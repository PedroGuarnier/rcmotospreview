"""Régua da loja (pedido do Pedro, 19/12/2026): mensagem no 1º e no 3º dia de atraso,
ligação a partir do 7º e mensagens continuando depois da ligação.

    python -m app.regua_loja            # só mostra o que mudaria
    python -m app.regua_loja --gravar   # grava

A régua padrão do sistema (D−3, D0, D+2, D+5, D+7 ligação, D+15 alerta) continua sendo a
do contrato para instalações novas; este comando ajusta a régua que já existe no banco:

- "Atraso: mensagem educada" passa de D+2 para D+1;
- "Atraso: mensagem firme" passa de D+5 para D+3;
- entram duas mensagens depois da ligação: D+10 e D+20.

Só mexe em etapa que ainda está como o sistema criou (mesmo dia e mesmo nome); etapa que a
loja já editou fica como está e aparece no resumo. Dia já ocupado por outra etapa também
não é tocado. Pode rodar de novo: o que já está ajustado é pulado. Tudo pelo ORM, no
Histórico com o dono como autor.
"""

import argparse
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import regua
from app.db import SessionLocal
from app.models import AcaoEtapa, EtapaRegua, Perfil, Usuario

# (dia de hoje, nome do sistema) -> dia novo
MUDAR_DIA = {
    (2, "Atraso: mensagem educada"): 1,
    (5, "Atraso: mensagem firme"): 3,
}
NOVAS: list[tuple[int, str, str]] = [
    (
        10,
        "Atraso: depois da ligação",
        "{primeiro_nome}, tentamos falar com você sobre a parcela {numero}/{total_parcelas} de "
        "{valor_atualizado}, em aberto há {dias_atraso} dias. Para regularizar, segue o Pix:"
        "\n{pix}\n\nSe preferir combinar outra forma de pagamento, responda esta mensagem.",
    ),
    (
        20,
        "Atraso: nova mensagem",
        "{primeiro_nome}, a parcela {numero}/{total_parcelas} de {valor_atualizado} continua "
        "em aberto há {dias_atraso} dias. Pix para pagamento:\n{pix}\n\nBoleto e outras "
        "formas: {link}\n\nSe precisar conversar sobre o pagamento, responda esta mensagem.",
    ),
]


def ajustar(db: Session, autor: Usuario, gravar: bool) -> list[str]:
    """Aplica (ou só descreve) o ajuste. Devolve as linhas do resumo."""
    db.info["usuario"] = autor  # quem aparece no Histórico
    regua.garantir_regua_padrao(db)
    etapas = list(db.scalars(select(EtapaRegua).order_by(EtapaRegua.dias)))
    ocupados = {e.dias for e in etapas}
    linhas: list[str] = []

    for (dia, nome), novo in MUDAR_DIA.items():
        ja_feita = next((e for e in etapas if e.nome == nome and e.dias == novo), None)
        etapa = next((e for e in etapas if e.nome == nome and e.dias == dia), None)
        if ja_feita is not None:
            linhas.append(f"= {nome}: já está no D+{novo}.")
        elif etapa is None:
            linhas.append(f"! {nome}: não está mais como o sistema criou (D+{dia}); não mexi.")
        elif novo in ocupados:
            linhas.append(f"! {nome}: o D+{novo} já tem outra etapa; não mexi.")
        else:
            linhas.append(f"> {nome}: D+{dia} → D+{novo}.")
            ocupados.discard(dia)
            ocupados.add(novo)
            if gravar:
                etapa.dias = novo

    for dia, nome, texto in NOVAS:
        if any(e.nome == nome for e in etapas):
            linhas.append(f"= {nome}: já existe.")
        elif dia in ocupados:
            linhas.append(f"! {nome}: o D+{dia} já tem outra etapa; não criei.")
        else:
            linhas.append(f"+ {nome}: mensagem nova no D+{dia}.")
            ocupados.add(dia)
            if gravar:
                db.add(EtapaRegua(dias=dia, nome=nome, acao=AcaoEtapa.mensagem, texto=texto))

    if gravar:
        db.commit()
    else:
        db.rollback()
    return linhas


def executar(gravar: bool) -> int:
    with SessionLocal() as db:
        autor = db.scalar(
            select(Usuario)
            .where(Usuario.perfil == Perfil.dono, Usuario.ativo.is_(True))
            .order_by(Usuario.id)
        )
        if autor is None:
            print("Crie o dono antes (python -m app.seed).")
            return 1
        for linha in ajustar(db, autor, gravar):
            print(linha)
        print()
        for etapa in db.scalars(select(EtapaRegua).order_by(EtapaRegua.dias)):
            situacao = "" if etapa.ativa else " (desligada)"
            print(f"  D{etapa.dias:+d}  {etapa.nome}{situacao}")
    if not gravar:
        print("\nNada foi gravado. Para gravar: python -m app.regua_loja --gravar")
    else:
        print("\nRégua ajustada.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--gravar", action="store_true", help="grava (sem isso, só mostra)")
    sys.exit(executar(parser.parse_args().gravar))


if __name__ == "__main__":
    main()
