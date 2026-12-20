"""Ajuste da régua da loja (19/12/2026): D+1 e D+3 em mensagem, ligação no D+7 e mensagens
depois da ligação (D+10 e D+20). Só mexe no que ainda está como o sistema criou."""

from datetime import timedelta

from sqlalchemy import func, select

from app import regua, regua_loja
from app.models import AuditLog, EtapaRegua, Parcela, Perfil, Usuario
from tests.conftest import cliente_logado  # noqa: F401
from tests.test_cobranca import asaas_falso, venda_parcelada  # noqa: F401
from tests.test_regua import TODOS_OS_DIAS, etapas, rodar


def dias(db) -> dict[int, str]:
    db.expire_all()
    return {e.dias: e.nome for e in db.scalars(select(EtapaRegua))}


def dono_de(db) -> Usuario:
    return db.scalar(select(Usuario).where(Usuario.perfil == Perfil.dono))


def test_ajuste_so_mostra_sem_gravar_e_grava_uma_vez(dono, db):
    autor = dono_de(db)
    linhas = regua_loja.ajustar(db, autor, gravar=False)
    assert "> Atraso: mensagem educada: D+2 → D+1." in linhas
    assert db.scalar(select(func.count(EtapaRegua.id))) == 0  # nada gravado

    regua_loja.ajustar(db, autor, gravar=True)
    assert dias(db) == {
        -3: "Lembrete",
        0: "Vence hoje",
        1: "Atraso: mensagem educada",
        3: "Atraso: mensagem firme",
        7: "Ligação (se não respondeu)",
        10: "Atraso: depois da ligação",
        15: "Alerta interno",
        20: "Atraso: nova mensagem",
    }
    # pelo ORM: as duas mudanças de dia e as duas etapas novas vão para o Histórico
    registros = db.scalars(select(AuditLog).where(AuditLog.entidade == "etapa_regua")).all()
    assert {r.acao for r in registros} >= {"criou", "alterou"}
    assert all(r.usuario_id == autor.id for r in registros)

    de_novo = regua_loja.ajustar(db, autor, gravar=True)  # rodar de novo não muda nada
    assert all(linha.startswith("=") for linha in de_novo)


def test_etapa_editada_pela_loja_fica_como_esta(dono, db):
    regua.garantir_regua_padrao(db)
    educada = db.scalar(select(EtapaRegua).where(EtapaRegua.dias == 2))
    educada.dias = 4  # a loja já mexeu
    db.add(EtapaRegua(dias=3, nome="Da loja", acao=regua.AcaoEtapa.mensagem, texto="Oi"))
    db.commit()
    linhas = regua_loja.ajustar(db, dono_de(db), gravar=True)
    assert any(lin.startswith("! Atraso: mensagem educada") for lin in linhas)
    assert any(lin.startswith("! Atraso: mensagem firme: o D+3") for lin in linhas)
    assert dias(db)[4] == "Atraso: mensagem educada" and dias(db)[5] == "Atraso: mensagem firme"


def test_regua_ajustada_dispara_nos_dias_novos(dono, asaas_falso, db):  # noqa: F811
    regua_loja.ajustar(db, dono_de(db), gravar=True)
    assert dono.put("/cobranca/regua/horario", json=TODOS_OS_DIAS).status_code == 200
    venda = venda_parcelada(dono)
    venc = db.scalar(
        select(Parcela.vencimento).where(Parcela.venda_id == venda["id"], Parcela.numero == 1)
    )
    assert etapas(rodar(db, venc + timedelta(days=1))) == [("1/3", 1, "registrado")]
    assert rodar(db, venc + timedelta(days=2)) == []
    assert etapas(rodar(db, venc + timedelta(days=3))) == [("1/3", 3, "registrado")]
    assert etapas(rodar(db, venc + timedelta(days=7))) == [("1/3", 7, "ligacao_pendente")]
    assert etapas(rodar(db, venc + timedelta(days=10))) == [("1/3", 10, "registrado")]
    assert etapas(rodar(db, venc + timedelta(days=15))) == [("1/3", 15, "alerta")]
    assert etapas(rodar(db, venc + timedelta(days=20))) == [("1/3", 20, "registrado")]
