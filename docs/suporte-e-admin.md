# Suporte e administração da Órbita

Itens 51 e 52 da rodada de testes. Documento de desenho, aberto em 26/11/2026.

**Atualizado em 03/12/2026 (PLAN-010, F0-T7):** este texto foi conferido com `admin.md`, com o código e com as
decisões do dono de 03/12/2026, que estão em [decisoes-admin-suporte.md](decisoes-admin-suporte.md). O que mudou:
endereço e cookie (seção 2), segundo fator só por app (seção 2), quem decide reembolso e onde (seções 1 e 8), motivo
(seção 3). Onde este texto fala em login, TOTP ou permissões centralizadas, isso é **planejado** (PLAN-010, Fase 1) e
ainda não existe no código.

**Estrutura para discussão (27/11/2026):** as telas existem em `src/pages/equipe/` (layout `src/layouts/Equipe.astro`,
dados de exemplo hoje em `src/equipe/dados/` por visão; o antigo `src/data/equipe-exemplo.ts` saiu na tela 12 do PLAN-011), só no `astro dev` (404 em produção, ficha F-12). Sem login e sem
API: os botões estão desligados e o seletor "Ver como" mostra o que Suporte, Financeiro e Admin veriam. Cada tela
termina com as perguntas "Para decidir". Telas: `/equipe/entrar`, `/equipe` (início), `/equipe/chamados`,
`/equipe/clientes`, `/equipe/reembolsos` e, na área Admin (desde a tela 2 do PLAN-011, 04/12/2026), `/equipe/admin/painel`,
`/equipe/admin/clientes`, `/equipe/admin/equipe`, `/equipe/admin/auditoria`, `/equipe/admin/seguranca`; o "Ver como" agora é
`?como=` no endereço, conferido no servidor de desenvolvimento. Fica por
último no projeto, junto com a fase de segurança (ver [ciberseguranca.md](ciberseguranca.md)), porque estas são as telas que
mais expõem dados de clientes. A regra geral: **cada pessoa da equipe vê só o necessário para a tarefa, e tudo o que ela vê
ou faz fica registrado.**

---

## 1. Quem usa e com que papel

| Papel | Quem é | Pode | Não pode |
|---|---|---|---|
| **Suporte** | Atendimento ao cliente | Buscar cliente, ver a ficha resumida, ver e responder chamados, reenviar e-mail de verificação, ver aparelhos conectados e encerrar sessões a pedido do cliente | Ver CPF/CNPJ inteiro, mudar plano, dar reembolso, apagar conta, ver os temas de alerta |
| **Financeiro** | Cobrança e notas | Tudo do suporte + ver assinatura, faturas e notas, **aprovar ou recusar** pedidos de reembolso (quem pede é o cliente, nunca a equipe) e trocar a forma de pagamento a pedido do cliente | Mudar papel de alguém, suspender ou apagar conta |
| **Admin** | Responsável pela Órbita | Tudo + gerenciar a equipe e os papéis, suspender ou apagar conta, ver o registro de auditoria, ver as métricas | Ver a senha de alguém (ela não existe em claro). Não existe "entrar como o cliente", nem com registro |

Nenhum papel enxerga senhas, códigos de verificação ou tokens: eles só existem como hash.

## 2. Acesso da equipe (o mais importante)

- **Login separado por área**, em endereço próprio: `suporte.<domínio>` (cookie `__Host-orbita_suporte`) e
  `admin.<domínio>` (cookie `__Host-orbita_admin`, só Admin). Esses cookies não servem no site nem no Portal do
  cliente, e vice-versa. (Versões antigas deste texto falavam em `equipe.` e `orbita_equipe`; isso foi abandonado, ver
  [admin.md](admin.md), seção 2.)
