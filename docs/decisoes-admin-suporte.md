# Decisões do admin e do suporte

Registro das decisões do dono sobre a área da equipe (suporte e administração), tomadas em **03/12/2026** ao aprovar o
desenho do PLAN-010 (tarefa F0-T8). Este arquivo é a lista única: os outros documentos
([admin.md](admin.md), [suporte-e-admin.md](suporte-e-admin.md), [preparacao-suporte-admin.md](preparacao-suporte-admin.md))
apontam para cá.

**Como ler.** Cada linha diz o que a decisão significa na prática e **onde ela entra** (código da tarefa do plano).
**Atualizado em 07/12/2026:** seção 6 com as respostas do dono ao Mapa de Design da Equipe (MD-1 a MD-22).
**Atualizado em 04/12/2026 (remediação do PLAN-010, ciclo 1):** DN-09, D-07 e DN-10 reescritas (ver 3.1).
**Atualizado em 03/12/2026 (commit `1476825`):** a Fase 0 e a Fase 1 do PLAN-010 estão no código, e cada linha traz, na
coluna "Situação", o que foi feito e em qual commit; o que é da Fase 2 ou 3 continua planejado. O que foi feito
**não foi testado num navegador nem com a API ao vivo**. Quem decidiu: **o dono**, em 03/12/2026, em todas as linhas. As fontes são o documento de design da equipe (seção 9) e a seção 14 do PLAN-010
("Aceito todas").

Legenda das tarefas: **F0-Tn** = Fase 0 (base segura, sem mudar o que o cliente vê); **F1-Tn** = Fase 1 (identidade da
equipe: login, segundo fator, permissões). **Fase 2** = telas de suporte e reembolso; **Fase 3** = gestão da equipe.

---

## 1. Decisões de desenho (D-01 a D-08 e D-11)

D-06 (upgrade de plano sem diferença, QA-008) **não foi decidida nesta rodada** e continua em aberto; por isso não
aparece abaixo. Enquanto não for decidida, não haverá botão "trocar plano" na equipe.

