"""Excluir veículo cadastrado por engano, inclusive o que teve venda cancelada."""

from sqlalchemy import func, select

from app.models import AuditLog, Cliente, EventoCobranca, Venda
from tests.conftest import nova_venda, novo_veiculo
from tests.test_cobranca import asaas_falso, venda_parcelada  # noqa: F401 (fixture)


def test_veiculo_sem_venda_sai_direto(dono, gerente):
    v = novo_veiculo(dono)
    assert gerente.delete(f"/veiculos/{v['id']}").status_code == 403  # só o dono
    assert dono.delete(f"/veiculos/{v['id']}").status_code == 204
    assert dono.get(f"/veiculos/{v['id']}").status_code == 404


def test_venda_ativa_nao_deixa_excluir(dono):
    v = novo_veiculo(dono)
    nova_venda(dono, v["id"])
    r = dono.delete(f"/veiculos/{v['id']}?com_vendas_canceladas=true")
    assert r.status_code == 409
    assert "tem venda registrada" in r.json()["detail"]


def test_venda_cancelada_sai_junto_com_confirmacao(dono, db):
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"])
    assert (
        dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "Cadastro errado"}).status_code
        == 200
    )

    detalhe = dono.get(f"/veiculos/{v['id']}").json()
    assert detalhe["vendas_canceladas"] == 1
    assert detalhe["exclusao_bloqueada"] is None

    # sem confirmar a venda cancelada, recusa e explica
    r = dono.delete(f"/veiculos/{v['id']}")
    assert r.status_code == 409
    assert "Confirme" in r.json()["detail"]

    assert dono.delete(f"/veiculos/{v['id']}?com_vendas_canceladas=true").status_code == 204
    assert dono.get(f"/veiculos/{v['id']}").status_code == 404
    assert db.get(Venda, venda["id"]) is None
    # o comprador continua no cadastro
    assert db.scalar(select(func.count()).select_from(Cliente)) == 1
    # a exclusão fica no histórico
    excluidos = db.scalars(select(AuditLog.entidade).where(AuditLog.acao == "excluiu")).all()
    assert "venda" in excluidos and "veiculo" in excluidos


def test_carne_no_asaas_mantem_o_historico(dono, db, asaas_falso):  # noqa: F811
    venda = venda_parcelada(dono)
    assert (
        dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "Desistiu"}).status_code == 200
    )
    veiculo_id = venda["veiculo"]["id"]
    detalhe = dono.get(f"/veiculos/{veiculo_id}").json()
    assert "carnê no Asaas" in detalhe["exclusao_bloqueada"]
    r = dono.delete(f"/veiculos/{veiculo_id}?com_vendas_canceladas=true")
    assert r.status_code == 409
    assert "carnê no Asaas" in r.json()["detail"]
    assert db.scalar(select(func.count()).select_from(EventoCobranca)) > 0


def test_gerente_nao_ve_os_campos_de_exclusao(dono, gerente):
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"])
    dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "x"})
    detalhe = gerente.get(f"/veiculos/{v['id']}").json()
    assert detalhe["vendas_canceladas"] == 0 and detalhe["exclusao_bloqueada"] is None
