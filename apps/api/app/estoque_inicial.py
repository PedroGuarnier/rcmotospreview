"""Carga do estoque a partir de uma planilha (.csv), com a ilustração (desenho) de cada veículo.

    python -m app.estoque_inicial                       # confere a planilha padrão, sem gravar
    python -m app.estoque_inicial --gravar              # cadastra o que ainda não existe
    python -m app.estoque_inicial outra.csv --gravar    # outra planilha

A planilha padrão é `estoque_inicial/estoque.csv` (separada por ponto e vírgula, como o Excel em
português salva), com os desenhos em `estoque_inicial/ilustracoes/`. Colunas:

    ilustracao;marca;modelo;ano_fabricacao;ano_modelo;cor;km;placa;valor_compra;preco_venda;observacoes

- `valor_compra` e `preco_venda` podem ficar em branco: nada é chutado. A equipe informa os
  valores na tela do veículo (sem valor de compra o estoque avisa e a venda não é registrada).
- Todo veículo da planilha entra "à venda" e aparece no site (decisão da loja, 07/12/2026). O
  preço só aparece no site se alguém ligar "Mostrar preço no site" no veículo; sem isso, o site
  mostra "Quer saber mais?" e o WhatsApp.
- Pode rodar de novo: o veículo que já existe (mesma placa, ou mesma marca, modelo, anos e cor)
  não é cadastrado de novo; se ainda estiver em "preparação" (carga antiga, de antes dessa
  decisão), passa para "à venda". Cadastro e mudança passam por `criar_veiculo` e
  `atualizar_veiculo`, como na tela: audit log com o dono como autor.
"""

import argparse
import csv
import sys
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app import fotos, schemas
from app.db import SessionLocal
from app.models import Perfil, Situacao, TipoVeiculo, Usuario, Veiculo
from app.rotas.veiculos import atualizar_veiculo, criar_veiculo

PASTA = Path(__file__).resolve().parent.parent / "estoque_inicial"
PLANILHA_PADRAO = PASTA / "estoque.csv"
COLUNAS = (
    "ilustracao",
    "marca",
    "modelo",
    "ano_fabricacao",
    "ano_modelo",
    "cor",
    "km",
    "placa",
    "valor_compra",
    "preco_venda",
    "observacoes",
)


@dataclass
class Linha:
    numero: int
    dados: schemas.VeiculoCriar | None
    ilustracao: Path | None
    erros: list[str]
    nome: str  # "Honda CG 160 Titan 2025/2026 Cinza", para as mensagens


def valor(texto: str) -> Decimal | None:
    """'R$ 12.500,00', '12500', '12.500' ou '12500,5' → Decimal. Vazio → None."""
    limpo = texto.replace("R$", "").replace(" ", "").strip()
    if not limpo:
        return None
    if "," in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif limpo.count(".") == 1 and len(limpo.split(".")[1]) == 3:
        limpo = limpo.replace(".", "")  # "12.500" = doze mil e quinhentos
    try:
        return Decimal(limpo)
    except InvalidOperation as exc:
        raise ValueError(f"valor inválido: {texto!r}") from exc


def inteiro(texto: str) -> int | None:
    limpo = texto.replace(".", "").replace(" ", "").strip()
    if not limpo:
        return None
    if not limpo.isdigit():
        raise ValueError(f"número inválido: {texto!r}")
    return int(limpo)


def ler_planilha(caminho: Path) -> list[Linha]:
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        leitor = csv.DictReader(arquivo, delimiter=";")
        faltam = [c for c in COLUNAS if c not in (leitor.fieldnames or [])]
        if faltam:
            sys.exit(f"A planilha não tem as colunas: {', '.join(faltam)}.")
        linhas = []
        for numero, bruto in enumerate(leitor, start=2):
            campo = {k: (bruto.get(k) or "").strip() for k in COLUNAS}
            if not any(campo.values()):
                continue
            linhas.append(_interpretar(numero, campo, caminho.parent))
        return linhas


def _interpretar(numero: int, campo: dict[str, str], pasta: Path) -> Linha:
    erros: list[str] = []
    numeros: dict[str, object] = {}
    for chave, conversor in (
        ("ano_fabricacao", inteiro),
        ("ano_modelo", inteiro),
        ("km", inteiro),
        ("valor_compra", valor),
        ("preco_venda", valor),
    ):
        try:
            numeros[chave] = conversor(campo[chave])
        except ValueError as exc:
            erros.append(f"{chave}: {exc}")

    ilustracao = None
    if campo["ilustracao"]:
        nome = Path(campo["ilustracao"]).name  # só o nome: nada de caminho para fora da pasta
        ilustracao = pasta / "ilustracoes" / nome
        if not ilustracao.is_file():
            erros.append(f"ilustração não encontrada: ilustracoes/{nome}")

    dados = None
    if not erros:
        try:
            dados = schemas.VeiculoCriar(
                tipo=TipoVeiculo.moto,
                marca=campo["marca"],
                modelo=campo["modelo"],
                cor=campo["cor"] or None,
                placa=campo["placa"] or None,
                observacoes=campo["observacoes"] or None,
                situacao=Situacao.a_venda,
                **numeros,
            )
        except ValidationError as exc:
            erros.extend(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors())
    anos = "/".join(a for a in (campo["ano_fabricacao"], campo["ano_modelo"]) if a)
    nome = " ".join(x for x in (campo["marca"], campo["modelo"], anos, campo["cor"]) if x)
    return Linha(numero, dados, ilustracao, erros, nome or f"linha {numero}")