| # | Decisão | Na prática | Onde entra | Quando e quem | Situação |
|---|---|---|---|---|---|
| D-01 | Onde cada ação vive | **Reembolsos** fica na área `suporte.` (Financeiro e Admin). Ações de alto risco (suspender, reativar, apagar, CPF/CNPJ inteiro, equipe, auditoria, segurança, painel) só na área `admin.`. O Admin pode entrar nas duas, com um login em cada, e no `admin.` vê só um link para os Reembolsos. | Regra `exige_area` em F1-T2 e F1-T6; a tela de Reembolsos é da Fase 2 | 03/12/2026, o dono | Feita no código: a tabela de permissões separa `suporte.` e `admin.` e a área vem da sessão (`5cb9de4`, `8833ad8`); a tela de Reembolsos é da Fase 2. |
| D-02 | Matriz de permissão por ação e papel | Fica valendo a tabela da seção 2.2 do documento de design: o que cada papel (Suporte, Financeiro, Admin) pode, em cada área. Tudo o que não está na tabela é **negado**. Ninguém vê senha, código, token nem o texto das perguntas feitas ao plugin. | `servicos/permissoes.py` e `exige(acao)` em F1-T2; aplicada nas rotas em F1-T6; teste célula por célula em F1-T7 | 03/12/2026, o dono | Feita: matriz em `servicos/permissoes.py`, negando por padrão (`5cb9de4`), aplicada nas rotas (`8833ad8`) e testada célula por célula (`e694818`). |
| D-03 | Revisão manual de reembolso vencida | **Sem aprovação automática** para pedido em revisão manual: alerta ao Admin no prazo e resumo diário; o Admin decide em até 2 dias úteis. | Fase 2, junto com a tela de Reembolsos. Hoje a rotina ainda aprova por prazo (`aprovar_vencidos`) e continua assim até lá | 03/12/2026, o dono | Fase 2, não feita. |
| D-04 | Motivos de recusa e texto jurídico | Não criar o motivo "ciclo de reembolsos" nem recusar por uso antes do parecer do jurídico (CDC, art. 49). Na dúvida, aprovar dentro dos 7 dias. | Fase 2, junto com a tela de Reembolsos | 03/12/2026, o dono | Fase 2, não feita. |
| D-05 | Auditoria de leitura sem digitar motivo | Ver ficha, buscar cliente, abrir chamado, pedido, auditoria ou lista nominal de online **gera linha na auditoria sozinha**, sem pedir motivo. Retenção de 5 anos. Motivo digitado só nas escritas e no CPF/CNPJ inteiro. | Base em F0-T2 (`auditar_em`, gravação atômica) e F1-T4 (`Regra.motivo` vale `nao` para identidade e leituras); as rotas de leitura são da Fase 2 | 03/12/2026, o dono | Base feita: `auditar_em` com motivo explícito, gravação atômica (`8d0c1e0`, `cab04d5`); as rotas de leitura são da Fase 2. |
| D-07 | Segundo fator e IPs do `admin.` (reescrita em 04/12/2026, ver 3.1) | **Só app autenticador (TOTP)** na v1; chave física fica para quando houver mais de uma pessoa na equipe. Lista de IPs permitidos para o `admin.`, **conferida a cada pedido** (decisão do dono em 03/12/2026, "Conferir a cada pedido"): o login de fora da lista recebe 403 `ip_recusado` antes da senha, e uma sessão já aberta que chegue de fora da lista também recebe 403 `ip_recusado` em `/eu`, na nova confirmação de senha e em qualquer rota futura do `admin.`. O 403 **não apaga a sessão**: ao voltar para um IP da lista, o mesmo cookie volta a valer. Sair (`DELETE /sessao`) funciona de qualquer IP. O `suporte.` nunca confere a lista. Lista vazia não filtra (em produção a configuração a exige, e lista vazia ou só com separadores é recusada na partida, ARES-QA-080). O texto "chave física" da tela de entrar sai. | TOTP em F1-T3 e F1-T4; `ADMIN_IPS` em F1-T4 (configuração) e F1-T6 (conferência); PLAN-010-REMEDIATION R3 (`sessao_da_area`); texto de `entrar.astro` em F1-T9 | 03/12/2026, o dono (conferência a cada pedido: decisão de 03/12/2026, registrada em 04/12/2026) | Feita: só app autenticador (`98b8864`, `cab04d5`), texto de chave física retirado da tela (`1476825`) e, em 04/12/2026, `ADMIN_IPS` a cada pedido (`2bd220f`, corrige a ARES-QA-071). **Verificada no REVIEW-017 (6 corrigidas verificadas, 3 concordâncias cada).** No ciclo 2, lista vazia ou só com separadores passou a ser recusada em produção (`63d08ad`, ARES-QA-080; verificada no REVIEW-018, 3 concordâncias). |
| D-08 | Motivo no corpo da requisição | O motivo vai no corpo do pedido, não no cabeçalho `X-Motivo` (acentos e travessões em cabeçalho são frágeis). `X-Motivo` sai da sessão e do CORS. | F1-T6 | 03/12/2026, o dono | Feita: `X-Motivo` removido da sessão e do CORS (`8833ad8`); ficha ARES-QA-058. |
| D-12 | Um login para as duas áreas (07/12/2026) | As áreas `suporte.` e `admin.` **continuam separadas**, mas a pessoa entra **uma vez** (e-mail, senha e segundo fator) e **escolhe em qual área entrar**. Só o Admin vê a escolha do `admin.`; Suporte e Financeiro entram direto no `suporte.`. A lista de IPs (`ADMIN_IPS`) continua valendo a cada pedido do `admin.`, e a reautenticação de 5 minutos continua por área (a D-15 a trocou por confirmação em cada ação). Muda o "um login em cada" da D-01. O "Ver como" das telas de exemplo não é login: é ferramenta de revisão, só no `astro dev` sem a API. | Plano novo (o PLAN-012 está travado): sessão e cookies entre as duas áreas, tela de escolha, testes da matriz e das corridas do login | 07/12/2026, o dono ("separadas, mas a pessoa consegue escolher em qual acessar com um mesmo login") | Feita em 10/12/2026 (PLAN-014): API no C8 (`0ceb504`, bilhete de uso único, `POST /equipe/v1/sessao/area`, resgate público `/sessao/area/resgate`, Sair encerra as duas áreas, migração 14) e telas no C9 (`5aff26a`, escolha da área depois do login, "Trocar de área"). Conferida pelo dono no P5 em 10/12/2026. A reautenticação de 5 minutos saiu com a D-15. A troca precisa de `PUBLIC_EQUIPE_SUPORTE_URL` e `PUBLIC_EQUIPE_ADMIN_URL` no site. |
| D-15 | Senha e código em toda ação que muda algo (07/12/2026) | Toda ação da equipe que **muda** algo (aprovar e recusar reembolso, encerrar sessões, desbloquear, trocar fator, convidar, excluir, arquivar e as que vierem) pede **senha e código do app na hora**, **sem a janela de 5 minutos** de hoje. Leituras não pedem (continuam auditadas). Efeito conhecido: cada código do app vale uma vez, então duas ações em menos de 30 s fazem esperar o próximo código. A confirmação continua no servidor (nada no navegador decide). | Plano curto (PLAN-014) logo depois do PLAN-012, junto com a D-12 e a D-14 | 07/12/2026, o dono, depois do P2 ("quero que seja necessário colocar o código e senha em tudo que eu for mexer, excluir, arquivar e etc") | Feita em 10/12/2026 (PLAN-014): API no C6 (`d1a4b4c`, senha e código no corpo de toda ação que muda algo, sem janela, `exige` recusa por padrão) e telas "Confirme que é você" por ação no C7 (`7d6b407`, com a ARES-QA-112). Conferida pelo dono no P4 em 09/12/2026. No P2, a segunda aprovação passou sem pedir de novo por causa da janela de 5 minutos (`audit/evidence/api-tests/plan012/20261207-1735-manual-reembolsos.md`); isso não acontece mais. |
| D-16 | Tela de registros para verificação (07/12/2026) | A tela Auditoria do `admin.` (hoje exemplo, tela 10 do PLAN-011) passa a ler a **auditoria real**: quem, quando, o quê, em qual cliente ou pedido, com filtros por pessoa, ação, cliente e data, e um botão **"Conferir a cadeia"** que diz se alguma linha foi apagada ou alterada (cadeia de hashes que já existe). Só o Admin no `admin.`; abrir a tela também gera linha. | Plano curto (PLAN-014) logo depois do PLAN-012 (antecipa a parte de Auditoria do PLAN-015) | 07/12/2026, o dono ("crie um sistema de logs para verificação") | Feita em 09/12/2026 (PLAN-014): API no C4 (`e563dc8`, filtros, conferência da cadeia, migração 13) e tela Auditoria real no C5 (`1a51937`). Conferida pelo dono no P3. Os registros são gravados desde o PLAN-010 (tabela `auditoria`). |
| D-14 | Tela de entrar da equipe: contorno e texto do erro (07/12/2026) | Dois ajustes vistos pelo dono no P2. (1) O contorno de foco dos campos (3 px mais 2 px de afastamento, de `forms.css`) quase encosta no rótulo ou no botão de baixo: o contorno passa a ficar colado à borda do campo, só nesta tela, sem mexer no `global.css`. (2) O erro único do login deixa de citar o e-mail: **"Não deu para entrar com esses dados. Confira e tente de novo."** Continua **o mesmo texto** para e-mail inexistente, senha errada e código errado (nada revela o que foi acertado), e o erro continua aparecendo só no passo 2, de propósito. | Plano curto (PLAN-014) logo depois do PLAN-012, junto com a D-12 (que já mexe nesta tela) | 07/12/2026, o dono ("a outline entra em outro campo"; "quando erro a senha ou o código fala sobre e-mail também") | Feita em 09/12/2026 (PLAN-014, C2 `6483629`). Conferida pelo dono no P1. A mensagem vem da API (`_credenciais_invalidas` em `api/app/servicos/identidade_equipe.py`); os testes que conferem o texto mudaram junto, por decisão do dono. |
| D-13 | Contas da equipe pela tela, não pelo terminal (07/12/2026) | O dono não quer criar conta, cadastrar o app autenticador, desbloquear nem trocar o segundo fator pelo terminal. Na tela do `admin.` (Equipe e papéis): **convidar** por link (a pessoa abre o link, cria a senha e lê o QR na própria tela), **desbloquear**, **trocar o segundo fator** de alguém, **trocar a própria senha** (QA-083) e remover. O login já é pela tela (`/equipe/entrar`). **A decidir no plano:** como nasce o primeiro Admin sem terminal (cada opção tem risco: uma tela "criar o primeiro Admin" aberta ao público deixa o primeiro que chegar virar Admin). | PLAN-015 (Equipe e papéis real), junto com a D-12 | 07/12/2026, o dono ("queria uma interface no Órbita para isso") | Decidida, não feita. Hoje continuam os comandos `primeiro-admin`, `resetar-fator` e `desbloquear`. |
| D-11 | Cores de situação das telas da equipe (Q-P7, PLAN-011) | **Opção A:** tokens semânticos `--warn`, `--danger` (vermelho) e `--info`, definidos **só no escopo da equipe** (`src/styles/equipe.css`, sob `.eq`), nunca em `tokens.json`/`tokens.css`. Perigo continua com texto e marcador de forma, nunca só cor. Promover os três tokens ao design system fica como decisão futura, separada. | PLAN-011, tela 1 (`/equipe/componentes`) | 04/12/2026, o dono | Feita no código da tela 1. Promoção ao design system: pendente. |

