# Sistema RC Motos Digital

Plataforma sob medida para a RC Motos, loja de motos e carros no Piauí. Desenvolvedor: Pedro Guarnier. Contrato assinado em 04/11/2026; pago em 10/11/2026.

## Prazos (contrato, contados da assinatura)
- Primeira versão em uso: até **25/11/2026**
- Entrega final: até **03/01/2027**
- Depois da entrega: 3 meses de manutenção sem custo; compromisso mínimo do desenvolvedor de 2 anos.

## Stack
- `apps/web`: Next.js (App Router) + TypeScript
- `apps/api`: FastAPI (Python) + SQLAlchemy 2 + Alembic
- PostgreSQL; `docker-compose.yml` para rodar local
- IA: Claude Haiku para a maior parte das conversas, Sonnet quando precisar raciocinar mais
- Pagamentos: Asaas (API + webhooks). WhatsApp: API oficial da Meta. Voz: Retell ou Vapi + Twilio/Zenvia.

## Regras de propriedade (contrato, cláusula 6)
- O software é cedido à RC Motos na entrega: código-fonte, banco, documentação e acessos.
- Domínio, hospedagem, banco e contas administrativas ficam **no nome da RC Motos**, com o Pedro como administrador. Montar a infra já assim (contas de cloud, IA e telefonia da loja).
- Documentar o suficiente para outro profissional continuar (README, `.env.example`, como subir e fazer deploy).

## Identidade visual
- Navy `#0A0940`, azul `#1610C4`, amarelo `#ECD02F`; fundo claro `#F2F3FA`
- Logo circular amarela com "RC MOTOS — DEUS É FIEL"; barras de velocidade do "R" como motivo
- Tipografia forte (Inter Display / Anton para títulos)

## Perfis e permissões
| Perfil | Vê / faz |
|---|---|
| dono | tudo, inclusive aportes pessoais e gestão de usuários |
| gerente | estoque, vendas, painel, cobrança; sem aportes, salvo se o dono habilitar |
| financeiro | parcelas, cobrança, renegociação, recebimentos, comissões |
| vendedor | estoque, registrar venda, suas próprias comissões |
- Histórico de ações (audit log) de toda criação/alteração: quem, quando, o quê.
- "Gastos pessoais investidos na loja" (aportes): módulo visível só para quem o dono habilitar.

## Escopo (cláusula 1 do contrato)

### 1. Gestão e vendas — primeira versão (até 25/11)
- Estoque de motos e carros: fotos, placa, chassi, RENAVAM, ano, cor, km, valor de compra, custos (manutenção, documentação, débitos pagos), preço de venda, situação.
- Baixa de venda em dois toques: comprador, valor, forma (à vista, financiado banco, parcelado na loja), vendedor; calcula lucro = venda − compra − custos; gera comissão pela regra do vendedor.
- Assistente de IA (chat): responde perguntas sobre vendas, estoque e financeiro ("quantas motos vendemos em outubro?") usando tools que consultam o banco; registra venda por mensagem com confirmação.
- Verificação de procedência pela placa (consulta básica: roubo/furto, leilão, Renajud, dados cadastrais), semáforo verde/amarelo/vermelho, laudo salvo no histórico do veículo. Provedor nacional (ex.: Infosimples).
- Login e senha individuais + hierarquia de acesso.

### 2. Atendimento e site
- IA no WhatsApp e Instagram: preço, disponibilidade, financiamento, horário; transfere para humano quando o cliente quer fechar.
- Site com catálogo sincronizado com o estoque, botão de WhatsApp por veículo (mensagem pré-preenchida), SEO local ("loja de motos em [cidade]").

