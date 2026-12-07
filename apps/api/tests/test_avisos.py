"""Comissão de venda cancelada (aparece em Comissões; a paga pede acerto), avisos do sistema e
o resumo da semana, sempre filtrados pelo perfil."""

from datetime import timedelta

from sqlalchemy import select

from app.models import Parcela
from app.tempo import hoje
from tests.conftest import nova_venda, novo_veiculo
from tests.test_cobranca import asaas_falso, venda_parcelada  # noqa: F401 (fixture)


def _venda_com_comissao_paga(dono, usuario_vendedor):
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"], vendedor_id=usuario_vendedor.id)
    cid = venda["comissao"]["id"]
    assert dono.post(f"/comissoes/{cid}/pagar").status_code == 200
    r = dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "Desistiu"})
    assert r.status_code == 200, r.text
    assert "já tinha sido paga" in r.json()["aviso"]
    return venda, cid


def test_comissao_a_pagar_de_venda_cancelada_aparece_fora_dos_totais(dono, usuario_vendedor):
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"], vendedor_id=usuario_vendedor.id)
    r = dono.post(f"/vendas/{venda['id']}/cancelar", json={"motivo": "Desistiu"})
    assert r.json()["aviso"] is None or "comissão" not in r.json()["aviso"]
    rel = dono.get("/comissoes").json()
    [item] = rel["itens"]
    assert item["status"] == "cancelada" and item["venda_cancelada"] is True
    assert item["motivo_cancelamento"] == "Desistiu" and item["precisa_acerto"] is False
    assert rel["total"] == "0.00" and rel["por_vendedor"] == []
    assert rel["pendentes_acerto"] == []


def test_comissao_paga_de_venda_cancelada_pede_acerto(dono, financeiro, vendedor, usuario_vendedor):
    venda, cid = _venda_com_comissao_paga(dono, usuario_vendedor)

    rel = dono.get("/comissoes").json()
    [item] = rel["itens"]
    assert item["status"] == "paga" and item["venda_cancelada"] and item["precisa_acerto"]
    assert rel["total"] == "300.00"  # o dinheiro saiu
    assert [c["id"] for c in rel["pendentes_acerto"]] == [cid]

    # o aviso chega a quem paga comissões, não ao vendedor
    assert any(a["chave"] == f"comissao-acerto-{cid}" for a in financeiro.get("/avisos").json())
    assert not any(a["chave"].startswith("comissao-acerto") for a in vendedor.get("/avisos").json())
    # o vendedor vê a própria comissão com o aviso de acerto em Comissões
    assert vendedor.get("/comissoes").json()["pendentes_acerto"][0]["id"] == cid

    assert vendedor.post(f"/comissoes/{cid}/acerto", json={"forma": "devolvida"}).status_code == 403
    assert dono.post(f"/comissoes/{cid}/acerto", json={"forma": "sumiu"}).status_code == 422

    # com acerto registrado, não dá para desfazer o pagamento
    r = financeiro.post(
        f"/comissoes/{cid}/acerto", json={"forma": "devolvida", "obs": "  Devolveu em Pix  "}
    )
    assert r.status_code == 200, r.text
    assert r.json()["acerto_forma"] == "devolvida" and r.json()["acerto_obs"] == "Devolveu em Pix"
    assert r.json()["acerto_por"]["id"] and r.json()["precisa_acerto"] is False
    assert dono.post(f"/comissoes/{cid}/desfazer-pagamento").status_code == 409

    rel = dono.get("/comissoes").json()
    assert rel["pendentes_acerto"] == [] and rel["total"] == "0.00"  # devolvida não conta
    assert not any(a["chave"].startswith("comissao-acerto") for a in dono.get("/avisos").json())

    # desfazer o acerto volta o aviso; desfazer o pagamento deixa a comissão cancelada
    assert dono.delete(f"/comissoes/{cid}/acerto").json()["precisa_acerto"] is True
    r = dono.post(f"/comissoes/{cid}/desfazer-pagamento")
    assert r.json()["status"] == "cancelada"
    assert dono.get("/comissoes").json()["pendentes_acerto"] == []


def test_acerto_so_em_comissao_paga_de_venda_cancelada(dono, usuario_vendedor):
    v = novo_veiculo(dono)
    venda = nova_venda(dono, v["id"], vendedor_id=usuario_vendedor.id)
    cid = venda["comissao"]["id"]
    assert dono.post(f"/comissoes/{cid}/acerto", json={"forma": "mantida"}).status_code == 409
    dono.post(f"/comissoes/{cid}/pagar")
    assert dono.post(f"/comissoes/{cid}/acerto", json={"forma": "mantida"}).status_code == 409


def test_parcelas_atrasadas_so_para_quem_ve_cobranca(
    dono,
    financeiro,
    vendedor,
    db,
    asaas_falso,  # noqa: F811
):
    venda_parcelada(dono)
    parcela = db.scalars(select(Parcela).order_by(Parcela.numero)).first()
    parcela.vencimento = hoje() - timedelta(days=3)
    db.commit()
    avisos = financeiro.get("/avisos").json()
    atraso = next(a for a in avisos if a["chave"].startswith("parcelas-atrasadas"))
    assert atraso["gravidade"] == "vermelho" and "1 parcela atrasada" in atraso["texto"]
    assert avisos[0]["gravidade"] == "vermelho"  # vermelhos primeiro
    assert not any(a["chave"].startswith("parcelas") for a in vendedor.get("/avisos").json())


def test_resumo_da_semana_conforme_o_perfil(dono, vendedor, usuario_vendedor):
    v1 = novo_veiculo(dono)
    nova_venda(dono, v1["id"], vendedor_id=usuario_vendedor.id)
    v2 = novo_veiculo(dono, placa="XYZ9A87")
    nova_venda(dono, v2["id"], data_venda=(hoje() - timedelta(days=9)).isoformat())

    s = dono.get("/avisos/semana").json()
    numeros = {n["chave"]: n for n in s["numeros"]}
    assert s["fim"] == hoje().isoformat()
    assert numeros["vendas"]["valor"] == "1" and numeros["vendas"]["anterior"] == "1"
    assert numeros["faturamento"]["valor"] == "14500.00"
    assert numeros["lucro"]["valor"] == "3000.00"
    assert {"visitas", "comissoes", "estoque", "recebido"} <= set(numeros)
    assert any("Vendido nesta semana" in d for d in s["destaques"])
    assert s["perguntas"]

    s = vendedor.get("/avisos/semana").json()
    numeros = {n["chave"]: n for n in s["numeros"]}
    assert numeros["vendas"]["rotulo"] == "Suas vendas" and numeros["vendas"]["valor"] == "1"
    assert numeros["vendas"]["anterior"] == "0"  # a venda de 9 dias atrás é do dono
    assert numeros["comissoes"]["rotulo"] == "Sua comissão a receber"
    assert numeros["comissoes"]["valor"] == "300.00"
    assert not {"lucro", "visitas", "recebido", "a_receber"} & set(numeros)