## 2. Decisões do plano (DN-01 a DN-14, "Aceito todas")

O dono aceitou as 14 recomendações do rascunho do plano, em bloco, em 03/12/2026. Os valores abaixo são os que o PLAN-010
adotou (seção 14). A coluna "Muda por configuração?" diz se dá para ajustar sem mexer no código.

| # | Tema | Valor adotado, na prática | Onde entra | Muda por configuração? | Situação |
|---|---|---|---|---|---|
| DN-01 | Formato de erro da API do cliente | **Aditivo:** todo erro ganha `detail.codigo` e `detail.mensagem`, e as chaves antigas continuam, para não quebrar o site. A migração completa só com uma versão nova da API. | F0-T3 | Não | Feita na API do cliente e na da equipe (`d7e1dc5`). |
| DN-02 | Segredo do app autenticador | Não fica no banco: é calculado a partir de `EQUIPE_CHAVE_TOTP` e de um sal por pessoa. Trocar a chave obriga todos a recadastrar o app. | F1-T3 e F1-T4 (tabela na F1-T1) | A chave (ambiente) | Feita: segredo derivado, tabela `equipe_fator` (`5d66df5`, `98b8864`, `cab04d5`). |
| DN-03 | Como o TOTP é feito | Só com a biblioteca padrão do Python (sem dependência nova), conferido pelos vetores de teste da RFC 6238. | F1-T3 | Não | Feita: TOTP só com a biblioteca padrão, vetores da RFC 6238 (`98b8864`). |
| DN-04 | Login | **Uma requisição** com e-mail, senha e código (ou código de recuperação). A tela pode mostrar duas etapas. | F1-T4 e F1-T6 | Não | Feita: `POST /equipe/v1/sessao` decide tudo num pedido (`cab04d5`, `8833ad8`). |
| DN-05 | Primeiro Admin | Criado **no terminal** (comando `primeiro-admin`); o convite pela tela fica para a Fase 3. A tabela de convites já nasce na migração 11. | F1-T5 (comando), F1-T1 (tabela); convite web na Fase 3 | Não | Feita: `primeiro-admin` e `resetar-fator` (`690c516`); **nunca rodados contra banco e chave reais**. Convite web na Fase 3. |
| DN-06 | Lista de senhas vazadas | **Arquivo de dados** no repositório (`api/app/dados/senhas-comuns.txt`), pequeno (no máximo 10 000 linhas), com fonte e licença no cabeçalho; não é dependência. Senha de 12 a 128 caracteres, sem conter o e-mail nem o nome. Fonte e licença estão no cabeçalho do arquivo. | F1-T4 | Caminho fixo | Feita: `senhas-comuns.txt` com 1197 entradas (SecLists, MIT), aprovada pelo dono (`cab04d5`); limite conhecido na ARES-QA-056. |
| DN-07 | `ADMIN_IPS` | Faixas de IP (CIDR) separadas por vírgula. Obrigatória em produção; vazia só no desenvolvimento. | F1-T4 e F1-T6 | Sim (ambiente) | Feita: configuração e conferência antes da senha (`cab04d5`, `8833ad8`). |
| DN-08 | Prefixo da API da equipe | `/equipe/v1`; a rota antiga `/equipe/eu` é removida. | F1-T6 | Não | Feita: rotas em `/equipe/v1`, `/equipe/eu` removida (`8833ad8`). |
| DN-09 | Limites de tentativas (reescrita em 04/12/2026, ver 3.1; ciclo 2 em 04/12/2026, ver 3.2) | **Por IP:** 20 tentativas em 15 minutos; resposta 429 genérica, que não diz o tempo restante (como antes). **Por conta:** 5 erros em 15 minutos bloqueiam a conta por 15 minutos **só para a rede de origem de quem errou** (/24 no IPv4, /64 no IPv6; endereço IPv4 mapeado conta como IPv4), e o bloqueio vale por área (`suporte.` e `admin.` separadas). Quem tenta de outra rede continua entrando com a senha certa. Um **teto por conta e área** (`EQUIPE_ALERTA_CONTA`, padrão 20 em 15 minutos, somando todas as redes) **só avisa** os Admins e **nunca bloqueia**. `ADMIN_IPS` não isenta ninguém do bloqueio. A resposta do bloqueio é a mesma da senha errada. **Segundo fator (ciclo 2, ARES-SEC-047):** com a senha certa, **10 tentativas** de segundo fator recusado em 15 minutos (`EQUIPE_LIMITE_FATOR`, padrão 10) bloqueiam a conta e a área em **todas as redes** por `EQUIPE_BLOQUEIO_S` (900 s), com o mesmo 401. Só conta a senha certa com TOTP errado ou fora de formato, código de recuperação errado ou fora de formato, passo repetido ou corrida perdida (na reautenticação, o TOTP errado na área da sessão). Senha errada nunca conta e acerto não zera o contador. | F1-T4; PLAN-010-REMEDIATION R2; PLAN-010-REMEDIATION-2 R1 | Sim (ambiente: `EQUIPE_ALERTA_CONTA`, `EQUIPE_LIMITE_FATOR`, e os limites e janelas já existentes) | Feita em duas etapas: por conta e por IP (`cab04d5`, `e694818`) e, em 04/12/2026, por conta, área e rede (`e82d63e`, corrige a ARES-SEC-046); em 04/12/2026 (ciclo 2), o limite do segundo fator (ARES-SEC-047, commit `b1a7af5`), **verificada no REVIEW-018 (3 concordâncias)**; a diferença de tempo que ele achou (ARES-SEC-048) teve a causa raiz corrigida no ciclo 3 (`8eb6626`); o resíduo que o REVIEW-019 mediu foi aceito pelo dono em 04/12/2026. |
| DN-10 | Alertas por e-mail na Fase 1 (reescrita em 04/12/2026, ver 3.1; ciclo 2 em 04/12/2026, ver 3.2) | Dois alertas, mais um aviso de teto, todos aos Admins: (1) bloqueio por tentativas, **no máximo um e-mail por conta e área em cada janela** (decisão D-R3: antes saía um por bloqueio, e muitas redes errando geravam uma enxurrada), com **uma linha de auditoria a cada bloqueio**; (2) uso de código de recuperação; (3) aviso do teto por conta (`equipe_alerta`), um por janela, sem bloquear, com a auditoria `alertou_tentativas`; (4) **bloqueio do segundo fator** (ciclo 2, D-R11), só aos Admins, com a auditoria `bloqueou_conta_fator` e o e-mail `equipe_bloqueio_fator`, que diz que a senha provavelmente é conhecida por outra pessoa e não sugere trocar a senha, porque a equipe não tem troca de senha até a Fase 3. Os textos não levam o e-mail digitado, o IP nem o código. Os demais alertas ficam para depois. | F1-T4; PLAN-010-REMEDIATION R2 | Não | Feita: os dois alertas (`cab04d5`) e, em 04/12/2026, a regra de um e-mail por janela e o aviso do teto (`e82d63e`) e o aviso do bloqueio do segundo fator (ciclo 2, commit `b1a7af5`), **verificado no REVIEW-018 (3 concordâncias)**; SEC-048 com a causa raiz corrigida no ciclo 3 (`8eb6626`) e o resíduo de tempo do REVIEW-019 aceito pelo dono em 04/12/2026. |
| DN-11 | Telas da equipe na Fase 1 | O formulário de entrar e a moldura falam com a API real **só se** `PUBLIC_EQUIPE_API_URL` existir; sem ela continuam maquete. | F1-T9 | Sim (ambiente) | Feita: `PUBLIC_EQUIPE_API_URL` (`1476825`); **não testada em navegador**. |
| DN-12 | Guarda de tentativas e bloqueios | 30 dias; a rotina de limpeza apaga o que passar disso (a auditoria continua com 5 anos). | F1-T4 (limpeza em `rotinas.py`) | Sim (ambiente) | Feita: 30 dias e limpeza em `rotinas.py` (`cab04d5`). |
| DN-13 | Várias sessões da mesma pessoa | Permitidas. A lista e o encerramento pela tela ficam para a Fase 3. | F1-T4 e F1-T6; tela na Fase 3 | Não | Feita: várias sessões permitidas (`cab04d5`); a tela é da Fase 3. |
| DN-14 | Banco compartilhado entre os processos | Registrado como risco **futuro**: o processo do cliente consegue escrever nas tabelas da equipe. Decidir antes de ir para produção. | Ficha em `registro.json` na F1-T10 | — | Ficha feita: ARES-QA-059, `futura`. A decisão continua em aberto. |

