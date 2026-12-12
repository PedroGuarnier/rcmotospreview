from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app import audit, producao
from app.config import obter_config
from app.db import SessionLocal
from app.interessados import instalar as instalar_interessados
from app.linha import instalar as instalar_linha
from app.rotas import (
    acordos,
    aportes,
    assistente,
    auth,
    clientes,
    cobranca,
    comissoes,
    configuracoes,
    documentos,
    fipe,
    historico,
    interessados,
    linha,
    painel,
    procedencia,
    procura,
    publico,
    publico_interesse,
    seguranca,
    usuarios,
    veiculos,
    vendas,
    webhooks,
)

cfg = obter_config()
# --- Segurança: em produção, recusa subir com configuração perigosa (ver app/producao.py) ---
producao.aplicar(cfg)
audit.instalar(SessionLocal)
instalar_linha(SessionLocal)  # entrada nas etapas e baixa do gravame
instalar_interessados(SessionLocal)  # veículo à venda que combina; interessado que comprou

app = FastAPI(
    title="RC Motos Digital — API",
    version="0.1.0",
    docs_url=None if cfg.producao else "/docs",
    redoc_url=None,
    openapi_url=None if cfg.producao else "/openapi.json",
)

for modulo in (
    auth,
    usuarios,
    veiculos,
    clientes,
    vendas,
    comissoes,
    painel,
    aportes,
    historico,
    linha,
    procedencia,
    procura,
    configuracoes,
    assistente,
    cobranca,
    acordos,
    webhooks,
    publico,
    # interessados, avise-me do site, documentos e FIPE
    interessados,
    documentos,
    fipe,
    publico_interesse,
    seguranca,  # --- Segurança: exigir duas etapas por perfil
):
    app.include_router(modulo.router)

# ---------- Venda nova: configuração da venda e contrato, recibo e termo de garantia
from app.rotas import documentos_venda, modelos_documento  # noqa: E402

app.include_router(documentos_venda.router)
# Biblioteca de modelos de documentos (o texto do advogado; Configurações → Modelos)
app.include_router(modelos_documento.router)
# ---------- Despesas, resultado do mês, relatório do contador e metas ----------
from app.despesas import conferir_pasta_privada  # noqa: E402
from app.rotas import despesas, metas, relatorios, resultado  # noqa: E402

conferir_pasta_privada()  # comprovantes nunca dentro da pasta pública de fotos
for modulo in (despesas, resultado, relatorios, metas):
    app.include_router(modulo.router)
# Minha área: a área pessoal de cada usuário (só a própria pessoa vê; fora dos números da loja)
from app.rotas import area_pessoal  # noqa: E402

app.include_router(area_pessoal.router)
# Avisos do sistema (sino) e o resumo da semana ao abrir o sistema
from app.rotas import avisos  # noqa: E402

app.include_router(avisos.router)
# Histórico do Asaas: espelho da conta inteira, só leitura (por enquanto só a conta de TI)
from app.rotas import historico_asaas  # noqa: E402

app.include_router(historico_asaas.router)
# BNDV (sistema anterior): importação das planilhas e conferência do estoque de lá
from app.rotas import bndv  # noqa: E402

app.include_router(bndv.router)

cfg.uploads_dir.mkdir(parents=True, exist_ok=True)
app.mount("/arquivos", StaticFiles(directory=cfg.uploads_dir), name="arquivos")

# Documentos anexados são privados: a pasta deles nunca fica dentro da pasta pública das fotos.
_publica, _privada = cfg.uploads_dir.resolve(), cfg.documentos_dir.resolve()
if _privada == _publica or _publica in _privada.parents or _privada in _publica.parents:
    raise RuntimeError("DOCUMENTOS_DIR não pode ficar dentro de UPLOADS_DIR (nem o contrário).")


@app.exception_handler(IntegrityError)
def _conflito(_: Request, __: IntegrityError) -> JSONResponse:
    return JSONResponse(
        {"detail": "Registro duplicado ou em uso por outro cadastro."},
        status_code=status.HTTP_409_CONFLICT,
    )


@app.exception_handler(StaleDataError)
def _mudou_agora(_: Request, __: StaleDataError) -> JSONResponse:
    # Duas pessoas mexendo no mesmo registro: o da outra já mudou (ou saiu) no meio do caminho.
    return JSONResponse(
        {"detail": "Outra pessoa mudou este registro agora. Atualize a tela e tente de novo."},
        status_code=status.HTTP_409_CONFLICT,
    )


_MENSAGENS = {
    "missing": "campo obrigatório",
    "string_too_short": "campo obrigatório",
    "string_too_long": "texto longo demais",
    "greater_than": "deve ser maior que zero",
    "greater_than_equal": "valor abaixo do mínimo",
    "less_than_equal": "valor acima do máximo",
    "decimal_parsing": "valor inválido",
    "decimal_max_places": "use no máximo 2 casas decimais",
    "decimal_max_digits": "valor grande demais",
    "int_parsing": "número inválido",
    "date_from_datetime_parsing": "data inválida",
    "date_parsing": "data inválida",
    "enum": "opção inválida",
}


@app.exception_handler(RequestValidationError)
def _validacao(_: Request, exc: RequestValidationError) -> JSONResponse:
    """Erros de validação em português: `detail` é uma frase pronta para mostrar na tela."""
    erros = []
    for erro in exc.errors():
        campo = next((str(p) for p in reversed(erro["loc"]) if isinstance(p, str)), "")
        campo = "" if campo == "body" else campo
        if erro["type"] == "value_error":
            mensagem = erro["msg"].removeprefix("Value error, ")
            campo = ""  # as mensagens próprias já dizem do que se trata
        else:
            mensagem = _MENSAGENS.get(erro["type"], "valor inválido")
        erros.append({"campo": campo, "mensagem": mensagem})
    frases = [f"{e['campo']}: {e['mensagem']}" if e["campo"] else e["mensagem"] for e in erros]
    return JSONResponse({"detail": "; ".join(frases), "erros": erros}, status_code=422)


@app.get("/saude", tags=["infra"])
def saude() -> dict:
    return {"status": "ok"}
