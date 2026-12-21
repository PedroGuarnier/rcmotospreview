# Colocar o RC Motos Digital em produção

Passo a passo para subir o sistema do zero num servidor Linux (VPS), mantê-lo atualizado e
recuperá-lo de um desastre. Foi escrito para outro profissional conseguir continuar sem
depender de quem montou.

> **Contrato, cláusula 6.** Domínio, hospedagem, banco de dados e todas as contas
> administrativas ficam **no nome da RC Motos** (CNPJ e e-mail da loja), com o desenvolvedor
> como administrador convidado. Nada de conta pessoal: se a pessoa sair, a loja continua dona de
> tudo. Isso vale para cada serviço citado abaixo.

## Sumário

1. [Como fica no servidor](#1-como-fica-no-servidor)
2. [Contas da loja](#2-contas-da-loja)
3. [Servidor: requisitos e provedores](#3-servidor-requisitos-e-provedores)
4. [Preparar o servidor](#4-preparar-o-servidor)
5. [DNS no registro.br](#5-dns-no-registrobr)
6. [Código e variáveis de produção](#6-código-e-variáveis-de-produção)
7. [Subir](#7-subir)
8. [Primeiro acesso](#8-primeiro-acesso)
9. [Asaas: sair do sandbox](#9-asaas-sair-do-sandbox)
10. [IA do assistente (Groq ou Anthropic)](#10-ia-do-assistente-groq-ou-anthropic)
11. [Consultar Placa (procedência)](#11-consultar-placa-procedência)
    - [B3: gravame pela API](#111-b3-gravame-pela-api-sng--revolução-sng)
12. [Backup e restauração](#12-backup-e-restauração)
13. [Atualizar a versão](#13-atualizar-a-versão)
14. [Monitoramento básico](#14-monitoramento-básico)
15. [Segurança: duas etapas e sessões](#15-segurança-duas-etapas-e-sessões)
16. [Checklist de go-live](#16-checklist-de-go-live)
17. [Problemas comuns](#17-problemas-comuns)

---

## 1. Como fica no servidor

```
Internet ──► Caddy (80/443, HTTPS automático)
               │  rcmotos.com.br, www.rcmotos.com.br, sistema.rcmotos.com.br
               ▼
             web (Next.js, porta 3000 só na rede interna)
               │  separa site e sistema pelo Host; /api/* e /arquivos/* vão para a API
               ▼
             api (FastAPI) ──► db (PostgreSQL 16)
             tarefas (régua de cobrança, conciliação com o Asaas, avisos da linha do veículo)
             backup (pg_dump + fotos/documentos, todo dia)
```

- Arquivos: `docker-compose.yml` (base, também usado no desenvolvimento) +
  `docker-compose.prod.yml` (o que muda em produção). Proxy em `infra/caddy/`, backup em
  `infra/backup/`.
- Só o Caddy publica portas (80 e 443). Web, API e banco ficam na rede interna do Docker.
- Volumes (onde os dados moram): `dados_banco` (PostgreSQL), `fotos` (fotos de veículos e
  documentos), `backups`, `caddy_dados` (certificados HTTPS), `caddy_config`.
- As migrações do banco rodam sozinhas quando a API sobe.

## 2. Contas da loja

Abra cada uma no nome da RC Motos (CNPJ, e-mail da loja) e convide o desenvolvedor como
administrador. Guarde as senhas num cofre de senhas da loja (ex.: Bitwarden/1Password em conta
da loja), nunca em planilha ou conversa.

| Serviço | Para quê | Observação |
|---|---|---|
| registro.br | domínio (ex.: `rcmotos.com.br`) | titular = CNPJ da loja |
| VPS (seção 3) | servidor | fatura no CNPJ; ative a verificação em duas etapas do painel |
| E-mail da loja (domínio) | recebe avisos do certificado, do Asaas, do backup | ex.: `ti@rcmotos.com.br` |
| Asaas | carnês, Pix e boletos das vendas parceladas | conta PJ aprovada (seção 9) |
| Groq **ou** Anthropic | IA do assistente | seção 10 |
| Consultar Placa | procedência pela placa | pré-pago, com créditos (seção 11) |
| Google Drive (Workspace da loja) ou S3 | cópia dos backups fora do servidor | seção 12 |
| Meta Business (futuro) | WhatsApp oficial | ainda não usado por este deploy |

## 3. Servidor: requisitos e provedores

**Mínimo** (loja com uma equipe pequena):

- Linux 64 bits: **Ubuntu Server 24.04 LTS** (recomendado) ou Debian 12;
- 2 vCPU, **4 GB de RAM** (funciona com 2 GB + 2 GB de swap, mas o build fica lento). Com
  **1 vCPU e 4 GB** (ex.: Hostinger KVM 1) o sistema roda bem para uma equipe pequena; só a
  atualização (`docker compose up -d --build`) demora mais. Crie 2 GB de swap (seção 4) e
  atualize fora do horário da loja; se ficar apertado, suba o plano pelo painel do provedor;
- 40 GB de SSD — o banco é pequeno; o que cresce são as fotos e os backups (cada backup diário
  copia as fotos inteiras; com 7 diários + 4 semanais + 6 mensais, reserve ~5× o tamanho da
  pasta de fotos, ou diminua a retenção);
- IPv4 fixo; portas 22 (SSH), 80 e 443 liberadas.

**Provedores** (escolha pelo preço do momento, sem preferência deste documento): qualquer VPS com
os requisitos acima serve — por exemplo Hostinger, Locaweb, Magalu Cloud, DigitalOcean, Vultr,
Contabo, Hetzner, AWS Lightsail, Google Cloud ou Azure. Critérios que importam:

- data center **no Brasil** (São Paulo) — menor latência para a loja e o celular dos clientes;
- fatura no CNPJ da loja, em reais, se possível;
- snapshots/backup do disco oferecidos pelo próprio provedor (um extra, não substitui a seção 12);
- painel com verificação em duas etapas.

## 4. Preparar o servidor

Como `root` (ou com `sudo`), uma vez só:

```bash
# Atualizações automáticas de segurança
apt update && apt -y upgrade
apt -y install unattended-upgrades git ufw
dpkg-reconfigure -plow unattended-upgrades

# Usuário de administração (entra por chave SSH, não por senha)
adduser rcmotos && usermod -aG sudo rcmotos
# copie sua chave pública para /home/rcmotos/.ssh/authorized_keys e teste o login antes de seguir
# depois, em /etc/ssh/sshd_config: PasswordAuthentication no  e  PermitRootLogin no; systemctl restart ssh

# Firewall: só SSH e HTTP/HTTPS
ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw allow 443/udp && ufw enable

# Swap (se a máquina tiver menos de 4 GB)
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab

# Docker (repositório oficial)
curl -fsSL https://get.docker.com | sh
usermod -aG docker rcmotos
```

> Precisa do Docker Compose **2.24 ou mais novo** (`docker compose version`): o
> `docker-compose.prod.yml` usa `!reset` para tirar a porta da web. O script oficial acima já
> instala uma versão atual.

> O Docker publica as portas 80/443 do Caddy por conta própria (regras dele, não do ufw). Por isso
> nenhum outro serviço do compose publica porta: não abra portas de banco ou API.

## 5. DNS no registro.br

Referência do próprio Registro.br sobre DNS e DNSSEC:
<https://registro.br/tecnologia/dnssec/dns-e-dnssec/>

No registro.br → domínio → **DNS** → "Editar zona" (modo avançado, servidores DNS do próprio
Registro.br), crie:

| Nome | Tipo | Valor |
|---|---|---|
| (vazio, "@") | A | IP do servidor |
| `www` | A | IP do servidor (ou CNAME para `rcmotos.com.br.`) |
| `sistema` | A | IP do servidor (ou CNAME para `rcmotos.com.br.`) |
| os três acima | AAAA | IPv6 do servidor, **só se** ele tiver IPv6 funcionando |

Os registros de e-mail (MX, SPF, DKIM) do provedor de e-mail da loja ficam como estão.
Confira a propagação antes de subir (o certificado HTTPS só sai com o DNS certo):

```bash
dig +short rcmotos.com.br www.rcmotos.com.br sistema.rcmotos.com.br   # os três = IP do servidor
```

## 6. Código e variáveis de produção

```bash
su - rcmotos
git clone <endereço do repositório da loja> rcmotos && cd rcmotos
cp .env.example .env && chmod 600 .env
```

Edite o `.env`. Para os segredos, gere valores aleatórios (um para cada):

```bash
openssl rand -hex 32
```

| Variável | Valor em produção | Observação |
|---|---|---|
| `COMPOSE_FILE` | `docker-compose.yml:docker-compose.prod.yml` | descomente; assim todo `docker compose ...` já usa a produção |
| `AMBIENTE` | (não precisa) | o `docker-compose.prod.yml` já força `producao` na API e no agendador |
| `POSTGRES_PASSWORD` | `openssl rand -hex 24` | definir **antes** do primeiro `up` (o banco é criado com ela) |
| `SEGREDO_JWT` | `openssl rand -hex 32` | assina os cookies de sessão; trocar = todos entram de novo |
| `CHAVE_CIFRA` | `openssl rand -hex 32` | cifra os segredos das duas etapas; **nunca troque** depois do go-live |
| `SITE_URL` | `https://rcmotos.com.br` | sem `www` e sem barra no fim |
| `SISTEMA_URL` | `https://sistema.rcmotos.com.br` | host diferente do site |
| `CADDY_EMAIL` | `ti@rcmotos.com.br` | avisos do Let's Encrypt |
| `DADOS_DEMO` | `false` | `true` é recusado em produção |
| `PROCEDENCIA_PROVEDOR` | vazio ou `consultarplaca` | `demonstracao` é recusado em produção |
| `CONSULTARPLACA_EMAIL`, `CONSULTARPLACA_API_KEY` | conta da loja | seção 11 |
| `IA_PROVEDOR` + `ANTHROPIC_API_KEY` (e `GROQ_API_KEY`, do áudio e reserva) | conta da loja | seção 10 |
| `ASAAS_URL` | `https://api.asaas.com/v3` | sandbox em produção só gera aviso (seção 9) |
| `ASAAS_API_KEY` | chave de **produção** da conta da loja | a do sandbox não vale |
| `ASAAS_WEBHOOK_TOKEN` | `openssl rand -hex 32` | o mesmo valor vai no cadastro do webhook |
| `ASAAS_AVISOS_DO_ASAAS` | `false` | quem avisa o cliente é a régua do sistema |
| `COBRANCA_CANAL` | `registro` | até o WhatsApp oficial ser ligado |
| `LOJA_WHATSAPP`, `LOJA_CIDADE`, `LOJA_ENDERECO`, `LOJA_HORARIO`, `LOJA_INSTAGRAM`, `LOJA_CNPJ`, `LOJA_RAZAO_SOCIAL` | dados reais da loja | aparecem no site; vazio = não aparece |
| `DONO_NOME`, `DONO_EMAIL`, `DONO_SENHA` | dono da loja | só para o primeiro acesso (seção 8); apague a senha depois |
| `BACKUP_HORARIO` | `03:30` | horário de Fortaleza (`BACKUP_FUSO`) |
| `BACKUP_MANTER_DIARIOS` / `_SEMANAIS` / `_MENSAIS` | `7` / `4` / `6` | retenção |
| `BACKUP_RCLONE_DESTINO` | ex.: `loja-cifrado:rcmotos-backups` | seção 12 |

**Guarde uma cópia do `.env`** no cofre de senhas da loja. Ele **não** entra no backup automático
(tem as chaves), e sem `CHAVE_CIFRA` e `POSTGRES_PASSWORD` a restauração fica mais difícil.

## 7. Subir

```bash
docker compose up -d --build
docker compose ps          # todos "healthy" em 1–3 minutos
docker compose logs api    # procure "AVISO de produção" e erros
```

**Checagens de inicialização** (`apps/api/app/producao.py`): em produção a API **recusa subir**
(o container reinicia e o log explica) com:

- `SEGREDO_JWT` vazio, curto (< 32), repetitivo ou com palavra comum; `CHAVE_CIFRA` fraca;
- `SITE_URL`/`SISTEMA_URL` vazios, sem `https://`, com IP/localhost, com caminho, iguais entre si,
  ou o sistema no `www` do site;
- `DADOS_DEMO=true`; `PROCEDENCIA_PROVEDOR=demonstracao`.

Só **avisa** (sobe mesmo assim): Asaas no sandbox (decisão: a loja pode começar a usar o sistema
antes de a conta de produção do Asaas ser aprovada — nenhum dinheiro de verdade se mexe no
sandbox), chave do Asaas/IA/Consultar Placa vazia, token do webhook curto e `CHAVE_CIFRA` vazia.

O Caddy pede os certificados sozinho na primeira subida (precisa do DNS certo e da porta 80
aberta). Acompanhe com `docker compose logs -f caddy`.

## 8. Primeiro acesso

```bash
docker compose exec api python -m app.seed      # cria o dono com DONO_* (NUNCA use --demo aqui)
```

Depois apague `DONO_SENHA` do `.env`. Então, em `https://sistema.rcmotos.com.br`:

1. Entre com o dono e **troque a senha** (Minha conta).
2. **Ative a verificação em duas etapas** (Minha conta → Ativar; aplicativo Google Authenticator,
   Microsoft Authenticator ou Authy) e guarde os códigos de recuperação no cofre da loja.
3. Em **Configurações → Verificação em duas etapas**, exija para os perfis que veem dinheiro e
   dados de clientes (recomendado: dono, gerente e financeiro).
4. Em **Equipe**, cadastre cada pessoa com o próprio e-mail e senha inicial; peça que troquem a
   senha no primeiro acesso.
5. Configure imposto, juros/multa, régua e linha do veículo em **Configurações**.
6. No celular, abra o endereço do sistema e use "Adicionar à tela inicial" (app instalável).

**Estoque inicial (opcional).** A planilha `apps/api/estoque_inicial/estoque.csv` (separada por
ponto e vírgula; abre no Excel) tem os veículos da loja com o desenho de cada um em
`apps/api/estoque_inicial/ilustracoes/`. `valor_compra` e `preco_venda` podem ficar em branco.
Todo veículo da planilha entra "à venda" e vai para o site; o preço só aparece no site se alguém
ligar "Mostrar preço no site" no veículo (sem isso, "Quer saber mais?" e o WhatsApp). Sem valor de
compra, o estoque avisa e a venda não é registrada até a equipe informar. Rodar de novo não
duplica, e o que ficou em "preparação" de uma carga antiga passa para "à venda". Atualize o
código no servidor e rode:

```bash
docker compose up -d --build api                                    # leva a planilha para a imagem
docker compose exec api python -m app.estoque_inicial               # confere, sem gravar
docker compose exec api python -m app.estoque_inicial --gravar      # cadastra o que falta
```

Pode rodar de novo: o veículo que já está no estoque é pulado.

## 9. Asaas: sair do sandbox

1. Conta Asaas **PJ no CNPJ da loja**, com os documentos aprovados.
2. Asaas → Integrações → **Chaves de API** → gere a chave de produção.
3. Asaas → Integrações → **Webhooks** → novo webhook:
   - URL: `https://sistema.rcmotos.com.br/api/webhooks/asaas`
   - Token de autenticação: o mesmo valor de `ASAAS_WEBHOOK_TOKEN`
   - Versão da API: v3; fila ativa; e-mail para avisos de falha: o da loja
   - Eventos: todos os de **cobrança** (`PAYMENT_*`: criada, confirmada, recebida, vencida,
     removida, restaurada, estornada, recebimento em dinheiro desfeito...). O sistema ignora com
     segurança os que não usa.
4. No `.env`: `ASAAS_URL=https://api.asaas.com/v3` e a chave **entre aspas simples**. A chave do
   Asaas começa com `$` (`$aact_prod_...`): sem aspas simples o Docker Compose lê `$aact...` como
   variável e a chave chega **vazia** na API (só aparece um aviso "variable is not set"). Para
   gravar sem a chave aparecer na tela nem no histórico do terminal:
   ```bash
   sed -i '/^ASAAS_API_KEY=/d' .env && read -rs -p "Cole a chave: " K && printf "ASAAS_API_KEY='%s'\n" "$K" >> .env && unset K; echo
   ```
5. `docker compose up -d api tarefas` (recria os dois com as variáveis novas). Confira sem mostrar a
   chave: `docker compose exec api python -c "import os; k=os.environ['ASAAS_API_KEY']; print(k[:11], len(k))"`
   tem de mostrar `$aact_prod_` (`$aact_hmlg_` é a do sandbox) e um tamanho bem maior que 11.
6. Teste: o Asaas tem o botão de reenviar evento do webhook; `docker compose logs api` deve mostrar
   `POST /webhooks/asaas` com 200. Sem token certo, a resposta é 401.

> **Vendas parceladas registradas no sandbox** têm o carnê na conta de teste e **não** migram.
> Não registre vendas parceladas reais enquanto o sistema estiver no sandbox; se registrou, fale
> com o desenvolvedor antes de trocar (os carnês precisam ser criados de novo na conta real).

## 10. IA do assistente (Anthropic ou Groq)

- **Anthropic** (Claude Haiku 5.5, pago por uso; o recomendado desde 21/12/2026): conta da loja
  em platform.claude.com, com cartão da loja, créditos e limite de gasto mensal configurado →
  API Keys → no `.env` do servidor, `IA_PROVEDOR=anthropic` e `ANTHROPIC_API_KEY=...` (edite
  com `nano .env`; a chave nunca vai para o git nem para conversa). Cada pergunta custa uma
  fração de centavo.
- **Groq** (tem camada gratuita, com limite baixo: cerca de 8 mil tokens por minuto, e um
  relatório usa uns 5 mil, então a 2ª pergunta seguida já pede "espere um minuto"): conta da
  loja em console.groq.com → API Keys → `GROQ_API_KEY=...`. **Mantenha a `GROQ_API_KEY` mesmo
  usando a Anthropic**: ela liga o áudio (Whisper) e fica de reserva das perguntas.
- Com as duas chaves, o provedor que não é o do `IA_PROVEDOR` responde quando o principal dá
  limite, falta de crédito, chave recusada ou fora do ar (o log da API mostra
  `respondendo pelo ...`).
- `IA_MODELO` vazio usa o padrão de cada provedor. Depois: `docker compose up -d api`.
- Conferir sem mostrar a chave:
  `docker compose exec api python -c "import os; print(os.environ['IA_PROVEDOR'], len(os.environ['ANTHROPIC_API_KEY']))"`
- Sem chave, o assistente continua cadastrando por mensagem e avisa que as perguntas estão
  desligadas.

## 11. Consultar Placa (procedência)

1. Conta da loja em consultarplaca.com.br; **compre créditos** (pré-pago; cerca de R$ 30 por placa
   no preço de tabela de 11/2026 — confira o preço atual).
2. Minha Conta → API: gere a chave.
3. `.env`: `PROCEDENCIA_PROVEDOR=consultarplaca`, `CONSULTARPLACA_EMAIL`, `CONSULTARPLACA_API_KEY`;
   `docker compose up -d api`.
4. Teste com a placa `AAA0000` (dados fictícios, não gasta crédito; o laudo sai como ilustrativo).
5. Acompanhe o saldo no site deles; sem crédito, a consulta mostra o erro do provedor.

## 11.1 B3: gravame pela API (SNG / Revolução SNG)

Na venda **parcelada na loja** (a loja é a credora), a linha do veículo registra, consulta, dá
baixa e cancela o gravame direto na B3. Sem a configuração abaixo, nada muda: o gravame continua
anotado à mão. Tudo no nome da loja.

1. **Cadastro na B3** (fora do sistema): a loja como instituição credora/participante no SNG,
   cadastrada no Detran-PI; **usuário institucional** pedido ao Cadastro
   (cadastro.financiamentos@b3.com.br); o usuário master gera a **chave de integração** no CADU
   (Integração → Cadastrar, produto "SNG-Nova Plataforma"; depois Integração → Consultar → Ver
   chave). A B3 cobra por inclusão e baixa.
2. **Pacote de acesso** (gestao.acesso@b3.com.br): um .zip por ambiente (homologação e produção
   não se misturam) com o certificado, a chave, o .p12 e um TXT com client_id/client_secret.
3. **Certificado no servidor**, fora do git, como o usuário do sistema:

   ```bash
   mkdir -p ~/rcmotos/segredos/b3 && chmod 711 ~/rcmotos/segredos/b3
   ```

   Copie para lá o certificado e a chave em PEM com os nomes `certificado.pem` e `chave.pem`. Se
   vier só o .p12, converta lá dentro (pede a senha que veio no TXT):

   ```bash
   cd ~/rcmotos/segredos/b3 && openssl pkcs12 -in certificado.p12 -clcerts -nokeys -out certificado.pem && openssl pkcs12 -in certificado.p12 -nocerts -nodes -out chave.pem && chmod 644 *.pem
   ```

   (A pasta é montada só leitura no container em `/segredos/b3`; o container roda com outro
   usuário, por isso a pasta fica 711 — entra sem listar — e os arquivos 644.)
4. **`.env`**: as variáveis `B3_*` do `.env.example` — URL do ambiente (comece pela
   homologação: `https://api-revolucaosng-cert.b3.com.br`), client_id/secret, a chave do CADU e os
   dados da loja **como cadastrada na B3** (o CNPJ tem de ser o do acesso, senão a B3 recusa com o
   código 57). O município é o **código TOM** (tabela da Receita), não o do IBGE. Depois:
   `docker compose up -d api`.
5. **Teste na homologação** com um veículo de teste. Na tela, a linha do veículo mostra
   "Homologação" enquanto a URL for a de certificação. Só depois troque para a produção (outro
   pacote: certificado, client_id/secret e chave próprios).

Como funciona: "Registrar na B3" mostra antes tudo o que vai (veículo, loja, comprador com o
documento mascarado, contrato e parcelas) e o que falta (chassi, RENAVAM, endereço, CEP, código
TOM da cidade do comprador — o sistema lembra o código de cada cidade já usada). O número do
apontamento fica na pós-venda; quando o carnê é quitado, o aviso pede a baixa **na B3** e o botão
"Dar baixa na B3" faz. "Cancelar na B3" vale até 30 dias do registro (Piauí) e antes de o
documento do veículo sair; venda cancelada com gravame ativo aparece na linha do veículo.
"Consultar na B3" lê a situação e, se a loja registrou o gravame fora do sistema (mesmo credor e
mesmo comprador), passa a acompanhar daqui. Cada chamada fica registrada com o que foi enviado e o
que voltou (`gravame_b3_operacoes`); nada é chamado sozinho.

## 12. Backup e restauração

### O que é feito sozinho

O serviço `backup` faz, todo dia a partir de `BACKUP_HORARIO` (horário de Fortaleza):

- `banco.dump`: `pg_dump` do banco inteiro (formato custom, compactado);
- `arquivos.tar.gz`: os três volumes de arquivos — `uploads/` (fotos dos veículos),
  `comprovantes/` (das despesas) e `documentos/` (CRLV, CNH, contratos);
- `SHA256SUMS` e `LEIA-ME.txt`.

Ficam no volume `backups`, em `diarios/`, `semanais/` e `mensais/` (os dois últimos são hard
links do diário: não ocupam espaço a mais). Retenção padrão: 7 diários, 4 semanais, 6 mensais.
Se o servidor estava desligado no horário, o backup do dia sai quando ele voltar. Se um backup
falha, o serviço fica `unhealthy` e tenta de novo em 30 minutos.

```bash
docker compose exec backup /backup/backup.sh          # fazer um agora (antes de atualizar, por ex.)
docker compose exec backup ls -l /backups/diarios     # listar
docker compose logs backup                            # ver o que aconteceu
```

### Cópia para fora do servidor (faça!)

Backup que só existe no servidor some junto com ele. O ponto de saída é o **rclone**
(`BACKUP_RCLONE_DESTINO`), que copia cada backup novo para um armazenamento da loja e **nunca
apaga lá** (a retenção do destino é feita no próprio serviço: regra de ciclo de vida no S3, ou
limpeza manual no Drive).

1. No servidor: `sudo apt install rclone`.
2. Crie a configuração **dentro de `infra/backup/rclone/`** (fica fora do git):
   ```bash
   rclone config --config infra/backup/rclone/rclone.conf
   ```
   - Google Drive da loja: remoto tipo `drive` (a autorização pede navegador: rode
     `rclone authorize "drive"` num computador e cole o resultado);
   - ou S3 / compatível (AWS, Backblaze B2, Wasabi, Magalu Cloud): remoto tipo `s3` com uma
     chave **só de escrita naquele bucket**.
   - **Recomendado:** um remoto tipo `crypt` por cima do anterior (ex.: `loja-cifrado`), para o
     backup chegar cifrado — ele tem CPF, endereço e telefone de clientes (LGPD). Guarde a senha
     do `crypt` no cofre da loja: sem ela o backup externo não abre.
3. `.env`: `BACKUP_RCLONE_DESTINO=loja-cifrado:rcmotos-backups`; `docker compose up -d backup`.
4. Teste: `docker compose exec backup /backup/backup.sh` e confira a pasta no destino.

### Restaurar

**Conferir um backup sem mexer em nada** (faça uma vez por mês):

```bash
docker compose exec backup /backup/restaurar.sh /backups/diarios/AAAA-MM-DD_HHMM \
    --banco rcmotos_conferencia --arquivos /tmp/conferencia
# mostra a contagem de usuários, veículos, vendas, clientes, parcelas e histórico; depois:
docker compose exec backup dropdb rcmotos_conferencia
```

**Recuperação de desastre** (servidor novo ou banco perdido):

1. Siga as seções 4 a 7 no servidor novo com o **mesmo `.env`** (mesmos `POSTGRES_PASSWORD`,
   `SEGREDO_JWT` e `CHAVE_CIFRA`).
2. Traga o backup: do destino externo (`rclone copy loja-cifrado:rcmotos-backups/<data> ./restaurar
   --config infra/backup/rclone/rclone.conf`) e copie para o volume:
   `docker compose cp ./restaurar backup:/backups/restaurar`.
3. Pare quem escreve no banco e restaure por cima:
   ```bash
   docker compose stop api tarefas web
   docker compose exec backup /backup/restaurar.sh /backups/restaurar \
       --banco rcmotos --arquivos /dados --substituir
   docker compose up -d
   ```
4. Entre no sistema e confira vendas, fotos, comprovantes, documentos e o histórico. A API aplica sozinha as migrações que
   faltarem (backup de uma versão anterior funciona).

> Testado em 01/12/2026: backup de um banco de demonstração e restauração num banco novo, com a
> contagem de todas as 29 tabelas e o conteúdo das fotos idênticos ao original, tanto rodando os
> scripts direto quanto dentro do container `backup` (Alpine).

## 13. Atualizar a versão

```bash
cd ~/rcmotos
docker compose exec backup /backup/backup.sh   # backup antes de tudo
git pull
docker compose up -d --build                   # refaz as imagens; migrações rodam ao subir
docker compose ps && docker compose logs --tail=50 api
docker image prune -f                          # apaga imagens antigas
```

Para voltar atrás: `git checkout <versão anterior>` e `docker compose up -d --build`. Se a versão
nova já tinha migrado o banco, restaure o backup feito antes da atualização (seção 12).

## 14. Monitoramento básico

- **No ar:** um monitor gratuito externo (ex.: UptimeRobot, Better Stack, Freshping), na conta da
  loja, chamando a cada 5 min:
  - `https://rcmotos.com.br/` (site)
  - `https://sistema.rcmotos.com.br/api/saude` (sistema + API; responde `{"status":"ok"}`)
  com alerta por e-mail/WhatsApp para o dono e o desenvolvedor.
- **Saúde dos serviços:** `docker compose ps` — tudo `healthy`. O `backup` fica `unhealthy` se o
  último backup falhou; o `tarefas`, se o laço parou há mais de 1 hora.
- **Logs:** `docker compose logs --tail=100 <serviço>`; cada serviço guarda no máximo 5 arquivos
  de 10 MB (não enche o disco).
- **Disco:** `df -h` e `docker system df` uma vez por semana (fotos e backups crescem).
- **Certificados:** o Caddy renova sozinho; o Let's Encrypt avisa no `CADDY_EMAIL` se algo falhar.
- **Cabeçalhos de segurança:** com Node instalado,
  `node apps/web/scripts/conferir-cabecalhos.mjs https://rcmotos.com.br https://sistema.rcmotos.com.br`.

## 15. Segurança: duas etapas e sessões

- **Duas etapas (TOTP):** cada pessoa ativa em Minha conta (QR code ou chave para digitar), confirma
  com um código e recebe 10 códigos de recuperação de uso único (guardados só em hash). O
  segredo fica cifrado no banco com `CHAVE_CIFRA`. Erros de código contam no mesmo limite do login
  (5 erros = 15 minutos bloqueado).
- **Exigir por perfil:** Configurações → Verificação em duas etapas (só o dono). Quem é do perfil e
  ainda não ativou continua conectado, mas só consegue abrir Minha conta até ativar.
- **Perdeu o celular:** entra com um código de recuperação; sem eles, o dono abre a pessoa em
  Equipe → "Redefinir duas etapas" (fica no histórico). Se for o **único dono**, com acesso ao
  servidor: `docker compose exec api python -m app.dois_fatores redefinir email@da.loja`.
- **Sessões:** Minha conta → Aparelhos conectados mostra onde a conta está aberta (navegador,
  último acesso e só o começo do IP) e permite sair de um ou de todos os outros. Trocar a senha
  desconecta os outros aparelhos; o dono desativar a pessoa, mudar o perfil ou redefinir a senha
  desconecta todos.
- **Cabeçalhos:** HSTS (Caddy), `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`,
  `frame-ancestors 'none'`/`X-Frame-Options` (web, `apps/web/next.config.ts`).

## 15.1 Minha área (finanças pessoais) e privacidade

- Cada pessoa da equipe pode ter uma área pessoal (Equipe → abrir a pessoa → "Liberar a Minha área"). A migração
  `0017` cria as tabelas `pessoal_*` e já libera para os donos ativos; ela roda sozinha quando a API sobe.
- No sistema ninguém vê a área de outra pessoa, nem o dono. **No servidor**, porém, quem tem acesso ao banco (o
  administrador técnico) consegue ler essas tabelas, e o **backup copia tudo** (banco e comprovantes em
  `comprovantes/pessoal/`). A tela "Privacidade e ajustes" diz isso às pessoas. Não abra essas tabelas sem um
  motivo técnico (restauração, correção) e sem avisar a pessoa.
- Desligar o acesso de alguém esconde a área, sem apagar. Só a própria pessoa apaga ("Apagar minha área", com
  senha); a cópia nos backups some quando eles giram (seção 12).

## 16. Checklist de go-live

- [ ] Todas as contas da seção 2 no nome da RC Motos, com o desenvolvedor como administrador.
- [ ] DNS de `@`, `www` e `sistema` apontando para o servidor (`dig`).
- [ ] `.env` completo, `chmod 600`, cópia no cofre da loja; `DONO_SENHA` apagada depois do seed.
- [ ] `docker compose ps`: tudo `healthy`; `docker compose logs api` sem erro, avisos entendidos.
- [ ] `https://rcmotos.com.br` abre o site; `https://www.rcmotos.com.br` redireciona para ele;
      `https://sistema.rcmotos.com.br` abre o login; cadeado válido nos três.
- [ ] Seed rodado **sem** `--demo`; nenhum dado ilustrativo no banco; faixa "ambiente de
      demonstração" **não** aparece.
- [ ] Dono com senha trocada e duas etapas ativas; exigência de duas etapas configurada.
- [ ] Equipe cadastrada com e-mails individuais.
- [ ] Asaas em produção (`ASAAS_URL` sem "sandbox"), webhook cadastrado e testado (200 no log).
- [ ] IA e Consultar Placa com chave da loja (teste uma pergunta e a placa `AAA0000`).
- [ ] Dados da loja (`LOJA_*`) conferidos no rodapé do site; `/privacidade` revisada.
- [ ] Backup: um manual feito, uma restauração de conferência feita, cópia externa chegando.
- [ ] Monitor externo configurado para site e `/api/saude`.
- [ ] Cabeçalhos conferidos com `conferir-cabecalhos.mjs`.
- [ ] Prévia de link testada (cole o link de um veículo no WhatsApp).

## 17. Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `api` reiniciando sem parar | checagem de produção recusou | `docker compose logs api`: a mensagem diz qual variável corrigir |
| Navegador acusa certificado inválido | DNS ainda não propagou ou porta 80 fechada | `dig`, `ufw status`, `docker compose logs caddy`; depois `docker compose restart caddy` |
| `/login` pelo endereço do site manda para o sistema | é o esperado: a sessão só existe no endereço do sistema | entre sempre por `https://sistema...` (é o endereço do app instalado) |
| Pagamento não dá baixa | webhook sem token certo ou URL errada | confira no Asaas a fila do webhook; a conciliação (a cada hora) corrige depois |
| "Código incorreto" sempre | relógio do celular fora da hora | ativar hora automática no celular; o servidor também precisa de NTP (`timedatectl`) |
| Ninguém com duas etapas consegue usar o código depois de mudar o `.env` | `CHAVE_CIFRA` (ou `SEGREDO_JWT`, se ela estava vazia) foi trocada | volte o valor antigo; senão cada um entra com código de recuperação e reativa |
| `backup` `unhealthy` | último backup falhou | `docker compose logs backup`; disco cheio é o mais comum (`df -h`) |