## 3. O que já vale hoje (Fase 0 e Fase 1)

- Duas instâncias da API no mesmo arquivo de banco: seguras **para as migrações** (`BEGIN IMMEDIATE` com releitura) e
  **para a cadeia de auditoria** (gravação atômica), quando F0-T1 e F0-T2 estiverem concluídas e testadas. O resto
  (limitadores de tentativas do cliente, SEC-024) continua por processo. Ver `backend-e-seguranca.md`, ponto S11.
- Nenhuma decisão acima mudou o que o cliente vê.
- Fase 1 no código: login da equipe em `/equipe/v1`, cookie e bloqueio por área, comandos `primeiro-admin` e
  `resetar-fator`, matriz de acesso testada (`e694818`) e a tela de entrar ligada à API (`1476825`). Detalhe em
  [admin.md](admin.md), seção 9. Ainda **sem teste em navegador**. A revisão de segurança do ciclo 1 da remediação
  (REVIEW-017) verificou as 6 corrigidas, com 3 concordâncias cada; SEC-047, QA-080 e QA-082 foram corrigidas no ciclo 2 e a
  verificação do REVIEW-018 confirmou as três, com 3 concordâncias cada. A SEC-048, achada nele, teve a causa raiz corrigida no ciclo 3
  (`8eb6626`); o REVIEW-019 confirmou a correção com uma célula de tempo fora do critério, e o dono aceitou o resíduo em 04/12/2026.