### 3. Financeiro e cobrança
- Venda parcelada cria o carnê no Asaas automaticamente; webhooks (`PAYMENT_CREATED`, `PAYMENT_OVERDUE`, `PAYMENT_RECEIVED`) fazem a baixa. O Asaas é a fonte da verdade sobre o que foi pago.
- Avisos ao dono do que vence no dia; lembrete ao cliente com Pix.
- Régua configurável (não hardcoded): D-3 lembrete, D0 vence hoje, D+2 educada, D+5 firme, D+7 ligação se não respondeu, D+15 alerta interno. Pausa ao pagar, com promessa ativa, com humano assumindo ou contestação. Disparos idempotentes.
- Agente de cobrança no WhatsApp com tools: `consultar_parcelas`, `gerar_pix_ou_segunda_via`, `registrar_promessa`, `simular_acordo`, `propor_ao_responsavel`, `registrar_acordo`, `transferir_humano`, `registrar_optout`. Confirmar identidade antes de falar da dívida; nunca falar com terceiros; respeitar CDC art. 42 e horário comercial.
- Ligação automática (voz natural) só para quem ignorou o WhatsApp: dias úteis 9h–18h, 1 tentativa/dia, máx. 3; manda o Pix no WhatsApp durante a ligação; salva transcrição e resumo. Confirmar com o fornecedor se precisa do prefixo 0303.
- Renegociação: política configurada pelo dono (prazo máx., divisão do atraso, desconto só em juros/multa, entrada mínima, 1 acordo/contrato a cada 6 meses). Fora da alçada → card para o dono aprovar/contrapropor/recusar. Aceite do cliente registrado ("ACEITO"); acordo quebrado retoma a régua.
- Painel de inadimplência: quem deve, quanto, há quantos dias, promessas.
- Tabela `eventos_cobranca` registrando todo evento desde o início.

### 4. Linha do veículo
- Etapas: compra → documentação → preparação → à venda → vendido → pós-venda → concluído. Quadro com veículos por etapa e parados há muito tempo.
- Débitos na compra (IPVA, licenciamento): digitados pela equipe no início; prazo limite e alertas (15, 7 dias e no dia); entram como custo; veículo com débito aberto não vai "à venda".
- Transferência pelo comprador: contagem de 30 dias a partir da venda, lembretes no WhatsApp (dias 10, 20, 25), alerta ao dono no vencimento e geração da notificação extrajudicial preenchida (modelo fornecido pelo advogado da loja).
- Gravame: alienação registrada na **B3**, baixa na **Tecnobank** — o sistema acompanha status e número do contrato e avisa na quitação da última parcela ("fazer a baixa na Tecnobank"). O registro oficial continua nessas plataformas; integração direta só se houver API acessível.
- RENAVE: status de entrada/saída do estoque por veículo e pendências.

### 5. Painel financeiro
- A receber até o mês que vem, ticket médio (por mês, moto/carro), faturamento e lucro em tempo real, comissões por vendedor (relatório do mês), recebimentos do Asaas conciliados com a venda.

### 6. Equipe
- E-mails profissionais no domínio da loja.

## Ordem sugerida
1. Base: monorepo, docker-compose, banco, auth/perfis, audit log.
2. Estoque + vendas + lucro + comissões + painel (primeira versão).
3. Assistente de IA no sistema + procedência pela placa.
4. Disparar cedo (dependem de terceiros): verificação Meta Business, templates de WhatsApp, conta Asaas/sandbox, número de telefonia, domínio.
5. Asaas + parcelas + régua WhatsApp → agente de cobrança → renegociação.
6. Site + atendimento IA WhatsApp/Instagram.
7. Linha do veículo, transferência, gravame, RENAVE.
8. Voz: piloto com ~10 clientes, ouvir gravações, ajustar, liberar.

## Convenções
- Interface e mensagens em português do Brasil; valores em R$, datas DD/MM/AAAA.
- Desenvolver o Asaas contra o sandbox com datas simuladas para rodar a régua inteira em minutos.
- Números de exemplo em telas/demos devem ser marcados como ilustrativos.

