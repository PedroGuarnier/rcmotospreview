# RC Motos Digital

Sistema sob medida da RC Motos (loja de motos e carros no Piauí): estoque, vendas, lucro,
comissões e painel — com login individual, hierarquia de acesso e histórico de tudo o que é
feito — e o site público da loja, com a vitrine ligada ao estoque e o laudo de procedência
pela placa. Escopo completo, prazos e regras do contrato estão em [`CLAUDE.md`](CLAUDE.md).

## O que já está pronto

| Módulo | Situação |
|---|---|
| Login e senha individuais, perfis (dono, gerente, financeiro, vendedor) | pronto |
| Histórico de ações (audit log): quem, quando, o quê | pronto |
| Estoque de motos e carros: dados, fotos, custos, situação | pronto |
| Baixa de venda em dois toques, lucro = venda − compra − custos | pronto |
| Comissão pela regra de cada vendedor + relatório do mês | pronto |
| Painel: faturamento e lucro do mês, ticket médio moto/carro, estoque, parados | pronto |
| Imposto estimado sobre a margem de cada venda, com alíquota configurada pelo dono | pronto |
| Aportes (gastos pessoais investidos na loja), visíveis só a quem o dono habilitar | pronto |
| Site público: vitrine sincronizada com o estoque, página por veículo, WhatsApp por veículo, SEO local, sitemap, prévia do link, contagem de procura | pronto; falta domínio e hospedagem |
| Procedência pela placa: tela de consulta, semáforo, laudo salvo no veículo | pronto; provedor Consultar Placa integrado, falta a conta da loja com créditos (ver abaixo) |
| Assistente por mensagem: cadastra e altera veículo, registra venda e anexa fotos, sempre com confirmação | pronto |
| Assistente de IA: responde perguntas sobre vendas, estoque, comissões e painel com os dados do sistema | pronto; Groq (gratuito) ou Claude, falta a conta da loja |
| Cobrança: carnê no Asaas na venda parcelada, baixa por webhook e conciliação, régua configurável, inadimplência, a receber | pronto no sandbox; falta a conta da loja e o WhatsApp oficial |
| Juros, multa e desconto configuráveis; renegociação com política do dono, card de aprovação e aceite | pronto no sandbox |
| Linha do veículo: quadro por etapa, débitos da compra, transferência, gravame, RENAVE | pronto; notificação extrajudicial com modelo provisório (falta o do advogado) |
| Agente de cobrança no WhatsApp, WhatsApp/Instagram com IA, voz | a fazer (dependem da Meta e da telefonia) |

O `index.html` na raiz é a prévia antiga do site mostrada ao cliente; o site de verdade é a
página inicial de `apps/web`.

## Site público

A página inicial (`/`) é o site da loja; o sistema da equipe fica em `/login`.

**Dois endereços, um servidor.** Com `SITE_URL` (ex. `https://rcmotos.com.br`) e `SISTEMA_URL`
(ex. `https://sistema.rcmotos.com.br`) preenchidas, o mesmo app separa os dois pelo endereço
(`apps/web/src/proxy.ts`): no site, rotas do sistema redirecionam (307) para o `SISTEMA_URL`; no
sistema, `/` abre `/inicio` (página inicial do perfil, ou login) e páginas do site voltam para o
`SITE_URL`; `www.` vai para o site (308). O sistema nunca é indexado (`noindex` e robots
`Disallow: /`), e o cookie de sessão vale só no endereço do sistema. Sem `SISTEMA_URL`, tudo fica
num endereço só (modo de desenvolvimento). No registro.br, `@`, `www` e `sistema` apontam para o
mesmo servidor; o proxy reverso precisa repassar o `Host` original (`X-Forwarded-Host` é
ignorado). Trocar os endereços só exige reiniciar, sem novo build.

**App no celular.** No endereço do sistema, "Adicionar à tela inicial" instala o sistema com o
ícone da RC Motos, em tela cheia (manifesto em `/sistema.webmanifest`, ícones em
`public/icones/`, gerados por `apps/web/scripts/gerar-icones.py`; com um logo em alta resolução,
rode o script de novo).