- **2FA obrigatório e mais forte** que o do cliente: **só app autenticador (TOTP)** na v1, com 10 códigos de
  recuperação. Chave física (WebAuthn/passkey) ficou de fora da v1 (decisão D-07, 03/12/2026): fica para quando
  houver mais de uma pessoa na equipe. Código por e-mail não basta para a equipe.
- **Sessão curta**: 30 minutos sem uso e no máximo 8 horas; sai de todos os aparelhos ao trocar a senha ou ser removido.
- **Ações sensíveis pedem a senha de novo** (reautenticação): reembolso, suspensão, exclusão, mudança de papel.
- **Lista de IPs permitidos** para a área `admin.` (`ADMIN_IPS`, D-07): vazia só no desenvolvimento; em produção é
  obrigatória. Planejada na Fase 1.
- **Contas da equipe** só são criadas por um Admin, por convite que vale 24 horas. Não há cadastro aberto.
- **Limite de tentativas** por IP e por conta, guardado no banco, com bloqueio temporário e aviso ao Admin.
- **Rotas próprias** (`/equipe/...`), cada uma conferindo o papel no servidor. A tela só esconde; quem decide é a API.

## 3. Registro de auditoria

Toda tela aberta e toda ação da equipe vira uma linha que ninguém edita nem apaga (nem o Admin). Só a rotina apaga o
que passou de **5 anos**, e só isso (`admin.md`, seção 5):

| Campo | Exemplo |
|---|---|
| Quando | 26/11/2026 15:42:10 |
| Quem | id da pessoa da equipe e o papel |
| O quê | `ver_ficha`, `reenviar_codigo`, `reembolso`, `mudar_papel`… |
| Sobre quem | id do cliente (nunca o e-mail no log) |
| Motivo | obrigatório nas escritas (ex.: "pedido no chamado 123"), sempre no corpo do pedido. Ver uma ficha, buscar ou abrir um chamado **não pedem motivo digitado**: a abertura é registrada sozinha (D-05, D-08) |
| De onde | IP e aparelho |

O cliente pode pedir, pela LGPD, quem acessou os dados dele; o registro responde isso.

**Situação do código (03/12/2026):** hoje só as **mudanças** são gravadas, e o código recusa qualquer linha sem motivo
(`api/app/servicos/registro.py`, função `auditar`), o que impede registrar leituras. A auditoria de leitura sem motivo
digitado (D-05) e o motivo no corpo em vez do cabeçalho `X-Motivo` (D-08) estão planejados no PLAN-010, Fase 1.

## 4. Telas do suporte (item 51)

O plano detalhado do suporte (canais, ciclo do chamado, dados, rotas, anexos, avisos e ideias) está em
[suporte.md](suporte.md), com as decisões de 27/11/2026.

1. **Entrar** — e-mail, senha e o 2FA da equipe. Sem "lembrar de mim".
2. **Início do suporte** — chamados abertos, os que esperam resposta há mais tempo e uma busca.
3. **Busca de cliente** — por e-mail completo ou id. Não lista todos os clientes e não aceita busca parcial (evita varrer
   a base). Cada busca entra no registro.
4. **Ficha do cliente (resumida)**:
   - nome, e-mail, data de cadastro, plano e situação (ativo, pendente, cancelado);
   - status do plugin (ativo ou inativo, item 40) e última vez que foi usado;
   - aparelhos conectados (só navegador, sistema e datas);
   - CPF/CNPJ mascarado (ex.: `***.982.247-**`);
   - histórico de chamados.
   - Não mostra: temas de alerta, perguntas feitas ao plugin, dados da nota completos.
5. **Chamado** — conversa com o cliente, anexos (só imagem e PDF, com limite de tamanho e verificação), mudança de
   situação (aberto, aguardando cliente, resolvido) e notas internas que o cliente não vê.
6. **Ações do suporte** — reenviar e-mail de verificação; encerrar sessões do cliente a pedido dele (com motivo).

O lado do cliente já tem onde isso aparece: "Seus chamados" na página Suporte do Portal (hoje "a definir").

