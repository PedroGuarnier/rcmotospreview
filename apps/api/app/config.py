from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

SEGREDO_PADRAO_DEV = "troque-este-segredo-antes-de-ir-para-producao"


class Config(BaseSettings):
    # hide_input_in_errors: erro de configuração não pode mostrar segredos no log.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    ambiente: str = "desenvolvimento"  # desenvolvimento | producao | teste
    database_url: str = "postgresql+psycopg://rcmotos:rcmotos@localhost:5432/rcmotos"

    # Sessão
    segredo_jwt: str = SEGREDO_PADRAO_DEV
    sessao_horas: int = 24 * 7
    cookie_sessao: str = "rc_sessao"

    # Login
    max_tentativas_login: int = 5
    bloqueio_login_minutos: int = 15

    # Arquivos (fotos dos veículos)
    uploads_dir: Path = Path("uploads")
    foto_tamanho_max_mb: int = 15

    # Regras de negócio
    fuso_horario: str = "America/Fortaleza"
    dias_parado_alerta: int = 45

    # Consulta de procedência pela placa: "" (desligada) | "demonstracao" | "consultarplaca".
    procedencia_provedor: str = ""
    # Conta na Consultar Placa (e-mail da conta + chave gerada em Minha Conta > API).
    consultarplaca_email: str = ""
    consultarplaca_api_key: str = ""
    # Provedor pago: laudo completo da mesma placa feito há menos de N horas é reaproveitado
    # em vez de pagar outra consulta (0 = sempre consulta de novo).
    procedencia_reuso_horas: int = 24

    # Quando true, a interface avisa que os números são ilustrativos (dados do seed --demo).
    dados_demo: bool = False

    # IA do assistente (perguntas sobre vendas, estoque e financeiro). Sem a chave do provedor
    # escolhido, fica desligada: o assistente continua cadastrando e avisa que as perguntas
    # não estão ligadas.
    ia_provedor: Literal["groq", "anthropic"] = "groq"
    groq_api_key: str = ""
    anthropic_api_key: str = ""
    ia_modelo: str = ""  # vazio = o padrão do provedor (app/ia/provedores.py)
    # Áudio no assistente: transcrição pelo Whisper do Groq, com a GROQ_API_KEY acima (mesmo
    # com IA_PROVEDOR=anthropic). Vazio = whisper-large-v3 (app/ia/voz.py).
    voz_modelo: str = ""

    # Asaas (cobrança das vendas parceladas na loja). Conta no nome da loja. Sem a chave, as
    # vendas parceladas são gravadas e o carnê fica "erro: Asaas não configurado" até ligar.
    asaas_url: str = "https://api-sandbox.asaas.com/v3"  # produção: https://api.asaas.com/v3
    asaas_api_key: str = ""
    # Token que o Asaas manda no cabeçalho asaas-access-token de cada webhook (definido ao
    # cadastrar o webhook no Asaas). Vazio = webhook recusado.
    asaas_webhook_token: str = ""
    # false = o Asaas não manda e-mail/SMS próprios ao cliente (quem avisa é a régua daqui).
    asaas_avisos_do_asaas: bool = False

    # ---------- B3: gravame (SNG / Revolução SNG), ver app/b3.py e DEPLOY.md ----------
    # Tudo no nome da loja (credora). Sem URL, client_id/secret, chave do CADU, certificado e os
    # dados do credor, a integração fica desligada e o gravame continua anotado à mão.
    # Homologação: https://api-revolucaosng-cert.b3.com.br · produção: https://api-revolucaosng.b3.com.br
    b3_url: str = ""
    b3_client_id: str = ""
    b3_client_secret: str = ""
    b3_chave: str = ""  # chave de integração gerada no CADU (vai só na chamada do token)
    # Certificado de cliente (mTLS) que a B3 manda no .zip: o certificado e a chave em PEM.
    # Arquivos montados no servidor, NUNCA no repositório.
    b3_certificado: str = ""
    b3_certificado_chave: str = ""
    b3_certificado_senha: str = ""  # só se a chave PEM tiver senha
    # Dados do credor (a loja), como cadastrados na B3. Município: código da tabela TOM
    # (Receita Federal), não o do IBGE.
    b3_credor_nome: str = ""
    b3_credor_cnpj: str = ""
    b3_credor_logradouro: str = ""
    b3_credor_numero: str = ""
    b3_credor_complemento: str = ""
    b3_credor_bairro: str = ""
    b3_credor_uf: str = "PI"
    b3_credor_municipio_tom: str = ""
    b3_credor_cep: str = ""
    b3_credor_telefone: str = ""  # com DDD
    # Cidade onde o crédito é liberado (a da loja), só letras e números, até 25 (as abreviações
    # oficiais da B3 para nomes longos); UF onde o gravame é incluído.
    b3_cidade_liberacao: str = ""
    b3_uf_licenciamento: str = "PI"

    # Régua de cobrança: por onde as mensagens saem. "registro" = só grava o que seria enviado
    # (o WhatsApp oficial entra aqui quando a Meta aprovar).
    cobranca_canal: Literal["registro"] = "registro"
    # Agendador (python -m app.tarefas): de quanto em quanto tempo roda a régua e a conciliação.
    tarefas_intervalo_minutos: int = 15
    conciliacao_intervalo_minutos: int = 60

    # ---------- Despesas da loja ----------
    # Comprovantes das despesas: pasta PRIVADA, fora de UPLOADS_DIR (que é servida sem login em
    # /arquivos). Só saem por GET /despesas/{id}/comprovante, com login e permissão.
    comprovantes_dir: Path = Path("comprovantes")
    comprovante_tamanho_max_mb: int = 10
    # ---- Interessados, documentos e FIPE
    # Documentos anexados (CRLV, CNH, contrato...): PRIVADOS. Pasta própria, fora de UPLOADS_DIR
    # (que é servida sem login em /arquivos). Em produção, um volume só dela, com backup.
    documentos_dir: Path = Path("documentos")
    documento_tamanho_max_mb: int = 10
    # Endereço público do site (o mesmo SITE_URL da web): vai no link do anúncio da mensagem
    # pronta para o interessado. Vazio = a mensagem sai sem o link.
    site_url: str = ""
    # Interessado sem compra e sem nenhum movimento há N meses é apagado (LGPD: o que a loja
    # não precisa guardar). 0 = nunca apaga.
    interessados_retencao_meses: int = 12
    # Tabela FIPE: API gratuita da Parallelum (limite diário por IP; respostas em cache no banco).
    fipe_url: str = "https://parallelum.com.br/fipe/api/v1"
    fipe_timeout_segundos: float = 8.0
    # --- Segurança e produção (ver app/producao.py e DEPLOY.md) ---
    # Endereços públicos (os mesmos da web): conferidos ao subir em produção. O SITE_URL também
    # vai no link do anúncio da mensagem pronta para o interessado (declarado acima).
    sistema_url: str = ""
    # Chave que cifra os segredos da verificação em duas etapas. Vazia = derivada do SEGREDO_JWT
    # (aí, trocar o SEGREDO_JWT invalida os aplicativos autenticadores: cada um entra com um
    # código de recuperação ou o dono redefine). Em produção, defina uma própria:
    # openssl rand -hex 32. NUNCA troque depois de alguém ativar as duas etapas.
    chave_cifra: str = ""
    # Nome que aparece no aplicativo autenticador (Google Authenticator, Authy...).
    dois_fatores_emissor: str = "RC Motos"
    # Tempo para digitar o código depois de acertar a senha.
    dois_fatores_minutos: int = 5

    @property
    def asaas_sandbox(self) -> bool:
        return "sandbox" in self.asaas_url

    @field_validator("ia_provedor", mode="before")
    @classmethod
    def _provedor_vazio_usa_padrao(cls, valor: str | None) -> str:
        return (valor or "groq").strip().lower()

    @field_validator("segredo_jwt", mode="before")
    @classmethod
    def _segredo_vazio_usa_padrao(cls, valor: str | None) -> str:
        # SEGREDO_JWT= (vazio) no .env equivale a não definir.
        return valor or SEGREDO_PADRAO_DEV

    @property
    def producao(self) -> bool:
        return self.ambiente == "producao"

    @model_validator(mode="after")
    def _exigir_segredo_em_producao(self) -> "Config":
        if self.producao and (self.segredo_jwt == SEGREDO_PADRAO_DEV or len(self.segredo_jwt) < 32):
            raise ValueError(
                "Defina SEGREDO_JWT com pelo menos 32 caracteres aleatórios em produção "
                "(ex.: openssl rand -hex 32)."
            )
        return self


@lru_cache
def obter_config() -> Config:
    return Config()