O site é a vitrine da loja: os produtos vêm primeiro, a procedência é um apoio.

- **Primeira dobra**: os veículos que chegaram por último já aparecem ao lado do título, com
  atalhos para motos e carros.
- **Vitrine**: mostra exatamente o que está "à venda" no sistema, em grade, com preço, fotos,
  filtro por tipo, busca e ordenação. Vendeu ou mudou de etapa, sai do site na hora. Veículo
  sem foto aparece com um cartão só com o nome do modelo.
- **Página do veículo** (`/veiculo/ID-marca-modelo-ano`): galeria, ficha, botão de WhatsApp com
  mensagem pronta, laudo de procedência e outros veículos da vitrine. Cada página tem título,
  descrição e dados estruturados próprios para o Google (os dados estruturados não saem com
  dados de demonstração).
- **Procedência**: o visitante digita a placa (ou abre o laudo na página do veículo) e vê o
  laudo guardado daquele veículo. Só vale para veículo à venda na loja — o site não faz consulta
  paga de placa de terceiros.
- **Proposta**: monta a mensagem de WhatsApp (veículo, forma de pagamento, entrada, parcelas,
  troca). O site não calcula juros nem promete valor.
- Telefone, cidade, endereço, horário e Instagram vêm das variáveis `LOJA_*`. O que não for
  preenchido não aparece — nada é inventado. **Preencha `LOJA_WHATSAPP` antes de publicar**: sem
  ele os botões abrem o WhatsApp sem destinatário.
- A placa completa não é publicada (só `ABC•••1`), para não facilitar clonagem. Quem digita a
  placa inteira, porque viu o veículo, consegue o laudo.
- **Laudo**: o site não promete laudo para todo veículo. Anúncio com laudo mostra o laudo; sem
  laudo, mostra uma linha discreta. Na área da equipe, veículo à venda sem laudo ganha um aviso
  e a etiqueta "Sem laudo" no Estoque (não bloqueia, porque a consulta é paga).
- **Google**: `/sitemap.xml` (início, cada veículo à venda e `/privacidade`) e `/robots.txt`
  (fora a área da equipe). Só valem com `SITE_URL` preenchido; com dados de demonstração o site
  pede para não ser indexado.
- **Prévia do link** (WhatsApp, Instagram, Facebook): a página do veículo usa a foto de capa; sem
  foto, uma imagem gerada com nome, ano, km e preço (`/og/veiculo/ID`). O início usa `/og/inicio`.
- **Rodapé**: `LOJA_CNPJ` (validado; inválido não aparece) e `LOJA_RAZAO_SOCIAL`, mais o link da
  página `/privacidade`, que descreve o que o site realmente guarda.
- **Contagem de procura**: visitas à página do veículo e cliques nos botões de WhatsApp (do
  cartão, da página e da proposta), por veículo e por dia. Sem cookie, sem IP e sem serviço de
  fora (`POST /publico/eventos`, com limite de taxa; robôs não contam). A equipe vê os números
  na página do veículo e em "Mais procurados no site" no painel.

## Assistente

Na área da equipe, **Assistente** (logo abaixo de Estoque no menu) faz por mensagem o que as
telas fazem, e responde perguntas sobre o negócio. Nada é gravado antes da confirmação ("sim" ou
o botão), e cada ação exige a mesma permissão da tela correspondente.

**Por mensagem (motor de regras, sem IA, sem custo):**
- **Cadastrar veículo** (`estoque.editar`): `chegou uma Honda CG 160 Fan 2022 vermelha, placa
  ABC1D23, 18.500 km, comprei ontem por 11.500 e vou vender por 14.900`. Obrigatórios: marca e
  modelo, tipo e valor de compra; o que faltar, ele pergunta. Data da compra entende "hoje",
  "ontem", "dia 20" e "15/11" (futura não vale). Marca fora do catálogo vira a pergunta "é moto
  ou carro?". Um veículo por mensagem; placa ou chassi repetido é avisado.
- **Alterar veículo** (`estoque.editar`): `a CG placa ABC1D23 agora custa 13.900`, `põe a XRE 300
  à venda`. Mostra antes → depois e grava pelo mesmo caminho do formulário.