### 3.1 O que mudou em 04/12/2026 (remediação do PLAN-010, ciclo 1)

As linhas DN-09, D-07 e DN-10 foram reescritas porque o REVIEW-016 achou, e o ciclo 1 corrigiu, quatro pontos:

- **ARES-SEC-046 (muda a DN-09):** o bloqueio por conta não dependia de quem errava, então um anônimo que soubesse o e-mail de
  um membro o mantinha bloqueado no `suporte.`. Agora o bloqueio é por conta, área e rede de origem, e um teto por conta só
  avisa.
- **D-R3 (muda a DN-10):** no máximo um e-mail de bloqueio por conta e área em cada janela, com auditoria a cada bloqueio.
  Era o padrão do plano, que o dono aceitou ao aprovar o PLAN-010-REMEDIATION (03/12/2026). Isso é uma decisão de desenho,
  não um aceite de risco: este ciclo não registra nenhum `aceito risco`.
- **ARES-QA-071 (muda a D-07):** `ADMIN_IPS` passou a valer em todo pedido do `admin.`, não só no login.
- **ARES-QA-070 (saída de emergência):** o comando `python -m app.equipe.comando desbloquear --email E`, no servidor,
  destrava a conta nas duas áreas e em todas as redes e audita `desbloqueou_conta`. Quem errou pode bloquear de novo: é uma
  saída de emergência, não a correção da ARES-SEC-046.

