# Decisões do admin e do suporte

Registro das decisões do dono sobre a área da equipe (suporte e administração), tomadas em **03/12/2026** ao aprovar o
desenho do PLAN-010 (tarefa F0-T8). Este arquivo é a lista única: os outros documentos
([admin.md](admin.md), [suporte-e-admin.md](suporte-e-admin.md), [preparacao-suporte-admin.md](preparacao-suporte-admin.md))
apontam para cá.

**Como ler.** Cada linha diz o que a decisão significa na prática e **onde ela entra** (código da tarefa do plano).
Tudo o que é "Fase 1" ou "Fase 2" abaixo é **planejado**: ainda não existe no código. Quem decidiu: **o dono**, em
03/12/2026, em todas as linhas. As fontes são o documento de design da equipe (seção 9) e a seção 14 do PLAN-010
("Aceito todas").

Legenda das tarefas: **F0-Tn** = Fase 0 (base segura, sem mudar o que o cliente vê); **F1-Tn** = Fase 1 (identidade da
equipe: login, segundo fator, permissões). **Fase 2** = telas de suporte e reembolso; **Fase 3** = gestão da equipe.

---

## 1. Decisões de desenho (D-01 a D-08)

D-06 (upgrade de plano sem diferença, QA-008) **não foi decidida nesta rodada** e continua em aberto; por isso não
aparece abaixo. Enquanto não for decidida, não haverá botão "trocar plano" na equipe.

| # | Decisão | Na prática | Onde entra | Quando e quem |
|---|---|---|---|---|
| D-01 | Onde cada ação vive | **Reembolsos** fica na área `suporte.` (Financeiro e Admin). Ações de alto risco (suspender, reativar, apagar, CPF/CNPJ inteiro, equipe, auditoria, segurança, painel) só na área `admin.`. O Admin pode entrar nas duas, com um login em cada, e no `admin.` vê só um link para os Reembolsos. | Regra `exige_area` em F1-T2 e F1-T6; a tela de Reembolsos é da Fase 2 | 03/12/2026, o dono |
| D-02 | Matriz de permissão por ação e papel | Fica valendo a tabela da seção 2.2 do documento de design: o que cada papel (Suporte, Financeiro, Admin) pode, em cada área. Tudo o que não está na tabela é **negado**. Ninguém vê senha, código, token nem o texto das perguntas feitas ao plugin. | `servicos/permissoes.py` e `exige(acao)` em F1-T2; aplicada nas rotas em F1-T6; teste célula por célula em F1-T7 | 03/12/2026, o dono |
| D-03 | Revisão manual de reembolso vencida | **Sem aprovação automática** para pedido em revisão manual: alerta ao Admin no prazo e resumo diário; o Admin decide em até 2 dias úteis. | Fase 2, junto com a tela de Reembolsos. Hoje a rotina ainda aprova por prazo (`aprovar_vencidos`) e continua assim até lá | 03/12/2026, o dono |
| D-04 | Motivos de recusa e texto jurídico | Não criar o motivo "ciclo de reembolsos" nem recusar por uso antes do parecer do jurídico (CDC, art. 49). Na dúvida, aprovar dentro dos 7 dias. | Fase 2, junto com a tela de Reembolsos | 03/12/2026, o dono |
| D-05 | Auditoria de leitura sem digitar motivo | Ver ficha, buscar cliente, abrir chamado, pedido, auditoria ou lista nominal de online **gera linha na auditoria sozinha**, sem pedir motivo. Retenção de 5 anos. Motivo digitado só nas escritas e no CPF/CNPJ inteiro. | Base em F0-T2 (`auditar_em`, gravação atômica) e F1-T4 (`Regra.motivo` vale `nao` para identidade e leituras); as rotas de leitura são da Fase 2 | 03/12/2026, o dono |
| D-07 | Segundo fator e IPs do `admin.` | **Só app autenticador (TOTP)** na v1; chave física fica para quando houver mais de uma pessoa na equipe. Lista de IPs permitidos para o `admin.`. O texto "chave física" da tela de entrar sai. | TOTP em F1-T3 e F1-T4; `ADMIN_IPS` em F1-T4 (configuração) e F1-T6 (conferência antes da senha); texto de `entrar.astro` em F1-T9 | 03/12/2026, o dono |
| D-08 | Motivo no corpo da requisição | O motivo vai no corpo do pedido, não no cabeçalho `X-Motivo` (acentos e travessões em cabeçalho são frágeis). `X-Motivo` sai da sessão e do CORS. | F1-T6 | 03/12/2026, o dono |

## 2. Decisões do plano (DN-01 a DN-14, "Aceito todas")

O dono aceitou as 14 recomendações do rascunho do plano, em bloco, em 03/12/2026. Os valores abaixo são os que o PLAN-010
adotou (seção 14). A coluna "Muda por configuração?" diz se dá para ajustar sem mexer no código.