## 5. Telas da administração (item 52)

O plano detalhado da administração (endereços, acesso, telas, auditoria, alertas, dados e ordem de construção) está
em [admin.md](admin.md), com as decisões de 27/11/2026.

1. **Painel** — números do negócio sem dados pessoais: assinantes por plano, novos e cancelados no mês, receita do mês,
   reembolsos, plugins ativos.
2. **Clientes** — a mesma busca do suporte, com a ficha completa: CPF/CNPJ inteiro (só ao clicar em "mostrar", com motivo
   e registro), dados da nota, assinatura, faturas, histórico de mudanças de plano.
3. **Assinaturas** — lista com filtros (plano, situação, forma de pagamento); ações: reembolso, suspender, reativar, sempre
   com reautenticação e motivo. As ações passam pelo Asaas pela mesma regra da API do cliente.
4. **Equipe** — quem tem acesso, com que papel, último acesso; convidar, mudar papel e remover.
5. **Auditoria** — o registro da seção 3, com filtro por pessoa, cliente, ação e data; exportação só para Admin.
6. **Segurança** — tentativas de login da equipe, bloqueios, sessões abertas da equipe, avisos da API
   (`problemas_de_producao`), versão das dependências.
7. **Conteúdo** — novidades da base e avisos que aparecem no Portal (hoje em `src/data/novidades.ts`).

## 6. Verificação de vulnerabilidades (mais forte que no resto do site)

- Revisão de segurança (`/security-review`) em toda mudança destas telas, antes do commit.
- Testes automáticos obrigatórios para cada rota de `/equipe`: sem sessão (401), sessão de cliente (401), papel errado
  (403), cliente inexistente (404), sem motivo na ação sensível (422), sem reautenticação (403), e que cada ação gerou a
  linha de auditoria.
- Teste de IDOR: trocar o id do cliente na URL nunca mostra dado que o papel não pode ver.
- Proteção contra CSRF reforçada: além do cookie `SameSite=Strict`, token por formulário e conferência do `Origin`.
- CSP própria, sem script de terceiros nas telas da equipe.
- Varredura com OWASP ZAP no ambiente de teste e teste manual de invasão antes de ligar em produção.
- Alertas para o Admin: muitas buscas em pouco tempo, ação fora do horário, login de IP novo.

## 7. Ordem sugerida de construção (quando chegar a vez)

Antes do passo 1, o app atual passa pela preparação de [preparacao-suporte-admin.md](preparacao-suporte-admin.md)
(camada de serviços, migrações, histórico, rotinas, origens e cookies).

1. Login da equipe com 2FA forte, papéis e registro de auditoria (sem isso, nenhuma tela entra).
2. Suporte: busca, ficha resumida e chamados (fecha o "Seus chamados" do Portal).
3. Admin: equipe, auditoria e segurança.
4. Admin: clientes, assinaturas e painel.
5. Revisão de segurança dedicada e teste de invasão.

## 8. Pedido de reembolso com aprovação da equipe (decidido em 27/11/2026; API e Portal prontos em 30/11/2026)

Desde 30/11/2026 (passo 6 da preparação) o reembolso é um **pedido**: a API e o Portal já seguem o fluxo abaixo, e
a aprovação automática por prazo roda na rotina. Falta a tela da equipe para aprovar ou recusar, que vem com o login
da equipe (seção 7, passo 1); até lá, todo pedido é aprovado por prazo.

**O que já existe (27/11/2026):**
- O questionário opcional no pop-up do reembolso (motivo e "o que podemos melhorar").
- A cada reembolso, a API guarda em `reembolso_feedback` o questionário e uma foto do uso do plugin naquele momento
  (`plugin.resumo_de_uso`): se baixou e quantas vezes, primeira e última conexão, dias entre elas, total de perguntas
  e perguntas por IA (Claude, ChatGPT, Copilot, Gemini ou "outra").