### 3.2 O que mudou no ciclo 2 (04/12/2026, PLAN-010-REMEDIATION-2)

As linhas DN-09 e DN-10 ganharam o limite do segundo fator (ARES-SEC-047, achada no REVIEW-017). Ao aprovar o
PLAN-010-REMEDIATION-2, o dono escolheu **D-R7 = 10** tentativas em 15 minutos (`EQUIPE_LIMITE_FATOR`) e aceitou os demais
padrões do plano (D-R8 a D-R11: bloqueio por conta e área em todas as redes por 900 s, acerto não zera o contador, o que
conta como recusa, aviso só aos Admins). São **decisões de desenho, não aceite de risco**: este ciclo não registra nenhum
`aceito risco`. O resíduo (Q1) segue aberto: quem tem a senha pode trancar o membro a cada janela, e a equipe não tem troca
de senha até a Fase 3; a saída é o `desbloquear` e o aviso aos Admins. A ficha ARES-QA-083 pede decidir se a troca de senha
vem antes do uso real. O ciclo 2 também corrigiu a ARES-QA-080 (`ADMIN_IPS` só com separadores, `63d08ad`) e a ARES-QA-082
(preflight da API do cliente sem cabeçalhos de segurança, `1f3a176`). O REVIEW-017 verificou as 6 corrigidas do ciclo 1, com 3
concordâncias cada; o REVIEW-018 verificou a SEC-047, a QA-080 e a QA-082, com 3 concordâncias cada.

### 3.3 O que mudou em 04/12/2026 (remediação do PLAN-010, ciclo 3)

O REVIEW-018 achou a ARES-SEC-048: o 401 de quem acertava a senha e errava o código demorava 1,6 a 2,0 ms a mais que o de quem
errava a senha, porque só esse caminho gravava uma linha na finalização. No PLAN-010-REMEDIATION-3 o dono pediu um ciclo
enxuto (só a SEC-048 e a documentação, para as telas da Fase 2 e da Fase 3 começarem) e aceitou os padrões D-R13 a D-R15: linha
provisória na fase 1, fechada na fase 3 por um `UPDATE` ou um `DELETE`, e os eventos que fazem cair um limite continuam
escrevendo mais, por desenho. Na SEC-048, a causa raiz foi corrigida em `8eb6626`. O REVIEW-019 confirmou a correção (invariante de linhas 3/3, 8 de 9 células de tempo) e achou um resíduo: a célula R x W da rodada 3 não passou, e a fase 3 ainda roda comandos só no caminho da senha certa (QA-087). O dono também
deixou a QA-084, a QA-085 e a QA-086 **fora do ciclo 3, para depois das telas**; as fichas ficam abertas. D-R8, DN-09 e DN-10 não
mudaram: o orçamento do segundo fator continua por conta e área. O dono aceitou o resíduo da SEC-048 em 04/12/2026 (motivo na ficha). O aceite não cobre a medida só em processo: o comportamento pela rede segue sem medida.

## 4. O que só o dono faz

Estes atos cabem ao dono pelas regras do ARES. O assistente não os executa nem digita senha ou chave.

1. **Aprovar planos**, digitando sozinho numa linha `aprovo PLAN-NNN`. Sem isso, o código não muda.
2. **Criar `EQUIPE_CHAVE_TOTP`** (pelo menos 32 caracteres) no arquivo de ambiente da API e guardar uma cópia fora do
   servidor. Perder a chave obriga a recadastrar o app de todos.
3. **Rodar `python -m app.equipe.comando primeiro-admin`** no próprio terminal: ele digita a própria senha, cadastra o app
   lendo o QR e guarda os 10 códigos de recuperação. O comando recusa se já houver Admin ativo.