- **Registrar venda** (`vendas.registrar`): `vendi a CG placa ABC1D23 pro João Silva por 14.900
  à vista, vendedor Carlos`. Acha o veículo entre os que estão à venda (mais de um candidato vira
  lista para escolher), mostra lucro, imposto e comissão previstos a quem vê custos e grava pelo
  mesmo serviço da tela de vendas. O vendedor registra só em nome próprio.
- **Fotos**: depois de cadastrar ou alterar, "Adicionar fotos" envia as fotos ali mesmo (no
  celular, abre a câmera).
- Número sem pista ou valor em escala duvidosa vira pergunta, nunca chute.

**Perguntas (IA):** "quantas motos vendemos este mês?", "qual o lucro de outubro?", "o que está
parado há mais de 30 dias?", "tem alguma CG 160 no estoque?", "e em setembro?".
- O modelo só responde com o que cinco consultas ao banco devolvem (vendas, estoque, comissões,
  painel, aportes), e cada uma devolve só o que o perfil de quem pergunta vê na tela: o vendedor
  vê as próprias vendas e comissões, sem lucro; aportes só para quem o dono habilitou.
- Quem não cadastra nem vende (financeiro) usa o assistente só para perguntas.
- Provedor trocável por `IA_PROVEDOR`: `groq` (padrão; modelo `openai/gpt-oss-120b`, há camada
  gratuita) ou `anthropic` (Claude Haiku 5.5). Sem a chave do provedor, o assistente avisa que as
  perguntas não estão ligadas e o resto funciona.
- Camada gratuita do Groq: cerca de 2 perguntas por minuto e 60 por dia (cada pergunta usa uns
  3 mil tokens). Passando disso, o assistente pede para esperar um minuto. No plano pago, cada
  pergunta custa uma fração de centavo.
- O log da aplicação registra provedor, modelo, tokens e tempo de cada pergunta, sem o texto.

**Onde está o código:** `apps/api/app/assistente.py` (interpretação e cadastro; `interpretar()`
é função pura), `assistente_acoes.py`, `assistente_venda.py`, `assistente_edicao.py`,
`assistente_busca.py`, `assistente_datas.py` (venda, alteração, datas), `app/ia/` (IA:
`atendimento.py` decide quem responde, `agente.py` faz o laço, `ferramentas.py` as consultas,
`provedores.py` Groq e Anthropic). Sem estado no servidor: o rascunho e as últimas perguntas vão e
voltam no `estado`, validados a cada mensagem.

## Cobrança (Asaas)

O Asaas é a fonte da verdade sobre o que foi pago. Código: `apps/api/app/asaas.py` (cliente da
API), `cobranca.py` (carnê e parcelas), `regua.py` (régua), `canais.py` (envio), `tarefas.py`
(agendador), rotas `rotas/cobranca.py` e `rotas/webhooks.py`.

- **Carnê automático**: venda "parcelada na loja" grava carnê e parcelas junto com a venda; o
  Asaas é chamado depois. Sem CPF/CNPJ do comprador, a cobrança fica "pendente de dados" (a tela
  tem onde completar); se o Asaas falhar, fica "erro", com "Tentar de novo" (o agendador também
  tenta, até 5 vezes). Repetir nunca duplica (`externalReference` única por carnê). O cliente
  escolhe boleto ou Pix. Cancelar a venda cancela as cobranças em aberto; com parcela paga, é
  preciso estornar no Asaas antes.
- **Baixa**: webhook `POST /api/webhooks/asaas` (token em `ASAAS_WEBHOOK_TOKEN`, idempotente)
  e conciliação periódica que consulta o Asaas e corrige o que um webhook perdido deixou para trás.
- **Régua** (`/configuracoes`, só o dono): etapas e textos editáveis (padrão D-3, D0, D+2, D+5,
  D+7 ligação, D+15 alerta interno), dias úteis e horário comercial. Pausa com pagamento,
  promessa ativa, humano assumindo, contestação ou opt-out. Um disparo por parcela e etapa,
  garantido no banco. Enquanto o WhatsApp oficial não está aprovado, o canal é "registro": a
  mensagem fica no histórico, mas não chega ao cliente (veja `ASAAS_AVISOS_DO_ASAAS`).