- O servidor MCP soma cada pergunta por IA em `plugin_uso_ia`; cada download feito fica em `plugin_downloads_feitos`.

**Fluxo planejado:**
1. O cliente confirma o pedido. A API cria a linha em `pedidos_reembolso` com situação `em_analise`, a foto do uso e o
   questionário. Nada é estornado ainda. O Portal mostra "Pedido em análise" na trilha do reembolso.
2. O acesso fica suspenso enquanto o pedido está em análise (evita usar e devolver).
3. Na tela **Reembolsos** (papel Financeiro ou Admin), que vive na área `suporte.` (D-01; o Admin que usa o `admin.`
   recebe um link para lá), a equipe vê o pedido com a foto do uso, o questionário e o histórico de pagamentos.
   Quem pede o reembolso é sempre o cliente; a equipe só decide.
4. **Aprovar**: a API estorna pelo Asaas (mesma regra de hoje), cancela a assinatura e avisa o cliente por e-mail.
   **Recusar**: só com motivo da lista fechada (fora do prazo de 7 dias, pagamento não identificado, pedido repetido ou
   indício de fraude), escrito para o cliente; o acesso volta. Ambas pedem reautenticação e entram na auditoria.
5. **Prazo máximo de análise**: 2 dias úteis. Passou do prazo sem decisão, a API hoje aprova sozinha e registra
   "aprovado por prazo". **Decidido em 03/12/2026 (D-03), para a Fase 2:** pedido em revisão manual **não** será
   aprovado sozinho; o Admin recebe alerta no prazo e resumo diário, e decide em até 2 dias úteis. Até a tela existir,
   continua valendo o comportamento atual.

**Limite legal:** dentro de 7 dias da compra (CDC, art. 49) o reembolso é direito do cliente e não depende de motivo,
de uso ou de resposta ao questionário. A análise serve para conferir prazo e pagamento e para tentar reter com uma
oferta, **nunca** para negar por "usou demais" ou "não respondeu". Validar este texto com o jurídico antes de ligar.

## 9. Usuários online (para o painel do admin, ainda não construído)

- **O que conta como online:** sessão do Portal ou do site com atividade nos últimos 5 minutos, ou pergunta feita pelo
  plugin nos últimos 5 minutos (`plugin_uso_ia.ultima`).
- **Como medir:** a API grava `ultima_atividade` na sessão a cada pedido autenticado, no máximo uma escrita por minuto
  por sessão (para não pesar no banco). Nada roda no navegador além das chamadas que já existem.
- **O que o painel mostra:** total online agora; separado em "no site/Portal" e "no plugin"; por plano; gráfico das
  últimas 24 horas (contagem a cada 5 minutos, guardada sem identificar ninguém).
- **Quem vê quem:** o número é para Admin e Suporte. A lista nominal (quem está online) só para Admin, com registro na
  auditoria, como qualquer acesso a dado de cliente.
- **Privacidade:** não guardar IP nem página visitada para isso; apagar as contagens com mais de 90 dias.

## 10. Decisões (27/11/2026 e 03/12/2026)

As decisões de 03/12/2026 (D-01 a D-05, D-07, D-08 e DN-01 a DN-14) estão listadas, com onde cada uma entra, em
[decisoes-admin-suporte.md](decisoes-admin-suporte.md). Em termos usados nestes documentos: "Reembolsos" é a tela; "pedido
de reembolso" é o que o cliente cria; "Equipe e papéis" é o nome da tela (o arquivo do protótipo se chama `time.astro`).

Decisões de 27/11/2026:

- Endereço: subdomínios próprios, `admin.<domínio>` e `suporte.<domínio>`; nada da equipe abre pelo site.
- Segundo fator da equipe: app autenticador.
- "Entrar como o cliente": não haverá.
- Guarda da auditoria: 5 anos.
- Chamados: sistema próprio, pelo Portal e por e-mail (detalhe em [suporte.md](suporte.md)).