def ja_existe(db, dados: schemas.VeiculoCriar) -> Veiculo | None:
    if dados.placa:
        return db.scalar(select(Veiculo).where(Veiculo.placa == dados.placa))
    return db.scalar(
        select(Veiculo).where(
            Veiculo.marca == dados.marca,
            Veiculo.modelo == dados.modelo,
            Veiculo.ano_fabricacao.is_(None)
            if dados.ano_fabricacao is None
            else Veiculo.ano_fabricacao == dados.ano_fabricacao,
            Veiculo.ano_modelo.is_(None)
            if dados.ano_modelo is None
            else Veiculo.ano_modelo == dados.ano_modelo,
            Veiculo.cor.is_(None) if dados.cor is None else Veiculo.cor == dados.cor,
        )
    )


def cadastrar(db, linha: Linha, autor: Usuario) -> Veiculo:
    """Cria o veículo pelo mesmo caminho da tela e põe a ilustração (audit log pelo ORM)."""
    assert linha.dados is not None
    veiculo = criar_veiculo(db, linha.dados, autor)
    if linha.ilustracao is not None:
        caminho = fotos.salvar_ilustracao(veiculo.id, linha.ilustracao.read_bytes())
        try:
            db.info["usuario"] = autor
            veiculo.ilustracao = caminho
            db.commit()
        except Exception:
            fotos.apagar_arquivos(caminho)
            raise
    return veiculo


def _faltam(dados: schemas.VeiculoCriar) -> str:
    faltam = [
        nome
        for nome, valor in (("valor de compra", dados.valor_compra), ("preço", dados.preco_venda))
        if valor is None
    ]
    return (
        f" (falta{'m' if len(faltam) > 1 else ''} {' e '.join(faltam)} no sistema)"
        if faltam
        else ""
    )


def executar(caminho: Path, gravar: bool) -> int:
    linhas = ler_planilha(caminho)
    recusadas = [linha for linha in linhas if linha.erros]
    for linha in recusadas:
        print(f"✗ linha {linha.numero} ({linha.nome}): " + "; ".join(linha.erros))
    if recusadas:
        print(f"\n{len(recusadas)} de {len(linhas)} linhas com problema. Nada foi gravado.")
        return 1

    with SessionLocal() as db:
        autor = db.scalar(select(Usuario).where(Usuario.perfil == Perfil.dono))
        if autor is None:
            print("Crie o dono antes (python -m app.seed).")
            return 1
        novos = mudados = 0
        for linha in linhas:
            assert linha.dados is not None
            existente = ja_existe(db, linha.dados)
            if existente is not None:
                if existente.situacao != Situacao.preparacao:
                    print(f"= {linha.nome}: já está no estoque (veículo {existente.id}), pulei.")
                    continue
                qual = f"{linha.nome} (veículo {existente.id})"
                if gravar:
                    try:
                        atualizar_veiculo(
                            db,
                            existente,
                            schemas.VeiculoAtualizar(situacao=Situacao.a_venda),
                            autor,
                        )
                    except HTTPException as exc:
                        db.rollback()
                        print(f"! {qual}: ficou em preparação: {exc.detail}")
                        continue
                    print(f"> {qual}: passou para à venda (no site).")
                else:
                    print(f"> {qual}: em preparação, passaria para à venda.")
                mudados += 1
                continue
            onde = "à venda (no site)" + _faltam(linha.dados)
            if gravar:
                veiculo = cadastrar(db, linha, autor)
                print(f"+ {linha.nome}: cadastrado como veículo {veiculo.id}, {onde}.")
            else:
                print(f"+ {linha.nome}: seria cadastrado, {onde}.")
            novos += 1
    if not gravar:
        print(
            f"\n{novos} para cadastrar e {mudados} para pôr à venda. "
            "Para gravar de verdade: --gravar"
        )
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("planilha", nargs="?", type=Path, default=PLANILHA_PADRAO)
    parser.add_argument("--gravar", action="store_true", help="cadastra (sem isso, só confere)")
    args = parser.parse_args()
    if not args.planilha.is_file():
        sys.exit(f"Planilha não encontrada: {args.planilha}")
    sys.exit(executar(args.planilha, args.gravar))


if __name__ == "__main__":
    main()
