"""Agendador da cobrança: roda a régua e a conciliação com o Asaas de tempos em tempos.

    python -m app.tarefas                       # laço (serviço "tarefas" do docker-compose)
    python -m app.tarefas --uma-vez             # um ciclo e sai
    python -m app.tarefas --simular-ate 2026-12-31 [--desde 2026-11-30] [--gravar]

Cada ciclo: tenta de novo os carnês e os acordos aceitos que ficaram por fazer no Asaas,
concilia (no intervalo de CONCILIACAO_INTERVALO_MINUTOS), confere os acordos (quebra e
quitação) e roda a régua do dia (só no horário comercial configurado). Duas cópias rodando
ao mesmo tempo não disparam nada em dobro: o ciclo pega uma trava no Postgres e, além
disso, cada disparo tem chave única no banco.

Também gera as despesas recorrentes da loja (aluguel, internet…) e os lançamentos recorrentes da
área pessoal de cada usuário, de cada competência que já começou, uma vez só (e, na simulação,
mostra as despesas da loja que seriam geradas até a data simulada).

--simular-ate roda a régua dia a dia com datas simuladas e mostra o que seria enviado, sem
gravar nada (com --gravar, grava como se os dias tivessem passado). Recusado em produção.
"""

import argparse
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

from app import (
    acordos,
    area_pessoal,
    audit,
    cobranca,
    despesas,
    historico_asaas,
    interessados,
    linha,
    regua,
)
from app.config import obter_config
from app.db import SessionLocal
from app.tempo import agora, hoje

DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
ROTULO_STATUS = {
    "registrado": "registrada",
    "enviado": "enviada",
    "falhou": "FALHOU",
    "sem_telefone": "sem telefone",
    "ligacao_pendente": "ligação pendente",
    "alerta": "alerta interno",
    "simulado": "seria enviada",
    "pausada": "pausada",
}


def _log(texto: str) -> None:
    print(f"[{agora():%d/%m/%Y %H:%M}] {texto}", flush=True)


def ciclo(conciliar_agora: bool) -> dict:
    """Um ciclo do agendador. Devolve o que fez (para log e testes)."""
    with regua.trava() as obtida:
        if not obtida:
            return {"pulado": "outra execução em andamento"}
        with SessionLocal() as db:
            # ---------- Despesas recorrentes: gera a despesa de cada competência (uma vez só).
            # Primeiro: só mexe no banco, e uma falha do Asaas ou da régua mais abaixo não pode
            # deixar o aluguel do mês sem lançar.
            feito: dict = {"despesas": len(despesas.gerar_recorrentes(db, hoje()))}
            # Minha área: os lançamentos recorrentes de cada pessoa (só de quem tem a área).
            feito["pessoal"] = area_pessoal.gerar_recorrentes(db, hoje())
            feito["carnes"] = cobranca.criar_carnes_pendentes(db)
            feito["acordos_efetivados"] = acordos.efetivar_pendentes(db)
            if conciliar_agora:
                feito["conciliacao"] = cobranca.conciliar(db)
            # Antes da régua: acordo quebrado devolve as parcelas do acordo à régua.
            feito["acordos"] = acordos.verificar_acordos(db, hoje())
            feito["regua"] = regua.rodar_regua(db, hoje(), momento=agora())
            # Linha do veículo: alertas de débito, lembretes e prazo da transferência.
            feito["linha"] = linha.rodar_avisos(db, hoje(), momento=agora())
            # Interessados: apaga quem não comprou e está parado além do prazo de guarda (LGPD).
            feito["interessados_apagados"] = interessados.apagar_antigos(db, hoje())
            # Histórico do Asaas: atualiza o espelho uma vez por dia (depois da 1ª vez na tela).
            try:
                sinc = historico_asaas.automatica(db)
            except Exception as exc:  # só leitura: falhar aqui não atrapalha a cobrança
                feito["historico_asaas"] = f"erro: {type(exc).__name__}"
            else:
                if sinc is not None:
                    feito["historico_asaas"] = sinc.erro or f"{sinc.cobrancas} cobranças"
            return feito


def laco() -> None:
    cfg = obter_config()
    intervalo = max(cfg.tarefas_intervalo_minutos, 1) * 60
    conciliacao = max(cfg.conciliacao_intervalo_minutos, 1) * 60
    ultima_conciliacao = 0.0
    _log(
        f"Agendador da cobrança: a cada {intervalo // 60} min "
        f"(conciliação a cada {conciliacao // 60} min)."
    )
    while True:
        inicio = time.monotonic()
        conciliar_agora = inicio - ultima_conciliacao >= conciliacao
        try:
            feito = ciclo(conciliar_agora)
        except Exception as exc:  # o laço não pode morrer por uma falha passageira
            _log(f"Erro no ciclo: {type(exc).__name__}: {exc}")
        else:
            if "pulado" in feito:
                _log(f"Ciclo pulado: {feito['pulado']}.")
            else:
                if conciliar_agora:
                    ultima_conciliacao = inicio
                    c = feito["conciliacao"]
                    _log(
                        f"Conciliação: {c['carnes']} carnês conferidos, "
                        f"{c['corrigidas']} parcelas corrigidas."
                    )
                    for erro in c["erros"]:
                        _log(f"  erro: {erro}")
                if feito["carnes"]:
                    _log(f"Carnês tentados de novo no Asaas: {feito['carnes']}.")
                if feito["acordos_efetivados"]:
                    _log(f"Acordos tentados de novo no Asaas: {feito['acordos_efetivados']}.")
                if any(feito["acordos"].values()):
                    _log(
                        f"Acordos: {feito['acordos']['quebrados']} quebrados, "
                        f"{feito['acordos']['quitados']} quitados."
                    )
                if feito["regua"]:
                    _log(f"Régua: {len(feito['regua'])} disparos.")
                if feito.get("linha"):
                    _log(f"Linha do veículo: {len(feito['linha'])} avisos.")
                if feito.get("despesas"):
                    _log(f"Despesas recorrentes geradas: {feito['despesas']}.")
                if feito.get("historico_asaas"):
                    _log(f"Histórico do Asaas atualizado: {feito['historico_asaas']}.")
                if feito.get("interessados_apagados"):
                    _log(f"Interessados apagados (guarda): {feito['interessados_apagados']}.")
        _sinal_de_vida()  # --- Produção: healthcheck do serviço
        time.sleep(max(intervalo - (time.monotonic() - inicio), 5))