4. **Rodar `resetar-fator`**, se ficar sem celular e sem códigos (o Admin único), e **`desbloquear --email`**, se a conta
   ficar bloqueada por tentativas erradas.
5. **Informar os IPs** que entram em `ADMIN_IPS` (casa e escritório) e, em produção, configurar o proxy de forma
   confiável.
6. **Autorizar cada push** e a republicação do guia e do painel de segurança nos links do claude.ai.
7. **Testar à mão** as telas da equipe nas portas 4322 e 4323 (F1-T9).
8. **Aceitar riscos** (`aceito risco ARES-SEC-NNN <motivo>`), desbloquear, pausar ou abortar execuções do ARES.
9. **Pareceres externos:** o do jurídico sobre os motivos de recusa de reembolso (D-04).

## 5. Decisões ainda em aberto

- D-06 (upgrade de plano, QA-008).
- Promoção de `--warn`, `--danger` e `--info` ao design system (D-11 decidiu só o escopo da equipe).
- Domínio definitivo, hospedagem e SMTP de produção; topologia final dos hosts da API e das telas da equipe.
- Quais números o Suporte vê fora do Painel (o Painel inteiro é só do Admin).
- DN-14, até antes da produção.
- MD-15 (a que sistema "DT" se refere), antes do PLAN-016.

## 6. Respostas do dono ao Mapa de Design da Equipe (MD-1 a MD-22)

Fonte: artefato "Mapa de Design da Equipe", aba "Decisões do dono", respostas salvas pelo dono em **02/12/2026** e
lidas em 07/12/2026; cópia literal em `audit/reports/RESPOSTAS-decisoes-design-equipe.md` (fora do projeto, na pasta do
ARES). O prefixo **MD** evita confusão com D-01 a D-11 acima, que são outra numeração. **Todo plano novo da equipe
(PLAN-013 em diante) parte destas respostas.** Onde uma resposta muda algo já construído ou aprovado, a mudança só entra
por um plano novo aprovado pelo dono (o PLAN-012 está travado).

**Numeração dos planos (08/12/2026, Q-02 do PLAN-013).** O número PLAN-013 ficou com a correção da ARES-SEC-049 e da
ARES-QA-110 (achados do REVIEW-021). O plano curto com MD-2, D-12, D-14, D-15 e D-16 é o **PLAN-014**, e os planos da equipe
andaram dois números: Equipe e papéis (D-13) **PLAN-015**, Chamados **PLAN-016**, Painel **PLAN-017**, builds e produção **PLAN-018**.
**Roteiro de 09/12/2026 (pedido do dono):** depois do Painel vêm **PLAN-018** Asaas real (sandbox, segurança máxima), **PLAN-019**
revisão completa de design e UX e **PLAN-020** deploy e produção (o antigo "builds e produção"). Esboço em `docs/planos-finais.md`.
Onde o PLAN-014 (travado) diz "até o PLAN-018", leia o plano de produção, agora PLAN-020.