- **Datas simuladas**: `docker compose exec api python -m app.tarefas --simular-ate AAAA-MM-DD`
  (ou o botão do dono na configuração da régua) roda a régua dia a dia e mostra o que seria
  enviado, sem gravar nada. Recusado em produção.
- **Telas**: `/cobranca` (inadimplência e o que vence hoje; o perfil financeiro entra aqui),
  `/financeiro` (a receber até o mês que vem, por venda), parcelas na página do veículo vendido
  (Pix para copiar, promessa, pausar a régua, contestação, histórico de `eventos_cobranca`) e o
  aviso do dia no `/painel`.
- **Agendador**: serviço `tarefas` no `docker-compose.yml`, que roda a régua e a conciliação
  periodicamente; seguro com duas cópias rodando.
- **Sandbox x produção**: o desenvolvimento usa o sandbox (`ASAAS_URL=https://api-sandbox.asaas.com/v3`,
  dinheiro fictício). Em produção, a conta é a da RC Motos (no CNPJ dela): gere a chave em
  Integrações → Chaves de API, troque `ASAAS_URL` para `https://api.asaas.com/v3` e cadastre o
  webhook em `https://<endereço do sistema>/api/webhooks/asaas` com o mesmo token de
  `ASAAS_WEBHOOK_TOKEN`.
- **Juros, multa e desconto** (dono, em `/configuracoes`): multa até 2% (CDC art. 52 §1º), juros
  de mora até 1% ao mês, desconto por pagamento antecipado. Vazio = não envia. Cada carnê guarda os
  percentuais do dia em que foi criado; o valor atualizado mostrado é sempre o que o Asaas devolve
  (sem ele, a tela diz "+ multa de X% e juros de Y% ao mês, calculados no pagamento").
- **Renegociação** (`app/acordos.py`; botão "Negociar" na parcela em atraso): o dono define a
  política (nº máximo de parcelas, entrada mínima, desconto permitido só sobre juros e multa, 1
  acordo por contrato a cada 6 meses). O simulador diz se a proposta está dentro da alçada; fora
  dela, vira um card para o dono aprovar, contrapropor ou recusar. O acordo só vale com o aceite
  do cliente ("ACEITO", registrado pela equipe até o WhatsApp existir). Ao efetivar, as cobranças
  originais são removidas no Asaas e as novas (entrada + parcelas) criadas; falha mostra "tentar
  de novo" ou "desfazer". Parcela do acordo vencida há N dias quebra o acordo e a régua volta.
  `simular_acordo`, `propor_ao_responsavel` e `registrar_acordo` são os serviços que o agente de
  cobrança no WhatsApp vai chamar.
- Ainda não: agente de cobrança no WhatsApp e ligação automática.

## Linha do veículo

Código em `apps/api/app/linha.py` e `rotas/linha.py`; telas em `components/linha/`.

- **Quadro** (`/quadro`): veículos por etapa (compra → documentação → preparação → à venda →
  vendido → pós-venda → concluído), dias na etapa, destaque para os parados (`DIAS_PARADO_ALERTA`)
  e pendências em cada cartão. "Mover" troca de etapa com as mesmas regras da edição.
- **Débitos da compra** (IPVA, licenciamento, multas): prazo limite e alertas com 15 e 7 dias e no
  dia. Pago, vira custo do veículo (ou se liga a um custo já lançado, sem duplicar). Veículo com
  débito aberto não vai "à venda" por nenhum caminho (tela, quadro, assistente).
- **Transferência pelo comprador**: 30 dias a partir da venda, lembretes nos dias 10, 20 e 25
  (textos editáveis pelo dono; saem pelo canal de envio da cobrança) e alerta ao dono no dia 30.
  A notificação extrajudicial sai preenchida para imprimir ou salvar em PDF
  (`/notificacao/<venda>`). O modelo atual é **provisório** e marcado como tal: o dono troca pelo
  modelo do advogado em Configurações.