# --- Produção: sinal de vida para o healthcheck (docker-compose.prod.yml) ---
# O laço toca este arquivo a cada ciclo; o healthcheck confere se foi tocado há pouco tempo.
SINAL_DE_VIDA = Path(tempfile.gettempdir()) / "tarefas-vivo"


def _sinal_de_vida() -> None:
    try:
        SINAL_DE_VIDA.touch()
    except OSError:
        pass


def imprimir_simulacao(disparos: list[regua.Disparo]) -> None:
    if not disparos:
        print("Nada a disparar no período.")
        return
    dia_atual = None
    for d in disparos:
        if d.dia != dia_atual:
            dia_atual = d.dia
            print(f"\n=== {d.dia:%d/%m/%Y} ({DIAS[d.dia.weekday()]})")
        print(
            f"- Venda nº {d.venda_id}, parcela {d.parcela} — {d.cliente} — "
            f"{d.etapa} (D{d.etapa_dias:+d}): {ROTULO_STATUS.get(d.status, d.status)}"
            + (f" [{d.detalhe}]" if d.detalhe else "")
        )
        if d.texto:
            for linha in d.texto.splitlines():
                print(f"    | {linha}")


def imprimir_avisos_linha(avisos: list[linha.Aviso]) -> None:
    print("\nLinha do veículo (débitos e transferência):")
    if not avisos:
        print("Nenhum aviso no período.")
        return
    dia_atual = None
    for a in avisos:
        if a.dia != dia_atual:
            dia_atual = a.dia
            print(f"\n=== {a.dia:%d/%m/%Y} ({DIAS[a.dia.weekday()]})")
        destino = "comprador" if a.para == "comprador" else "equipe"
        print(
            f"- {a.veiculo} — {a.tipo} para {destino}: {ROTULO_STATUS.get(a.status, a.status)}"
            + (f" [{a.detalhe}]" if a.detalhe else "")
        )
        for texto in a.texto.splitlines():
            print(f"    | {texto}")


def imprimir_despesas(geradas: list[despesas.Gerada]) -> None:
    print("\nDespesas recorrentes:")
    if not geradas:
        print("Nenhuma despesa a gerar no período.")
        return
    for g in geradas:
        valor = f"{g.valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
        print(
            f"- {g.competencia:%m/%Y}: {g.descricao} — R$ {valor} (vence {g.vencimento:%d/%m/%Y})"
        )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m app.tarefas", description=__doc__.split("\n")[0]
    )
    parser.add_argument("--uma-vez", action="store_true", help="roda um ciclo e sai")
    parser.add_argument("--simular-ate", type=date.fromisoformat, metavar="AAAA-MM-DD")
    parser.add_argument("--desde", type=date.fromisoformat, metavar="AAAA-MM-DD")
    parser.add_argument("--gravar", action="store_true", help="na simulação, grava os disparos")
    args = parser.parse_args(argv)
    audit.instalar(SessionLocal)
    linha.instalar(SessionLocal)
    interessados.instalar(SessionLocal)

    if args.simular_ate:
        if obter_config().producao:
            sys.exit("Simulação de datas não roda em produção.")
        desde = args.desde or hoje()
        with SessionLocal() as db:
            try:
                disparos = regua.simular(db, desde, args.simular_ate, gravar=args.gravar)
            except ValueError as exc:
                sys.exit(str(exc))
        print(
            f"Régua de {desde:%d/%m/%Y} a {args.simular_ate:%d/%m/%Y}"
            + (
                " (GRAVADO no banco)"
                if args.gravar
                else " (simulação: nada foi gravado nem enviado)"
            )
        )
        imprimir_simulacao(disparos)
        with SessionLocal() as db:
            avisos = linha.simular(db, desde, args.simular_ate, gravar=args.gravar)
        imprimir_avisos_linha(avisos)
        # ---------- Despesas recorrentes que seriam geradas até a data simulada
        with SessionLocal() as db:
            geradas = despesas.simular(db, args.simular_ate, gravar=args.gravar)
        imprimir_despesas(geradas)
        return
    if args.uma_vez:
        feito = ciclo(conciliar_agora=True)
        if "pulado" not in feito:
            feito = {**feito, "regua": len(feito["regua"]), "linha": len(feito["linha"])}
        print(feito)
        return
    laco()


if __name__ == "__main__":
    main()