## Estado do código (atualizado em 02/12/2026)
- Feito: itens 1 e 2 da ordem sugerida (base, auth/perfis, audit log, estoque, vendas, lucro, comissões, painel, aportes); o site público (item 6, sem a IA de atendimento); e a procedência pela placa (telas, semáforo, laudo no veículo), com o provedor de demonstração e o adaptador da **Consultar Placa** (`apps/api/app/consultarplaca.py`, testado só com a placa de teste `AAA0000`; falta a conta da loja com créditos). Também feito: imposto estimado sobre a margem (venda − compra) com alíquota configurada pelo dono em `/configuracoes` (tabela `configuracao`, linha única); a comissão segue sobre o lucro antes do imposto. E o **assistente** (`/assistente`): cadastra e altera veículo, registra venda e anexa fotos por mensagem (motor de regras, com confirmação) e responde perguntas sobre o negócio com IA (`app/ia/`, provedor trocável: Groq `openai/gpt-oss-120b` por padrão, por escolha do Pedro, ou Claude Haiku; falta a conta no nome da loja). Também no site: sitemap/robots, prévia do link (`/og/*`), CNPJ no rodapé, `/privacidade` e contagem de visitas/cliques por veículo. E a **cobrança, primeira parte** (item 5 da ordem), contra o sandbox do Asaas: carnê automático na venda parcelada, webhook + conciliação, régua configurável com canal "registro" (WhatsApp oficial ainda não aprovado), agendador (`app/tarefas.py`, serviço `tarefas`), inadimplência (`/cobranca`), a receber (`/financeiro`). Também: juros/multa/desconto configuráveis e renegociação (`app/acordos.py`), e a **linha do veículo** (item 4: quadro, débitos, transferência com notificação extrajudicial de modelo provisório, gravame, RENAVE; `app/linha.py`). Também feito (01/12): **venda nova** em partes (`app/venda_pagamentos.py`, tela `/vendas/nova`) com troca, financiamento ligado ao gravame, parcelado pela Tabela Price e contrato/recibo/garantia (`app/documentos_venda.py`, modelos provisórios); **gestão** (despesas com recorrentes e comprovante, lucro real, relatório do contador em .xlsx, metas; `app/despesas.py`); **relacionamento** (interessados com aviso de chegada, "me avise" no site, clientes, documentos anexados, FIPE; `app/interessados.py`, `app/documentos.py`, `app/fipe.py`); **segurança e produção** (duas etapas, sessões, backup diário, `docker-compose.prod.yml` com Caddy, `DEPLOY.md`). Também feito (02/12): **documentos da venda com os modelos do advogado** — biblioteca de modelos (`/configuracoes/modelos`, `app/modelos_documento.py`, importação do Word em `app/importar_docx.py`), **termo de responsabilidade** (data/hora e km da entrega na venda) e **termo de devolução** (venda cancelada, dados da devolução no cancelamento ou depois), emissão com seletor de modelo, imprimir/PDF e Word (.docx) gerado no navegador (`apps/web/src/lib/docx.ts`). Os textos provisórios (inclusive responsabilidade e devolução) ainda precisam da revisão do advogado da loja. Também feito (03/12): **ilustração do veículo** (desenho com fundo transparente, `Veiculo.ilustracao`, PNG; aparece no site, na lista do estoque e na prévia do link enquanto não há foto) e a **carga do estoque por planilha** (`python -m app.estoque_inicial`, `apps/api/estoque_inicial/`: as 11 motos do estoque de 03/12 com os desenhos; entram sem valores, "à venda" (no site com "Quer saber mais?"), e a loja informa os valores no sistema). E o **site sem preço** (03/12, pedido da loja): no lugar do valor, "Quer saber mais?" com o WhatsApp da loja e "Fazer proposta" (com campo de oferta opcional); a consulta de procedência pela placa saiu do site (seção e rota `/publico/procedencia/{placa}`), o laudo continua na página do veículo que tem laudo. **Em produção desde 07/12/2026** (VPS Hostinger KVM 1, `docker-compose.prod.yml` + Caddy; site em rcmotos.com.br, sistema em sistema.rcmotos.com.br; Asaas de **produção** com a conta da loja aprovada e webhook cadastrado; as 11 motos carregadas, sem valores). No `.env` do servidor a chave do Asaas vai entre aspas simples (começa com `$`; ver `DEPLOY.md`, seção 9). Também feito (07/12): a **Minha área** (`/minha-area`, `app/area_pessoal.py`, `app/rotas/area_pessoal.py`): finanças pessoais de cada pessoa da equipe (despesas e receitas com categorias, contas de todo mês, comprovante, veículos pessoais com IPVA/licenciamento/seguro/revisão e avisos 15 e 7 dias antes e no dia, resumo do mês, histórico, exportação e "apagar tudo"); avisos só no sistema por enquanto (WhatsApp depois). Fora da cláusula 1 do contrato. Próximo: revisão visual geral; agente de cobrança e atendimento no WhatsApp/Instagram (dependem da Meta); voz.
- Assistente: ações (cadastro, alteração, venda) são motor de regras sem IA (`app/assistente.py` + `assistente_*.py`); `interpretar()` é função pura (frase → campos). Gravações passam pelos mesmos caminhos das telas (`criar_veiculo`, `atualizar_veiculo`, `servicos.registrar_venda`). Perguntas vão para a IA (`app/ia/atendimento.py` decide; o motor de regras classifica primeiro). As tools da IA só devolvem o que o perfil vê na tela. Sem estado no servidor (o cliente devolve o `estado`). Na dúvida sobre um número, pergunta; não chuta. Testes da IA nunca chamam a API real (transporte falso).
- Site e sistema = um app só, separados pelo endereço (`SITE_URL` / `SISTEMA_URL`, em `apps/web/src/proxy.ts`; no Next 16 o middleware se chama proxy). Sem `SISTEMA_URL`, sistema em `/login` no mesmo endereço. A lista de rotas do sistema sai das pastas de `app/(sistema)` no build (`next.config.ts`): rota nova entra sozinha. O site não tem link para a área da equipe.
- Site público = página inicial de `apps/web` (`src/components/site/`). `index.html` na raiz é só a prévia antiga. O site é **vitrine de produtos**: primeira dobra com os últimos veículos, grade com filtro/busca/ordenação, página por veículo em `/veiculo/[slug]` (slug `ID-marca-modelo-ano`; só o ID identifica) e "Como pagar" com o formulário de proposta. **Preço no site só por escolha, veículo a veículo** (decisão da loja, 03/12/2026): `Veiculo.mostrar_preco` (padrão falso; muda quem tem `estoque.editar`); `VeiculoPublico.preco` vem `None` sem a chave, e aí o site, o JSON-LD e a prévia do link mostram "Quer saber mais?" e o WhatsApp. "À venda" não exige preço nem valor de compra (decisão da loja, 07/12/2026: as motos vão para o site sem valores, com "Quer saber mais?"); o valor de compra só é exigido para registrar a venda. Sem consulta de placa no site; o laudo aparece só na página do veículo que tem laudo (sem laudo, o site não fala de procedência). Não voltar com o motivo do sol/farol (disco, anel de texto, horizonte, estrada): o cliente pediu para tirar.
- Visual do site (01/12/2026, pedido do Pedro): estilo **álbum de figurinhas**, claro, com o amarelo como cor principal (papel amarelo/creme/gelo, tinta navy, azul RC em figurinha; coral, menta e lilás só em figurinha), Anton gigante, pílulas e contornos navy, sem sombra nem degradê; as barras do "R" são a forma-assinatura. O sistema continua no visual próprio (`ui.tsx`/`globals.css`); o CSS do site fica todo escopado em `.site` (`site.css`). Veículo sem foto mostra ilustração na cor do cadastro (`components/site/ilustracao/`: `arte.ts` é a fonte única, 9 silhuetas; serve também a prévia do link em `lib/imagemCompartilhar.tsx`). Endereço desconhecido do site cai em `app/[...resto]` (404 com nav e rodapé do site).
- Dados da loja no site vêm de `LOJA_*` (nunca escrever telefone/endereço no código). O site não inventa número, depoimento nem taxa de juros.
- Rotas `/publico/*` da API não têm login: só pode sair delas o que é público (sem custos, chassi, RENAVAM, comprador, placa completa em listagem).
- A contagem do site (`contagem_site`) grava por SQL direto, de propósito: é contador, não dado de negócio, e não vai para o audit log. Não guarda IP nem cookie.
- Cobrança: o Asaas é a fonte da verdade; carnê e parcelas gravam na transação da venda e o Asaas é chamado depois do commit. Testes usam `tests/asaas_falso.py`, nunca o Asaas real. A régua recebe "hoje" como parâmetro (datas simuladas). Canal de envio em `app/canais.py`: o WhatsApp entra implementando `Canal.enviar`.
- Linha do veículo: o aviso "fazer a baixa na Tecnobank" sai de um listener do SQLAlchemy quando uma parcela vira paga (`linha.carne_quitado`); parcelas canceladas por acordo não contam como em aberto. Débito aberto bloqueia "à venda" dentro de `atualizar_veiculo`, então vale para todos os caminhos.
- O site não promete laudo para todo veículo (decisão de 26/11/2026: não bloquear "à venda" sem laudo; avisar a equipe).
- Modelos de documentos: tabela `modelos_documento`, vários por tipo (contrato, recibo, garantia, responsabilidade, devolucao, notificacao); no máximo um padrão por tipo, garantido no banco (índice único parcial; padrão não pode estar arquivado). Sem padrão, sai o provisório embutido no código (não editável, sempre com a faixa "MODELO PROVISÓRIO"). Gerencia quem tem `documentos.modelos` (dono e gerente); emite quem vê a venda, mas **só dono e gerente escolhem outro modelo** (`?modelo_id=` / `?provisorio=true`; para os outros perfis a API responde 403 e o seletor não aparece). Imprimir ou baixar o Word registra a via (`POST …/emissao`, tabela `documentos_emitidos`, guarda o texto do modelo daquela vez): sem escolha, o documento abre com o texto da última via emitida (a 2ª via sai igual, mesmo com o modelo editado, trocado ou arquivado). **Só se exclui modelo que nunca foi padrão nem saiu em documento**; o resto se arquiva (o histórico fica no audit). Formato do texto: uma linha = um parágrafo, linha só de maiúsculas = título (menos abaixo da linha de assinatura), `**negrito**`, `{campo}`; a leitura é uma só para a tela/impressão e para o Word (`apps/web/src/lib/modeloTexto.ts`). A regra de título é a mesma na importação do Word (`importar_docx.e_titulo`): mudou uma, mude a outra. A importação do .docx não usa dependência nova e recusa zip bomb, entidade externa e o que não é .docx; `{CAMPO}` desconhecido vira `[CAMPO]` (lacuna). A análise do texto (`analisar`, linear: linha longa não trava) aponta campo desconhecido, campo importante ausente e lacunas com o campo sugerido e as palavras em volta; a sugestão só vale com a pista colada à lacuna (não atravessa vírgula nem outra lacuna; testemunha, estado civil, RG e "____ dias" ficam sem sugestão). A tela nunca troca sem conferência: só as lacunas marcadas. Os editores antigos (ConfigVenda, ConfigLinha) só apontam para a biblioteca.
- Entrega e devolução: `Venda.entregue_em`/`km_entrega` (venda registrada no dia = momento do registro; data passada = em branco, alguém informa por `PATCH /vendas/{id}/entrega`; o sistema não chuta a hora). A entrega não pode ser antes da data da venda. Devolução em tabela própria (`DevolucaoVenda`), informada no `POST /cancelar` ou por `PUT /vendas/{id}/devolucao`; nada é estornado no Asaas, o termo só registra o que a loja devolveu. O termo dá quitação: devolvido + retido tem de fechar com o que o comprador pagou (`documentos_venda.valor_pago`: entradas e parcelas pagas) ou vir com `confirmar_diferenca`; retido maior que o pago é recusado. Retenção não informada não é "nenhuma" (sai para preencher). Sem garantia configurada (dias e km vazios) não há termo de garantia; a garantia conta da entrega.
- Vendedor e comissão da venda (07/12/2026): a comissão é um retrato gravado na venda (`Comissao.regra`/`regra_valor`). Na venda nova, sem o campo `comissao` vale a regra do vendedor (Equipe); com o campo, vale a informada (nulo = sem comissão), só para quem tem `comissoes.definir` (dono e gerente). Depois de registrada, `PUT /vendas/{id}/vendedor` troca o vendedor e/ou a comissão (`servicos.definir_vendedor_e_comissao`); comissão paga não muda (desfaz o pagamento antes); venda cancelada não muda. A regra do vendedor em Equipe nunca é alterada por aqui. Em Comissões: "Ajustar", "Vendas sem comissão" (só para quem define) e "Marcar paga" com a data (`POST /comissoes/{id}/pagar` com `data` opcional, nem futura nem antes da venda). `/usuarios/vendedores` só traz a regra de comissão para quem define. A página do veículo vendido mostra vendedor e comissão (`VendaDoVeiculo.comissao`, `comissao_visivel`: quem vê todas ou a própria).
- Valor de compra a informar (03/12/2026): `Veiculo.valor_compra` aceita vazio (carga inicial, a loja ainda não sabe). Sem ele o veículo pode ir "à venda" (aparece no site sem preço), mas não é vendido (`servicos._conferir_venda`), `custo_total`/lucro previsto ficam `None` e a tela avisa ("Falta valor de compra", `falta_valor_compra`, visível a todos os perfis; o valor só para `custos.ver`). O que já foi informado não se apaga, só se corrige. O assistente continua pedindo o valor de compra no cadastro.
- Ilustração do veículo: não é foto. A primeira foto sempre passa na frente; sem foto, o site mostra o desenho do veículo (ou, sem desenho, a silhueta de `arte.ts`) com o aviso "Ilustração · fotos em breve". Upload em `PUT/DELETE /veiculos/{id}/ilustracao` (`estoque.editar`: dono e gerente); o arquivo é regravado como PNG com transparência, sem metadados, com nome novo a cada troca. A carga por planilha (`app/estoque_inicial.py`) passa por `criar_veiculo` (audit log, dono como autor), não chuta valor, põe tudo "à venda" (no site, sem preço até ligarem a chave) e não duplica o que já existe; o que ficou em "preparação" de uma carga antiga passa para "à venda" ao rodar de novo.
- Venda: `servicos.registrar_venda` continua o caminho único (tela e assistente); as partes (`venda_pagamentos`) somam exatamente o valor; chamadas no formato antigo viram partes. A troca cria o veículo por `criar_veiculo(..., commit=False)` na transação da venda. `POST /vendas/previa` aplica as mesmas regras sem gravar. A `forma` antiga da venda é derivada das partes.
- Arquivos privados (comprovantes em `COMPROVANTES_DIR`, documentos em `DOCUMENTOS_DIR`) nunca ficam dentro de `UPLOADS_DIR` (público em `/arquivos`; a API recusa subir) e só saem por rota com login. O backup copia os três volumes.
- Interessados: o aviso de chegada sai de listener do SQLAlchemy quando o veículo passa a "à venda" (qualquer caminho). Rotas `/publico/avise-me` exigem consentimento. O cache da FIPE grava por SQL direto (cache técnico, fora do audit), como a contagem do site.
- Minha área (finanças pessoais): liberada por pessoa (`Usuario.acesso_area_pessoal`, permissão `area_pessoal`, fora da base do dono; só quem tem `usuarios.gerir` liga/desliga; dono novo já entra liberado). **Ninguém vê a área de outra pessoa, nem o dono**: toda rota filtra por `usuario_id` do logado, não existe parâmetro de usuário, id alheio responde 404. Desligar o acesso esconde, não apaga. Tabelas `pessoal_*`: **nenhum módulo da loja as lê** (painel, resultado, relatório do contador, assistente/IA, exportações da loja); um teste (`test_area_pessoal.py`) falha se outro módulo citar esses modelos. Dinheiro pessoal que vai para a loja continua sendo Aporte. O audit dessas entidades vai para `pessoal_historico` (mesmo listener de `app/audit.py`, dicionário `PESSOAIS`), nunca para `audit_log`; as categorias padrão criadas pelo sistema não geram histórico (`session.info["historico_pessoal_silencioso"]`). Recorrentes geram como as despesas da loja (`gerada_ate`, índice único recorrente+competência) no agendador e ao abrir a área. Comprovantes em `COMPROVANTES_DIR/pessoal/<usuario_id>/…`, só por rota com login da própria pessoa. "Apagar tudo" pede senha e a palavra APAGAR e apaga por SQL (inclusive o histórico pessoal). A tela diz com clareza que os dados ficam no servidor da loja, que o administrador técnico tem acesso ao banco e que o backup copia tudo.
- Segurança: `usuario_atual` valida a sessão na tabela `sessoes` (o cookie leva só a chave). Em produção, `app/producao.py` recusa configuração perigosa. Deploy e backup: `DEPLOY.md`.
- A placa interativa é um componente só (`apps/web/src/components/placa/`), usado no site e na área da equipe.
- Permissões: matriz única em `apps/api/app/permissoes.py`; a web recebe a lista em `/auth/eu`.
- Audit log é automático (`apps/api/app/audit.py`, listener do SQLAlchemy): toda mudança feita pelo ORM é registrada. Não usar SQL direto para alterar dados de negócio.
- Schemas da API (`apps/api/app/schemas.py`) e tipos da web (`apps/web/src/lib/tipos.ts`) andam juntos: mudou um, mude o outro.
- O Next instalado tem mudanças em relação a versões antigas: ver `apps/web/AGENTS.md` antes de mexer.

## Comandos
- API (em `apps/api`): `uv run pytest` · `uv run ruff check . && uv run ruff format .` · `uv run alembic revision --autogenerate -m "..."` · `uv run uvicorn app.main:app --reload`
- Web (em `apps/web`): `npm run lint` · `npx tsc --noEmit` · `npm run build` · `API_URL=http://localhost:8000 npm run dev`
- Tudo junto: `docker compose up --build` e `docker compose exec api python -m app.seed [--demo]`
- Testes da API precisam do Postgres local com o banco `rcmotos_teste` (usuário/senha `rcmotos`).