- **Gravame**: plataforma (B3), nº do contrato, datas e situação. Quando a última parcela do
  carnê da loja é paga (inclusive por acordo), aparece "fazer a baixa na Tecnobank" até marcarem
  como baixado. Sem integração com B3/Tecnobank: o registro oficial continua lá.
- **RENAVE**: entrada no estoque e saída na venda, com as pendências no quadro e no painel.

## Procedência pela placa

- Na área da equipe (**Procedência**), dono e gerente consultam qualquer placa. O laudo fica no
  histórico; se a placa é de um veículo do estoque, aparece na página dele. Placa consultada
  antes da compra é ligada ao veículo quando ele for cadastrado.
- Sem `PROCEDENCIA_PROVEDOR`, a tela avisa que a consulta está desligada. Com `demonstracao`
  (ou `DADOS_DEMO=true`) os resultados são **ilustrativos** e marcados como tal — placas
  terminadas em 3 dão "atenção" e em 7, "alerta". O modo demonstração é recusado com
  `AMBIENTE=producao`, e laudo ilustrativo nunca aparece no site fora da demonstração.
- **Provedor real: Consultar Placa** (`PROCEDENCIA_PROVEDOR=consultarplaca`, código em
  `apps/api/app/consultarplaca.py`, documentação em <https://docs.consultarplaca.com.br>).
  - Criar a conta **no nome da loja** em consultarplaca.com.br, gerar a chave em Minha Conta →
    API e preencher `CONSULTARPLACA_EMAIL` e `CONSULTARPLACA_API_KEY`. Sem os dois, a consulta
    fica desligada.
  - É pré-pago: comprar créditos no site deles. Cada placa faz quatro consultas avulsas
    (básica, roubo e furto, leilão, Renajud), cerca de R$ 30 no preço de tabela de 11/2026.
    A básica vai primeiro; se a placa não existe, as outras três não são feitas.
  - A placa `AAA0000` devolve dados fictícios sem gastar crédito; o laudo dela sai marcado
    como ilustrativo. Serve para conferir a chave depois de configurar.
  - Laudo completo da mesma placa feito nas últimas `PROCEDENCIA_REUSO_HORAS` horas (24) é
    reaberto em vez de pagar outra consulta. Item que o provedor não conseguiu verificar
    fica em "atenção" (o laudo não dá verde) e a próxima consulta refaz tudo.
  - A consulta de leilão pode levar alguns minutos quando há oferta registrada (o provedor
    pede espera de até 300 s); o proxy na frente do sistema precisa tolerar esse tempo.
  - Regras do semáforo: Renajud ativo, roubo ou furto sem devolução e leilão classe C ou D
    dão "alerta"; roubo ou furto já devolvido, leilão classe A ou B, sinistro, remarketing e
    divergência de chassi ou ano com o cadastro da loja dão "atenção".
- Para trocar de provedor: escrever uma função que devolve o mesmo formato de `dados`
  (`veiculo` + `itens` com `situacao` ok/atencao/alerta) e registrá-la em `_PROVEDORES`
  (`apps/api/app/procedencia.py`). Telas, semáforo e histórico funcionam em cima disso.

## Estrutura

```
apps/api   FastAPI + SQLAlchemy 2 + Alembic (Python 3.13, gerenciado com uv)
apps/web   Next.js (App Router) + TypeScript + Tailwind
docker-compose.yml   banco (PostgreSQL 16) + api + web
```

O navegador só fala com a web. Ela repassa `/api/*` e `/arquivos/*` para a API pela rede
interna, então o cookie de sessão fica na mesma origem e a API não precisa ser exposta.

## Rodar com Docker (jeito mais simples)

```bash
cp .env.example .env
```

Edite o `.env` (senha do banco, `DONO_NOME`, `DONO_EMAIL`, `DONO_SENHA`) e suba:

```bash
docker compose up --build -d
```

Crie o primeiro usuário (o dono), uma única vez:

```bash
docker compose exec api python -m app.seed
```

Abra <http://localhost:3000> e entre com o e-mail e a senha do dono. Os demais usuários são
criados pelo dono na tela **Equipe**. As migrações do banco são aplicadas sozinhas toda vez
que a API sobe.

Para experimentar com dados de exemplo (veículos, vendas e usuários **ilustrativos**), ponha
`DADOS_DEMO=true` no `.env` e rode:

```bash
docker compose exec api python -m app.seed --demo
```

Os usuários de exemplo (`gerente@exemplo.com`, `financeiro@exemplo.com`,
`vendedor1@exemplo.com`, `vendedor2@exemplo.com`) entram com a senha `rcmotos123`. O `--demo`
se recusa a rodar com `AMBIENTE=producao`.

## Rodar sem Docker (desenvolvimento)

Pré-requisitos: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 22 e um PostgreSQL 16
local com um banco `rcmotos` (e `rcmotos_teste` para os testes).

API, em `apps/api`:

```bash
cp .env.example .env
uv sync
uv run alembic upgrade head
DONO_EMAIL=voce@exemplo.com DONO_SENHA=uma-senha-forte uv run python -m app.seed
uv run uvicorn app.main:app --reload --port 8000
```

Web, em `apps/web`:

```bash
npm install
API_URL=http://localhost:8000 npm run dev
```

A documentação interativa da API fica em <http://localhost:8000/docs> (desligada em produção).

## Testes e verificações

API (roda contra um Postgres de verdade, no banco `rcmotos_teste`, que é apagado a cada teste):

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

Web:

```bash
npm run lint && npx tsc --noEmit && npm run build
```

O GitHub Actions (`.github/workflows/ci.yml`) roda tudo isso a cada pull request.

## Banco e migrações

Depois de mudar `apps/api/app/models.py`:

```bash
uv run alembic revision --autogenerate -m "descrição da mudança"
uv run alembic upgrade head
```

Revise o arquivo gerado em `apps/api/alembic/versions/` antes de commitar.

## Perfis e permissões

A matriz fica em um único lugar: `apps/api/app/permissoes.py`. A API valida cada rota e a
interface recebe a lista pronta em `/auth/eu` (não há regra duplicada no front).

| Perfil | Pode |
|---|---|
| dono | tudo: equipe, aportes, histórico geral, excluir veículo, alíquota do imposto |
| gerente | estoque (editar, custos, fotos), vendas (registrar e cancelar), painel, comissões (ver) |
| financeiro | vendas e clientes (ver), comissões (ver e marcar como paga) |
| vendedor | ver estoque **sem** valor de compra/custos/lucro, registrar venda no próprio nome, ver as próprias vendas e comissões |

Consultar procedência: dono e gerente. Ver o laudo já salvo de um veículo: todos.

Aportes: só o dono e quem ele marcar em **Equipe → Pode ver os aportes**.

## Regras de negócio que valem saber

- **Lucro** = valor da venda − valor de compra − custos lançados no veículo.
- **Imposto estimado** = alíquota × margem, onde margem = valor da venda − valor de compra (os
  custos não entram; margem negativa não gera imposto). A alíquota é uma só, informada pelo dono
  em **Configurações** com o número do contador; começa em 0, que desliga o cálculo. Cada venda
  guarda a alíquota do dia da baixa: mudar a alíquota não altera vendas já registradas. O imposto
  não entra no lucro (base da comissão); aparece à parte, com o **lucro líquido** = lucro − imposto,
  nas vendas, no veículo e no painel. É estimativa: o valor a pagar é o apurado pelo contador.
- **Comissão**: cada usuário tem uma regra (% do lucro, % da venda ou valor fixo). A venda guarda
  um retrato da regra; mudar a regra depois não altera vendas antigas. Venda com prejuízo não
  gera comissão negativa.
- Custo lançado **depois** da venda refaz o lucro; a comissão acompanha enquanto estiver pendente
  e fica congelada depois de paga.
- Só veículo **à venda** (com preço de venda) pode receber baixa. Cancelar a venda devolve o
  veículo para "à venda" e cancela a comissão (se já estiver paga, é preciso desfazer o pagamento antes).
- Etapas do veículo já seguem a linha do contrato: compra → documentação → preparação → à venda →
  vendido → pós-venda → concluído.
- Fotos são redimensionadas (1920 px + miniatura de 480 px) e têm os metadados removidos (GPS).
- Cinco senhas erradas seguidas bloqueiam o login daquele e-mail por 15 minutos. Trocar a senha
  ou desativar o usuário derruba as sessões abertas na hora.

## Colocar em produção

Pela cláusula 6 do contrato, domínio, hospedagem, banco e contas ficam **no nome da RC Motos**,
com o desenvolvedor como administrador.

1. Servidor (ou serviço de containers) com Docker, na conta da loja.
2. `.env` com `AMBIENTE=producao`, senha forte do banco e `SEGREDO_JWT` gerado com
   `openssl rand -hex 32`. A API se recusa a subir em produção sem esse segredo.
3. **HTTPS obrigatório**: em produção o cookie de sessão só trafega por HTTPS. Coloque um proxy
   com certificado (Caddy, Nginx ou o balanceador da nuvem) na frente da porta da web.
4. `docker compose up --build -d` e `docker compose exec api python -m app.seed` para criar o dono.
5. **Backups**: os dados vivem em dois volumes — `dados_banco` (PostgreSQL) e `fotos`. Agende
   `pg_dump` diário e cópia do volume de fotos para fora do servidor.

Atualizar a versão: `git pull` seguido de `docker compose up --build -d` (as migrações rodam ao subir).

## Variáveis de ambiente

Docker (`.env` na raiz): veja [`.env.example`](.env.example).

| Variável (API) | Para quê | Padrão |
|---|---|---|
| `DATABASE_URL` | conexão com o PostgreSQL | banco local `rcmotos` |
| `AMBIENTE` | `desenvolvimento` ou `producao` | `desenvolvimento` |
| `SEGREDO_JWT` | assina a sessão; obrigatório em produção (≥ 32 caracteres) | segredo de desenvolvimento |
| `SESSAO_HORAS` | duração do login | 168 (7 dias) |
| `UPLOADS_DIR` | pasta das fotos | `uploads` |
| `DADOS_DEMO` | mostra o aviso "números ilustrativos" | `false` |
| `PROCEDENCIA_PROVEDOR` | provedor da consulta de placa: vazio (desligada), `demonstracao` ou `consultarplaca` | vazio |
| `CONSULTARPLACA_EMAIL` / `CONSULTARPLACA_API_KEY` | conta da loja na Consultar Placa | vazio |
| `PROCEDENCIA_REUSO_HORAS` | horas em que um laudo pago da mesma placa é reaproveitado (0 = nunca) | 24 |
| `ASAAS_URL` | API do Asaas: sandbox ou produção | sandbox |
| `ASAAS_API_KEY` | chave da conta do Asaas | vazio |
| `ASAAS_WEBHOOK_TOKEN` | token que o Asaas envia no webhook | vazio |
| `ASAAS_AVISOS_DO_ASAAS` | deixa o próprio Asaas avisar o cliente (e-mail/SMS) além da régua | `false` |
| `IA_PROVEDOR` | IA das perguntas do assistente: `groq` ou `anthropic` | `groq` |
| `GROQ_API_KEY` / `ANTHROPIC_API_KEY` | chave do provedor escolhido; vazia = perguntas desligadas | vazio |
| `IA_MODELO` | modelo; vazio = `openai/gpt-oss-120b` (Groq) ou `claude-haiku-5-5` (Anthropic) | vazio |
| `DIAS_PARADO_ALERTA` | dias na mesma etapa para aparecer em "parados" | 45 |
| `FUSO_HORARIO` | fuso da loja | `America/Fortaleza` |

| Variável (web) | Para quê | Padrão |
|---|---|---|
| `API_URL` | endereço interno da API | `http://localhost:8000` |
| `SITE_URL` | endereço público do site (SEO) | vazio |
| `SISTEMA_URL` | endereço do sistema da equipe; vazio = sistema em `/login` no mesmo endereço do site | vazio |
| `LOJA_WHATSAPP`, `LOJA_CIDADE`, `LOJA_ENDERECO`, `LOJA_HORARIO`, `LOJA_INSTAGRAM` | dados da loja mostrados no site | vazios |
| `LOJA_CNPJ`, `LOJA_RAZAO_SOCIAL` | rodapé do site (CNPJ inválido não aparece) | vazios |