| # | Tema | Valor adotado, na prática | Onde entra | Muda por configuração? |
|---|---|---|---|---|
| DN-01 | Formato de erro da API do cliente | **Aditivo:** todo erro ganha `detail.codigo` e `detail.mensagem`, e as chaves antigas continuam, para não quebrar o site. A migração completa só com uma versão nova da API. | F0-T3 | Não |
| DN-02 | Segredo do app autenticador | Não fica no banco: é calculado a partir de `EQUIPE_CHAVE_TOTP` e de um sal por pessoa. Trocar a chave obriga todos a recadastrar o app. | F1-T3 e F1-T4 (tabela na F1-T1) | A chave (ambiente) |
| DN-03 | Como o TOTP é feito | Só com a biblioteca padrão do Python (sem dependência nova), conferido pelos vetores de teste da RFC 6238. | F1-T3 | Não |
| DN-04 | Login | **Uma requisição** com e-mail, senha e código (ou código de recuperação). A tela pode mostrar duas etapas. | F1-T4 e F1-T6 | Não |
| DN-05 | Primeiro Admin | Criado **no terminal** (comando `primeiro-admin`); o convite pela tela fica para a Fase 3. A tabela de convites já nasce na migração 11. | F1-T5 (comando), F1-T1 (tabela); convite web na Fase 3 | Não |
| DN-06 | Lista de senhas vazadas | **Arquivo de dados** no repositório (`api/app/dados/senhas-comuns.txt`), pequeno (no máximo 10 000 linhas), com fonte e licença no cabeçalho; não é dependência. Senha de 12 a 128 caracteres, sem conter o e-mail nem o nome. A fonte e a licença ainda serão conferidas antes de gravar o arquivo. | F1-T4 | Caminho fixo |
| DN-07 | `ADMIN_IPS` | Faixas de IP (CIDR) separadas por vírgula. Obrigatória em produção; vazia só no desenvolvimento. | F1-T4 e F1-T6 | Sim (ambiente) |
| DN-08 | Prefixo da API da equipe | `/equipe/v1`; a rota antiga `/equipe/eu` é removida. | F1-T6 | Não |
| DN-09 | Limite por IP | 20 tentativas em 15 minutos; resposta 429 genérica, que não diz o tempo restante. Por conta: 5 erros em 15 minutos, bloqueio de 15 minutos. | F1-T4 | Sim (ambiente) |
| DN-10 | Alertas por e-mail na Fase 1 | Só dois: bloqueio por tentativas e uso de código de recuperação, enviados aos Admins. Os demais alertas ficam para depois. | F1-T4 | Não |
| DN-11 | Telas da equipe na Fase 1 | O formulário de entrar e a moldura falam com a API real **só se** `PUBLIC_EQUIPE_API_URL` existir; sem ela continuam maquete. | F1-T9 | Sim (ambiente) |
| DN-12 | Guarda de tentativas e bloqueios | 30 dias; a rotina de limpeza apaga o que passar disso (a auditoria continua com 5 anos). | F1-T4 (limpeza em `rotinas.py`) | Sim (ambiente) |
| DN-13 | Várias sessões da mesma pessoa | Permitidas. A lista e o encerramento pela tela ficam para a Fase 3. | F1-T4 e F1-T6; tela na Fase 3 | Não |
| DN-14 | Banco compartilhado entre os processos | Registrado como risco **futuro**: o processo do cliente consegue escrever nas tabelas da equipe. Decidir antes de ir para produção. | Ficha em `registro.json` na F1-T10 | — |

## 3. O que já vale hoje (Fase 0)

- Duas instâncias da API no mesmo arquivo de banco: seguras **para as migrações** (`BEGIN IMMEDIATE` com releitura) e
  **para a cadeia de auditoria** (gravação atômica), quando F0-T1 e F0-T2 estiverem concluídas e testadas. O resto
  (limitadores de tentativas do cliente, SEC-024) continua por processo. Ver `backend-e-seguranca.md`, ponto S11.
- Nenhuma decisão acima mudou o que o cliente vê.

## 4. O que só o dono faz

Estes atos cabem ao dono pelas regras do ARES. O assistente não os executa nem digita senha ou chave.

1. **Aprovar planos**, digitando sozinho numa linha `aprovo PLAN-NNN`. Sem isso, o código não muda.
2. **Criar `EQUIPE_CHAVE_TOTP`** (pelo menos 32 caracteres) no arquivo de ambiente da API e guardar uma cópia fora do
   servidor. Perder a chave obriga a recadastrar o app de todos.
3. **Rodar `python -m app.equipe.comando primeiro-admin`** no próprio terminal: ele digita a própria senha, cadastra o app
   lendo o QR e guarda os 10 códigos de recuperação. O comando recusa se já houver Admin ativo.
4. **Rodar `resetar-fator`**, se ficar sem celular e sem códigos (o Admin único).
5. **Informar os IPs** que entram em `ADMIN_IPS` (casa e escritório) e, em produção, configurar o proxy de forma
   confiável.
6. **Autorizar cada push** e a republicação do guia e do painel de segurança nos links do claude.ai.
7. **Testar à mão** as telas da equipe nas portas 4322 e 4323 (F1-T9).
8. **Aceitar riscos** (`aceito risco ARES-SEC-NNN <motivo>`), desbloquear, pausar ou abortar execuções do ARES.
9. **Pareceres externos:** o do jurídico sobre os motivos de recusa de reembolso (D-04).

## 5. Decisões ainda em aberto

- D-06 (upgrade de plano, QA-008).
- Domínio definitivo, hospedagem e SMTP de produção; topologia final dos hosts da API e das telas da equipe.
- Quais números o Suporte vê fora do Painel (o Painel inteiro é só do Admin).
- DN-14, até antes da produção.
