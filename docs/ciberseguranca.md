# Cibersegurança da Órbita

Documento vivo, aberto em 26/11/2026 (item 50 da rodada de testes). Junta o que protege o site e a API hoje, as ameaças que
consideramos, os riscos em aberto e o plano de testes. O detalhe técnico de cada rota continua em
[backend-e-seguranca.md](backend-e-seguranca.md) (seção 6, riscos S1 a S17); aqui fica a visão de segurança e o que fazer.

Próximas partes deste documento: a revisão da assinatura com o Asaas (item 37) e a segurança das áreas de suporte e de
administração (itens 51 e 52), que terão regras mais duras que o resto do site.

## 0. Como funciona o sistema de segurança (desde 27/11/2026)

A segurança da Órbita é documentada em três lugares que andam juntos:

| Onde | Para quê |
|---|---|
| `docs/seguranca/registro.json` | **Fonte única** de todas as vulnerabilidades: uma ficha por achado, com id, situação, gravidade, área, problema, ação, onde, teste, commit e origem. |
| [Painel de segurança](https://claude.ai/artifact/HPpHTMdkdzKGD2T5Xr41d6) (`docs/seguranca/painel.html`) | Visualização interativa do registro: contagem por situação, filtros, busca, fichas ligadas, checklist de nova funcionalidade. Lê o `registro.json` publicado junto. |
| Este documento | Visão geral: o que protegemos, ameaças, controles que já existem, decisões pendentes, incidentes e regras. |

**As quatro situações de uma ficha**
- **Corrigida:** tem correção no código e, quando dá, um teste que falha no código antigo.
- **Em observação:** o risco existe e está aceito por ora; depende de uma decisão (seção 4.2) ou da produção (proxy, servidor, Sandbox).
- **Não necessária:** duplicata, falso positivo ou risco aceito sem ação; aponta para a ficha certa em `ligadas`.
- **Futura:** risco analisado antes de construir a funcionalidade (admin, suporte, plugin real, envio de alertas).

**Quando aparece uma vulnerabilidade nova**
1. Criar a ficha em `registro.json` como `observacao` (ids: `S…` revisão interna, `ARES-…` revisão automática,
   `CAND-…` revisão do código, `F-…` futura, `N-…` risco aceito, `DEV-…` só no ambiente local).
2. Corrigir num commit próprio, com teste de regressão.
3. Mudar a ficha para `corrigida` com o teste e o commit, e acrescentar a linha na seção 5.1 (ou um incidente na 5).
4. Republicar o painel no mesmo link (publicar `docs/seguranca/painel.html` com o `registro.json` junto) e commitar
   o registro com a correção.

O histórico completo da revisão ARES (evidências, verificadores, ZAP) continua no artefato antigo
[Vulnerabilidades da Órbita](https://claude.ai/artifact/UqJWvjZsAcGB94uDhCssjD) (`artefatos/06-vulnerabilidades/`).

### 0.1 Checklist de toda nova funcionalidade

Antes de construir, a funcionalidade passa por esta lista (a mesma da aba "Nova funcionalidade" do painel). O que não
puder ser cumprido agora vira ficha `futura` ou `observacao` no registro, no mesmo commit.

- **Entrada:** todo campo novo com `max_length` e, quando a lista é conhecida, `Literal`; nenhuma regex com
  quantificador aninhado sobre texto do usuário (testar com 100 mil caracteres).
- **Autorização:** dono e plano saem da sessão; regra de plano ou de papel conferida na API.
- **Testes mínimos de cada rota:** sem sessão (401), outra conta (403/404), plano ou papel errado (403), campo
  gigante (422), corpo gigante (413).
- **Cobrança:** rota que confere o estado e chama o Asaas roda em `uma_operacao_por_vez`, com teste em paralelo.
- **Segredos:** só no `api/.env`, comparados com `hmac.compare_digest`.
- **Navegador:** valor de fora por `textContent`; formulário com dado pessoal em `method="post"`; redirecionamento por
  `caminhoSeguro`; nada de dado pessoal no endereço.
- **Ambiente:** rota de simulação ou teste só com `ASAAS_SIM_ENABLED` ou `ORBITA_ENV=development`, e em
  `problemas_de_producao` se for perigosa.
- **Dados (LGPD):** guardar só o necessário; dizer o que é pessoal, quem vê e por quanto tempo.
- **Repetição:** pedido repetido ou simultâneo não duplica nada (idempotência ou `UNIQUE`).
- **Revisão:** cobrança, login, plugin, admin ou suporte passam pela revisão de segurança antes do commit.

---

## 1. O que protegemos

| Ativo | Onde fica | Por que importa |
|---|---|---|
| Contas (e-mail, nome, senha) | SQLite da API (`usuarios`) | Senha guardada só como hash scrypt; a conta abre o Portal e o plugin. |
| Sessões | Cookie `orbita_sessao` + `sessoes` (só o SHA-256 do token) | Quem rouba a sessão entra na conta. |
| Códigos de 6 dígitos (2FA) | `desafios` (só o SHA-256) | Liberam cadastro, login, troca de senha e de e-mail. |
| Dados de cobrança e nota | `assinantes`, `assinaturas`; cartão no Asaas | CPF/CNPJ é dado pessoal; o cartão nunca deve ficar conosco. |
| Acesso pago | `assinaturas.status_acesso` | Se alguém libera sem pagar, perdemos receita; se cobra em dobro, perdemos a confiança. |
| Temas de alerta e preferências | `alertas`, `preferencias` | Revelam a área de atuação do cliente. |
| Segredos do servidor | `api/.env` (fora do git) | Chave do Asaas, token do webhook, segredo do servidor MCP, SMTP. |

## 2. Quem pode atacar e como

| Quem | O que tenta | Onde olhamos |
|---|---|---|
| Visitante anônimo | Derrubar a API, adivinhar contas, disparar e-mails, abrir páginas da conta | Limites de tamanho, regex sem ReDoS, limite de tentativas, middleware de sessão |
| Assinante curioso | Ver ou mexer em dados de outra conta, usar recurso do Ouro sem pagar, assinar duas vezes | Autorização sempre pela sessão; regra de plano conferida na API; item 37 |
| Quem rouba uma sessão | Usar a conta de outra pessoa | Cookie HttpOnly e SameSite; lista de aparelhos e "Sair dos outros aparelhos" |
| Quem finge ser o Asaas | Liberar acesso com um webhook falso | Token do webhook com `compare_digest`; recusa token de exemplo em produção |
| Quem finge ser o servidor MCP | Marcar o plugin como ativo de outra conta | Segredo `PLUGIN_SERVIDOR_TOKEN` em `X-Orbita-Servidor`, comparação em tempo constante |
| Pessoa de dentro (futuro: suporte e admin) | Ver dados demais, mudar plano sem registro | Itens 51 e 52: papéis, 2FA obrigatório, registro de auditoria |

## 3. Controles que já existem

**Conta e sessão** (`api/app/auth.py`)
- Senha com scrypt e sal por usuário; comparação em tempo constante. Senha de 8 a 128 caracteres.
- 2FA por e-mail em todo cadastro, login, troca de senha e troca de e-mail: código de 6 dígitos, 10 minutos, 5 tentativas
  por desafio e no máximo 10 códigos errados por conta em 15 minutos.
- Tokens de sessão, desafio e download guardados só como SHA-256.
- Cookie `HttpOnly`, `SameSite=Lax` e `Secure` em produção (`COOKIE_SECURE=true`).
- Troca de senha e troca de e-mail derrubam as outras sessões; a troca de e-mail pede a senha atual e avisa o endereço
  antigo. Lista de aparelhos com "este aparelho", "Sair dos outros" e "Sair de todos".
- Limites na memória com tamanho contido (classe `Limitador`, que não cria chave na leitura e varre as vencidas):
  10 falhas de login por e-mail em 15 minutos; 5 erros da senha atual por conta na troca de senha ou de e-mail;
  10 códigos errados por conta somando todos os desafios. Falta o limite por IP (ver S5).
- O login roda o scrypt mesmo quando o e-mail não existe (`SENHA_FICTICIA`): o tempo não revela quem tem conta.

**Entrada de dados** (todas as rotas)
- Todo texto que entra tem tamanho máximo (`max_length`); acima dele, 422 antes de processar.
- Validação de e-mail com regex linear (sem ReDoS; incidente S17).
- Corpo de pedido limitado a 64 KB (413), por middleware em `api/app/main.py`.
- Valores de listas fechadas (planos, formas, fontes, áreas, dias) validados pelo tipo (`Literal`).
- SQL sempre parametrizado.
- CPF e CNPJ (inclusive o alfanumérico de 2026) com dígito verificador conferido na API (`app/documentos.py`) e no site
  (`src/scripts/validate.ts`).
- Nome e empresa do contato sem caractere de controle (nada de quebra de linha no assunto do e-mail). **Em aberto:** U+2028, U+2029 e U+0085 em `empresa` ainda dão 500 (ARES-QA-002, reapareceu no REVIEW-008; ver 5.2).

**Pedidos de outros sites** (`api/app/main.py`)
- CORS só para o `SITE_URL`, com cookies.
- `ConfereOrigem`: POST, PUT, PATCH e DELETE com `Origin` diferente do `SITE_URL` recebem 403 (CSRF por subdomínio, S8).
- Cabeçalhos em toda resposta da API: `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, CSP que proíbe tudo
  e HSTS com `COOKIE_SECURE`.

**Autorização**
- Nenhuma rota aceita id de usuário de fora: tudo sai da sessão.
- Recurso do Ouro (alertas e resumo) conferido na API, não só na tela: 403 nos outros planos.
- Download do plugin só com assinatura ativa; link de 15 minutos.
- Rotas de simulação (`simular-pagamento`, `simular-conexao`, `/asaas-sim`) só existem com `ASAAS_SIM_ENABLED=true`.

**Pagamento**
- Webhook do Asaas com token, idempotente, e eventos atrasados não reativam assinatura encerrada.
- Uma operação de cobrança por conta de cada vez (`uma_operacao_por_vez`, tabela `operacoes_cobranca`): assinar,
  trocar plano ou forma, cancelar, reativar e reembolsar. O pedido concorrente recebe 409 `em_andamento`.
- Só os 4 últimos dígitos do cartão ficam conosco (o número ainda passa pela API; ver S3).

**Ambiente** (`api/app/config.py`)
- `ORBITA_ENV` diz onde a API roda; o padrão é `production`. O desenvolvimento declara `ORBITA_ENV=development`.
- A API não sobe com configuração perigosa (`problemas_de_producao`). Em produção: simulação ligada, `COOKIE_SECURE=false`
  ou SMTP vazio. Em qualquer ambiente: simulação fora de localhost. Sem a simulação: token de exemplo, chave da
  simulação, código do 2FA na resposta, segredo do MCP curto.
- `/docs`, `/redoc` e `/openapi.json` só em desenvolvimento.

**Site** (Astro)
- Páginas da conta e de compra fora do Google (`noindex`, `X-Robots-Tag`).
- O `next` do Entrar só aceita caminho interno (`caminhoSeguro`: sem caractere de controle, sem barra invertida, mesma origem). **Corrigido em 03/12/2026 (PLAN-009, bloco S):** a **saída** que começa com `//` ou `/\` volta a `/conta`, o que fecha `/.//evil.example` e `/x/..//evil.example` (ARES-SEC-004, reapareceu no REVIEW-008; ver 5.1, sexta rodada). **Verificada no REVIEW-014 (3 concordâncias; condição: `npm run build` antes de publicar).**
- Valores vindos da API entram na tela por `textContent`, não por HTML.
- Formulários com dado pessoal usam `method="post"`: sem JavaScript, nada vai para o endereço.
- Cabeçalhos de segurança nas páginas renderizadas no servidor (`src/scripts/cabecalhos.ts`); as estáticas dependem do proxy (S7).

## 4. Riscos em aberto

Os riscos S1 a S17 estão detalhados em [backend-e-seguranca.md](backend-e-seguranca.md). Resumo do que falta, em ordem:

| # | Risco | Gravidade | O que fazer | Quando |
|---|---|---|---|---|
| S18 | **Assinatura em dobro por pedidos simultâneos** (novo, 26/11/2026; **corrigido** em 26/11/2026, ver 4.1 e 5.1) | ~~Alto~~ | Hoje `POST /billing/assinatura` confere se já existe assinatura e só depois cria a cobrança no Asaas e grava com `INSERT OR REPLACE`. Dois pedidos ao mesmo tempo (clique duplo, duas abas) passam os dois pela conferência: o Asaas cria duas assinaturas e a primeira fica órfã, cobrando. Corrigir com uma trava por usuário (reserva gravada no banco antes de chamar o Asaas, com `INSERT` que falha se já houver) e chave de idempotência no Asaas; teste com pedidos em paralelo. | Item 37 |
| S3 | Cartão passa pela API (ARES-ARC-001) | Alto | Tokenização do Asaas no navegador ou página de pagamento do Asaas; a API recebe só o token. **Decisão pendente** (4.2). | Com o Sandbox (item 29) |
| QA-008 | **Upgrade libera o Ouro sem cobrar a diferença** (piorou em 26/11/2026: alertas e resumo dependem do plano) | Médio (proposta) | Quem paga Prata e sobe para Ouro usa o recurso Ouro até a próxima cobrança sem pagar a diferença. Definir a regra (cobrança proporcional na hora, ou o plano novo só vale depois do pagamento). **Decisão pendente** (4.2). | Antes de publicar |
| S5 | Limite de tentativas só na memória (em parte corrigido: limites por conta e memória contida, ver 5.1; limite por IP no login e no envio de código desde 30/11/2026) | Alto | Falta: os contadores no banco ou no Redis (hoje ficam na memória de cada processo, ver ARES-SEC-024) e CAPTCHA invisível depois de N falhas. Depende de saber qual proxy vai na frente da API (o IP real vem dele, ver ARES-SEC-030). | Antes de publicar |
| S4 | Código do 2FA no log sem SMTP (**corrigido** em 26/11/2026: produção exige SMTP, ver 5.1) | ~~Alto~~ | — | — |
| S6 | `/docs` aberto (**corrigido** em 26/11/2026: só em desenvolvimento, ver 5.1) | ~~Médio~~ | — | — |
| S7 | Cabeçalhos de segurança (em parte corrigido: API e páginas do servidor, ver 5.1) | Médio | Falta: os mesmos cabeçalhos nas páginas estáticas, no proxy; e uma CSP que restrinja scripts e estilos (exige revisar fontes, fotos e scripts). | Antes de publicar |
| S8 | CSRF por subdomínio (**corrigido** em 26/11/2026: `Origin` conferido, ver 5.1) | ~~Médio~~ | — | — |
| S9 (ARES-SEC-007) | Descoberta de contas (login corrigido: mesmo tempo com ou sem conta, ver 5.1) | Baixo | O cadastro responde 409 para e-mail que já tem conta. **Decisão do dono em 30/11/2026: manter o 409** (é útil para quem se cadastra). O 409 passa pelo limite de envio por IP antes de conferir se o e-mail existe. **Risco aceito formalmente pelo dono em 01/12/2026 (17:11:19Z), motivo literal: "entendo o risco e assumo a consequência"** (registrado em `audit/state.json`, `accepted_risks`; ver 5.3). Nenhuma mudança de código. Resíduo aceito: quem usa muitos IPs ainda descobre contas, devagar. | Aceito; sem ação |
| SEC-009 | Contato empresarial (corrigido no código em 30/11/2026: um único destinatário, e-mail só ASCII simples e limite por destino normalizado, ver 5.1) | Baixo | Falta: IP real atrás do proxy (`--proxy-headers` e `--forwarded-allow-ips` no uvicorn, ver ARES-SEC-030) e CAPTCHA. | Com o proxy |
| SEC-021 | Reembolso de 7 dias repetido em ciclo (assina, usa, reembolsa, assina de novo) (**em parte corrigido e aceito pelo dono até existir a tela de admin**: histórico em 30/11/2026 e política "segundo pedido vai para a equipe" em 01/12/2026, ver 5.1 e 5.3) | Baixo | Implementado no código (PLAN-005, C2): se a mesma conta, ou outra conta com o mesmo CPF/CNPJ, já tem pedido aprovado, o novo pedido nasce em **revisão manual** (continua em análise, acesso suspenso, e a aprovação por prazo o ignora); a resposta da API é igual à do pedido comum e a equipe decide normalmente. A política **não recusa**: é decisão de negócio e jurídica (CDC, art. 49; mesma conversa da CAND-04), que continua pendente. **Risco aceito pelo dono em 01/12/2026 (17:13:12Z), com uma condição: documentar até existir a tela de admin (ver 5.3, que traz a mitigação provisória e o gatilho de revisão).** A decisão jurídica (CDC, art. 49) e o texto do site continuam pendentes. Resíduos: sem a tela da equipe, o pedido em revisão fica em análise com o acesso suspenso até alguém agir; conta nova com outro CPF/CNPJ não é detectada e segue aprovada por prazo; o texto de `src/pages/conta/plano.astro` (linhas ~103 e ~461) ainda diz que o pedido sem resposta é aprovado automaticamente (decisão do dono, igual para todos os pedidos); o e-mail do primeiro pedido também deixou de prometer aprovação automática (confirmar com o jurídico); corrida entre duas contas com o mesmo CPF/CNPJ antes de qualquer aprovação (SEC-042, só teórica). | Gatilho de revisão: existir a tela de admin que decida esses pedidos (5.3); jurídico em paralelo |
| SEC-030 | IP do cliente atrás do proxy decide os limites por IP | Informativo | Código pronto (`ip_do_cliente`, um lugar só). Falta configurar o proxy de produção: `--proxy-headers` e `--forwarded-allow-ips` só com o IP do proxy; errado, todos viram um IP (bloqueio coletivo) ou o cliente escolhe o próprio IP. | Com o proxy |
| SEC-024 | Limitadores só na memória de cada processo | Informativo | Reiniciar zera os contadores e N processos multiplicam cada teto por N. Aceito com um processo só (S11); com mais de um, contadores no banco ou no Redis (junto com o S5). | Com a hospedagem |
| SEC-004 | **Open redirect no `?next=` do Entrar reapareceu** (REVIEW-008, 30/11/2026) e foi **corrigido em 03/12/2026** (PLAN-009 bloco S, commit `8355b5d`; ver 5.1, sexta rodada) | Baixo | `/.//evil.example`, `/x/..//evil.example` e `/%2e//evil.example` viravam `//evil.example` em `caminhoSeguro` (`src/scripts/caminho-seguro.ts`) e passavam na guarda de origem. Agora a função confere a **saída** e devolve o padrão (`/conta`) se ela começar com `//` ou `/\`. Vermelho `audit/evidence/api-tests/plan009-sec004/20261203-180200-s2b-antes` (5 de 6 testes passam, 1 falha), verde `audit/evidence/api-tests/plan009-sec004/20261203-180210-s2b-depois` (6 de 6). **Condição:** só chega ao site publicado depois de `npm run build`. **Corrigida e verificada (REVIEW-014: pentest 3×, 45 variantes de `?next=`, verificadores A e B).** | Build do dono |
| SEC-035 | **Redirect aberto no servidor estático do `@astrojs/node` 11.1.14** (REVIEW-008; **confirmado por execução** no ciclo 5, `audit/evidence/api-tests/plan007-sec035/RESULTS.md`; aceito pelo dono em 01/12/2026 20:17:20Z, "corrigir em nova rodada, servidor Windows"; **corrigido em 03/12/2026**, PLAN-009 bloco S, commit `8355b5d`) | Baixo | O `serve-static` monta o `Location` do 301 de barra final com o caminho cru, antes do middleware: `GET //evil.example/..%5c_astro/` dava `301 Location: //evil.example/..%5c_astro`. Correção: `servidor/guarda.mjs` (recusa com 400 caminho que começa com `//`, tem `\` ou `%5c`, ou não começa com `/`) e `servidor/iniciar.mjs`, usados por **`npm start`**. **O comando antigo `node dist/server/entry.mjs` e o `npm run preview` continuam vulneráveis** (G3 prova: `audit/evidence/api-tests/plan009-sec035/20261203-180012-s3-entry-cru-continua-vermelho`). Ação do dono: trocar o comando de start da produção (ver 5.1, sexta rodada). **Corrigida e verificada (REVIEW-014: pentest 3×, 196 request-targets sem `Location` externo, verificadores A e B), com a condição de a produção iniciar por `npm start` e levar a pasta `servidor/` (ARES-QA-043).** | Troca do start pelo dono |
| SEC-045 | **Ex-assinante que exclui a conta e a recria com o mesmo e-mail ativava o Demo** (REVIEW-014, confirmado por execução em 3 de 3 rodadas e por 2 verificadores; **corrigido em 03/12/2026**, PLAN-009-REMEDIATION R1; commit `1e997e5`) | Baixo | A regra DN-12 ("quem já pagou não ativa o Demo") conferia o pagamento só pelo `usuario_id` (`demo.py:101`), e a exclusão da conta apaga o `usuario_id`. Agora a marca HMAC do e-mail é gravada na primeira cobrança paga (`assinaturas.mudar_status`) e na exclusão de conta que já pagou (`contas.excluir`), por `demo.marcar_email`; a conta recriada recebe o 409 de sempre. Sem migração, sem rota nova, sem e-mail em log. Teste: `api/tests/test_demo.py::test_ex_assinante_exclui_e_recria_conta_409` e variações (seção 11). **Resíduo:** contas excluídas antes desta correção não têm e-mail guardado. | Verificação (REVIEW-015) |
| SEC-028 e SEC-032 | Terceiros trancavam a vítima fora do cadastro pelo teto `codigo:{email}` (pentest 7a). (**corrigidos no código** em 01/12/2026, PLAN-005 C1, com teste vermelho e depois verde, ver 5.1; o REVIEW-011 (ciclo 3) os deu como `fixed` e o `audit/findings/AUDIT-4-verifier.json` confirmou, depois do PLAN-006, que continuam fechados) | ~~Baixo~~ | Teto de códigos errados por finalidade (cadastro x login) e por (e-mail, IP), 10 por janela; teto de 50 por e-mail só contra IP que já errou; criar a conta apaga os desafios de cadastro; reenviar recusa desafio de cadastro de e-mail que já tem conta. Pelo teste, a vítima confirma o cadastro depois da saturação. **Resíduo:** a mudança do SEC-032 afrouxou o SEC-002 (teto por IP, 50 só contra IP que já errou). **Isso foi corrigido em 01/12/2026 (PLAN-006, D1):** para login, troca de senha e troca de e-mail o teto voltou a ser **absoluto** (10 códigos errados por finalidade e conta, sem IP), e o cadastro segue por (e-mail, IP). Ver 5.1, quarta rodada. | Verificado (REVIEW-011, REVIEW-012) |
| SEC-031 | Corrida entre ler "sujo"/"conhecido" e reservar a tentativa (login, envio de código e conferência do código). Era **não reproduzida sem alargar a janela** (**corrigida no código** em 01/12/2026, PLAN-005 C1, ver 5.1; dada como corrigida no REVIEW-011) | ~~Baixo~~ | `Limitador.tentar_e_ver` lê e reserva na mesma seção crítica; testes de rajada com leitura lenta (janela alargada, como na prova do REVIEW-008). | Verificação (REVIEW-011) |
| SEC-033 | Contato: terceiro esgota o limite por destino (5/h) do e-mail da vítima | Baixo | Com o destino cheio, gravar e encaminhar a mensagem à equipe e pular só a confirmação ao destino. | Decisão do dono (fora do ciclo 1) |
| QA-002 | **Quebra de linha no contato reapareceu** (U+2028, U+2029 e U+0085 em `empresa` dão 500) | Baixo | 422 quando `len(valor.splitlines()) > 1`; teste com `\u2028`. | Decisão do dono (fora do ciclo 1) |
| SEC-034, QA-023 a QA-029, QA-032 | Informativos do REVIEW-008, vários não verificados por duas pessoas (IPv6 /64, e-mails legados, webhook, `Limitador.desfazer`, teste que passa pelo motivo errado; a SEC-035 tem linha própria acima) | Informativo | Detalhe em 5.2 e nas fichas do `registro.json`. | Conforme a ficha |
| DEP-003, DEP-004, DEP-005 | **Cobertura de ferramenta e cadeia de suprimentos (ciclo 5, PLAN-007).** **DEP-003:** `api/requirements-lock.txt` criado em 01/12/2026 (25 pacotes fixados com `==`, gerado só pela leitura dos metadados do `api/.venv`, sem rodar o pip nem acessar a rede; retrato de Windows, CPython 3.11.0, **sem hashes**; `uvloop`, dependência exclusiva de Linux, **não está fixado** porque o dono informou que a produção é Windows). **DEP-004 e DEP-005:** o dono decidiu resolver, e não aceitar; a varredura oficial depende do patch dos scripts do ARES (`audit/evidence/patches/plan007-d3/`). **As varreduras oficiais do ciclo 5 estão registradas na 5.1 (sexta rodada, "Varreduras oficiais do ciclo 5")**: DEP-003 e DEP-004 corrigidas, DEP-005 persiste (Semgrep só em texto) e DEP-007 (sem cobertura de `.astro` e `dist/`) é lacuna nova. Nada disso está aceito como risco. | Informativo | Rodar `npm audit` à mão antes de publicar; DEP-005 e DEP-007 são lacunas da ferramenta. | Conforme a ficha |
| SEC-037 | Cadastro: com muitos IPs, um anônimo chuta o código de 6 dígitos do cadastro de um e-mail alheio (REVIEW-011; o REVIEW-012 o mantém aberto) | Baixo | Probabilidade baixíssima por janela (0,024% com 200 IPs, medida pelo contador do banco). Proposta do REVIEW-012: reduzir IPv6 a /64 (SEC-034) e dar mais entropia à prova do cadastro (código maior ou link de confirmação). **Não corrigido.** | Decisão do dono |
| SEC-042, SEC-043 e SEC-044 | **Precisam de validação, sem severidade** (ver 5.1, quinta rodada): aprovação de reembolso por duas execuções simultâneas da rotina (SEC-042); orçamento de chutes na troca de e-mail contra um mesmo destino depois da correção da SEC-040 (SEC-043); corrida entre login/reenvio e a troca de senha (SEC-044) | — | Cada uma depende de um fato que o código não mostra (duração da rotina em produção, número de IPs distinguíveis, prova executada). Nenhuma foi confirmada por um segundo verificador. | Validação no próximo review |
| CAND-04 | Reembolso aceito depois de cancelar | — | Hoje uma assinatura cancelada dentro dos 7 dias ainda pode pedir reembolso. Pode ser o certo pelo CDC, art. 49. **Decisão pendente** (4.2). | Com o jurídico |
| S10, S11 | CPF/CNPJ legível; SQLite | Médio | Disco e backups criptografados; PostgreSQL ao crescer. | Infra |
| S12 | Sessões e desafios vencidos (**corrigido** em 30/11/2026: rotina diária de limpeza, ver 5.1) | ~~Baixo~~ | Falta: agendar `python -m app.rotinas` a cada minuto no servidor. | Com a hospedagem |
| S16 | Dependências | Baixo | `pip-audit` e `npm audit` mensais. | Rotina |

## 4.1 Correção do S18: assinatura em dobro (feita em 26/11/2026)

**O problema, passo a passo** (`api/app/billing.py`, `criar_assinatura`, antes da correção):
1. Lia `assinaturas` e, se já houvesse assinatura viva, respondia 409.
2. Criava o cliente no Asaas (se ainda não existia) e gravava em `assinantes`.
3. Criava a assinatura no Asaas (`asaas.criar_assinatura`).
4. Gravava em `assinaturas` com `INSERT OR REPLACE`.

Entre o passo 1 e o 4 passa o tempo da chamada ao Asaas (centenas de milissegundos). Dois pedidos no mesmo intervalo
(clique duplo, duas abas, repetição automática do navegador) passavam os dois pelo passo 1: duas assinaturas no Asaas, a
segunda substituía a primeira no nosso banco e a primeira ficava órfã, cobrando todo mês sem aparecer no Portal. O passo 2
tinha o mesmo defeito: dois clientes no Asaas para a mesma pessoa e um erro 500 no segundo `INSERT`.

**O que foi feito** (commit `81e7a5c`, ARES-QA-003; estendido às outras rotas de cobrança em `2f10846`, CAND-01 a 03):
1. **Reserva por conta antes de chamar o Asaas:** `uma_operacao_por_vez` faz `INSERT` na tabela `operacoes_cobranca`
   (chave `usuario_id`); se a linha já existe, o pedido recebe **409 `em_andamento`**. A chave primária do SQLite garante
   isso mesmo com mais de um processo da API.
2. **A conferência de "já é assinante" acontece dentro da reserva,** sem janela entre as duas.
3. **A reserva sai no fim do pedido** (`finally`), com sucesso ou erro; reserva com mais de 120 s é tratada como
   abandonada e apagada.
4. **Cliente do Asaas criado uma vez só,** porque a criação também fica dentro da reserva.
5. **No site:** com o 409 `em_andamento`, o Checkout mostra o aviso e o link para Plano e pagamento, sem mexer no pedido da
   outra aba.
6. **Testes:** `test_pedidos_simultaneos_criam_uma_assinatura_so` (falha no código antigo com 4× 201),
   `test_reserva_esquecida_expira` e `test_reembolsos_simultaneos_estornam_uma_vez_so`.

**O que ficou do plano e ainda não foi feito:**
- O `INSERT OR REPLACE` continua; hoje só substitui assinatura em estado final, porque a conferência já roda dentro da
  reserva. Trocar por `INSERT` + `UPDATE` explícito deixaria isso garantido pelo código, não pela ordem das linhas.
- **Rede de segurança no Asaas:** ao criar, consultar se já existe assinatura ativa com a mesma `externalReference` e
  reaproveitar; conferir se o Asaas aceita chave de idempotência quando o Sandbox estiver ligado (item 29).
- Testes que faltam: nova assinatura depois de uma cancelada ou reembolsada, e erro do Asaas no meio do pedido liberando a
  reserva para o pedido seguinte.

**Fica para o item 37** (precisa do Sandbox): webhook repetido e fora de ordem com o Asaas real, troca de plano e de forma
ao mesmo tempo, e a conferência periódica de assinaturas órfãs no Asaas (relatório para o Admin, item 52).

## 4.2 Decisões pendentes (26/11/2026)

O que a revisão ARES deixou em aberto porque depende de uma escolha do time, do jurídico ou da infraestrutura. Os outros achados
estão corrigidos (seção 5.1) ou abertos por falta de correção no código (seções 4 e 5.2; REVIEW-008).

| Decisão | Quem decide | Opções | Achado |
|---|---|---|---|
| Como cobrar o upgrade no meio do mês | Empresa | (a) cobrança proporcional na hora, via Asaas; (b) o plano novo só vale depois do pagamento da diferença; (c) o plano novo só vale na próxima cobrança | ARES-QA-008 |
| Como receber o cartão | Empresa e técnico | (a) página de pagamento do Asaas; (b) tokenização do Asaas no navegador, com o formulário próprio | ARES-ARC-001 (S3) |
| Cadastro com e-mail que já tem conta | Empresa | (a) manter o 409 "Esse e-mail já tem conta"; (b) responder sempre 202 e avisar por e-mail. **Decidido em 30/11/2026: (a).** Aceite formal registrado pelo dono em 01/12/2026 (17:11:19Z; 5.3) | ARES-SEC-007 (S9) |
| Reembolso depois de cancelar | Jurídico | (a) manter (direito de arrependimento em 7 dias); (b) recusar depois do cancelamento | CAND-04 |
| Política de reembolso repetido (assina, reembolsa, assina de novo) | Empresa e jurídico | (a) um reembolso por conta; (b) um por CPF/CNPJ (exige cuidar da corrida entre contas e de uma resposta que revele que o CPF já teve reembolso); (c) um por pagador (depende do Asaas real); (d) sem recusa automática: o pedido repetido vai para a equipe; (e) manter e aceitar o risco. **Em 30/11/2026 o dono decidiu deixar para depois; em 01/12/2026 decidiu "segundo pedido vai para a equipe" (opção d), já implementada no código** (PLAN-005, C2, ver 5.1). A revisão jurídica da política (CDC, art. 49) continua pendente, o texto de `plano.astro` ainda promete aprovação automática. **Em 01/12/2026 (17:13:12Z) o dono aceitou o risco da SEC-021 com a condição de documentá-lo até existir a tela de admin** (5.3). Recusar um arrependimento legítimo em 7 dias pode ser ilegal (CDC, art. 49) | ARES-SEC-021 |
| Proxy de produção | Técnico | Nginx, Caddy ou Cloudflare: dele dependem o IP real (`--forwarded-allow-ips` só com o IP do proxy), o limite por IP, o CAPTCHA e os cabeçalhos das páginas estáticas | S5, S7, SEC-009, SEC-030 |
| CNPJ alfanumérico no Asaas | Técnico, com o Sandbox | Confirmar se o Asaas real aceita o formato; API e site já aceitam | ARES-QA-009 |

## 5. Incidentes

| Data | O que houve | Causa | Correção |
|---|---|---|---|
| 26/11/2026 | A API parou de responder; o site devolvia 503 nas páginas da conta. | ReDoS no regex de e-mail: um e-mail com domínio longo cheio de pontos segurava o processo (S17). | Regex linear, limite de tamanho em todos os campos e corpo de até 64 KB; testes em `api/tests/test_limites.py`. |

Para cada incidente novo: o que o usuário viu, a causa confirmada, a correção, o teste que impede a volta e a linha aqui.

## 5.1 Correções da revisão ARES (a partir de 26/11/2026)

Achados das revisões REVIEW-001 a 005 do ARES (registro completo no artefato
[Vulnerabilidades da Órbita](https://claude.ai/artifact/UqJWvjZsAcGB94uDhCssjD), cópia em `artefatos/06-vulnerabilidades/`).
Cada correção tem um commit próprio e um teste de regressão que falha no código antigo.

| ID | Gravidade | O que estava errado | Correção | Teste |
|---|---|---|---|---|
| ARES-SEC-017 e ARES-QA-012 | Alta | Com uma sessão roubada, dava para trocar o e-mail sem a senha; o dono ficava trancado fora (a recuperação vai para o e-mail) e as outras sessões continuavam abertas. | `POST /auth/email/trocar` exige a senha atual (401 `senha_atual`); ao confirmar, as outras sessões caem e o e-mail antigo recebe aviso (`correio.avisar_troca_de_email`). Na tela, campo "Sua senha atual". | `test_conta.py::test_troca_de_email_exige_senha_derruba_sessoes_e_avisa_o_antigo` |
| ARES-QA-003 (risco S18) | Alta | Quatro `POST /billing/assinatura` ao mesmo tempo (clique duplo, duas abas) criavam quatro assinaturas cobradas no Asaas; a Órbita guardava uma e as outras ficavam órfãs, cobrando. | Reserva por conta na tabela `operacoes_cobranca` (INSERT atômico) antes de chamar o Asaas, liberada no fim mesmo com erro e vencida após 120 s; o segundo pedido recebe 409 `em_andamento`. O Checkout mostra o aviso e não mexe no pedido da outra aba. | `test_billing.py::test_pedidos_simultaneos_criam_uma_assinatura_so`, `test_reserva_esquecida_expira` |
| ARES-SEC-018 | Média (Alta junto com a SEC-017) | Com uma sessão roubada, a senha atual podia ser chutada sem limite na troca de senha, contornando o limite do login. | Contador de erros da senha atual por conta, o mesmo na troca de senha e na de e-mail: no 5º erro em 15 minutos, 429 até a janela passar. | `test_conta.py::test_senha_atual_tem_limite_de_tentativas` |
| ARES-SEC-002 | Média | O código de 6 dígitos tinha 5 tentativas por desafio, mas cada login novo abria outro desafio com mais 5: sem teto por conta. | Teto de 10 códigos errados por e-mail em 15 minutos, somando todos os desafios: acima dele, nem o código certo passa e o login não abre desafio novo (429). Acerto zera o contador. | `test_auth.py::test_codigo_tem_teto_por_conta_somando_os_logins` |
| ARES-SEC-016 | Média | O contador de falhas do login criava uma chave por e-mail digitado (até numa leitura) e nunca apagava: um anônimo fazia a memória da API crescer sem limite com e-mails inventados. | Classe `Limitador` em `auth.py`: ler não cria chave, fila vazia sai, chave é hash curto, cada fila guarda no máximo o teto e há varredura das chaves vencidas a cada 1.000 falhas. A memória fica proporcional às falhas dos últimos 15 minutos. Ainda falta o limite por IP (S5). | `test_auth.py::test_limitador_de_login_nao_cresce_sem_limite`, `test_limitador_guarda_no_maximo_o_teto_por_chave` |
| ARES-QA-010 | Baixa | "Reenviar o código" na troca de senha ou de e-mail criava um desafio sem dono, e a confirmação sempre respondia 410. | `/auth/codigo/reenviar` repassa o `usuario_id` do desafio original. | `test_conta.py::test_reenviar_o_codigo_da_troca_funciona` |
| ARES-QA-011 | Informativa | Se outra conta pegasse o mesmo e-mail entre a conferência e a gravação (corrida), a confirmação da troca de e-mail ou do cadastro respondia 500. | O `UPDATE`/`INSERT` trata o `IntegrityError` do UNIQUE e responde 409 `email_em_uso`. | `test_conta.py::test_corrida_na_confirmacao_da_troca_de_email_responde_409`, `test_corrida_na_confirmacao_do_cadastro_responde_409` |
| ARES-QA-002 | Baixa | Quebra de linha em "empresa" (vai no assunto do e-mail) derrubava `/contato/empresarial` com 500, e a mensagem se perdia porque era gravada só depois do envio. | Nome e empresa com caractere de controle recebem 422; a mensagem é gravada antes do envio e marcada como enviada depois. **Só vale para os caracteres de controle comuns: U+2028, U+2029 e U+0085 reapareceram no REVIEW-008 (30/11/2026) e ainda dão 500; a ficha voltou para observação (5.2).** | `test_contato.py::test_quebra_de_linha_em_nome_ou_empresa_e_recusada_sem_500`, `test_mensagem_fica_registrada_mesmo_se_o_envio_falhar` |
| ARES-SEC-004 | Baixa | O `?next=` do Entrar só barrava `//` e `/\` no começo; `/%09/site` passava e o navegador, que remove o TAB, ia para outro domínio (open redirect, útil para phishing). | Função única `caminhoSeguro` (`src/scripts/caminho-seguro.ts`), usada no middleware e no `entrar.astro`: recusa caractere de controle e barra invertida e confere que o caminho resolvido continua na mesma origem. Primeiro teste automático do site: `npm run test:site`. **Reapareceu no REVIEW-008 (30/11/2026): `/x/..//evil.example` e `/.//evil.example` viram `//evil.example` e passam na conferência de origem; a ficha voltou para observação (5.2).** | `scripts/testes/caminho-seguro.test.ts` |
| ARES-SEC-007 (parte do login; risco S9) | Baixa | O login com e-mail inexistente pulava o scrypt e respondia mais rápido: o tempo revelava quais e-mails têm conta. | O login confere a senha contra um hash fictício quando a conta não existe (`SENHA_FICTICIA`), então o tempo é o mesmo. O 409 do cadastro foi mantido por decisão do dono em 30/11/2026 (seção 4, S9) e o risco foi aceito formalmente por ele em 01/12/2026 (17:11:19Z; ver 5.3). | `test_auth.py::test_login_com_email_inexistente_tambem_roda_o_scrypt` |
| ARES-QA-009 | Informativa | A API só contava se o CPF/CNPJ tinha 11 ou 14 dígitos; número inventado ia para o Asaas e para a nota (o site conferia, mas a API não). | `app/documentos.py` confere os dígitos verificadores de CPF, CNPJ e CNPJ alfanumérico (Receita, julho de 2026) na assinatura e nos dados da nota; os limites de tamanho já existiam. O site também aceita o CNPJ alfanumérico (campo com letras, máscara e o mesmo cálculo em `src/scripts/validate.ts`, testes em `scripts/testes/documentos.test.ts`). **Pendente:** confirmar se o Asaas real aceita CNPJ alfanumérico. | `test_documentos.py` |
| CAND-01 a CAND-03 (novos, achados ao conferir o código do pull) | Não classificados | Reembolso, troca de plano, troca de forma, cancelar e reativar conferiam o estado e só depois chamavam o Asaas: pedidos simultâneos pediam o estorno mais de uma vez ou deixavam o banco e o Asaas em estados opostos. | As cinco rotas usam a mesma reserva por conta da ARES-QA-003 (`uma_operacao_por_vez`); o pedido concorrente recebe 409 `em_andamento`. | `test_billing.py::test_reembolsos_simultaneos_estornam_uma_vez_so` |
| CAND-05 (novo, a partir de um alerta do ZAP) | Não classificado | Os formulários não declaravam `method`, então o padrão era GET: se o script da página falhasse ou demorasse e a pessoa apertasse Enter, a senha (e, no Checkout, o número e o CVV do cartão) iam para o endereço, o histórico e o log do servidor. O ZAP viu `/entrar?email=…&senha=…`. | `method="post"` nos 12 formulários com dado pessoal (Entrar, Checkout, Conta e segurança, Alertas, forma de pagamento e os dois de contato). A busca do Portal continua GET de propósito. | Revisão do HTML (`grep "<form"`); o site ainda não tem teste de navegador |
| ARES-SEC-006 (riscos S1 e S2) | Precisava validar | "Produção" era deduzida do `COOKIE_SECURE`: com `COOKIE_SECURE=false`, a simulação (acesso sem pagar, token público do webhook) subia num servidor público. | Variável `ORBITA_ENV` (`production` por padrão). Em produção: simulação proibida e `COOKIE_SECURE` obrigatório. Em qualquer ambiente: simulação só com site e API em localhost. O desenvolvimento declara `ORBITA_ENV=development` (`.claude/launch.json`, `api/.env.example`, testes). | `test_config.py::test_simulacao_em_producao_e_recusada_mesmo_sem_cookie_secure`, `test_producao_e_o_padrao`, `test_simulacao_so_roda_em_localhost` |
| ARES-QA-007 (parte; riscos S4 e S5) | Informativa | Produção subia sem SMTP, e o código do 2FA ia para o log; e-mails entravam no log com `%s`. | Em produção a API se recusa a subir sem `SMTP_HOST`; e-mails no log com `%r`. **Pendente:** limite por IP em `/auth`, que depende de saber qual proxy vai na frente da API (mesma questão da SEC-009). | `test_config.py::test_producao_sem_smtp_nao_sobe` |
| ARES-QA-005 (risco S6) | Informativa | `/docs`, `/redoc` e `/openapi.json` mostravam todas as rotas (inclusive as da simulação) a qualquer um. | Só existem com `ORBITA_ENV=development`; em produção, 404. | `test_config.py::test_docs_fechados_em_producao` |
| ARES-SEC-005 | Precisava validar | `/asaas-sim/_eventos` (só com a simulação ligada) respondia sem autenticação e listava eventos de cobrança. | Exige a mesma chave `access_token` das rotas `/v3` da simulação. Com a SEC-006, a simulação também só roda em localhost. | `test_asaas_sim.py::test_eventos_da_simulacao_exigem_a_chave` |
| ARES-QA-004 (risco S7; parte do S8) | Informativa | Site e API sem CSP, anti-clickjacking, nosniff, Referrer-Policy e HSTS (o ZAP confirmou nos dois). | API: middleware `CabecalhosDeSeguranca` com nosniff, `X-Frame-Options: DENY`, Referrer-Policy, CSP que proíbe tudo (a API só devolve JSON) e HSTS com `COOKIE_SECURE`. Site: `src/scripts/cabecalhos.ts` no middleware, com CSP que barra moldura, `base`, plugins e envio de formulário para fora. **Pendente:** (1) as páginas estáticas do site não passam pelo middleware, então o proxy de produção precisa mandar os mesmos cabeçalhos; (2) uma CSP que restrinja scripts e estilos; (3) conferência de `Origin` nas rotas que mudam estado (S8). | `test_limites.py::test_cabecalhos_de_seguranca_em_toda_resposta`, `scripts/testes/cabecalhos.test.ts`; conferido com `curl` no build (`/conta` e `/entrar` com os cabeçalhos, `/` estática sem eles) |
| ARES-DEP-001 e ARES-DEP-002 (risco S16) | Informativa | fastapi 0.115.6 trazia a starlette 0.41.3, com 8 CVEs (nenhum alcançável pelo código, mas vulnerável); o pytest 8.3.4 (1 CVE) estava no `requirements.txt` de produção. | fastapi 0.162.5 e starlette 1.10.0, agora fixada explicitamente; pytest 9.2.0 em `requirements-dev.txt`, separado do de produção. Versões com pelo menos duas semanas de publicação. | `pip-audit` do ambiente: 9 alertas antes, "No known vulnerabilities found" depois; os 128 testes passam nas versões novas |
| ARES-SEC-009 (parte) | Precisava validar | O formulário de contato aceita qualquer e-mail e mandava a ele uma confirmação com o nome e a empresa digitados (texto de um estranho assinado pela Órbita); o limite era só por IP, que muda fácil. | A confirmação não repete nada do que foi digitado; limite de 5 mensagens por hora também por endereço de destino (mesmo `Limitador` da SEC-016). **Pendente:** IP real atrás do proxy e CAPTCHA, que dependem da produção. | `test_contato.py::test_confirmacao_nao_repete_o_texto_de_quem_escreveu`, `test_limite_por_destino_mesmo_mudando_de_ip` |
| Risco S8 (parte da ARES-QA-004) | Média (no doc. do projeto) | CSRF por subdomínio: `SameSite=Lax` e o CORS fechado barram o ataque comum, mas um subdomínio comprometido do mesmo site ainda conseguiria mandar um POST com o cookie. | Middleware `ConfereOrigem`: pedido que muda estado (POST, PUT, PATCH, DELETE) com `Origin` diferente do `SITE_URL` recebe 403 `origem_recusada`; sem `Origin` (webhook, servidor MCP) segue como antes; o preflight do CORS continua funcionando. | `test_limites.py::test_pedido_de_outra_origem_que_muda_estado_e_recusado` |
| Risco S12 e ficha F-17 (passo 5 da preparação, 30/11/2026) | Baixa | Sessões e desafios vencidos ficavam no banco para sempre; a nova fila de e-mail guardaria mensagens com dados pessoais. | `python -m app.rotinas` (trava no banco, cada rotina idempotente): limpeza diária de sessões, desafios, contagens de online e e-mails antigos. Na fila, o código do 2FA nunca é gravado e o corpo some quando o e-mail sai ou é desistido. | `test_rotinas.py` (6 testes) |
| Ficha F-18 (passo 7 da preparação, 30/11/2026) | Média | Na API da equipe, um pedido ao admin com o token de uma sessão do suporte apagava essa sessão (achado no teste ao vivo, antes do commit). | A sessão de outra área só é recusada; apagar só quando venceu ou a pessoa foi removida. | `test_equipe_sessao.py::test_sessao_vale_so_na_propria_area` |

**Revisão ARES, segunda rodada (30/11/2026, PLAN-002).** Achados dos REVIEW-006 e 007 (27/11/2026). Cada correção teve o teste escrito antes, visto falhando, e depois passando; a suíte da API foi de 179 para 444 testes (265 novos; os 179 do baseline continuam todos presentes), todos passando (evidência `audit/evidence/pytest/20261130-172917-plan002-t11`). Nada foi commitado ainda. **O revisor final rejeitou esta rodada (`audit/reports/FINAL-REVIEW-0.md`); o que ficou aberto está na seção 5.2.**

| ID | Gravidade | O que estava errado | Correção | Teste |
|---|---|---|---|---|
| ARES-SEC-022 | Baixa | O limite conferia e só depois registrava, sem trava: pedidos paralelos passavam todos (25 senhas erradas conferidas para um teto de 10). | `Limitador.tentar` confere e registra num passo só, sob trava; login, envio de código e contato usam essa operação. | `test_limitador_atomico.py::test_rajada_paralela_de_senhas_erradas_nao_passa_do_teto`, `test_rajada_paralela_de_codigos_errados_respeita_as_5_tentativas_do_desafio` |
| ARES-SEC-009 (resto) | Baixa | O "e-mail" aceito podia virar dois destinatários no envio (vírgula, `<>`, aspas, encoded-word) e o limite por destino não via `+etiqueta`. | `email_valido` (ASCII simples, regex linear, 422 no contato, no cadastro e na troca de e-mail); `correio.enviar` manda a um destinatário com o envelope fixo (`to_addrs`), também para a fila; `normalizar_destino` como chave do limite (só a chave: o e-mail enviado é o digitado). IDN em Unicode precisa vir em punycode. | `test_destino_email.py`, `test_limites.py::test_regex_recusa_lista_de_destinatarios_e_encoded_word` |
| ARES-SEC-019 | Baixa | Cadastro, reenvio e troca de e-mail mandavam código sem limite por destino e por IP (inundação da caixa de um terceiro); `desafios` vencidos ficavam até a rotina diária. | 3 envios por destino e IP e 20 por IP em 15 minutos, mais teto de 10 por hora por destino (429 `muitos_envios`), somando as três rotas; `novo_desafio` apaga os desafios vencidos. | `test_envio_de_codigo.py` |
| ARES-SEC-028 (30/11/2026: só o envio; **corrigida no código** em 01/12/2026, ver a rodada do PLAN-005 abaixo) | Baixa | Restrição de desenho do SEC-019: pedidos de terceiros não podem trancar a vítima fora do cadastro. | **Envio do código (30/11/2026):** o teto por destino só recusa o IP que já pediu aquele destino (a vítima de IP novo recebe o código); chaves do cadastro separadas das do login. **Teto `codigo:{email}` (01/12/2026, via ARES-SEC-032):** corrigido pela tarefa C1 do PLAN-005, que tem o teste da vítima confirmando o cadastro. | `test_envio_de_codigo.py::test_terceiros_nao_impedem_o_cadastro_da_vitima` (a vítima recebe o código) e `test_teto_codigo_plan005.py::test_vitima_confirma_o_cadastro_mesmo_depois_que_o_atacante_satura_o_teto` (a vítima confirma o cadastro) |
| ARES-SEC-020 | Baixa | Dez senhas erradas de qualquer pessoa trancavam o login do dono por 15 minutos. | Chave (e-mail, IP) com 10 falhas; teto de 50 por e-mail só para IP que já falhou (IP novo continua avaliado; o 2FA continua obrigatório). | `test_bloqueio_login.py` |
| ARES-SEC-007 (cadastro) | Baixa | O cadastro responde 409 a e-mail que já tem conta. | Mantido por decisão do dono (30/11/2026); passa pelo limite de envio por IP antes de conferir se o e-mail existe. **Risco aceito pelo dono em 01/12/2026 (17:11:19Z), motivo "entendo o risco e assumo a consequência" (5.3).** | `test_envio_de_codigo.py::test_cadastro_tem_limite_por_destino_e_ip` |
| ARES-SEC-021 (histórico) e ARES-QA-022 | Baixa e informativa | Assinar de novo apagava a assinatura anterior (`INSERT OR REPLACE`) e o reembolso feito no painel do Asaas (`PAYMENT_REFUNDED`) não entrava no histórico. | Migração 7: a linha antiga vai para `assinaturas_anteriores`; `pedidos_reembolso` guarda `subscription_id` e `origem`; o reembolso externo vira pedido `externo` (sem duplicar). A política do segundo pedido veio em 01/12/2026 (rodada do PLAN-005, abaixo); o dono aceitou o risco restante em 01/12/2026 (17:13:12Z), com a condição de documentá-lo até existir a tela de admin (5.3). | `test_reembolso_historico.py`, `test_migracoes.py::test_migracao_7_preserva_dados` |
| ARES-QA-013 e ARES-QA-020 | Informativa | O webhook do Asaas respondia 500 a token não ASCII, a corpo que não é objeto JSON e a `payment`/`subscription` de tipo errado. | Token comparado em bytes (401); formato conferido antes de gravar o id do evento: 400 `evento_invalido`. | `test_webhook_robustez.py` |
| ARES-SEC-030 (código) | Informativa | Os limites por IP dependem de qual IP a API enxerga. | `ip_do_cliente`, um lugar só, com a regra documentada; a API não lê `X-Forwarded-For` por conta própria. **Pendente:** configurar o proxy de produção. | `test_destino_email.py::test_ip_do_cliente_e_unico_e_trata_ausencia` |

**Revisão ARES, terceira rodada (01/12/2026, PLAN-005).** Tarefas C1 e C2: código e testes escritos e executados; **ainda sem verificação independente** (REVIEW-011) e **nada commitado**. A suíte da API foi de 444 para **468 testes passando** (24 novos; o baseline de 179 continua presente). Cada correção teve o teste visto falhando antes e passando depois.

| ID | Gravidade | O que estava errado | Correção | Teste e evidência |
|---|---|---|---|---|
| ARES-SEC-032 (e a parte restante da SEC-028) | Baixa | O teto de códigos errados (`codigo:{email}`) era por e-mail e somava todos os desafios: um anônimo o saturava e o código certo da vítima tomava 429. | Teto por finalidade (cadastro x login) e por (e-mail, IP), 10 por janela; teto de 50 por e-mail e finalidade (`CODIGO_MAX_FALHAS_EMAIL`) só recusa o IP que já errou; criar a conta apaga os desafios de cadastro do e-mail; `reenviar` recusa (410 expirado) desafio de cadastro se o e-mail já tem conta. Pelo teste, a vítima confirma o cadastro (200) depois da saturação. **Resíduo (descrição da época; corrigido em 01/12/2026 no PLAN-006 D1, ver a quarta rodada):** o SEC-002 ficou mais frouxo contra atacante distribuído (antes 10 códigos errados por e-mail no total; agora 10 por IP e teto de 50 só contra IP que já errou; cada desafio continua com 5 tentativas e código de 6 dígitos); códigos de troca de senha e de e-mail têm teto próprio; limitadores na memória (SEC-024). | `api/tests/test_teto_codigo_plan005.py` (12 testes). Antes: `audit/evidence/pytest/20261201-012126-plan005-c1-antes` (10 de 12 falharam). Depois: `20261201-012232-plan005-c1-depois` (12 passaram). Suíte: `20261201-012318-plan005-c1-suite` (456 passando) |
| ARES-SEC-031 | Baixa | No login, no envio de código e na conferência do código, ler "sujo"/"conhecido" e reservar a tentativa ficavam em seções críticas separadas. Só reproduzia com a janela alargada (`sleep` em `Limitador.bloqueado`); sem isso, nunca foi demonstrada. | `Limitador.tentar_e_ver` lê e reserva na mesma seção crítica e é usado no login, em `pode_enviar_codigo` e em `conferir`. | Os testes de rajada de `test_teto_codigo_plan005.py` usam leitura lenta (janela alargada): com o teto cheio, uma rajada de IP novo avalia 1 senha ou envia 1 código. Mesmas execuções da linha acima |
| ARES-SEC-021 (política do segundo pedido) | Baixa | Nada impedia que a mesma conta, ou outra conta com o mesmo CPF/CNPJ, tivesse o segundo reembolso aprovado por prazo (o pentest mostrou 2 seguidos). | Migração 8 (`pedidos_reembolso.revisao_manual`). Se já existe pedido aprovado da mesma conta ou de outra conta com o mesmo CPF/CNPJ (JOIN em `assinantes`, sem cópia nova do CPF, sem pontuação; conta de origem `externo` também conta; pedido recusado não conta), o novo pedido nasce com `revisao_manual=1`, continua em análise (acesso suspenso) e `aprovar_vencidos` o ignora. A resposta da API é idêntica à do pedido comum (sem oráculo) e a equipe decide normalmente (`decidir_reembolso`). O e-mail passou a dizer, para todos os pedidos, que a equipe analisa e responde, sem prometer aprovação automática. **A política não recusa:** é decisão de negócio e jurídica (CDC, art. 49); **o dono aceitou o risco em 01/12/2026 (17:13:12Z), com a condição de documentá-lo até existir a tela de admin; a mitigação provisória e o gatilho de revisão estão em 5.3.** **Resíduos:** (1) sem a tela da equipe, o pedido em revisão fica em análise com o acesso suspenso até alguém agir; (2) conta nova com outro CPF/CNPJ não é detectada e segue aprovada por prazo (teste de limite conhecido); (3) `src/pages/conta/plano.astro` (linhas ~103 e ~461) ainda diz que o pedido sem resposta é aprovado automaticamente (inconsistente; texto do site pendente de decisão do dono, igual para todos); (4) o e-mail do primeiro pedido também deixou de prometer aprovação automática (confirmar com o jurídico); (5) corrida entre duas contas com o mesmo CPF/CNPJ antes de qualquer aprovação | `api/tests/test_reembolso_reincidencia.py` (11 testes) e `test_migracoes.py::test_migracao_8_preserva_dados` (mais um ajuste mínimo em `test_migracao_7_preserva_dados`). Antes: `20261201-012714-plan005-c2-antes` (12 de 20 falharam). Depois: `20261201-012837-plan005-c2-depois` (40 passaram). Suíte: `20261201-012850-plan005-c2-suite` (468 passando) |

**Não verificado no PLAN-005 (tarefa C3): ARES-DEP-003, DEP-004 e DEP-005.** Nenhuma foi verificada. Só o `pip-audit` executou, com `--no-deps`: 0 vulnerabilidades nos pins diretos (`audit/evidence/deps/20261201-011855-api` e `20261201-011952-orbita-fiscal`), sem olhar as dependências transitivas. O OSV-Scanner respondeu `no_manifests` nos dois alvos (o `package-lock.json` existe; a varredura começou em `C:\`). O Semgrep não gerou SARIF nem `summary.json` (`semgrep-core rule validation failed`; `audit/evidence/sast/20261201-012032-orbita-fiscal` e `20261201-012148-api`). Para cobrir é preciso o dono autorizar edições em `.claude/scripts/run-deps.py` (linhas 25 e 44) e em `.claude/scripts/run-sast.py` (linhas 72 e 78); o dono escolheu não editar scripts por ora. Isso não afirma ausência de vulnerabilidade e nenhum risco foi aceito. **(Texto do PLAN-005, mantido como histórico. A situação atual, do PLAN-007, está na quinta rodada abaixo.)**

**Riscos residuais desta rodada** (registrados no `registro.json`; nenhum é crítico ou alto):
- Os limitadores ficam na memória de cada processo (ARES-SEC-024): reiniciar zera e N processos multiplicam os tetos.
- IP real atrás do proxy (ARES-SEC-030): depende da configuração de produção.
- Quem o teto por destino ou por e-mail já "conhece" (mesmo IP dos pedidos, por exemplo na mesma rede) pode tomar 429 até a janela passar: é o limite do desenho (SEC-019, SEC-020 e SEC-028; ver QA-029).
- O código certo consome 1 das 5 tentativas do desafio, e `Limitador.desfazer`, sob concorrência extrema, afrouxa no máximo uma tentativa (SEC-022, QA-024; API nova que ainda espera o ok do dono).
- Reembolso externo numa conta já cancelada não muda o status dela; o Portal mostra o pedido de reembolso mais recente da conta (SEC-021, QA-022).
- Pedido de reembolso em revisão manual fica em análise, com o acesso suspenso, até a equipe agir; não existe ainda a tela da equipe (SEC-021; risco aceito pelo dono, com mitigação provisória e gatilho de revisão em 5.3).
- O id do evento do webhook é gravado antes do processamento: uma falha posterior queima o id (QA-013).
- **Abertos de gravidade baixa no REVIEW-008** (ver 5.2): SEC-033 e QA-002 (a SEC-004 foi corrigida em 03/12/2026, 5.1, sexta rodada). SEC-028, SEC-031 e SEC-032 foram corrigidos no código em 01/12/2026 (PLAN-005, C1) e dados como corrigidos no REVIEW-011 (verificação independente).
- ~~O SEC-002 ficou mais frouxo contra atacante distribuído desde o PLAN-005~~ **(corrigido em 01/12/2026, PLAN-006 D1: o teto voltou a ser absoluto, 10 códigos errados por finalidade e conta, para login, troca de senha e troca de e-mail; ver a quarta rodada em 5.1)**. O que sobra no cadastro é o teto por (e-mail, IP), com o limite de 50 por e-mail só contra IP que já errou (SEC-037).
- Política de reembolso repetido (o segundo pedido vai para a equipe, mas o jurídico e o texto do site seguem pendentes) depende do dono (seção 4.2). O aceite do 409 do cadastro (SEC-007) e o da SEC-021 já foram registrados pelo dono em 01/12/2026 (5.3).
- Dependências npm, transitivas e Semgrep sem cobertura de ferramenta (DEP-003, DEP-004, DEP-005): situação do PLAN-007 na quinta rodada (5.1); as varreduras oficiais estão registradas na sexta rodada (5.1).

**Revisão ARES, quarta e quinta rodadas (01/12/2026, PLAN-006 e PLAN-007).** Fontes: `audit/findings/REVIEW-012.json` e `.md` (ciclo 4), `audit/findings/AUDIT-4-verifier.json` (ciclo 4) e `audit/findings/AUDIT-5-verifier.json` (verificador T2v do ciclo 5, só leitura, sem executar teste). Nada foi commitado. A suíte da API foi de 468 para 480 testes (PLAN-006, `audit/evidence/pytest/20261201-031250-plan006-final`) e para **496 testes** (PLAN-007, `audit/evidence/pytest/20261201-154412-plan007-t3-suite-completa`: 496 passaram, 0 falhas, 0 erros, 0 pulados). A suíte final do PLAN-007 (`audit/evidence/pytest/20261201-155846-plan007-final`, depois da última edição de `auth.py` e de `test_desafios_plan007.py`) deu 496 testes passando.

| ID | Gravidade | O que estava errado | Correção | Teste e evidência |
|---|---|---|---|---|
| ARES-SEC-002 (regressão do ciclo 3, corrigida no ciclo 4) | Média | A correção da SEC-032 (PLAN-005) deixou o teto de códigos errados do 2FA de login, troca de senha e troca de e-mail por (e-mail, IP), com teto de 50 só contra IP que já errou: medido pelo contador do banco, 10 IPs avaliavam 50 chutes, 60 IPs, 100 e 200 IPs, 240 (antes: 10 por e-mail no total). Exigia a senha da vítima e muitos IPs. | **Teto absoluto restaurado em 01/12/2026 (PLAN-006, D1):** 10 códigos errados por finalidade e conta para login, troca de senha e troca de e-mail (`CODIGO_TETO_ABSOLUTO`, `reservar_chute` e `liberar_chute`, chave sem IP); o cadastro segue por (e-mail, IP), então a vítima do cadastro continua podendo confirmar (SEC-028 e SEC-032 seguem fechados). | `test_teto_codigo_plan005.py::test_codigos_de_login_tem_teto_absoluto_mesmo_com_ips_novos` e `::test_codigos_de_troca_de_senha_e_de_email_tem_teto_absoluto_mesmo_com_ips_novos`. Antes: `audit/evidence/pytest/20261201-024746-plan006-d1-antes` (6 de 19 falharam; 60 IPs = 60 chutes avaliados). Depois: `20261201-024856-plan006-d1-depois` (54 passaram). Segundo verificador: `audit/findings/AUDIT-4-verifier.json` refutou qualquer caminho acima de 10 chutes por e-mail. No ciclo 5 o `AUDIT-5-verifier.json` conferiu na fonte que a SEC-002 não regrediu com a chave por conta da SEC-040 |
| ARES-SEC-038 | Baixa | Duas contas com o mesmo CPF/CNPJ e pedidos de reembolso em análise ao mesmo tempo eram aprovadas por prazo (`aprovar_vencidos` aprovou 2 de 2): a regra de reincidência só contava pedidos já aprovados e rodava uma vez. | `decidir_reembolso(por_prazo=True)` refaz a conferência de reincidência sob a reserva da conta e antes de qualquer estorno; se houver reincidência, o pedido vira `revisao_manual=1` e nada é estornado. Resposta e e-mail continuam iguais (sem oráculo). | `test_reembolso_sobreposto.py::test_dois_pedidos_do_mesmo_cpf_sobrepostos_aprovam_so_um`. Antes: `audit/evidence/pytest/20261201-024642-plan006-d2-antes` (4 de 5 falharam; `{'aprovados': 2}`). Depois: `20261201-024750-plan006-d2-depois` (36 passaram). Resíduos: SEC-042 (execuções simultâneas) e a troca de CPF (SEC-039, do REVIEW-012, ainda sem ficha neste registro) |
| ARES-SEC-041 | Baixa | Confirmar a troca de senha não apagava os desafios de login pendentes, e `/auth/codigo/reenviar` renovava um desafio de login sem pedir a senha e sem conferir a validade: quem teve a senha uma vez mantinha 10 chutes de 2FA por janela e o login do dono ficava em 429. | Confirmar a troca de senha e a de e-mail apaga os desafios de login do e-mail (`auth.py`); `reenviar` responde 410 `expirado` para desafio vencido, antes do limite de envio. O teto SEC-002 não é zerado (só se apagam desafios). Corrigida no ciclo 5 (PLAN-007, T2). | `api/tests/test_desafios_plan007.py` (9 testes): `test_trocar_a_senha_derruba_desafios_de_login_pendentes`, `test_trocar_o_email_derruba_desafios_de_login_pendentes`, `test_reenviar_recusa_desafio_vencido`, `test_o_teto_de_codigos_de_login_continua_cheio_depois_da_troca_de_senha`. Antes: `audit/evidence/pytest/20261201-145725-plan007-t2-antes` (9 testes, 5 falhas, as de SEC-040 e SEC-041). Depois: `20261201-145753-plan007-t2-sec041-depois` (6 passaram). Verificador T2v: caminho sequencial fechado na fonte (`AUDIT-5-verifier.json`); resíduo de corrida em ARES-SEC-044 |
| ARES-SEC-040 | Baixa | O teto de códigos errados da troca de e-mail era chaveado pelo **endereço de destino**: uma conta qualquer travava por 15 minutos a troca de **outra** conta para o mesmo endereço (429, renovável). | Para a finalidade `email` o teto passa a ser por conta (`codigo-email:email:{usuario_id}`), continuando absoluto por conta. Corrigida no ciclo 5 (PLAN-007, T2). | `test_desafios_plan007.py::test_erros_de_troca_de_email_de_uma_conta_nao_travam_a_troca_de_outra_conta_para_o_mesmo_destino` e `::test_teto_de_troca_de_email_vale_por_conta_mesmo_trocando_o_destino`. Antes: `20261201-145725-plan007-t2-antes`. Depois: `audit/evidence/pytest/20261201-145816-plan007-t2-sec040-depois` (9 passaram). Suíte parcial de autenticação: `20261201-145825-plan007-t2-auth-suite` (281 passaram). Verificador T2v: caminho fechado na fonte; resíduo de desenho em ARES-SEC-043 |
| ARES-DEP-003 | Informativa | Não havia lockfile da API: só os 6 pins diretos; as dependências transitivas eram resolvidas a cada instalação. | `api/requirements-lock.txt` (25 pacotes `==`, de produção, extras incluídos; sem `pip`, `setuptools`, `wheel`). Gerado em 01/12/2026 só pela leitura dos metadados instalados (nenhum pip, nenhuma rede, nenhum código de build). Cabeçalho: retrato de Windows (CPython 3.11.0), **sem hashes** (o ambiente instalado não guarda o hash do wheel; gerar com hash exige dependência nova ou download, que precisa do ok do dono), `uvloop` (Linux) **não fixado** e `colorama` só no Windows. **A produção é Windows, segundo o dono; se isso mudar, o lockfile deve ser regenerado no ambiente de produção.** Uso: `pip install -r requirements.txt -c requirements-lock.txt`. | `api/tests/test_cadeia_de_suprimentos.py` (7 testes, entre eles `test_lockfile_bate_com_as_versoes_instaladas`, que acusa drift, e `test_api_em_execucao_nao_carrega_pip_nem_setuptools`). Antes: `audit/evidence/pytest/20261201-144015-plan007-t1-antes` (6 de 7 falharam). Depois: `20261201-145410-plan007-t1-depois` (7 passaram). Gerador, grafo e hash: `audit/evidence/deps-lock/20261201-175228-plan007-t1/` (SHA-256 do arquivo igual ao gerado). O pip-audit oficial do lockfile (REVIEW-013): 0 vulnerabilidades, `audit/evidence/deps/20261201-155848-orbita-fiscal` |

**Ambiente de desenvolvimento (`api/.venv`).** O PLAN-007 registra que o `pip 22.3` e o `setuptools 65.5.0` do ambiente tinham 23 vulnerabilidades, segundo o `pip-audit` **não oficial** do ciclo 4 (`audit/evidence/deps/20261201-030620-plan006-d3-deps-PATCHCOPY`, cópia do script com patch). No ciclo 5 (T3) foram atualizados para **pip 26.3 e setuptools 84.2.1** (só wheels, versões com mais de 14 dias de publicação); `pip check`: "No broken requirements found". Evidência: `audit/evidence/deps-env/20261201-184309-plan007-t3` (`antes.txt`, `depois.txt`, `instalacao.log`, `versoes-candidatas.json`). Isso atinge só o ambiente de desenvolvimento e de testes; a produção deve ser instalada a partir do lockfile em um ambiente novo. **Confirmação pela varredura oficial do ambiente (`pip-audit` do ambiente instalado, REVIEW-013): 0 vulnerabilidades, `audit/evidence/deps/20261201-155848-orbita-fiscal`.**

**Ferramentas e cobertura (DEP-004 e DEP-005), situação em 01/12/2026.** O dono decidiu resolver as duas (não aceitar). O patch dos scripts do ARES (`run-sast.py` e `run-deps.py`, com os testes `tests/test_scan_scripts.py`) está preservado em `audit/evidence/patches/plan007-d3/` (`SHA256SUMS.txt`). Uma execução **não oficial**, com cópia do script com patch, deu 0 vulnerabilidades no `package-lock.json` (OSV, `audit/evidence/deps/20261201-030620-plan006-d3-deps-PATCHCOPY`). Isso não substitui a varredura oficial. **Resultado oficial (REVIEW-013):** Semgrep em texto degradado, CodeQL, OSV e pip-audit estão na sexta rodada (5.1, "Varreduras oficiais do ciclo 5"). Os arquivos `.astro` do site não são lidos pelo Semgrep (sem parser); a leitura manual deles foi a T6d (`t6d_astro_review` em `audit/findings/AUDIT-5-triage.json`).

**Abertos ou a validar nesta rodada** (nenhum é crítico ou alto)
- **ARES-SEC-037** (baixa, aberta): cadastro de e-mail alheio por chute do código com muitos IPs (0,024% com 200 IPs). Não corrigida; a proposta do REVIEW-012 está na seção 4.
- **ARES-SEC-042** (needs_validation, teórica, **sem severidade**): duas execuções simultâneas da rotina de aprovação por prazo (ou a equipe decidindo ao mesmo tempo) podem aprovar dois pedidos do mesmo CPF/CNPJ, porque a reserva é por conta e o pedido só vira aprovado depois do estorno. Falta o fato: quanto dura uma rodada em produção.
- **ARES-SEC-043** (needs_validation, **sem severidade**, `AUDIT-5-verifier.json`): com a chave por conta da SEC-040, o orçamento de chutes contra a prova de posse de **um** endereço de destino deixou de ser global (10 por janela) e passou a crescer com o número de contas e de IPs do atacante (limitado pelos limites de envio por IP). Depende de quantos IPs distintos o servidor enxerga em produção (proxy, SEC-030). Troca de desenho do teto; a SEC-040 continua fechada. Opção do verificador: acrescentar um teto por destino que só recuse conta que já errou, ou aceitar o risco formalmente. **Decisão do dono, ainda não pedida.**
- **ARES-SEC-044** (needs_validation, **sem severidade**, `AUDIT-5-verifier.json`): corrida entre um login ou reenvio em voo e a confirmação da troca de senha: o desafio de login pode ser gravado depois do `DELETE` e, como `reenviar` não confere a versão da senha, renovado. Caminho claro na fonte, **não executado** e sem segundo verificador. Exige que o atacante tenha a senha antiga e mande logins em rajada durante a troca; o efeito seria o da SEC-041 (baixa). Prova proposta: bloquear a conferência da senha com um evento e confirmar a troca em outra thread.

**Sexta rodada (03/12/2026, PLAN-009 bloco S, que incorpora o PLAN-008): ARES-SEC-035 e ARES-SEC-004.** Fontes: `audit/plans/PLAN-009.md` e `audit/plans/PLAN-008.md` (detalhe técnico), `audit/findings/REVIEW-013.json`, `audit/reports/FINAL-REVIEW-5.md`. Commit do código: `8355b5d`. **Estado: correção aplicada, testada e verificada no REVIEW-014 (pentest V1 em 3 rodadas e verificadores A e B, três concordâncias; atualizado na sétima rodada).** As fichas estão como `corrigida` no registro, "corrigida e verificada", com as condições: SEC-035 só com a produção por `npm start` (e a pasta `servidor/`), SEC-004 só depois de `npm run build`.

- **SEC-035, causa.** `node_modules/@astrojs/node/dist/serve-static.js:88-95` (`dist/server/entry.mjs:6023-6029`) monta o `Location` do 301 de barra final com o caminho **cru** da requisição e responde antes de qualquer middleware do Astro (por isso `src/middleware.ts` não ajuda). No Windows, `\` e `%5c` viram separador de pasta e `//evil.example/..%5c_astro/` resolve para `dist/client/_astro`.
- **SEC-035, vermelho (S1).** Contra `dist/server/entry.mjs` cru, 13 dos 26 testes de integração falham (`audit/evidence/api-tests/plan009-sec035/20261203-175800-s1-integracao-antes`): os quatro candidatos com `//` dão 301 com `Location` iniciado por `//` (reproduz `audit/evidence/api-tests/plan007-sec035/RESULTS.md`). **Observado também** (sem severidade atribuída aqui): a forma absoluta `GET http://evil.example/../../_astro/` dá `Location: http://evil.example/../../_astro` (antes só hipótese, CAND-P8-01); `/\evil.example/` cru deu 404 neste build. Teste unitário antes da guarda: `audit/evidence/api-tests/plan009-sec035/20261203-175800-s1-unit-antes` (falha trivial, o módulo não existia). `SHA-256` de `dist/server/entry.mjs` nas três rodadas: `22f9375cad915e71b9e2b778a666486eb42221d6cd7e017759e92155bd98175e`.
- **SEC-035, correção (S2).** `servidor/guarda.mjs` (`alvoRecusado` e `protegerServidor`: 400 `Bad request.` sem `Location` para caminho que começa com `//`, contém `\` ou `%5c`, ou não começa com `/`; a query não é inspecionada; sem log do request-target; falha fechada se o servidor não tiver exatamente um ouvinte de `request`) e `servidor/iniciar.mjs` (usa o próprio `startServer()` do adaptador, com `HOST`, `PORT`, `SERVER_CERT_PATH`, `SERVER_KEY_PATH` e `ASTRO_NODE_LOGGING`; sai com código 1 se o build faltar ou o adaptador mudar). `package.json`: `start` e `test:servidor`. Nenhuma dependência nova; `node_modules/`, `dist/`, `astro.config.mjs` e `package-lock.json` não mudaram.
- **SEC-035, verde (S3).** Unitário 7/7 (`audit/evidence/api-tests/plan009-sec035/20261203-180010-s3-unit-depois`); integração pelo invólucro 26/26 (`audit/evidence/api-tests/plan009-sec035/20261203-180011-s3-integracao-depois`); site completo 90/90 em 10 arquivos (`audit/evidence/api-tests/plan009-sec035/20261203-180013-s3-site-completo`). **Contra o comando antigo continua vermelho** (`audit/evidence/api-tests/plan009-sec035/20261203-180012-s3-entry-cru-continua-vermelho`: os mesmos 13 testes falham, nomes iguais ao S1): a proteção depende do comando de start.
- **SEC-004, causa e correção (S2b).** `new URL('/.//evil.example', base)` fica na mesma origem com pathname `//evil.example`; a conferência só olhava a entrada. `caminhoSeguro` passa a conferir a **saída** e devolve o padrão se ela começar com `//` ou `/\`. Vermelho `audit/evidence/api-tests/plan009-sec004/20261203-180200-s2b-antes` (6 testes, 5 passam, 1 falha: `/.//evil.example` devolvia `//evil.example`; `src/scripts/caminho-seguro.ts` ainda com SHA-256 `d7af6874…`); verde `audit/evidence/api-tests/plan009-sec004/20261203-180210-s2b-depois` (6/6; SHA-256 novo `d3fe378f…`). Os três usos (`src/scripts/rotas-plano.ts`, usado por `src/middleware.ts`, e `src/pages/entrar.astro`) chamam a mesma função, sem cópia.
- **Desvios registrados.** (1) `src/middleware.ts` e `src/pages/entrar.astro` já tinham mudado no commit `22e6b3d` (partes F/A do PLAN-009), antes do S3: o critério "intactos até o S3" não pôde ser cumprido; `caminho-seguro.ts` não mudava desde `c9d5be0`, então o vermelho da SEC-004 foi reproduzível. (2) O plano esperava 9 testes no `test:site`; o baseline real do S0 foi **80 testes em 9 arquivos**. (3) O `dist/` **não foi reconstruído** (o plano só o reconstrói na tarefa TV): o `dist/` atual tem a SEC-004 antiga. (4) Os nomes das pastas de evidência `s2b-antes` e `s2b-depois` (18:02) são posteriores ao horário real; o horário real de cada execução está em `ambiente.txt` (`data_utc`: 17:59:26Z e 17:59:36Z, antes do `s3-site-completo`, 18:00:25Z).
- **O que só o dono faz.** (a) Trocar o comando de start da produção (serviço, pm2, NSSM, `web.config`) para `npm start` / `node servidor/iniciar.mjs` e levar a pasta `servidor/` junto com o `dist/`; enquanto isso a SEC-035 continua explorável lá (P1). (b) Rodar `npm run build` antes de publicar, para a SEC-004 chegar ao `dist/`. (c) Conferir o upstream do `@astrojs/node` e reportar ao Astro (P5). (d) Decidir o proxy de produção, que deve recusar também `//`, `\` e `%5c` no caminho (P7, SEC-030). O sistema operacional de produção (Windows) é declaração do dono, não está registrado no repositório.

**Varreduras oficiais do ciclo 5 (PLAN-007, registradas pelo REVIEW-013).** Semgrep em texto degradado (DEP-005: `semgrep-core` 1.186.0 falha no Windows por `socketpair`): 147 arquivos, 354 regras, **0 achados** (`audit/evidence/sast/20261201-160019-plan007-sast`, `logs/semgrep-text.log`). CodeQL Python e JavaScript `ok`, 10 resultados triados em `audit/findings/AUDIT-5-triage.json` (os de `dist/server/entry.mjs:6028` e `:6039` são o mesmo redirect da SEC-035). OSV-Scanner sobre o `package-lock.json`: 333 pacotes, 0 vulnerabilidades; pip-audit dos três `requirements*` e do ambiente instalado: 0 (`audit/evidence/deps/20261201-155848-orbita-fiscal`). Leitura manual dos 57 arquivos `.astro` (T6d): `t6d_astro_review` no mesmo `AUDIT-5-triage.json`. DEP-003 e DEP-004 corrigidas; DEP-005 persiste; DEP-007 (Semgrep sem parser para `.astro` e sem cobertura de `dist/`) é lacuna nova.

**Sétima rodada (PLAN-009-REMEDIATION, 03/12/2026, ciclo 1): ARES-SEC-045, ARES-QA-040, ARES-QA-041, ARES-QA-034, ARES-QA-036 e a mudança de contrato da Nossa história (QA-035, QA-037, OBS-001).** Fontes: `audit/plans/PLAN-009-REMEDIATION.md` (tarefas R1 a R5), `audit/findings/REVIEW-014.json` e `audit/reports/FINAL-REVIEW-6.md`. Commits do código: SEC-045 e QA-040 em `1e997e5`; QA-041 em `ad0d234`; QA-034 em `ab0e1a2`; R5 (Nossa história) em `ef92ac0`; DOC (R6): `de7fb1d`. **Estado: correção aplicada e testada; verificação independente (REVIEW-015) pendente.** A ficha está como `corrigida` no registro e **não está `fixed`**: isso só vem do REVIEW-015, com três concordâncias.

- **SEC-045, causa.** `demo.ativar` (`demo.py:101`) conferia "já pagou" (DN-12) só por `usuario_id`. `contas.excluir` apaga o usuário e a conta recriada ganha outro `usuario_id`; a única ligação que sobrevive à exclusão é a marca HMAC do e-mail, que só era gravada quando o Demo era ativado. Quem pagou e nunca usou o Demo não tinha marca, então cancelar, excluir a conta e recadastrar o mesmo e-mail devolvia o Demo (201). Confirmado por execução em 3 de 3 rodadas (`audit/evidence/api-tests/plan009-v1/RESULTS.md`, seção 4) e por 2 verificadores; gravidade baixa (7 dias, 1 aparelho, sem dado de terceiros).
- **SEC-045, correção (R1).** `demo.ja_pagou` concentra a consulta (usada por `ativar`, na mesma ordem das checagens); `demo.marcar_email` grava a marca HMAC do e-mail normalizado em `demo_marcas` (upsert, a guarda só aumenta, 24 meses; sem chave antiabuso forte não grava e não falha; sem e-mail nem marca em log). A marca é gravada na primeira cobrança paga (`assinaturas.mudar_status`, com o e-mail atual da conta, o que cobre "pagou com A, trocou para B, excluiu, recriou com A") e na exclusão de conta que já pagou (`contas.excluir`, antes de apagar o usuário). Quem nunca pagou não ganha marca. A conta recriada cai no `INSERT` da marca e recebe o mesmo 409 `demo_indisponivel` das outras recusas. Sem migração, sem rota nova.
- **SEC-045, teste e evidência.** `api/tests/test_demo.py`, seção 11: `test_ex_assinante_exclui_e_recria_conta_409` e variações (maiúsculas e `+etiqueta`, troca de e-mail antes de excluir, conta que nunca pagou sem marca, chave antiabuso fraca sem falha, guarda estendida da marca existente). Vermelho: `audit/evidence/pytest/20261203-160822-plan009-rem1-r1-antes` (6 falhas). Verde: `audit/evidence/pytest/20261203-160917-plan009-rem1-r1-depois` (62 de 62; com o R4, `test_demo.py` chega a 67 de 67, `audit/evidence/pytest/20261203-161404-plan009-rem1-r4-depois`). Regressão: `audit/evidence/pytest/20261203-160934-plan009-rem1-r1-regressao` (351 de 351).
- **Resíduo.** Contas excluídas antes desta correção não têm marca de Demo, mas a tabela `assinantes` guarda o e-mail da compra mesmo depois da exclusão da conta; a marca de ex-pagante **pode ser gravada depois** (backfill não feito, só registrado como possibilidade; ARES-QA-044). Risco operacional: trocar a `ANTIABUSO_CHAVE` invalida **todas** as marcas HMAC já gravadas (Demo e ex-pagante), então não trocar a chave sem um plano de remarcação.
- **QA-040 (informativa), causa e correção (R4).** `rotinas.limpeza` apagava as marcas vencidas (`demo.limpar_marcas`) mas nunca a tabela `demos`: a linha de uma conta excluída ficava para sempre, sem prazo de guarda (LGPD, art. 15 e 16). `demo.limpar_demos` apaga as linhas de **conta excluída**, já encerradas, 24 meses depois do encerramento (mesma guarda das marcas); **nunca** apaga Demo aberto nem Demo de conta que ainda existe (decisão D-R7 do dono). A rotina devolve a contagem na chave `demos`, ao lado de `demo_marcas`. Idempotente.
- **QA-040, teste e evidência.** `api/tests/test_demo.py`, seção 12: `test_limpeza_apaga_demo_de_conta_excluida_ha_mais_de_24_meses`, `test_limpeza_mantem_demo_de_conta_excluida_recente`, `test_limpeza_mantem_demo_de_conta_existente`, `test_limpeza_nao_apaga_demo_aberto` e `test_a_rotina_de_limpeza_chama_limpar_demos`. Vermelho: `audit/evidence/pytest/20261203-161345-plan009-rem1-r4-antes` (5 falhas). Verde: `audit/evidence/pytest/20261203-161404-plan009-rem1-r4-depois` (67 de 67). Regressão: `audit/evidence/pytest/20261203-161412-plan009-rem1-r4-regressao` (355 de 355). Verificação independente no REVIEW-015.
- **QA-041 (informativa), causa e correção (R3).** O log da API gravava o endereço de e-mail do cliente (dado pessoal, CWE-532) em falha de envio, destino recusado, aviso de troca de e-mail, código de verificação sem SMTP e pedido de troca de senha; em falha de SMTP, `log.exception` gravava também o traceback, e o texto de `SMTPRecipientsRefused` leva o endereço. Agora o endereço saiu dos logs, **inclusive do traceback**: `correio.enviar` registra só o tipo do erro, sem `exc_info`, e o log passa a mostrar o id da fila (`servicos/emails.py`, `_logar_falha`: id, tipo do e-mail e tentativa). Trechos: `correio.py:69,91,117,120,137`, `servicos/emails.py` e `auth.py:691`. Varredura: nenhum outro log da API grava endereço. O código de verificação continua no log só em desenvolvimento (`SMTP_HOST` vazio, que a configuração de produção recusa), agora sem o endereço.
- **QA-041, teste e evidência.** `api/tests/test_log_sem_email.py` (7 casos): falha de SMTP, destino recusado (parametrizado), aviso de troca de e-mail, código sem SMTP, fila com id e pedido de troca de senha, todos sem o endereço no `caplog` e sem `exc_info`. Vermelho: `audit/evidence/pytest/20261203-161216-plan009-rem1-r3-antes` (7 de 7 falham). Verde: `audit/evidence/pytest/20261203-161245-plan009-rem1-r3-depois` (7 de 7). Regressão: `audit/evidence/pytest/20261203-161249-plan009-rem1-r3-regressao` (164 de 164). Verificação independente no REVIEW-015.
- **QA-034 (informativa), causa e correção (R2).** A guarda do servidor (`servidor/guarda.mjs`, `alvoRecusado`) tinha as regras R1 a R4 e nenhuma para os bytes `[\x00-\x20\x7f]` (CWE-20); hoje quem recusa TAB, VT e FF é só o parser HTTP do Node v26, que é versão do ambiente. A regra **R5** (`guarda.mjs:36`) recusa com o mesmo 400 sem `Location` os bytes NUL, TAB, LF, VT, FF, CR, espaço e DEL no caminho (expressão linear, sem log do alvo). Só o caminho é inspecionado: `%09` e `%20` codificados, a query, o fragmento e `OPTIONS *` continuam aceitos.
- **QA-034, teste e evidência.** `scripts/testes/guarda-servidor.test.ts:57-89`: `R5: recusa NUL, TAB, LF, VT, FF, CR, espaço e DEL no caminho` e `R5: caminho válido continua aceito; bytes codificados e a query não são inspecionados; OPTIONS * aceito`. Vermelho: `audit/evidence/api-tests/plan009-rem1/20261203-160733-r2-antes` (8 de 9, 1 falha: NUL). Verde: `audit/evidence/api-tests/plan009-rem1/20261203-160745-r2-depois` (9 de 9). Site completo: `audit/evidence/api-tests/plan009-rem1/20261203-160747-r2-site-completo` (`npm run test:site`, 92 de 92 naquele momento). Limite: não há teste contra o servidor real (o parser do Node recusa antes), o teste é da função. Verificação independente no REVIEW-015.
- **Mudança de contrato da Nossa história (R5, decisão do dono de 03/12/2026).** A página `/nossa-historia`, o resumo da equipe na landing, o item "Equipe" e o link do rodapé **vão ao ar em produção, sem a trava de 404**. A decisão do dono **substitui DN-17, DN-18 e o critério 15 do PLAN-009** (que previam 404 em produção até o parecer do advogado e a revisão do dono). Os testes que exigiam 404 e a ausência da página foram **invertidos com justificativa registrada no commit, não enfraquecidos** (a página dá 200, sem `Location`, sem "a preencher", sem "Rascunho", sem frase pessoal; `noindex` e a faixa de rascunho só no `astro dev`), e o teste que apanha alegação numérica sem `fonte` (`alegacoesSemFonte`) continua sendo o que falha se algo for publicado sem base. `publicavel()` fica como função pura de "revisão completa" (indicador, sem uso em página). O que a decisão do dono deixa como **observação**, e não como trava: revisão jurídica e do dono do texto e do "até 10x" (CDC/CONAR, LGPD) e a autorização de foto e de biografia de João, Mauro e Ana (OBS-001, QA-035, QA-037). **Risco residual** (FINAL-REVIEW-6, seção 8): LGPD, por biografias e fotos de terceiros sem autorização registrada; CDC/CONAR, porque o "até 10x" é estimativa interna sem medição; a revisão do advogado passa a ser só observação. São riscos de conformidade, não de segurança, e ficam com o dono. Também mudaram em R5: as frases pessoais saíram, a Ana aparece como "Engenheira de computação" e foto real só com `foto.autorizada: true`, com teste.
- **QA-036 (informativa), causa e correção (R5b).** O "até 10x" estava fixo em `nossa-historia.astro` (`grafico: { sem: 1, com: 10 }`), fora do arquivo de dados e da checagem `alegacoesSemFonte`. Agora está em `src/data/equipe-historia.ts` (`solucao.comparativo`), com a fonte "estimativa interna do escritório, sem medição formal" visível sob o gráfico interativo (`ComparativoTarefas`, com tabela equivalente para leitor de tela); a mesma escala vale nas 4 tarefas (decisão do dono D-R3). Testes: `scripts/testes/publicacao.test.ts`, `scripts/testes/comparativo-tarefas.test.ts` e `scripts/testes-servidor/servidor-estatico.test.ts`. Evidência em `audit/evidence/api-tests/plan009-rem1/`: vermelho `20261203-161057-r5-antes` (55 testes, 14 falham); verde `20261203-161337-r5-depois` (64 de 64); cartão da equipe `20261203-161821-r5-equipe-cartao-antes` (3 de 3 falham) e `-depois` (19 de 19); `npm run test:site` final `20261203-161821-r5-test-site-final` (106 de 106). **Não testado:** navegador real (teclado, leitor de tela, movimento reduzido, tema escuro), que exige verificação manual. QA-035 e QA-037 viram `observacao` (ver acima). Verificação independente no REVIEW-015.
- **DOC (R6, ARES-QA-042): fichas dos resíduos e atualização de SEC-035 e SEC-004.** O `registro.json` passou de 99 para 120 fichas. Novas `observacao`/`futura` (ids `OBS-NNN` **provisórios**, sem id definitivo do ARES): OBS-002 (duas pessoas na mesma conta de IA, resíduo de T-01), OBS-003 (Demo com e-mails realmente diferentes, resíduo de T-05), OBS-004 (login OAuth pendente, DN-16: nenhuma rota pública emite credencial; `futura`), OBS-005 (`POST /plugin/uso` obsoleta), OBS-006 (formato de erro desigual entre módulos), OBS-007 (Demo: janela sem chave antiabuso forte e contas excluídas antes da SEC-045), OBS-008 (`demos` de conta viva sem prazo, decisão D-R7), OBS-009 (versão do Node de produção não fixada), mais **ARES-QA-038** (`futura`), **ARES-QA-039**, **ARES-QA-043** (produção só por `npm start`) e **ARES-DEP-008**, as três decididas como fichas (D-R8), e a própria **ARES-QA-042** (`corrigida`, verificação no REVIEW-015). **SEC-035 e SEC-004 passam a "corrigidas e verificadas"** (REVIEW-014: pentest V1 em 3 rodadas e verificadores A e B, 3 concordâncias), com as condições: SEC-035 só com a produção por `npm start` e a pasta `servidor/` (G3 continua vermelho de propósito contra o comando antigo); SEC-004 só depois de `npm run build`. Outros itens da lista do REVIEW-014 sem ficha, de ciclos anteriores (por exemplo QA-016 a QA-019, QA-030, QA-031, QA-033, SEC-023, SEC-039), **não foram tocados** nesta etapa.
- **Contagens da TV de remediação (03/12/2026, depois do commit `ef92ac0`).** pytest da API **910 de 910** (`audit/evidence/pytest/20261203-163126-plan009-rem1-tv-suite`); `npm run test:site` **107 de 107** (`audit/evidence/api-tests/plan009-site/20261203-163111-tv-rem1-test-site`); teste do servidor **31 de 31** contra `npm start` (`audit/evidence/api-tests/plan009-site/20261203-163045-tv-rem1-g2-servidor`); G3 contra o `entry.mjs` cru com **13 falhas de propósito** (`audit/evidence/api-tests/plan009-site/20261203-163109-tv-rem1-g3-entry-cru`); build sem `PUBLIC_DEMO_HABILITADO`, `SHA-256` do `dist/server/entry.mjs` `ad1e65c7…` (`audit/evidence/api-tests/plan009-site/20261203-163022-tv-rem1-build`). Navegador real (teclado, leitor de tela, movimento reduzido, tema escuro) e a produção real **não foram testados**.
- **Oitava rodada, nota (REVIEW-015, 03/12/2026; T-pre do PLAN-010).** O REVIEW-015 (ciclo 1 da remediação) deixou seis fichas novas, todas informativas, sem severidade acima de info: ARES-QA-044 (a OBS-007 dizia "sem dado para recuperar", mas `assinantes` guarda o e-mail da compra; trocar a `ANTIABUSO_CHAVE` invalida todas as marcas, texto corrigido), ARES-QA-045 (marca do e-mail da compra vence 24 meses depois do pagamento), ARES-QA-046 (marca fora da transação do webhook, `futura`), ARES-QA-047 (`needs_validation`, **sem severidade**: cartão confirmado sem `paymentDate`), ARES-QA-048 (`CartaoEquipe.astro` não confere `foto.autorizada`, `futura`) e ARES-QA-049 (alegações comparativas sem fonte, junto da OBS-001). As 13 fichas do PLAN-009 ganharam o commit `de7fb1d`. O `registro.json` passa de 120 para 126 fichas. Painel republicado pelo orquestrador, com ok do dono.
- **Login da equipe, serviço de identidade (03/12/2026, PLAN-010 F1-T4; revisão independente).** `api/app/servicos/identidade_equipe.py`, `senhas_vazadas.py` e `api/app/dados/senhas-comuns.txt` (1197 senhas do SecLists, MIT), sem rota ainda (F1-T6). Controles: senha de 12 a 128 caracteres, sem o e-mail nem o nome e fora da lista; 5 erros por conta e por área em 15 min bloqueiam 15 min, 20 por IP; e-mail inexistente também conta; mesmo 401 para todo caso errado, com scrypt, TOTP e hash do código de recuperação sempre calculados; e-mail aos Admins no bloqueio e no uso de código de recuperação; produção recusa subir sem `COOKIE_SECURE`, SMTP, `ADMIN_IPS` e `EQUIPE_CHAVE_TOTP` de 32 caracteres ou mais. Revisão (`audit/findings/AUDIT-PLAN010-F1T4-security-audit.json` e `.md`): **ARES-QA-050 (C01, média, corrigida)**: o bloqueio era `conta:<id>` para as duas áreas, então 5 erros em `suporte.` trancavam o único Admin em `admin.`; agora a chave é `conta:<id>:<area>` e a reautenticação usa a área da sessão (`test_bloqueio_de_uma_area_nao_tranca_a_outra`, `test_reautenticar_usa_a_area_da_sessao_para_tentativas_e_bloqueio`). **ARES-QA-051 (C02, baixa, corrigida)**: a checagem de transação aberta lia `in_transaction` sem `banco.trava` e dava 500 com pedidos simultâneos; agora fica sob a trava (`test_login_nao_tropeca_em_transacao_de_outra_thread_no_mesmo_banco`). **C10 (informativa, corrigida)**: `auditar_em` passou a exigir `motivo` explícito (sem padrão `None`). Observações: **ARES-QA-052 (C04, baixa)**: 403 `papel` antes da senha em `admin.`, resíduo aceito no §6 do plano, só dentro do `ADMIN_IPS`; **ARES-QA-053 (C12, needs_validation, sem severidade)**: IP efetivo depende do proxy, ligado à ARES-SEC-030; **ARES-QA-054 (C13)**: limite por IP por endereço IPv6, um /64 o contorna (ARES-SEC-034); **ARES-QA-055 (C14)**: SHA-256 sem chave nas chaves `ip:` e `email:`, retenção de 30 dias; **ARES-QA-056 (C15, `futura`)**: sem NFKC nem strip, lista de 1197 entradas. A verificação 3x de C01, C02 e C04 ainda está pendente no estágio de revisão de segurança. Commit: a preencher. pytest da API **1279 de 1279** (`audit/evidence/pytest/20261203-212017-plan010-f1-t4-fix-suite`). O `registro.json` passa de 126 para 133 fichas.

## 5.2 Revisão ARES do PLAN-002: o que ficou aberto, lacunas e desvios (REVIEW-008, 01/12/2026)

Fontes: `audit/findings/REVIEW-008.json` e `.md` (verdade da rodada) e `audit/reports/FINAL-REVIEW-0.md` (revisor final: **rejeitado**). Resultado do REVIEW-008:
nenhum achado crítico ou alto; 1 médio (QA-008, herdado, só por leitura, não reproduzido), 7 baixos e 21 informativos. O ciclo 1 do PLAN-002-REMEDIATION só corrige
esta documentação: nenhum código foi alterado, nada foi commitado.

**Abertos de gravidade baixa (código não corrigido; fora do escopo do ciclo 1 por decisão do dono em 01/12/2026)**
- **ARES-SEC-004** (reapareceu; **corrigida em 03/12/2026**, PLAN-009 bloco S, verificada no REVIEW-014, condição `npm run build`): `/x/..//evil.example` e `/.//evil.example` viravam `//evil.example` em `src/scripts/caminho-seguro.ts`; confirmado por execução (node).
- **ARES-QA-002** (reapareceu): U+2028, U+2029 e U+0085 em `empresa` dão 500 no contato (`api/app/contato.py:43`).
- **ARES-SEC-028** (era "corrigida só em parte"): **corrigida no código em 01/12/2026** (PLAN-005, C1, ver 5.1); o objetivo (trancar o cadastro da vítima) tinha o caminho pelo **ARES-SEC-032**, também corrigido. Dada como corrigida no REVIEW-011 (verificação independente).
- **ARES-SEC-032** (nova no REVIEW-008): um anônimo saturava `codigo:{email}` e trancava o código certo da vítima (e-mail ainda sem conta). Provado pela rede em `audit/evidence/api-tests/20261130-1741-plan002-pentest/s7_resumo.json`. **Corrigida no código em 01/12/2026** (PLAN-005, C1), com teste vermelho e depois verde; o SEC-002 ficou mais frouxo contra atacante distribuído (ver 5.1).
- **ARES-SEC-031** (nova no REVIEW-008): corrida (TOCTOU) entre ler "sujo"/"conhecido" e reservar a tentativa (`auth.py:489` e `:432`). **Não reproduzida sem alargar a janela** (5 rajadas = 1 passagem); com a janela alargada, 10 tentativas de senha ou 3 códigos por rajada. **Corrigida no código em 01/12/2026** (PLAN-005, C1: `Limitador.tentar_e_ver`); dada como corrigida no REVIEW-011.
- **ARES-SEC-033** (nova): terceiro esgota o limite por destino (5/h) do contato e a vítima perde o formulário por até 1 hora.

**Riscos aceitos formalmente pelo dono em 01/12/2026** (ver 5.3; as frases abaixo valiam até aquela data e foram atualizadas)
- **ARES-SEC-007 (S9):** o 409 do cadastro foi mantido (decidido em 30/11/2026) e **aceito pelo dono em 01/12/2026, 17:11:19Z**, motivo literal "entendo o risco e assumo a consequência" (`audit/state.json`, `accepted_risks`).
- **ARES-SEC-021:** o pentest mostrou 2 reembolsos aprovados seguidos na mesma conta. O histórico já é guardado e, desde 01/12/2026 (PLAN-005, C2), o segundo pedido vai para a equipe (revisão manual, sem recusa automática). A decisão jurídica (CDC, art. 49) continua pendente, com resíduos listados em 5.1 (tela da equipe, CPF/CNPJ diferente, texto do `plano.astro`, e-mail do primeiro pedido, corrida entre contas). **Aceito pelo dono em 01/12/2026, 17:13:12Z, com a condição de documentá-lo até existir a tela de admin: a documentação está em 5.3.**
- O critério 4 do §12 do PLAN-002 (SEC-007 e SEC-021 `fixed` ou aceitas) passa a ser cumprido pelos dois aceites do dono e pela documentação de 5.3; o veredito é da revisão independente, não deste documento.

**Informativos novos ou não verificados por duas pessoas** (fichas no `registro.json`)
- SEC-034 (IPv6 /64; depende do deploy). A SEC-035 (redirect do `@astrojs/node`) e a DEP-004 (npm não auditado) deixaram de ser teóricas: a SEC-035 foi confirmada por execução no ciclo 5 e corrigida em 03/12/2026 (5.1, sexta rodada); a DEP-004 foi corrigida (OSV oficial, 333 pacotes, 0 vulnerabilidades).
- QA-023 (e-mails legados fora do novo `email_valido`), QA-024 (`Limitador.desfazer`), QA-025 (token do webhook não ASCII), QA-026 (reenvio de desafio vencido),
  QA-027 (webhook com JSON muito aninhado), QA-028 (`paymentDate` extrema), QA-029 (resíduo de desenho do limite) e QA-032 (teste que passa pelo motivo errado).
- QA-023, QA-027, QA-028 e QA-032 têm um único descobridor ou não foram reexecutados; SEC-034 é teórico (SEC-035 e DEP-004 deixaram de ser teóricos, ver acima).

**Lacunas da revisão (o que não rodou ou rodou pela metade)**

*Atualização do ciclo 5 (01/12/2026): a lista abaixo é a da rodada do PLAN-002. A DEP-003 ganhou o lockfile (5.1, quinta rodada) e as varreduras oficiais do Semgrep, do OSV e do pip-audit com os scripts corrigidos estão na sexta rodada (5.1).*
- **Semgrep falhou** ("rule validation failed", 5 tentativas, a última em 01/12/2026 no PLAN-005 C3, sem SARIF e sem `summary.json`); só o CodeQL (Python e JS) rodou nas rodadas anteriores. O `run-sast.py` quebra com `FileNotFoundError` quando o Semgrep não gera SARIF (DEP-005).
- **O OSV-Scanner não cobriu o npm** (`no_manifests` nos dois alvos, inclusive em 01/12/2026, embora o `package-lock.json` exista) e o `run-deps.py` não faz `npm audit` (DEP-004).
- **O pip-audit rodou com `--no-deps`**: 0 vulnerabilidades nas dependências diretas, sem olhar as indiretas (que também não têm versão fixada, DEP-003); repetido em 01/12/2026 com o mesmo resultado.
- **A tarefa C3 do PLAN-005 não verificou DEP-003, DEP-004 nem DEP-005**: cobrir exige o dono autorizar edições em `run-deps.py` (linhas 25 e 44) e `run-sast.py` (linhas 72 e 78), e ele escolheu não editar scripts por ora.
- **O `code_review` rodou sem o `git diff`** (o agente não tem shell); o diff completo, principalmente de `api/tests/test_auth.py`, nunca foi lido por um revisor.
- **O pentest ficou incompleto:** o tempo do login (inconclusivo), o SMTP, a API da equipe, o volume do `Limitador` e o proxy/vários workers ficaram de fora; o `run-api-tests.py` não rodou.
- As provas do verificador B (SEC-031, SEC-033, QA-002, QA-023 a QA-026) estão só no scratchpad da sessão (`verifier-b`, com `test_prova.py`, `test_dbg.py` e `SAIDA-LITERAL.log`), fora de `audit/evidence/`.

**Desvios do PLAN-002 pendentes de ok do dono**
- `Limitador.desfazer` (`api/app/auth.py:350`): API nova fora do plano; remove a tentativa mais recente, não a da própria reserva (QA-024).
- TLD `xn--` aceito em `email_valido` (`auth.py:94`): o plano pedia TLD com pelo menos 2 letras.
- Validação de `paymentDate` (`api/app/billing.py:124-131`): vai além do RF-12 do plano; deixou lacunas (QA-028).
- `api/tests/test_auth.py` editado fora dos arquivos permitidos (a única mudança identificada pelo revisor final é o SMTP falso com `to_addrs`; o diff completo não foi visto).
- Teste do T2 reescrito depois de falhar: `correio.enviar` com `a@x.test;vitima@y.test` devolveu `True` quando se esperava `False`; o caso virou
  `test_correio_com_ponto_e_virgula_o_envelope_so_leva_o_primeiro_endereco` (`test_destino_email.py:200-204`), que espera `True` e `RCPT TO == ["a@x.test"]`.

**Limitações de ferramenta (L-01 a L-03)**

Três ferramentas do ARES não cobriram parte do projeto na rodada do PLAN-002. São limitações das ferramentas, não ausência de vulnerabilidade: o que elas não olharam
continua **não coberto**. A redação vem do PLAN-003, seção 1 (critério 3).

| ID | Limitação | Evidência | Onde fica registrada |
|---|---|---|---|
| L-01 | O **Semgrep não executou** (`semgrep-core rule validation failed` em 5 execuções, nos packs base fixos do `run-sast.py`; o script quebra com `FileNotFoundError` sem SARIF) | `audit/evidence/sast/20261130-173358-plan002`, `20261130-173931-plan002-semgrep-retry`, `20261201-003816-plan002-r2-py`, `20261201-012032-orbita-fiscal`, `20261201-012148-api` (as duas últimas, do PLAN-005, sem SARIF e sem `summary.json`) | `registro.json` (ARES-DEP-005), REVIEW-009 (`checks.sast = failed`), esta seção |
| L-02 | O **OSV-Scanner não analisou o site**: o `package-lock.json` existe, a varredura começou em `C:\` e o `run-deps.py` só aceita `--target` e `--label`, sem apontar o lockfile; **dependências npm não auditadas** | `audit/evidence/deps/20261130-173401-plan002`, `20261201-003852-plan002-r2`, `20261201-011855-api`, `20261201-011952-orbita-fiscal` (as duas últimas, do PLAN-005: `no_manifests` nos dois alvos) | `registro.json` (ARES-DEP-004), REVIEW-009 |
| L-03 | O **pip-audit roda com `--no-deps`**: 0 vulnerabilidades só nos pins diretos; dependências transitivas não auditadas | campo `cmd` do `summary.json` da execução de dependências | esta seção, REVIEW-009 (a ficha ARES-DEP-003 foi criada no `registro.json` em 01/12/2026) |

Essas limitações só ficam aceitas por registro formal do próprio dono (só ele registra). Até 01/12/2026 os únicos aceites registrados em `audit/state.json` são os da SEC-007 e da SEC-021 (5.3); **nenhuma limitação L-01 a L-03 está aceita**, e o dono decidiu resolvê-las (DEP-003, DEP-004 e DEP-005). A tarefa C3 do PLAN-005 (01/12/2026) **não as verificou**:
naquele momento o dono escolheu não editar `run-deps.py` nem `run-sast.py`. A situação atual está na quinta rodada (5.1): lockfile criado e varreduras oficiais registradas na sexta rodada (5.1).

## 5.3 Riscos aceitos pelo dono (01/12/2026)

Só o dono registra um aceite de risco. Os **três** abaixo foram registrados em `audit/state.json` (`accepted_risks`, por `user-chat`) na **rodada anterior**. O `state.json` foi reiniciado em 01/12/2026 às 20:37:48Z para a rodada atual e **não os traz mais**; a fonte é o `audit/findings/REVIEW-013.md` (seção "Aceitos pelo dono") e o `audit/reports/FINAL-REVIEW-5.md` (§1, item 4). **Não há outro aceite**: DEP-003, DEP-004, DEP-005, DEP-007, SEC-037, SEC-040/041, SEC-042, SEC-043 e SEC-044 não estão aceitos.

| Ficha | Motivo literal registrado | Quando | Situação no registro |
|---|---|---|---|
| ARES-SEC-007 (S9) | "entendo o risco e assumo a consequência" | 01/12/2026, 17:11:19Z | `nao_necessaria` (risco aceito sem ação) |
| ARES-SEC-021 | "mas documente até existir a tela de admin para lidar com esse risco" | 01/12/2026, 17:13:12Z | `observacao` (aceito por ora, com a condição abaixo) |
| ARES-SEC-035 | "corrigir em nova rodada, servidor Windows" | 01/12/2026, 20:17:20Z | `corrigida` (corrigida em 03/12/2026, PLAN-009 bloco S; **o aceite fica só como histórico**; corrigida e verificada no REVIEW-014, condição `npm start`) |

### Risco aceito: SEC-007 (cadastro revela se o e-mail já tem conta)

- **O que está aceito:** `POST /auth/cadastro` responde 409 `email_em_uso` para e-mail que já tem conta e 202 para e-mail novo. O dono decidiu manter o 409 em 30/11/2026 (útil para quem se cadastra) e aceitou o risco em 01/12/2026. Nenhuma mudança de código.
- **Mitigações que já existem:** o login gasta o mesmo tempo com ou sem conta (`SENHA_FICTICIA`); o 409 passa pelo limite de envio por IP (3 por destino e IP e 20 por IP em 15 minutos) antes de conferir se o e-mail existe (SEC-019).
- **Resíduo aceito:** quem usa muitos IPs ainda descobre contas, devagar. O dado revelado é só a existência da conta.
- **Gatilho de revisão:** nenhum foi definido pelo dono. A alternativa recusada foi responder sempre 202 e avisar por e-mail (4.2).

### Risco aceito: SEC-021 (até existir a tela de admin)

**Condição do dono:** documentar o risco até existir a tela de admin que lide com ele. Esta seção cumpre a condição: descreve o risco, o que o código faz hoje, a mitigação provisória e o gatilho de revisão.

**O que está aceito**
- A mesma conta, ou outra conta com o mesmo CPF/CNPJ, que já teve um reembolso aprovado, passa a ter o novo pedido em revisão manual (`revisao_manual=1`): o pedido fica em análise, com o acesso suspenso, e a aprovação por prazo o ignora. A política **não recusa** nada automaticamente.
- **Resíduos que continuam:** (1) **a mesma pessoa com outro CPF/CNPJ** em conta nova não é detectada e segue aprovada por prazo; (2) **não existe tela da equipe** que decida os pedidos em revisão; (3) a corrida entre duas contas com o mesmo CPF/CNPJ (SEC-042, teórica) e a troca de CPF por outra conta (SEC-039 do REVIEW-012, teórica, ainda sem ficha neste registro); (4) o texto de `src/pages/conta/plano.astro` (linhas ~103 e ~461) ainda diz que o pedido sem resposta é aprovado automaticamente (ARES-QA-033; decisão do dono, igual para todos os pedidos); (5) a decisão jurídica sobre a política (CDC, art. 49) continua pendente.

**Como o código se comporta hoje** (conferido em 01/12/2026 em `api/app/servicos/assinaturas.py` e `api/app/rotinas.py`)
- `reembolsar` (linha ~455) grava `revisao_manual=1` quando já existe pedido aprovado da mesma conta ou de outra conta com o mesmo CPF/CNPJ.
- `aprovar_vencidos` (linhas ~544-556) só seleciona pedidos `em_analise` com `revisao_manual = 0` e com o prazo vencido; o pedido em revisão manual **nunca** é aprovado por prazo.
- `decidir_reembolso` (linha ~479) é a única decisão humana (recusa só com motivo de lista fechada; ator `cliente` recebe 403). **Nenhuma rota da API chama essa função**: a busca em `api/app` só a encontra na definição e na chamada de `aprovar_vencidos` (ator sistema, por prazo). Logo, hoje **não há rota nem tela que decida** um pedido em revisão manual; só é possível chamando o serviço fora da API, com acesso ao servidor e ao banco.

**Mitigação provisória (até existir a tela de admin) — a confirmar pelo dono**

O dono **ainda não informou** quem decide nem com que frequência. O que vale hoje é só a proposta abaixo; ela não é um procedimento em vigor.

| Ponto | Situação |
|---|---|
| O que fazer | Consulta periódica dos pedidos com `revisao_manual=1` e situação `em_analise` (consulta somente leitura) e decisão de cada um pelo serviço `decidir_reembolso`, com ator da equipe e motivo (a ação fica na auditoria). |
| Quem decide | **A confirmar pelo dono**: quem a firma designar. |
| Com que frequência | **A confirmar pelo dono.** |
| Prazo para responder ao cliente (CDC, art. 49) | **A confirmar pelo dono, com o jurídico.** Enquanto não houver decisão, o cliente fica com o acesso suspenso e o pedido sem prazo. |
| Dado pessoal | A consulta mostra CPF/CNPJ e dados de cobrança: restringir a quem for designado e não copiar para fora do servidor (LGPD, seção 0.1). |

**Gatilho de revisão:** existir a tela de admin que decida esses pedidos (`docs/admin.md`; ficha F-05, que ainda lista "falta a tela da equipe"). Quando ela existir, o aceite deixa de valer e a SEC-021 deve ser reavaliada. Uma data de revisão (o PLAN-007 sugeriu 01/03/2027) é proposta e **também depende de confirmação do dono**.


## 6. Plano de testes de segurança

**Automáticos da API** (`cd api` e `.venv\Scripts\python.exe -m pytest`, **496 testes passando** em 01/12/2026 (0 falhas, 0 erros, 0 pulados), evidência `audit/evidence/pytest/20261201-155846-plan007-final` (suíte final do PLAN-007; a anterior, `20261201-154412-plan007-t3-suite-completa`, rodou antes de uma edição posterior de `auth.py` e de `test_desafios_plan007.py`); eram 480 no fim do PLAN-006 (`20261201-031250-plan006-final`), 468 no PLAN-005 (`20261201-012850-plan005-c2-suite`), 444 em 30/11/2026 (`20261130-172917-plan002-t11`), 131 em 26/11/2026 e 179 antes do PLAN-002; o baseline de 179 continua presente)
- Conta e sessão, limites de tentativas, troca de senha e de e-mail: `test_auth.py`, `test_conta.py`.
- Cobrança, webhook e pedidos em paralelo (assinatura e reembolso): `test_billing.py`.
- Configuração de produção (`ORBITA_ENV`, SMTP, `/docs`): `test_config.py`.
- Entrada de dados, ReDoS, cabeçalhos e `Origin`: `test_limites.py`.
- CPF e CNPJ: `test_documentos.py`. Contato: `test_contato.py`. Simulação: `test_asaas_sim.py`.
- Plugin e segredo do servidor MCP: `test_plugin.py`. Regra do Ouro nos alertas: `test_alertas.py`.
- Teto de código errado por finalidade e por (e-mail, IP), vítima confirmando o cadastro e rajadas com `tentar_e_ver` (SEC-028, SEC-031, SEC-032): `test_teto_codigo_plan005.py` (12 testes).
- Reembolso repetido em revisão manual (SEC-021) e migração 8: `test_reembolso_reincidencia.py` (11 testes), `test_migracoes.py`.
- Teto absoluto de código errado para login, troca de senha e de e-mail (SEC-002, D1 do PLAN-006): mais 6 testes em `test_teto_codigo_plan005.py` (18 no total). Reembolsos sobrepostos do mesmo CPF (SEC-038): `test_reembolso_sobreposto.py` (5 testes).
- Desafios de login derrubados na troca de senha e de e-mail, reenvio recusado quando vencido e teto da troca de e-mail por conta (SEC-040, SEC-041): `test_desafios_plan007.py` (9 testes).
- Lockfile da API e prova de que a API em execução não carrega `pip` nem `setuptools` (DEP-003): `test_cadeia_de_suprimentos.py` (7 testes).

**Automáticos do site** (`npm run test:site`, **90 testes em 10 arquivos** em 03/12/2026, 0 falhas e 0 pulados, evidência `audit/evidence/api-tests/plan009-sec035/20261203-180013-s3-site-completo`; o baseline do S0 era 80 em 9 arquivos, `audit/evidence/api-tests/plan009-sec035/20261203-175600-s0-baseline`): `next` do Entrar (inclui a SEC-004), cabeçalhos, CPF/CNPJ, guarda do servidor e as páginas do PLAN-009, em `scripts/testes/`. **Integração do servidor** (`npm run test:servidor`, **26 testes**, exige `npm run build`, evidência `audit/evidence/api-tests/plan009-sec035/20261203-180011-s3-integracao-depois`): sobe `npm start` só em 127.0.0.1 e confere 400 sem `Location` e a invariante de todo 3xx; contra o comando antigo continua vermelho (`audit/evidence/api-tests/plan009-sec035/20261203-180012-s3-entry-cru-continua-vermelho`).

**A acrescentar**
- Item 37: webhook repetido e fora de ordem com assinaturas reais do Sandbox.
- Limite por IP (S5), quando existir.
- Teste que o REVIEW-008 pede e ainda não existe: `\u2028` no contato (QA-002). Os casos `/.//x` e `/a/..//x` da SEC-004 existem desde 03/12/2026 em `caminho-seguro.test.ts`. A vítima confirmando o cadastro (SEC-032) e a corrida "sujo"/"conhecido" (SEC-031, com leitura lenta em vez de `threading.Barrier`) passaram a existir em 01/12/2026 (`test_teto_codigo_plan005.py`).
- Cobertura de ferramenta (DEP-003, DEP-004, DEP-005): o lockfile existe (DEP-003). As varreduras **oficiais** com os scripts corrigidos estão registradas na 5.1 (sexta rodada). Antes de publicar, `npm audit` à mão antes de publicar.
- Provas pedidas pelo verificador do ciclo 5 e ainda inexistentes: corrida entre login/reenvio e a troca de senha (SEC-044) e orçamento de chutes de várias contas contra o mesmo destino (SEC-043).
- Upgrade seguido de recurso do Ouro (QA-008), depois da decisão.
- Para cada rota nova: sem sessão (401), sessão de outra conta (404 ou 403), plano errado (403), campo gigante (422),
  corpo gigante (413).

**Revisões**
- Rodar a revisão de segurança (`/security-review`) em toda mudança de cobrança, login e, no futuro, admin e suporte.
- Antes de publicar: varredura com o OWASP ZAP contra o ambiente de teste, `pip-audit` e `npm audit`.
- A cada trimestre: revisar este documento, os riscos em aberto e quem tem acesso aos segredos.

## 7. Regras para quem mexe no código

1. Todo campo de texto novo nasce com `max_length`.
2. Nenhuma regex sobre texto do usuário com quantificadores aninhados ou sobrepostos; quando houver dúvida, limitar o
   tamanho antes e testar com 100 mil caracteres.
3. Regra de plano ou de dono sempre na API; a tela só esconde.
4. Segredo só no `api/.env`; nunca no código, no git, no log ou no chat.
5. Comparar segredos com `hmac.compare_digest`.
6. Valor que veio de fora entra na tela por `textContent`.
7. Toda rota de simulação ou de teste fica atrás de `ASAAS_SIM_ENABLED` e entra em `problemas_de_producao` se for perigosa.
8. Mudança em cobrança, login, admin ou suporte passa pela revisão de segurança antes do commit.
9. Rota de cobrança que confere o estado e depois chama o Asaas roda dentro de `uma_operacao_por_vez`; teste com
   pedidos em paralelo.
10. Toda correção de segurança tem um teste de regressão que falha no código antigo e um commit próprio.
11. Configuração que só vale no desenvolvimento depende de `ORBITA_ENV=development`, nunca de outra variável.
12. Formulário com dado pessoal usa `method="post"`; destino de redirecionamento passa por `caminhoSeguro`.

## 8. Encerramento da fase de segurança (27/11/2026)

A fase de segurança aberta em 26/11/2026 (item 50) termina aqui. O que ela entregou:

- **Correções:** 26 fichas corrigidas no registro, entre elas o ReDoS que derrubou a API (S17), a assinatura e o
  reembolso em dobro (S18, CAND-01 a 03), a troca de e-mail sem senha (ARES-SEC-017), os limites de 2FA e de senha
  atual, o open redirect do Entrar, a trava de produção (`ORBITA_ENV`), o `/docs` fechado, a conferência de `Origin` e
  as dependências atualizadas. Cada uma com teste de regressão; 134 testes da API passando.
- **Sistema de documentação:** registro único em `docs/seguranca/registro.json` (seção 0), painel
  [Segurança da Órbita](https://claude.ai/artifact/HPpHTMdkdzKGD2T5Xr41d6) e checklist de nova funcionalidade
  (seção 0.1), também em `CLAUDE.md`.
- **Riscos das próximas partes analisados antes de construir:** login e auditoria da equipe, IDOR, anexos, aprovação do
  reembolso, usuários online, e-mail falsificado, chat, servidor MCP e pacote do plugin (fichas F-01 a F-14), com as
  decisões em [suporte.md](suporte.md) e [admin.md](admin.md).

**O que fica, e quando volta**

| O que | Situação no registro | Quando |
|---|---|---|
| Item 37 com o Sandbox do Asaas (webhook real, idempotência, órfãs) | Em observação | Com o Sandbox (item 29) |
| S3: cartão pela página ou tokenização do Asaas | Em observação | Decisão da seção 4.2 |
| S5 e SEC-009: limite por IP e CAPTCHA | Em observação | Com o proxy de produção |
| S7: CSP de scripts e cabeçalhos nas páginas estáticas | Em observação | Com o proxy de produção |
| QA-008 e CAND-04: upgrade e reembolso depois de cancelar | Em observação | Decisões da seção 4.2 |
| S9 (SEC-007): 409 do cadastro | Não necessária (risco aceito pelo dono em 01/12/2026) | Sem ação; ver 5.3 |
| SEC-021: reembolso repetido | Em observação (aceito pelo dono até existir a tela de admin) | Gatilho: tela de admin; ver 5.3 |
| S10, S11 e S16: criptografia de disco, backups, auditoria de dependências | Em observação | Infraestrutura e rotina |
| Varredura OWASP ZAP, `pip-audit` e `npm audit` | — | Antes de publicar |
| Telas da equipe (F-01 a F-06, F-12 a F-14) | Futuras | Ao construir suporte e admin |

Daqui em diante a segurança não é mais uma fase separada: toda funcionalidade nova passa pelo checklist da seção 0.1,
e cada achado novo entra no registro e no painel no mesmo commit.