| # | Pergunta | Resposta do dono (resumo) | Situação hoje | Para onde vai |
|---|---|---|---|---|
| MD-1 | Ações perigosas no `suporte.` ou só no `admin.` | Automatizar o que der; a pessoa só confere. | Compatível com D-01 e D-02: a rotina aprova por prazo os pedidos comuns; a separação de áreas fica. | Sem mudança. |
| MD-2 | Quem vê o quê | Suporte vê nome, e-mail e ID, **sem** dados pessoais nem de pagamento, mas vê a **situação de quitação** (data de pagamento da fatura, pendência, em dia, suspensa). Financeiro vê tudo da assinatura. Admin vê tudo. | **Feito em 09/12/2026 (PLAN-014, C3 `aece9a8`, conferido pelo dono no P2):** o Suporte não recebe mais o documento mascarado e vê a situação de quitação, sem valor, forma de pagamento, QR, linha digitável nem link. Antes conflitava com o C3 do PLAN-012. | **Decidido em 07/12/2026:** plano curto (PLAN-014) logo depois do PLAN-012, só para a matriz (`servicos/permissoes.py`) e a ficha do Suporte: sai o documento mascarado, entra a situação de quitação sem valor, QR, linha digitável nem link de pagamento. |
| MD-3 | Reembolso parado em revisão manual | Prazo do reembolso **não é definido agora** (depende da forma de pagamento e dos bancos). **Lembrete diário** à equipe responsável e aos Admins dos pedidos abertos há mais de 2 dias. | D-03 continua (revisão manual nunca é aprovada sozinha). O "até 2 dias úteis" da D-03 deixa de ser prazo fixo. O lembrete não existe. | Lembrete diário: plano próprio depois do PLAN-012 (rotina + e-mail, horário da MD-17). |
| MD-4 | Recusar por uso dentro dos 7 dias | **Não recusa por uso.** Quem pediu reembolso depois de **mais de 4 dias de uso** fica com o CPF bloqueado para assinar de novo pelo site; ao tentar, vê "ocorreu um erro, entre em contato pelo e-mail X". | Confirma D-04 (sem motivo "uso"). O bloqueio de CPF não existe. | Plano próprio na API do cliente (Checkout). E-mail da mensagem: **suporte@orbitafiscal.com.br** (decidido em 07/12/2026; provisório até comprar o domínio). Vale passar pelo jurídico junto com a D-04. |
| MD-5 | Auditar toda leitura | Sim, tudo registrado. | Feito (D-05; leituras do C3 e do C5 auditadas). | Sem mudança. |
| MD-6 | Troca para plano mais caro no meio do mês | Sem resposta. | D-06 continua em aberto; sem botão "trocar plano". | Em aberto. |
| MD-7 | Chave física e IPs do `admin.` | Sem resposta no artefato. | Coberta pela D-07 (03/12/2026). | Sem mudança. |
| MD-8 | Motivo no corpo ou em `X-Motivo` | Sem resposta no artefato. | Coberta pela D-08 (03/12/2026). | Sem mudança. |
| MD-9 | Suspender conta cancela a cobrança no Asaas? | Sem resposta. | Não construído. | PLAN-015 (suspender): perguntar ao dono antes; padrão do documento: não cancelar sozinho. |
| MD-10 | Aprovar pelo celular, recusar só no computador | **Tudo no computador.** | O PLAN-012 tem o padrão "recusar só no computador" (só visual; o servidor não confere o aparelho). | **Decidido em 07/12/2026:** aplicar no C7 do PLAN-012, registrado como desvio do plano. No celular, a tela de Reembolsos mostra fila e detalhe sem Aprovar nem Recusar, com o aviso "Decida no computador". Continua só visual (o servidor não confere o aparelho). |
| MD-11 | Três cores novas de aviso | Aprovado. | Feito no escopo da equipe (D-11). A promoção ao design system fica pendente. | Promoção: decisão futura. |
| MD-12 | Suporte vê quantas pessoas estão online | Pode ver os online. | **Conflita com o padrão do PLAN-011** (total não mostrado no Início do Suporte). | Início real do Suporte (PLAN-016). **Decidido em 07/12/2026:** o Suporte vê **só o total**; a lista com nomes continua só do Admin. |
| MD-13 | Números do Painel | Primeira versão com **"-"** onde ainda não há dado; a ligação com tabelas e APIs vem depois. | O exemplo do PLAN-011 mostra "a definir". | PLAN-017 (Painel real): "-" no lugar de "a definir". |
| MD-14 | Oferta de retenção | **Sem oferta.** O cliente só confirma que quer cancelar. | Feito: o Portal não tem oferta, e a equipe não tem "Fazer oferta". | Sem mudança. |
| MD-15 | Situações dos chamados | "Similar ao do DT". | Não construído. | PLAN-016 (Chamados). **A decidir:** a que sistema "DT" se refere. |
| MD-16 | Pedido LGPD "quem acessou meus dados" | Já está nos termos de privacidade. | Texto legal existente (rascunho, revisão jurídica pendente). | Sem tela nova. |
| MD-17 | Horário e fuso | America/Sao_Paulo, 9h às 18h em dias úteis, ajustável. | As telas usam o fuso de São Paulo; a rotina de prazo usa a data do servidor (ARES-QA-100). | Lembretes e alertas novos (MD-3) seguem esse horário; a QA-100 é resolvida no plano de produção (PLAN-018). |
| MD-18 | Versão das rotas e endereços | Fazer como achar melhor; ajustar depois. | Feito: `/equipe/v1` (DN-08). Endereços definitivos com a hospedagem. | PLAN-018. |
| MD-19 | Entrada de e-mail (IMAP ou webhook) e envio em produção | Decidir depois do e-mail organizacional. | Em aberto. | PLAN-016 (Chamados) espera essa decisão. |
| MD-20 | Senhas vazadas: lista local ou consulta externa | Lista local **e** exigir letra maiúscula, número e símbolo. | A lista local existe (DN-06). A exigência de maiúscula, número e símbolo **não existe** (`validar_senha_nova` só confere tamanho, e-mail, nome e lista). | PLAN-015, junto com a troca de senha da equipe (QA-083). Vale para senha nova; senhas já criadas continuam até a troca. |
| MD-21 | Clientes e Reembolsos antes de Chamados | Sim. | Feito: é o PLAN-012. | Sem mudança. |
| MD-22 | Quem confere a revisão manual até a tela existir | Não se aplica: a revisão manual **não vai ao ar antes da tela de Reembolsos**. | Coerente com o PLAN-012: as telas reais só saem do desenvolvimento no PLAN-020 (produção, antes PLAN-018). | PLAN-020: a revisão manual e a tela de Reembolsos vão ao ar juntas. |
