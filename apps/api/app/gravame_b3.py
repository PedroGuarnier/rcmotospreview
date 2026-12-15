"""Gravame da venda parcelada na loja pela API da B3 (a loja é a credora).

O que a equipe faz pela linha do veículo, com confirmação na tela:
- **Registrar na B3** (inclusão de apontamento, alienação fiduciária): os dados saem da venda,
  do comprador, do veículo e do carnê; a tela mostra tudo antes (prévia) e o que falta.
  Devolve o número do apontamento, guardado em `PosVenda.gravame_b3_apontamento`.
- **Dar baixa na B3** quando o carnê é quitado (o aviso de quitação aponta para cá).
- **Cancelar na B3**: registro errado ou venda desfeita, até 30 dias do registro no Piauí e
  antes de o documento do veículo sair; depois disso, só a baixa.
- **Consultar na B3** (última posição pelo chassi): atualiza a situação e adota um gravame da
  loja registrado fora do sistema (mesmo credor e mesmo comprador), para dar baixa daqui.

Só para venda **parcelada na loja**: no financiamento quem registra e dá baixa é o banco. Cada
chamada vira uma linha em `gravame_b3_operacoes` (o que foi enviado e o que voltou, sem
credenciais); a mudança na pós-venda passa pelo ORM e vai para o Histórico. Nada aqui roda
sozinho: toda operação na B3 (que é cobrada por ela) sai de um clique de alguém.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import b3, linha, regua
from app.config import Config, obter_config
from app.models import (
    Cobranca,
    FormaPagamento,
    MunicipioTom,
    OperacaoB3,
    Parcela,
    PosVenda,
    SituacaoGravame,
    SituacaoParcela,
    StatusVenda,
    TipoPagamento,
    Usuario,
    Venda,
    VendaPagamento,
)
from app.tempo import hoje

ALIENACAO_FIDUCIARIA = 3
INDICE = "PREFIXADO"
PRAZO_CANCELAMENTO_DIAS = 30  # Piauí (manual de cancelamento)

# Tabela de situação do veículo na B3 (`codDetalheTransacao`).
DETALHES = {
    1: "Arrendamento mercantil",
    2: "Reserva de domínio",
    3: "Alienação fiduciária",
    4: "Baixada pelo credor",
    5: "Baixada pelo Detran",
    6: "Nunca constou no SNG",
    7: "Cancelada pelo credor",
    8: "Cancelada pelo Detran",
    9: "Arrendamento, documento emitido",
    10: "Reserva de domínio, documento emitido",
    11: "Alienação fiduciária, documento emitido",
    12: "Transferência de propriedade",
    13: "Transferência cancelada",
    14: "Não realizada: erro de comunicação",
    15: "Não realizada: chassi não localizado",
    16: "Não realizada: roubo/furto",
    17: "Não realizada: veículo com restrição",
    18: "Não realizada: dados divergentes",
    19: "Não realizada: erro de execução",
    20: "Penhor",
    21: "Penhor, documento emitido",
}
BAIXADO = {4, 5}
CANCELADO = {7, 8}

UFS = {
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA", "PB",
    "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
}  # fmt: skip


class ErroGravame(Exception):
    """Regra do sistema (não da B3): `status` é o HTTP da resposta (409 ou 422)."""

    def __init__(self, mensagem: str, status: int = 409):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status = status


# ---------- formatação no padrão da B3


def texto(valor: Any, tamanho: int, *, so_letras_e_numeros: bool = False) -> str:
    """Maiúsculas, sem acento, um espaço entre palavras, no tamanho máximo do campo."""
    s = unicodedata.normalize("NFKD", str(valor or "")).encode("ascii", "ignore").decode()
    s = s.upper()
    s = re.sub(r"[^A-Z0-9 ]" if so_letras_e_numeros else r"[^A-Z0-9 .,/\-]", " ", s)
    return re.sub(r"\s+", " ", s).strip()[:tamanho].strip()


def digitos(valor: Any) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def placa_b3(placa: str | None) -> str | None:
    s = re.sub(r"[^A-Z0-9]", "", (placa or "").upper())
    return s if re.fullmatch(r"[A-Z]{3}\d[A-Z0-9]\d{2}", s) else None


def chassi_b3(chassi: str | None) -> str | None:
    s = re.sub(r"[^A-Z0-9]", "", (chassi or "").upper())
    return s if 6 <= len(s) <= 21 else None


def telefone_b3(numero: str | None) -> tuple[str, str] | None:
    d = digitos(numero)
    if len(d) > 11 and d.startswith("55"):
        d = d[2:]
    if len(d) < 10:
        return None
    return d[:2], d[2:][-9:]


def _valor(v: Decimal) -> float:
    return float(Decimal(v).quantize(Decimal("0.01"), ROUND_HALF_UP))


def _percentual(v: Decimal) -> float:
    return float(Decimal(v).quantize(Decimal("0.001"), ROUND_HALF_UP))


def _meses(inicio: date, fim: date) -> int:
    meses = (fim.year - inicio.year) * 12 + fim.month - inicio.month
    return max(meses + (1 if fim.day > inicio.day else 0), 1)


def _soma_meses(dia: date, meses: int) -> date:
    ano, mes = divmod(dia.month - 1 + meses, 12)
    ano, mes = dia.year + ano, mes + 1
    for d in (dia.day, 30, 29, 28):
        try:
            return date(ano, mes, d)
        except ValueError:
            continue
    raise ValueError(dia)


def cidade_chave(cidade: str | None) -> str:
    return texto(cidade, 80, so_letras_e_numeros=True)


# ---------- o que a venda tem


def parcelado_na_loja(venda: Venda) -> VendaPagamento | None:
    """A parte "parcelado na loja" da venda (a loja é a credora), ou None."""
    for parte in venda.pagamentos:
        if parte.tipo == TipoPagamento.parcelado_loja:
            return parte
    return None


def se_aplica(venda: Venda) -> bool:
    """Gravame pela B3 só na venda parcelada na loja, registrada no sistema."""
    if venda.importada:
        return False
    return parcelado_na_loja(venda) is not None or venda.forma == FormaPagamento.parcelado_loja


def _parcelas(db: Session, venda: Venda) -> list[tuple[date, Decimal]]:
    cobranca_id = db.scalar(select(Cobranca.id).where(Cobranca.venda_id == venda.id))
    if cobranca_id is not None:
        linhas = db.execute(
            select(Parcela.vencimento, Parcela.valor)
            .where(
                Parcela.cobranca_id == cobranca_id,
                Parcela.situacao != SituacaoParcela.cancelada,
            )
            .order_by(Parcela.numero)
        ).all()
        if linhas:
            return [(v, valor) for v, valor in linhas]
    parte = parcelado_na_loja(venda)
    n = (parte.numero_parcelas if parte else None) or venda.numero_parcelas
    valor = (parte.valor_parcela if parte else None) or venda.valor_parcela
    primeiro = (parte.primeiro_vencimento if parte else None) or venda.primeiro_vencimento
    if not (n and valor and primeiro):
        return []
    return [(_soma_meses(primeiro, i), valor) for i in range(n)]


def _principal(venda: Venda) -> Decimal | None:
    parte = parcelado_na_loja(venda)
    if parte is not None:
        return parte.valor
    if venda.entrada is not None:
        return venda.valor - venda.entrada
    return None


def municipio_salvo(db: Session, uf: str | None, cidade: str | None) -> int | None:
    if not uf or not cidade:
        return None
    return db.scalar(
        select(MunicipioTom.codigo).where(
            MunicipioTom.uf == uf.upper(), MunicipioTom.cidade == cidade_chave(cidade)
        )
    )


def _guardar_municipio(db: Session, uf: str, cidade: str, codigo: int) -> None:
    chave = cidade_chave(cidade)
    registro = db.scalar(
        select(MunicipioTom).where(MunicipioTom.uf == uf.upper(), MunicipioTom.cidade == chave)
    )
    if registro is None:
        db.add(MunicipioTom(uf=uf.upper(), cidade=chave, codigo=codigo))
    elif registro.codigo != codigo:
        registro.codigo = codigo


# ---------- escolhas da tela e prévia


@dataclass
class Escolhas:
    """O que a equipe confere ou completa na tela antes de registrar."""

    numero_contrato: str | None = None
    municipio_tom: int | None = None  # da cidade do comprador
    uf_placa: str | None = None
    veiculo_novo: bool = False
    remarcado: bool = False


def sugestoes(db: Session, venda: Venda, config: Config | None = None) -> Escolhas:
    config = config or obter_config()
    pos = db.scalar(select(PosVenda).where(PosVenda.venda_id == venda.id))
    parte = parcelado_na_loja(venda)
    contrato = (
        (pos.gravame_contrato if pos else None)
        or (parte.contrato if parte else None)
        or f"RC{venda.id:06d}"
    )
    cliente = venda.cliente
    tom = municipio_salvo(db, cliente.uf, cliente.cidade)
    if (
        tom is None
        and config.b3_credor_municipio_tom
        and (cliente.uf or "").upper() == config.b3_credor_uf.upper()
        and cidade_chave(cliente.cidade)
        and cidade_chave(cliente.cidade) == cidade_chave(config.b3_cidade_liberacao)
    ):
        tom = int(digitos(config.b3_credor_municipio_tom) or 0) or None
    veiculo = venda.veiculo
    return Escolhas(
        numero_contrato=contrato,
        municipio_tom=tom,
        uf_placa=config.b3_uf_licenciamento.upper() if placa_b3(veiculo.placa) else None,
        veiculo_novo=veiculo.km == 0,
        remarcado=False,
    )


@dataclass
class Previa:
    grupos: list[tuple[str, list[tuple[str, str]]]] = field(default_factory=list)
    faltando: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    dados: dict | None = None  # o corpo da inclusão (None enquanto faltar algo)


def _endereco(
    nome: str,
    logradouro: str | None,
    numero: str | None,
    complemento: str | None,
    bairro: str | None,
    uf: str | None,
    tom: int | None,
    cep: str | None,
    telefone: str | None,
    falta: list[str],
) -> dict:
    fone = telefone_b3(telefone)
    cep_d = digitos(cep)
    uf_ok = (uf or "").upper() if (uf or "").upper() in UFS else None
    itens = (
        (logradouro, "endereço (rua)"),
        (numero, "número do endereço"),
        (bairro, "bairro"),
        (uf_ok, "UF"),
        (tom, "código TOM do município"),
        (len(cep_d) == 8 or None, "CEP"),
        (fone, "telefone com DDD"),
    )
    falta.extend(f"{nome}: {rotulo}" for valor, rotulo in itens if not valor)
    bloco: dict[str, Any] = {
        "nomeEndereco": texto(logradouro, 30),
        "numEndereco": texto(numero, 5),
        "nomeBairroEndereco": texto(bairro, 20),
        "siglaUfEndereco": uf_ok,
        "codMunicipioEndereco": tom,
        "numCepEndereco": cep_d[:8],
        "numDddTelefone": fone[0] if fone else None,
        "numTelefone": fone[1] if fone else None,
    }
    if complemento and texto(complemento, 20):
        bloco["descComplementoEndereco"] = texto(complemento, 20)
    return bloco


def montar(db: Session, venda: Venda, escolhas: Escolhas, config: Config | None = None) -> Previa:
    """O corpo da inclusão do apontamento, a prévia para a tela e o que falta."""
    config = config or obter_config()
    previa = Previa()
    falta = previa.faltando
    veiculo = venda.veiculo
    cliente = venda.cliente

    # Veículo
    chassi = chassi_b3(veiculo.chassi)
    placa = placa_b3(veiculo.placa)
    renavam = digitos(veiculo.renavam)
    if not chassi:
        falta.append("Veículo: chassi")
    if not veiculo.ano_fabricacao or not veiculo.ano_modelo:
        falta.append("Veículo: ano de fabricação e ano do modelo")
    if not escolhas.veiculo_novo:
        if not placa:
            falta.append("Veículo: placa (ou marque 0 km)")
        if not renavam:
            falta.append("Veículo: RENAVAM (veículo emplacado)")
    uf_placa = (escolhas.uf_placa or "").upper()
    if not escolhas.veiculo_novo and uf_placa not in UFS:
        falta.append("Veículo: UF da placa")
    uf_lic = config.b3_uf_licenciamento.upper()
    bloco_veiculo: dict[str, Any] = {
        "numChassi": chassi,
        "indRemarcacao": 1 if escolhas.remarcado else 0,
        "numAnoFabricacao": veiculo.ano_fabricacao,
        "numAnoModelo": veiculo.ano_modelo,
        "indVeiculoNovo": 1 if escolhas.veiculo_novo else 0,
        "siglaUfLicenciamento": uf_lic,
    }
    if not escolhas.veiculo_novo:
        bloco_veiculo.update(
            {"siglaUfPlaca": uf_placa or None, "numPlaca": placa, "numRenavam": renavam or None}
        )

    # Credor (a loja)
    cnpj = digitos(config.b3_credor_cnpj)
    bloco_credor = {
        "nome": texto(config.b3_credor_nome, 40),
        "numDocumento": cnpj,
        **_endereco(
            "Loja (B3_CREDOR_*)",
            config.b3_credor_logradouro,
            config.b3_credor_numero,
            config.b3_credor_complemento,
            config.b3_credor_bairro,
            config.b3_credor_uf,
            int(digitos(config.b3_credor_municipio_tom) or 0) or None,
            config.b3_credor_cep,
            config.b3_credor_telefone,
            falta,
        ),
    }
    if not bloco_credor["nome"] or len(cnpj) != 14:
        falta.append("Loja (B3_CREDOR_*): razão social e CNPJ")

    # Comprador (financiado)
    doc = digitos(cliente.cpf_cnpj)
    if len(doc) not in (11, 14):
        falta.append("Comprador: CPF ou CNPJ")
    if escolhas.municipio_tom is not None and not 1 <= escolhas.municipio_tom <= 9999:
        falta.append("Comprador: código TOM com até 4 dígitos")
    bloco_financiado = {
        "nome": texto(cliente.nome, 40),
        "indTipoDocumento": 2 if len(doc) == 14 else 1,
        "numDocumento": doc,
        **_endereco(
            "Comprador",
            cliente.logradouro,
            cliente.numero,
            cliente.complemento,
            cliente.bairro,
            cliente.uf,
            escolhas.municipio_tom,
            cliente.cep,
            cliente.telefone or cliente.telefone2,
            falta,
        ),
    }

    # Contrato
    parcelas = _parcelas(db, venda)
    principal = _principal(venda)
    numero = texto(escolhas.numero_contrato, 20, so_letras_e_numeros=True).replace(" ", "")
    if not numero:
        falta.append("Contrato: número")
    if not parcelas:
        falta.append("Contrato: parcelas do carnê")
    if not principal or principal <= 0:
        falta.append("Contrato: valor financiado")
    cidade_lib = texto(config.b3_cidade_liberacao, 25, so_letras_e_numeros=True)
    if not cidade_lib:
        falta.append("Loja: cidade de liberação (B3_CIDADE_LIBERACAO)")
    bloco_contrato: dict[str, Any] = {}
    if parcelas and principal:
        primeiro, valor_parcela = parcelas[0]
        ultimo = parcelas[-1][0]
        parte = parcelado_na_loja(venda)
        taxa = parte.taxa_mes if parte and parte.taxa_mes else Decimal("0")
        cfg = regua.configuracao(db)
        multa = cfg.cobranca_multa_percentual or Decimal("0")
        mora = cfg.cobranca_juros_mes_percentual or Decimal("0")
        bloco_contrato = {
            "numContrato": numero,
            "dtContrato": venda.data_venda.isoformat(),
            "qteMesesVigenciaContrato": max(_meses(venda.data_venda, ultimo), len(parcelas)),
            "codTipoApontamento": ALIENACAO_FIDUCIARIA,
            "valPrincipal": _valor(principal),
            "dtLiberacao": venda.data_venda.isoformat(),
            "siglaUfLiberacao": config.b3_credor_uf.upper(),
            "nomeCidadeLiberacao": cidade_lib,
            "dtVencimentoPrimeiraParcela": primeiro.isoformat(),
            "dtVencimentoUltimaParcela": ultimo.isoformat(),
            "valParcela": _valor(valor_parcela),
            "nomeIndiceCorrecaoUtilizado": INDICE,
            "indMulta": 1 if multa > 0 else 0,
            "indJurosMora": 1 if mora > 0 else 0,
            "indPenalidade": 0,
            "indComissao": 0,
            "numDocumentoVendedor": cnpj,
            "indTipoDocumentoRecebedor": 2,
            "numDocumentoRecebedor": cnpj,
        }
        if multa > 0:
            bloco_contrato["valPercentualMulta"] = _percentual(multa)
        if mora > 0:
            bloco_contrato["valPercentualJurosMora"] = _percentual(mora)
        if taxa > 0:
            anual = ((1 + taxa / 100) ** 12 - 1) * 100
            bloco_contrato["valPercentualTaxaJurosMes"] = _percentual(taxa)
            bloco_contrato["valPercentualTaxaJurosAno"] = _percentual(anual)
        if primeiro < hoje():
            previa.avisos.append(
                "A primeira parcela já venceu: a B3 pode recusar (o vencimento da 1ª parcela "
                "não pode ser antes do dia do registro)."
            )
        if (cliente.uf or "").upper() and (cliente.uf or "").upper() != uf_lic:
            previa.avisos.append(
                f"O comprador mora fora do {uf_lic}: a B3 pode recusar o endereço de outra UF."
            )

    def moeda(v: Any) -> str:
        t = f"{Decimal(str(v)):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return f"R$ {t}"

    def dia(v: str | None) -> str:
        return date.fromisoformat(v).strftime("%d/%m/%Y") if v else "—"

    def doc_mascarado(d: str) -> str:
        return f"•••{d[-4:]}" if d else "—"

    previa.grupos = [
        (
            "Veículo",
            [
                ("Chassi", chassi or "—"),
                ("Placa", "0 km" if escolhas.veiculo_novo else (placa or "—")),
                ("UF da placa", "—" if escolhas.veiculo_novo else (uf_placa or "—")),
                ("RENAVAM", "—" if escolhas.veiculo_novo else (renavam or "—")),
                ("Ano", f"{veiculo.ano_fabricacao or '—'}/{veiculo.ano_modelo or '—'}"),
                ("Remarcado", "Sim" if escolhas.remarcado else "Não"),
                ("UF do gravame", uf_lic),
            ],
        ),
        (
            "Credor (a loja)",
            [
                ("Nome", bloco_credor["nome"] or "—"),
                (
                    "CNPJ",
                    f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}"
                    if len(cnpj) == 14
                    else "—",
                ),
            ],
        ),
        (
            "Comprador",
            [
                ("Nome", bloco_financiado["nome"] or "—"),
                ("CPF/CNPJ", doc_mascarado(doc)),
                (
                    "Endereço",
                    " ".join(
                        x
                        for x in (
                            bloco_financiado["nomeEndereco"],
                            bloco_financiado["numEndereco"],
                            "-",
                            bloco_financiado["nomeBairroEndereco"],
                        )
                        if x
                    ).strip(" -")
                    or "—",
                ),
                ("UF", bloco_financiado["siglaUfEndereco"] or "—"),
                ("Município (TOM)", str(escolhas.municipio_tom or "—")),
                ("CEP", bloco_financiado["numCepEndereco"] or "—"),
            ],
        ),
        (
            "Contrato",
            [
                ("Número", numero or "—"),
                ("Data", dia(bloco_contrato.get("dtContrato"))),
                (
                    "Valor financiado",
                    moeda(bloco_contrato["valPrincipal"]) if bloco_contrato else "—",
                ),
                (
                    "Parcelas",
                    f"{len(parcelas)} × {moeda(parcelas[0][1])}" if parcelas else "—",
                ),
                ("1ª parcela", dia(bloco_contrato.get("dtVencimentoPrimeiraParcela"))),
                ("Última parcela", dia(bloco_contrato.get("dtVencimentoUltimaParcela"))),
                (
                    "Juros",
                    f"{bloco_contrato['valPercentualTaxaJurosMes']:.2f}% ao mês".replace(".", ",")
                    if "valPercentualTaxaJurosMes" in bloco_contrato
                    else "Sem juros",
                ),
                ("Tipo", "Alienação fiduciária"),
            ],
        ),
    ]
    if not falta:
        previa.dados = {
            "veiculo": bloco_veiculo,
            "credor": bloco_credor,
            "financiado": bloco_financiado,
            "contrato": bloco_contrato,
        }
    return previa


# ---------- operações


def _travar(db: Session, venda_id: int) -> None:
    """Uma operação na B3 por venda de cada vez (dois cliques não registram duas vezes)."""
    db.execute(select(Venda.id).where(Venda.id == venda_id).with_for_update())


def _operacao(
    db: Session,
    venda: Venda,
    tipo: str,
    usuario: Usuario | None,
    *,
    sucesso: bool,
    codigo: int | None,
    mensagem: str | None,
    apontamento: int | None = None,
    enviado: dict | None = None,
    resposta: Any = None,
) -> None:
    db.add(
        OperacaoB3(
            venda_id=venda.id,
            tipo=tipo,
            sucesso=sucesso,
            codigo=codigo,
            mensagem=(mensagem or "")[:500] or None,
            apontamento=apontamento,
            homologacao=b3.homologacao(),
            enviado=enviado,
            resposta=resposta if isinstance(resposta, dict) else None,
            usuario_id=usuario.id if usuario else None,
        )
    )


def _falhou(db: Session, venda: Venda, tipo: str, usuario: Usuario, erro: b3.ErroB3, **kw) -> None:
    """Grava a tentativa que falhou (fora da transação da regra) e repassa o erro."""
    db.rollback()
    _operacao(
        db,
        venda,
        tipo,
        usuario,
        sucesso=False,
        codigo=erro.codigo,
        mensagem=erro.mensagem,
        resposta=erro.corpo,
        **kw,
    )
    db.commit()
    raise erro


def _conferir_configurado() -> None:
    if not b3.configurado():
        raise ErroGravame(
            "A integração com a B3 ainda não está ligada no servidor (falta o cadastro da loja "
            "na B3: certificado, acesso e chave). Enquanto isso, anote o gravame à mão.",
            409,
        )


def _conferir_venda(venda: Venda, *, ativa: bool = True) -> None:
    if not se_aplica(venda):
        raise ErroGravame(
            "Gravame pela B3 só na venda parcelada na loja (no financiamento, quem registra é o "
            "banco).",
            422,
        )
    if ativa and venda.status != StatusVenda.ativa:
        raise ErroGravame("Esta venda foi cancelada.", 409)


def _validacao(venda: Venda, pos: PosVenda) -> dict:
    return {
        "numChassiVeiculo": chassi_b3(venda.veiculo.chassi),
        "numDocumentoFinanciado": digitos(venda.cliente.cpf_cnpj) or None,
        "numApontamento": pos.gravame_b3_apontamento,
    }


def registrar(db: Session, venda: Venda, escolhas: Escolhas, usuario: Usuario) -> int:
    """Inclusão do apontamento na B3. Devolve o número do apontamento."""
    _conferir_venda(venda)
    _conferir_configurado()
    _travar(db, venda.id)
    pos = linha.obter_pos_venda(db, venda)
    if pos.gravame_b3_apontamento is not None:
        raise ErroGravame(
            f"Este gravame já está registrado na B3 (apontamento {pos.gravame_b3_apontamento})."
        )
    if pos.gravame_situacao != SituacaoGravame.sem_gravame:
        raise ErroGravame(
            "O gravame desta venda já está anotado como registrado (feito fora do sistema). Use "
            "“Consultar na B3” para acompanhar daqui, ou corrija a anotação em “Editar”."
        )
    previa = montar(db, venda, escolhas)
    if previa.dados is None:
        raise ErroGravame("Falta preencher: " + "; ".join(previa.faltando) + ".", 422)
    try:
        with b3.cliente() as api:
            resposta = api.incluir_apontamento(previa.dados)
    except b3.ErroB3 as erro:
        _falhou(db, venda, "inclusao", usuario, erro, enviado=previa.dados)
    numero = b3._int(resposta.get("numApontamento"))
    if numero is None:
        _falhou(
            db,
            venda,
            "inclusao",
            usuario,
            b3.ErroB3(
                "A B3 respondeu sem o número do apontamento. Use “Consultar na B3”.",
                corpo={"data": resposta},
            ),
            enviado=previa.dados,
        )
    config = obter_config()
    pos.gravame_b3_apontamento = numero
    pos.gravame_b3_situacao = "ATIVO"
    pos.gravame_b3_detalhe = DETALHES[ALIENACAO_FIDUCIARIA]
    pos.gravame_b3_consultado_em = datetime.now(UTC)
    if pos.gravame_situacao == SituacaoGravame.sem_gravame:
        pos.gravame_situacao = SituacaoGravame.registrado
    pos.gravame_plataforma = linha.ONDE_REGISTRAR_GRAVAME
    pos.gravame_credor = texto(config.b3_credor_nome, 120) or pos.gravame_credor
    pos.gravame_contrato = previa.dados["contrato"]["numContrato"]
    pos.gravame_registrado_em = hoje()
    cliente = venda.cliente
    if escolhas.municipio_tom and cliente.uf and cliente.cidade:
        _guardar_municipio(db, cliente.uf, cliente.cidade, escolhas.municipio_tom)
    _operacao(
        db,
        venda,
        "inclusao",
        usuario,
        sucesso=True,
        codigo=b3.SUCESSO,
        mensagem=resposta.get("mensagemRetorno"),
        apontamento=numero,
        enviado=previa.dados,
        resposta={"data": resposta},
    )
    db.flush()
    if pos.gravame_baixa_avisada_em is None:
        linha.conferir_quitacao(db, venda.id)
    elif linha.carne_quitado(db, venda.id):
        pos.gravame_situacao = SituacaoGravame.baixa_pendente
    db.commit()
    return numero


def _pos_com_apontamento(db: Session, venda: Venda) -> PosVenda:
    pos = db.scalar(select(PosVenda).where(PosVenda.venda_id == venda.id))
    if pos is None or pos.gravame_b3_apontamento is None:
        raise ErroGravame(
            "Não há gravame desta venda registrado pela B3 no sistema. Se foi registrado fora, "
            "use “Consultar na B3”."
        )
    if pos.gravame_situacao in (SituacaoGravame.baixado, SituacaoGravame.sem_gravame):
        raise ErroGravame("Este gravame não está ativo.")
    return pos


def baixar(db: Session, venda: Venda, usuario: Usuario) -> None:
    """Baixa do apontamento: com o carnê quitado ou, na venda cancelada, quando já passou o
    prazo do cancelamento."""
    _conferir_venda(venda, ativa=False)
    _conferir_configurado()
    _travar(db, venda.id)
    pos = _pos_com_apontamento(db, venda)
    if venda.status == StatusVenda.ativa and not linha.carne_quitado(db, venda.id):
        raise ErroGravame("O carnê ainda não foi quitado: a baixa sai depois da última parcela.")
    validacao = _validacao(venda, pos)
    try:
        with b3.cliente() as api:
            resposta = api.baixar(validacao)
    except b3.ErroB3 as erro:
        _falhou(
            db, venda, "baixa", usuario, erro,
            apontamento=pos.gravame_b3_apontamento, enviado=validacao,
        )  # fmt: skip
    pos.gravame_situacao = SituacaoGravame.baixado
    pos.gravame_baixado_em = hoje()
    pos.gravame_b3_situacao = "BAIXADO"
    pos.gravame_b3_detalhe = DETALHES[4]
    pos.gravame_b3_consultado_em = datetime.now(UTC)
    _operacao(
        db,
        venda,
        "baixa",
        usuario,
        sucesso=True,
        codigo=b3.SUCESSO,
        mensagem=resposta.get("mensagemRetorno"),
        apontamento=pos.gravame_b3_apontamento,
        enviado=validacao,
        resposta={"data": resposta},
    )
    db.commit()


def cancelar(db: Session, venda: Venda, usuario: Usuario) -> None:
    """Cancelamento do apontamento (registro errado ou venda desfeita): vale também para venda
    cancelada. No Piauí, até 30 dias do registro e antes de sair o documento do veículo."""
    _conferir_venda(venda, ativa=False)
    _conferir_configurado()
    _travar(db, venda.id)
    pos = _pos_com_apontamento(db, venda)
    if (
        pos.gravame_registrado_em is not None
        and (hoje() - pos.gravame_registrado_em).days > PRAZO_CANCELAMENTO_DIAS
    ):
        raise ErroGravame(
            f"Passaram mais de {PRAZO_CANCELAMENTO_DIAS} dias do registro: a B3 só aceita a baixa."
        )
    validacao = _validacao(venda, pos)
    numero = pos.gravame_b3_apontamento
    try:
        with b3.cliente() as api:
            resposta = api.cancelar(validacao)
    except b3.ErroB3 as erro:
        _falhou(db, venda, "cancelamento", usuario, erro, apontamento=numero, enviado=validacao)
    nota = f"Gravame (apontamento {numero}) cancelado na B3 em {hoje():%d/%m/%Y}."
    pos.gravame_situacao = SituacaoGravame.sem_gravame
    pos.gravame_b3_apontamento = None
    pos.gravame_registrado_em = None
    pos.gravame_baixado_em = None
    pos.gravame_b3_situacao = "CANCELADO"
    pos.gravame_b3_detalhe = DETALHES[7]
    pos.gravame_b3_consultado_em = datetime.now(UTC)
    pos.gravame_obs = f"{pos.gravame_obs} {nota}".strip()[:300] if pos.gravame_obs else nota
    _operacao(
        db,
        venda,
        "cancelamento",
        usuario,
        sucesso=True,
        codigo=b3.SUCESSO,
        mensagem=resposta.get("mensagemRetorno"),
        apontamento=numero,
        enviado=validacao,
        resposta={"data": resposta},
    )
    db.commit()


def _data_b3(valor: Any) -> date | None:
    try:
        return date.fromisoformat(str(valor)[:10]) if valor else None
    except ValueError:
        return None


def consultar(db: Session, venda: Venda, usuario: Usuario) -> str:
    """Última posição do veículo na B3 (pelo chassi). Atualiza a situação; adota o gravame da
    loja feito fora do sistema; marca baixado/cancelado o que a B3 já fechou. Devolve a frase
    para a tela."""
    _conferir_venda(venda, ativa=False)
    _conferir_configurado()
    chassi = chassi_b3(venda.veiculo.chassi)
    placa = placa_b3(venda.veiculo.placa)
    if not chassi and not placa:
        raise ErroGravame("Cadastre o chassi do veículo para consultar na B3.", 422)
    _travar(db, venda.id)
    consulta = {"numChassi": chassi, "numPlaca": None if chassi else placa}
    try:
        with b3.cliente() as api:
            ap = api.ultima_posicao(chassi, None if chassi else placa)
    except b3.ErroB3 as erro:
        _falhou(db, venda, "consulta", usuario, erro, enviado=consulta)
    pos = linha.obter_pos_venda(db, venda)
    pos.gravame_b3_consultado_em = datetime.now(UTC)
    if ap is None:
        pos.gravame_b3_situacao = "SEM GRAVAME"
        pos.gravame_b3_detalhe = DETALHES[6]
        frase = "A B3 não tem gravame para este veículo."
        _operacao(
            db, venda, "consulta", usuario, sucesso=True, codigo=b3.SEM_RESULTADO,
            mensagem=frase, enviado=consulta,
        )  # fmt: skip
        db.commit()
        return frase
    numero = b3._int(ap.get("numApontamento"))
    situacao = texto(ap.get("descStatus"), 60) or None
    detalhe_cod = b3._int(ap.get("codDetalheTransacao"))
    fechado_em = _data_b3(ap.get("dtFechamento"))
    credor_doc = digitos((ap.get("credor") or {}).get("numDocumento"))
    financiado_doc = digitos((ap.get("financiado") or {}).get("numDocumento"))
    da_loja = bool(credor_doc) and credor_doc == digitos(obter_config().b3_credor_cnpj)
    do_comprador = bool(financiado_doc) and financiado_doc == digitos(venda.cliente.cpf_cnpj)
    pos.gravame_b3_situacao = situacao
    pos.gravame_b3_detalhe = DETALHES.get(detalhe_cod or 0) if detalhe_cod else None
    frase = f"Situação na B3: {situacao or 'sem informação'}"
    if pos.gravame_b3_detalhe:
        frase += f" ({pos.gravame_b3_detalhe.lower()})"
    if not da_loja:
        frase += ". O gravame mais recente deste veículo é de outro credor."
    elif numero is not None and numero == pos.gravame_b3_apontamento:
        if fechado_em and detalhe_cod in BAIXADO:
            pos.gravame_situacao = SituacaoGravame.baixado
            pos.gravame_baixado_em = pos.gravame_baixado_em or fechado_em
        elif fechado_em and detalhe_cod in CANCELADO:
            pos.gravame_situacao = SituacaoGravame.sem_gravame
            pos.gravame_b3_apontamento = None
            pos.gravame_registrado_em = None
        frase += "."
    elif (
        pos.gravame_b3_apontamento is None
        and do_comprador
        and fechado_em is None
        and (situacao or "").startswith("ATIVO")
        and venda.status == StatusVenda.ativa
    ):
        # Registrado pela loja fora do sistema: passa a ser acompanhado daqui.
        contrato = ((ap.get("contrato") or {}).get("dadosContrato") or {}).get("numContrato")
        pos.gravame_b3_apontamento = numero
        if pos.gravame_situacao == SituacaoGravame.sem_gravame:
            pos.gravame_situacao = SituacaoGravame.registrado
        pos.gravame_plataforma = linha.ONDE_REGISTRAR_GRAVAME
        pos.gravame_credor = texto((ap.get("credor") or {}).get("nome"), 120) or None
        pos.gravame_contrato = texto(contrato, 60) or pos.gravame_contrato
        pos.gravame_registrado_em = _data_b3(ap.get("dtInclusao")) or pos.gravame_registrado_em
        frase += f". Gravame da loja encontrado (apontamento {numero}): agora acompanhado aqui."
        db.flush()
        if pos.gravame_baixa_avisada_em is None:
            linha.conferir_quitacao(db, venda.id)
        elif linha.carne_quitado(db, venda.id):
            pos.gravame_situacao = SituacaoGravame.baixa_pendente
    else:
        frase += "."
    _operacao(
        db, venda, "consulta", usuario, sucesso=True, codigo=b3.SUCESSO, mensagem=frase,
        apontamento=numero, enviado=consulta,
    )  # fmt: skip
    db.commit()
    return frase


def operacoes(db: Session, venda_id: int, limite: int = 20) -> list[OperacaoB3]:
    return list(
        db.scalars(
            select(OperacaoB3)
            .where(OperacaoB3.venda_id == venda_id)
            .order_by(OperacaoB3.id.desc())
            .limit(limite)
        )
    )
