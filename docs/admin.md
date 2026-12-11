# Administração da Órbita: plano

Documento de planejamento da área de administração (item 52), aberto em 27/11/2026. Detalha a parte de admin de
[suporte-e-admin.md](suporte-e-admin.md); o suporte está em [suporte.md](suporte.md). A estrutura das telas para
discussão está em `/equipe` (só no `astro dev`). **Situação em 03/12/2026 (PLAN-010, Fase 0 e Fase 1, commit `1476825`):**
existem a base (API da equipe em processo separado, auditoria só de inserção) e o **login da equipe**: rotas `/equipe/v1`,
senha mais código do app autenticador (TOTP), sessão e cookie por área, tabela de permissões, bloqueios, comandos
`primeiro-admin` e `resetar-fator` e a tela de entrar ligada à API quando `PUBLIC_EQUIPE_API_URL` existe. **Ainda não
existem** as telas de trabalho (clientes, reembolsos, auditoria, equipe), o convite por link e a troca de senha: são as
Fases 2 e 3. O que foi construído **não foi testado num navegador nem com a API ao vivo**, e a revisão de segurança do
ciclo 1 da remediação (REVIEW-017) verificou as 6 correções, com 3 concordâncias cada; SEC-047, QA-080 e QA-082 foram
corrigidas no ciclo 2 e verificadas no REVIEW-018 (3 concordâncias cada); a SEC-048, achada nele, teve a causa raiz corrigida no ciclo 3 (`8eb6626`). O REVIEW-019 confirmou a correção (invariante de linhas 3/3, 8 de 9 células de tempo; a célula R x W da rodada 3 não passou) e o dono aceitou o resíduo em 04/12/2026. A medida foi só em processo: o comportamento pela rede segue sem medida e não está coberto pelo aceite. As decisões de 03/12/2026 estão em [decisoes-admin-suporte.md](decisoes-admin-suporte.md).

---

## 1. Decisões tomadas (27/11/2026)

| Tema | Decisão |
|---|---|
| Endereço | **Subdomínios próprios**, um para cada área, quando o domínio for comprado: `admin.<domínio>` para a administração e `suporte.<domínio>` para o suporte. Nenhuma das duas abre pelo site (`<domínio>/equipe` não existe em produção). |
| Segundo fator | **App autenticador** (código de 6 dígitos, TOTP), obrigatório para toda a equipe. O código por e-mail do cliente não serve para a equipe. |
| "Entrar como o cliente" | **Não haverá.** A ficha do cliente mostra o necessário; o acesso mais perigoso fica fora do sistema. |
| Guarda da auditoria | **5 anos.** Depois disso, as linhas são apagadas por rotina mensal. |
| Onde fica cada ação (D-01, 03/12/2026) | **Reembolsos vive no `suporte.`** (Financeiro e Admin); ações de alto risco (suspender, reativar, apagar, CPF/CNPJ inteiro, equipe, auditoria, segurança, painel) só no `admin.`. O Admin usa as duas áreas, com um login em cada. |
| Quem pode o quê (D-02, 03/12/2026) | A matriz do documento de design (seção 2.2), a ser centralizada em `servicos/permissoes.py` (Fase 1). |
| Leitura sem motivo digitado (D-05) | Ver ficha, buscar e abrir chamado, pedido, auditoria ou lista nominal são **registrados sozinhos**, sem pedir motivo; retenção de 5 anos. Motivo digitado só nas escritas e no CPF/CNPJ inteiro. |
| Motivo no corpo (D-08) | O motivo vai no corpo do pedido, não no cabeçalho `X-Motivo`. |

## 2. Endereços e isolamento

| Área | Endereço | Quem entra | Cookie |
|---|---|---|---|
| Site e Portal do cliente | `<domínio>` | Clientes | `orbita_sessao` (só do domínio principal, sem `Domain=`) |
| Suporte | `suporte.<domínio>` | Suporte, Financeiro e Admin | `__Host-orbita_suporte` |
| Administração | `admin.<domínio>` | Só Admin | `__Host-orbita_admin` |

- **Cookie `__Host-`:** só vale no próprio subdomínio, sempre `Secure`, sem `Domain` e com `Path=/`. A sessão do admin
  não vai para o suporte nem para o site, e vice-versa. `SameSite=Strict` e `HttpOnly` nas duas áreas, sem `Max-Age`; o
  token nunca vai no corpo da resposta. A área do login vem da `Origin` do pedido, nunca do corpo. A topologia final dos
  cookies entre os subdomínios e o do cliente ainda precisa ser validada na produção (ARES-QA-060).
- **Um login para as duas áreas (D-12, PLAN-014, 10/12/2026).** A pessoa entra **uma vez** (e-mail, senha e código do app). O Admin
  escolhe a área depois do login (página `/equipe/entrar/area`) e pode usar "Trocar de área" no menu; Suporte e Financeiro entram
  direto no `suporte.`. As sessões e os cookies continuam **separados por área**: a troca passa por um **bilhete de uso único**, que
  vale 60 s e é pedido na área atual e resgatado na área de destino. "Sair" encerra as duas áreas do mesmo login. O `ADMIN_IPS`
  continua valendo a cada pedido do `admin.`. Como o bilhete funciona está na seção 10.2. Para a troca funcionar, o site precisa de
  `PUBLIC_EQUIPE_SUPORTE_URL` e `PUBLIC_EQUIPE_ADMIN_URL` (as mesmas origens do `SUPORTE_URL` e do `ADMIN_URL` da API); sem elas a
  troca é recusada.
- **API:** as rotas da equipe ficam num serviço separado do da API do cliente (`api/app/equipe/`, processo próprio;
  decidido em 30/11/2026). O CORS de cada área aceita só a própria origem.
- **Fora do Google e dos buscadores:** `robots.txt` com `Disallow: /`, `X-Robots-Tag: noindex` e nenhum link a partir do
  site.
- **Cabeçalhos:** CSP restrita (só scripts da própria origem, sem terceiros, sem fontes externas), `frame-ancestors
  'none'`, HSTS com `includeSubDomains` no domínio todo.
- **Lista de IPs do `admin.` (D-07, DN-07):** configuração `ADMIN_IPS`, endereços ou faixas (CIDR) separados por
  vírgula. Obrigatória em produção, e vazia ou só com separadores (por exemplo `","`) é recusada na partida (ARES-QA-080); vazia só no desenvolvimento. Com uma pessoa só, o IP de casa e do escritório bastam.
  É conferida **a cada pedido** do `admin.` (decisão do dono, "Conferir a cada pedido", ARES-QA-071): no login, antes da
  senha, e depois dele em toda chamada com sessão (`/eu`, nova confirmação de senha e as rotas futuras). IP de fora recebe 403
  `ip_recusado` sem gastar tentativa. O 403 não apaga a sessão: voltando a um IP da lista, o mesmo cookie vale de novo, e
  sair (`DELETE /sessao`) funciona de qualquer IP. O `suporte.` não confere a lista. Em produção, a API recusa subir com ela vazia. Atrás de proxy, o IP lido depende de configurar o proxy de forma confiável (risco SEC-030, ARES-QA-053).
- No desenvolvimento, as telas continuam em `/equipe` no `astro dev` (404 fora dele, ficha F-12) até os subdomínios
  existirem.

## 3. Acesso da equipe

**Contas**
- Só um Admin cria contas, por convite com link de uso único que vale 24 horas. Não há cadastro aberto. **O convite pela
  tela é da Fase 3**; a tabela `equipe_convites` já existe (migração 11).
- A primeira conta de Admin é criada por um comando no servidor (não por tela), com a senha definida pela própria
  pessoa, digitada duas vezes e sem eco: `python -m app.equipe.comando primeiro-admin --email … --nome …`. O comando recusa
  se já houver Admin ativo, mostra o QR do app e a chave em texto, só grava depois de um código válido do app e mostra uma
  vez os 10 códigos de recuperação.
- Remover alguém derruba todas as sessões dela na hora.

**Entrar**
1. E-mail e senha (de 12 a 128 caracteres, sem conter o e-mail nem o nome, e fora de uma **lista local de senhas
   comuns**: um arquivo de texto no repositório, pequeno, com fonte e licença no cabeçalho; não é uma dependência
   nem uma consulta na internet, DN-06).
2. Código do app autenticador (TOTP) **ou** um código de recuperação. No cadastro do app, a pessoa recebe **10 códigos
   de recuperação** de uso único, guardados só como hash; cada um só vale uma vez, mesmo em pedidos simultâneos. **Só app
   autenticador na v1**; chave física não existe (D-07). O mesmo código do app não vale duas vezes.
3. Sem "lembrar de mim" e sem "lembrar este aparelho".
4. **Tudo numa só requisição** (DN-04): e-mail, senha e código seguem juntos; a tela pode mostrar em duas etapas, mas a
   API só decide no fim. A resposta é igual, e a API faz a mesma escrita (uma linha e um COMMIT) em toda tentativa e o scrypt sempre roda; ainda há leituras só do caminho da senha certa (ARES-QA-087); só a tentativa que faz cair um limite faz mais (ARES-SEC-048).

**Sessão**
- 30 minutos sem uso; no máximo 8 horas. Cada login ou reautenticação gera um token novo. Sair de todos os aparelhos ao
  trocar a senha ou ser removido é da Fase 3 (hoje só o `resetar-fator` apaga as sessões da pessoa). Várias sessões da
  mesma pessoa são permitidas (DN-13).
- **Confirmação em cada ação (D-15, PLAN-014 C6 e C7, 10/12/2026).** Toda ação que muda algo (aprovar e recusar reembolso,
  encerrar sessões, e as das Fases 2 e 3: suspensão, exclusão, mudar papel, convidar, mostrar CPF/CNPJ inteiro, exportar a
  auditoria) leva a **senha e o código do app no corpo do pedido**, a cada vez, **sem janela de 5 minutos**. A tela mostra
  "Confirme que é você". Leitura não pede. A rota `POST /equipe/v1/sessao/reautenticar` continua na API, mas as telas não a usam mais
  (ficha ARES-QA-117). Efeito conhecido: cada código vale uma vez, então duas ações em menos de 30 s fazem esperar o próximo.

**Tentativas**
- 5 erros de senha ou de código por conta, **por área e por rede de origem** em 15 minutos: bloqueio de 15 minutos **só para
  aquela rede** (/24 no IPv4, /64 no IPv6) e e-mail ao Admin. Errar no `suporte.` não tranca o `admin.` (ARES-QA-050), e
  quem erra de uma rede não tranca o membro que entra de outra (ARES-SEC-046). Quem está na mesma rede continua bloqueado,
  mesmo estando em `ADMIN_IPS`. Sai no máximo um e-mail de bloqueio por conta e área em cada janela, e cada bloqueio fica na
  auditoria (DN-10).
- **Teto que só avisa:** se a soma dos erros de uma conta e área, em todas as redes, chegar a `EQUIPE_ALERTA_CONTA` (padrão
  20 em 15 minutos), os Admins recebem um e-mail por janela e a auditoria grava `alertou_tentativas`. O teto **não bloqueia**
  ninguém. O valor tem de ser maior ou igual ao limite por conta.
- **Bloqueio do segundo fator** (ARES-SEC-047): quem tem a senha certa e erra o segundo fator `EQUIPE_LIMITE_FATOR` vezes
  (padrão 10 em 15 minutos, mínimo 1) bloqueia a conta naquela área **em todas as redes** por `EQUIPE_BLOQUEIO_S` (900 s),
  com o mesmo 401 de sempre. Contam: TOTP errado ou fora de formato, código de recuperação errado ou fora de formato, passo
  repetido ou corrida perdida; na reautenticação, o TOTP errado na área da sessão. **Não contam** senha errada (por isso a
  ARES-SEC-046 continua corrigida) nem os acertos, e um acerto **não zera** o contador. Os Admins recebem um e-mail
  (`equipe_bloqueio_fator`, sem o e-mail digitado, o IP nem o código) e a auditoria grava `bloqueou_conta_fator`. O e-mail
  avisa que a senha provavelmente é conhecida por outra pessoa; não manda trocar a senha, porque a equipe ainda não tem
  troca de senha (Fase 3). Resíduo: quem tem a senha pode trancar o membro a cada janela; a saída é o `desbloquear`.
- Limite por IP guardado no banco (não na memória), para valer mesmo com a API reiniciada: 20 tentativas em 15 minutos,
  com resposta 429 genérica, que não diz quanto falta (DN-09). Os limites são configuráveis.
- Dados de tentativas e bloqueios ficam 30 dias (DN-12, configurável) e só com hash da chave, nunca o e-mail em claro.

**Perdeu o celular do app**
- Entra com um código de recuperação e cadastra o app de novo. Sem códigos, outro Admin reseta o segundo fator; com uma
  pessoa só, o reset é pelo comando no servidor `resetar-fator --email …`, que só o dono roda no próprio terminal: troca o
  segredo do app, gera novos códigos, apaga as sessões da pessoa e grava na auditoria. Aceita qualquer pessoa ativa da
  equipe, não só Admin (ARES-QA-065). O primeiro Admin é criado por `primeiro-admin`, também no terminal (DN-05); o convite
  pela tela fica para a Fase 3. Os comandos recusam rodar sem `EQUIPE_CHAVE_TOTP` válida.
- **Conta bloqueada por tentativas erradas:** o comando no servidor `python -m app.equipe.comando desbloquear --email …`
  (só o dono, no próprio terminal) apaga os bloqueios e as tentativas da conta nas **duas áreas e em todas as redes** e grava
  `desbloqueou_conta` na auditoria. Também apaga o bloqueio do segundo fator (`EQUIPE_LIMITE_FATOR`, ARES-SEC-047), que
  vale em todas as redes, e o contador dele. Quem vir o e-mail `equipe_bloqueio_fator` deve falar com a pessoa antes de
  desbloquear, porque a senha dela pode estar com outra pessoa. Não pede senha nem código, não mostra o e-mail e **não mexe** no segundo fator, nos
  códigos, nas sessões, no limite por IP nem em outras contas. Quem errou pode bloquear de novo: é uma saída de emergência,
  não a correção do bloqueio (ARES-QA-070).

## 4. Telas da administração

| Tela | O que mostra | Ações (todas com motivo e auditoria) |
|---|---|---|
| **Painel** | Assinantes por plano, novos e cancelados no mês, receita do mês, reembolsos, plugins ativos, online agora e gráfico de 24 h | Nenhuma |
| **Clientes** | A mesma busca do suporte (e-mail completo ou id) e a ficha completa: assinatura, faturas, histórico de planos, foto de uso do plugin, CPF/CNPJ mascarado | Mostrar CPF/CNPJ inteiro, suspender, reativar, apagar conta |
| **Assinaturas** | Lista com filtros (plano, situação, forma de pagamento) | Suspender, reativar, trocar plano a pedido |
| **Reembolsos** | **Mora no `suporte.`** (D-01); aqui, no `admin.`, há só um link para lá. Pedidos em análise (suporte-e-admin.md, seção 8) | Aprovar, recusar com motivo da lista, oferta (Financeiro e Admin, no `suporte.`) |
| **Equipe e papéis** | Quem tem acesso, papel, segundo fator, último acesso | Convidar, mudar papel, remover, resetar segundo fator |
| **Auditoria** | Toda ação e toda tela aberta pela equipe, com filtro por pessoa, cliente, ação e data | Exportar CSV (gera linha na própria auditoria) |
| **Segurança** | Tentativas de login da equipe, bloqueios, sessões abertas, avisos de configuração da API, versões das dependências e link para o registro de vulnerabilidades | Encerrar sessões da equipe |
| **Conteúdo** | Novidades da base e avisos que aparecem no Portal (hoje em `src/data/novidades.ts`) | Publicar e despublicar aviso |

O Admin também abre o `suporte.` (fila e chamados) com a mesma conta, entrando lá.

## 5. Auditoria

- Uma linha por tela aberta e por ação: quando, quem (id e papel), o quê (`ver_ficha`, `mostrar_documento`,
  `aprovar_reembolso`, `mudar_papel`…), sobre quem (id do cliente, nunca o e-mail), motivo (obrigatório nas ações
  sensíveis), de onde (IP e aparelho).
- **Só inserção:** a API não tem rota de edição nem de exclusão; o usuário do banco que a API usa não tem permissão de
  `UPDATE` nem de `DELETE` nessa tabela (quando for PostgreSQL). Cada linha guarda o hash da anterior, para mostrar se
  alguma sumiu.
- **Dado pessoal da equipe (LGPD):** IP e aparelho de quem usa a área da equipe são gravados na sessão e na auditoria
  com finalidade de **segurança** (saber quem entrou e de onde). A auditoria guarda o id da pessoa, nunca o e-mail
  digitado no login. Retenção: 5 anos na auditoria (D-05); 30 dias para tentativas e bloqueios (DN-12).
- **5 anos de guarda**; a rotina mensal apaga só o que passou disso.
- Atende o pedido do cliente pela LGPD de saber quem acessou os dados dele.

## 6. Alertas para o Admin

**Na Fase 1 (DN-10) saem só dois, e já estão feitos:** bloqueio por tentativas erradas e uso de código de recuperação, por e-mail aos Admins ativos (dependem do SMTP). Os outros ficam para
as fases seguintes. Lista completa, por e-mail, na hora:
- login da equipe de IP ou aparelho novo;
- bloqueio por tentativas erradas;
- mais de 30 buscas de cliente em 10 minutos pela mesma pessoa;
- ação sensível fora do horário comercial;
- exportação da auditoria;
- configuração perigosa detectada na API (`problemas_de_producao`).

## 7. Dados (tabelas na API)

| Tabela | Campos principais |
|---|---|
| `equipe` | id, nome, email, papel, senha_hash, criado_em, removido_em (a coluna `totp_segredo` existe mas fica sem uso: o segredo é derivado, ver seção 8) |
| `equipe_fator` | equipe_id, versao, sal, ultimo_passo (impede reusar o mesmo código), ativado_em (migração 11) |
| `equipe_recuperacao` | id, equipe_id, codigo_hash, criado_em, usado_em |
| `equipe_sessoes` | token_hash, equipe_id, area (suporte ou admin), criada_em, ultimo_uso, ip, aparelho, reauth_ate |
| `equipe_convites` | token_hash, email, nome, papel, tipo, equipe_id, criado_por, criado_em, expira, usado_em (a tela é da Fase 3) |
| `equipe_tentativas` e `equipe_bloqueios` | chave_hash (SHA-256 de `conta:…:<área>`, `email:…:<área>` ou `ip:…`, nunca o dado em claro), quando, bloqueio até; guarda de 30 dias |
| `auditoria` | id, quando, equipe_id, papel, acao, alvo_tipo, alvo_id, motivo, ip, aparelho, hash_anterior |
| `avisos_portal` | id, titulo, texto, publicado_em, despublicado_em, criado_por |

## 8. Segurança (checklist da seção 0.1 de ciberseguranca.md)

- **Entrada:** motivo das ações sensíveis com até 300 caracteres; listas fechadas para papel, ação e filtros.
- **Autorização:** papel conferido em cada rota da API, nunca só na tela; cliente pelo id na URL sempre passa pela
  checagem de papel (teste de IDOR, F-02).
- **Testes de cada rota da equipe:** sem sessão (401), sessão de cliente (401), sessão do `suporte.` no `admin.` (401),
  papel errado (403), sem reautenticação (403), sem motivo (422), cliente inexistente (404), e a linha de auditoria criada.
- **Segredos:** o segredo do TOTP **não fica no banco**: é derivado de `EQUIPE_CHAVE_TOTP` (mínimo de 32 caracteres, só
  no arquivo de ambiente da API, criada pelo dono) e de um sal por pessoa (DN-02). Trocar a chave obriga a recadastrar o
  app de todos; guardar uma cópia da chave fora do servidor. Comparação em tempo constante. Pronto (F1-T3 e F1-T4); a API da equipe recusa subir em produção sem a chave, com chave curta ou com a chave de teste.
- **Navegador:** CSRF com `SameSite=Strict` e `Origin` obrigatório e conferido em toda escrita (pronto); token por
  formulário não existe; texto vindo da API é posto por `textContent`. O banco é compartilhado com o processo do cliente
  (risco futuro, ARES-QA-059, DN-14).
- **Revisão:** `/security-review` em toda mudança destas telas; OWASP ZAP e teste manual de invasão antes de ligar em
  produção.

## 9. Ordem de construção e o login da equipe

**Login da equipe, como está hoje (PLAN-010, Fase 1; API em `api/app/equipe/`, porta 8001 no desenvolvimento):**

| Rota | O que faz |
|---|---|
| `POST /equipe/v1/sessao` | Entra: e-mail, senha e **ou** o código do app **ou** um código de recuperação, num pedido só. Define o cookie da área. Erros iguais para e-mail inexistente, senha errada e código errado. |
| `DELETE /equipe/v1/sessao` | Sai (pode repetir sem erro) e expira o cookie. |
| `POST /equipe/v1/sessao/reautenticar` | Senha e código de novo; troca o token. Sem uso nas telas desde a D-15 (ficha ARES-QA-117); a confirmação agora vai no corpo de cada ação. |
| `POST /equipe/v1/sessao/area` e `POST /equipe/v1/sessao/area/resgate` | Troca de área com o mesmo login (D-12), seção 10.2. |
| `GET /equipe/v1/eu` | Quem é, o papel e as ações que o papel pode nesta área. |

- Toda ação passa por `exige(ação)`: sessão da área, área, papel e, nas que mudam algo, a confirmação no corpo (D-15), e o que não está na tabela é negado.
  Cada resposta leva `Cache-Control: no-store`, e todo erro tem `detail.codigo` e `detail.mensagem`.
- 5 erros por conta e por área em 15 minutos bloqueiam 15 minutos; 20 erros por IP dão 429 sem dizer o tempo. Em `admin.`,
  papel e `ADMIN_IPS` são conferidos antes da senha.
- A rota antiga `GET /equipe/eu` e o cabeçalho `X-Motivo` foram removidos (DN-08, D-08).
- No site, sem `PUBLIC_EQUIPE_API_URL` as telas `/equipe` continuam maquete; com ela, o entrar e a moldura falam com a API
  (configurações `api-equipe`, `site-suporte` e `site-admin` do `.claude/launch.json`). Para a troca de área (D-12, C9 do PLAN-014) os
  dois sites também levam `PUBLIC_EQUIPE_SUPORTE_URL` (`http://localhost:4322`) e `PUBLIC_EQUIPE_ADMIN_URL` (`http://localhost:4323`),
  iguais ao `SUPORTE_URL` e ao `ADMIN_URL` da API; sem elas a troca é recusada. Em produção entram no plano de deploy (PLAN-020).
- **Falta fazer pelo dono:** criar a `EQUIPE_CHAVE_TOTP` e o `ADMIN_IPS` no `api/.env`, rodar o `primeiro-admin` e testar
  as telas à mão.

**Ordem das fases:**

1. **Pronto (sem teste em navegador):** tabelas da equipe, comando de criação do primeiro Admin, login com app
   autenticador e códigos de recuperação.
2. **Pronto, em parte:** sessões por área e reautenticação. As telas que exigem reautenticação e a auditoria de leitura
   vêm com as Fases 2 e 3.
3. Equipe e papéis (convite, remover, resetar segundo fator pela tela) e Segurança.
4. Clientes e Assinaturas (com Asaas pela mesma regra da API do cliente).
5. Reembolsos com aprovação (muda o fluxo do cliente, seção 8 de suporte-e-admin.md).
6. Painel e usuários online.
7. Conteúdo (avisos do Portal).
8. Subdomínios no deploy, revisão de segurança dedicada e teste de invasão.

## 10. API das telas (PLAN-012, 07/12/2026)

Rotas da API da equipe que as telas Clientes e Reembolsos usam. Tudo em `/equipe/v1`, só pela API da equipe (porta 8001 no
desenvolvimento), com `Origin` de `SUPORTE_URL` ou `ADMIN_URL`, cookie `__Host-orbita_<área>`, resposta `no-store`, corpo de até
64 KiB e campos desconhecidos recusados (422). Erros no formato `{"detail": {"codigo", "mensagem"}}`. A autorização de cada rota
vem da tabela de permissões (`api/app/servicos/permissoes.py`), na ordem: sessão da área (401 `sem_sessao_equipe`), área
(403 `area_recusada`), papel (403 `papel`) e reautenticação (403 `reautenticar`). No `admin.` o IP também é conferido a cada pedido
(403 `ip_recusado`). Todo 403 de papel, área ou reautenticação grava a linha `acesso_negado` na auditoria, e todo 429 grava
`limite_excedido`. Nenhuma rota devolve o e-mail ou o documento fora do que a tela do papel pode ver.

| Rota | Área e papéis | Reautenticação | Corpo | Sucesso | Erros | Repetição | Linha na auditoria | Limite por pessoa |
|---|---|---|---|---|---|---|---|---|
| `POST /clientes/busca` | `suporte.`: Suporte, Financeiro e Admin; `admin.`: Admin | não | `{"termo"}`: e-mail inteiro ou id da conta; acima de 254 caracteres dá 422 `termo_invalido` | 200 `{"cliente": {"id", "nome"} \| null}` (nunca `LIKE`; não achar e termo torto dão `null`) | 401, 403, 422, 429 `limite_excedido` | leitura, segura | `buscar_cliente` (alvo: a conta achada ou vazio; o termo não é gravado) | 60 em 10 min |
| `GET /clientes/{id}` | as mesmas; blocos por papel: assinatura, nota fiscal e faturas só Financeiro e Admin; `pluginUso` só Admin no `admin.` | não | não tem; `id` no formato uuid4 (senão 422) | 200 ficha: `conta` (documento mascarado), `plano`, `plugin`, `pluginUso`, `assinatura`, `notaFiscal`, `faturas`, `faturasErro`, `aparelhos`, `historico`, `acoes` | 401, 403, 404 `cliente_inexistente`, 422, 429 | leitura, segura | `ver_ficha` (alvo: a conta) | 120 em 10 min |
| `POST /clientes/{id}/documento` | só `admin.`, Admin (no `suporte.` dá 403 `area_recusada`) | sim: `confirmacao` (senha e código) no corpo, a cada vez (D-15) | `{"motivo", "confirmacao"}`, motivo de 3 a 300 caracteres depois de tirar espaços repetidos | 200 `{"tipo", "documento", "validoAte"}` (`validoAte` = 60 s à frente; a tela esconde o número depois disso) | 401, 403 `reautenticar`, `papel`, `area_recusada` ou `ip_recusado`, 404 `cliente_inexistente` ou `documento_inexistente`, 422 `motivo_obrigatorio` ou `motivo_invalido`, 429 | não é idempotente de propósito: cada revelação é uma linha | `ver_documento_inteiro` (com o motivo), gravada e confirmada antes de o documento sair | 10 por hora |
| `POST /clientes/{id}/sessoes/encerrar` | `suporte.`: os três papéis; `admin.`: Admin | sim: `confirmacao` no corpo (D-15, desde o C6 do PLAN-014) | `{"motivo", "confirmacao"}`, motivo de 3 a 300 | 200 `{"encerradas": n}` (0 se não havia sessão) | 401, 403, 404 `cliente_inexistente`, 422 | idempotente por natureza | `equipe_encerrou_sessoes` (com o motivo) e uma linha no histórico da conta | **sem limite** (decisão do dono de 06/12/2026, ficha ARES-QA-098) |
| `GET /reembolsos` | só `suporte.`: Financeiro e Admin (no `admin.` dá 403 `area_recusada`; Suporte dá 403 `papel`) | não | consulta: `aba` (`para_decidir`, `em_analise` ou `decididos`), `revisao` e `vencido` (0 ou 1), `limite` (1 a 50; padrão 25), `cursor`; parâmetro fora da lista dá 422 `parametro_invalido` | 200 `{"itens", "contagens", "proximoCursor"}` | 401, 403, 422 (`parametro_invalido`, `cursor_invalido`) | leitura, com cursor assinado (vale só no processo que o gerou) | `ver_fila_reembolsos` (uma por página, sem alvo) | sem limite (ficha ARES-QA-101) |
| `GET /reembolsos/{id}` | as mesmas; `fotoUso` só com a permissão de uso do plugin no reembolso (Financeiro e Admin) | não | não tem; `id` numérico (senão 422) | 200 detalhe: pedido, questionário (texto do cliente, mostrar só como texto), `fotoUso`, `pagamentos`, `pagamentosErro`, motivos de recusa disponíveis | 401, 403, 404 `pedido_inexistente`, 422 | leitura, segura | `ver_reembolso` (alvo: a conta do cliente) | sem limite |
| `POST /reembolsos/{id}/decisao` | só `suporte.`: Financeiro e Admin | sim: `confirmacao` no corpo em toda decisão (D-15, desde o C6 do PLAN-014) | cabeçalho `Idempotency-Key` (uuid4, obrigatório) e `{"acao": "aprovar" \| "recusar", "motivo", "motivoRecusa", "confirmacao"}`; `motivo` de 3 a 300; `motivoRecusa` obrigatório e da lista fechada só na recusa, proibido na aprovação | 200 `{"pedido": {"id", "situacao"}}`; 202 `{"codigo": "nao_confirmado"}` quando o Asaas não deu resposta certa | 401, 403, 404 `pedido_inexistente`, 409 `ja_decidido` ou `em_andamento`, 422 (`chave_idempotencia`, `chave_reutilizada`, `entrada_invalida`, `motivo_recusa`, `motivo_indisponivel`, `motivo_obrigatorio`), 429, 502 `asaas_recusou` (nada foi estornado; o pedido volta para "Para decidir") | a mesma chave com o mesmo pedido e corpo devolve a mesma resposta; chave com outro pedido ou corpo dá 422; a chave fica guardada por 30 dias; no 202, repetir com a mesma chave só reconfere no Asaas e nunca estorna de novo | `reembolso_decisao_iniciada` (antes de qualquer chamada ao Asaas) e depois `reembolso_aprovado`, `reembolso_recusado`, `reembolso_estorno_falhou` ou `reembolso_nao_confirmado` | 20 por hora (a repetição também conta) |

- **Fonte da verdade:** a API da equipe não publica OpenAPI (`openapi_url=None`, decisão do PLAN-010). O contrato vale pelos
  testes: `api/tests/test_equipe_clientes_contrato.py` e `api/tests/test_equipe_reembolsos_contrato.py`, que comparam as chaves e os
  status por papel e por área, e pelo retrato das rotas em `api/tests/contrato_equipe.json` (conferido por `test_equipe_matriz.py`
e pelos arquivos de contrato). O arquivo `test_equipe_contrato_plan012.py`, citado no plano, não existe: foi dividido nos dois acima.
- **Versão:** tudo dentro de `/equipe/v1`, só com acréscimo. `/eu`, `/sessao` e `/sessao/reautenticar` não mudaram.
- **Cabeçalhos:** o CORS da API da equipe aceita os cabeçalhos `content-type` e `idempotency-key`.
- **Limites:** contados por pessoa em janela deslizante (tabela `equipe_uso`, só id, ação e hora); a tentativa recusada não é gravada.
- **D-15 (PLAN-014 C6, 10/12/2026):** a coluna "Reautenticação" acima já mostra o que vale hoje: nas rotas de escrita, a senha e o
  código do app vão em `confirmacao` no corpo, a cada ação, sem janela de 5 minutos. Falta de `confirmacao`: 403 `reautenticar`;
  senha ou código errado: 403 `confirmacao_recusada`; código já usado: 409 `codigo_repetido`.

### 10.1 Auditoria (PLAN-014 C4, D-16, 09/12/2026)

Só Admin no `admin.` (com `ADMIN_IPS`), ações `ver_auditoria` e `conferir_cadeia_auditoria` na tabela de permissões, sem
reautenticação nem motivo (são leituras). Suporte e Financeiro, e o Admin no `suporte.`, recebem 403 auditado.

| Rota | Entrada | Sucesso | Erros | Linha na auditoria | Limite por pessoa |
|---|---|---|---|---|---|
| `GET /auditoria` | consulta fechada: `pessoa` (id), `acao` (lista fechada de rótulos), `cliente` (uuid4), `pedido` (número), `de` e `ate` (`AAAA-MM-DD`, dias inteiros no horário de Brasília, no máximo 400 dias), `limite` (1 a 100, padrão 50), `antes` (id); qualquer outra chave, repetida ou fora do formato dá 422 | 200 `{"itens": [{id, quando, pessoa: {id, nome, papel} ou null, acao, acaoRotulo, alvo: {tipo, id} ou null, motivo}], "proximo": id ou null}`; nunca IP, aparelho nem hash (Q-07) | 401, 403, 422, 429 | `ver_auditoria`, na mesma transação da leitura | 120 em 10 min |
| `GET /auditoria/opcoes` | nenhuma | 200 `{pessoas: [{id, nome, papel, removida}], acoes: [{id, rotulo}]}` | 401, 403, 429 | não grava (só a lista de nomes e ações para os filtros) | o da lista |
| `POST /auditoria/cadeia` | `{}` (campo a mais dá 422) | 200 `{situacao: "integra", "quebrada" ou "incompleta", linhasConferidas, primeiraLinha, ultimaLinha: {id, quando}, quebradaNaLinha (só quebrada), carimbo (só íntegra, "<id>-<16 hex>")}` | 401, 403, 409 `conferencia_em_andamento`, 422, 429 | `conferiu_cadeia`, depois da conferência; se a gravação falha, 500 sem resultado | 6 por hora |

- **Filtro por pedido:** a decisão de reembolso grava na auditoria a **conta** do cliente, não o número do pedido. O filtro
  `pedido` acha a conta dona do pedido e mostra as linhas de reembolso dessa conta. Se a conta tiver mais de um pedido, as linhas
  dos pedidos não se separam.
- **Conferir a cadeia:** uma conferência por vez no processo; lê em lotes de 5 000 linhas numa leitura separada (instantâneo do
  WAL, não segura a gravação de ninguém), com orçamento de 20 s ("incompleta" quando acaba). **Limite honesto:** a cadeia sozinha
  não percebe se alguém com acesso ao arquivo do banco apagar as últimas linhas ou refizer todos os hashes, nem a exclusão das
  linhas mais antigas (a guarda de 5 anos). Por isso o **carimbo** (id da última linha e o começo do hash dela): anote-o fora do
  sistema de vez em quando e compare.
- **Migração 13:** só os índices `auditoria_acao (acao, id)` e `auditoria_quando (quando, id)`. **Caminho de volta (manual, com as
  duas APIs paradas e cópia do banco):** em `api/`, `python -m app.migracoes --reverter-ate 12`, que numa transação faz
  `DROP INDEX auditoria_acao; DROP INDEX auditoria_quando` e apaga a linha da versão 13 da tabela `migracoes`. Nenhuma linha da
  auditoria é tocada.

### 10.2 Um login para as duas áreas (PLAN-014 C8, D-12, 10/12/2026)

| Método | Rota | Quem | O quê |
|---|---|---|---|
| POST | `/equipe/v1/sessao/area` | sessão da área atual (ação `trocar_area`, todos) | `{"destino": "suporte"\|"admin"}` → `{bilhete, url}`; destino `admin` só papel Admin (relido do banco) e IP em `ADMIN_IPS`; 10 pedidos em 15 min por pessoa |
| POST | `/equipe/v1/sessao/area/resgate` | público (quem autentica é o bilhete) | `{"bilhete"}` na página da área de destino; devolve como o login e grava o cookie da área |
| DELETE | `/equipe/v1/sessao` | cookie opcional | "Sair" encerra também a sessão da outra área aberta pelo mesmo login (Q-06) |

- **Bilhete:** 32 bytes aleatórios, só o hash no banco, vale 60 s e uma vez (um `UPDATE` atômico), preso à área de destino, à rede de
  origem (/24 ou /64), ao mesmo login ainda vivo; papel e conta relidos; bloqueios de rede e de fator da área de destino conferidos; a
  sessão nova herda a hora do login (as 8 h não se estendem). Vai no **fragmento** da URL (`/equipe/entrar/area#b=…`). Toda falha é o
  mesmo 403 `troca_recusada` "Não deu para abrir esta área. Entre de novo.". O resgate tem limite por IP (20 falhas em 15 min, só as
  falhas contam, conferido antes de tocar o bilhete): 429 `muitas_tentativas`. Sessões abertas antes da migração 14 não trocam de área
  até a pessoa entrar de novo.
- **Migração 14:** coluna `login_id` em `equipe_sessoes` (com índice) e tabela `equipe_trocas_area`. **Caminho de volta (manual, com as
  duas APIs paradas e cópia do banco):** em `api/`, `python -m app.migracoes --reverter-ate 13`, que numa transação apaga a tabela
  `equipe_trocas_area`, o índice `equipe_sessoes_login`, a coluna `login_id` (exige SQLite 3.35 ou mais) e a linha da versão 14. As
  sessões abertas continuam valendo; os bilhetes somem.

### 10.3 Migração 15: intenção de assinatura (PLAN-015 C5, 11/12/2026)

- Tabela `cobranca_intencoes` (só ids, plano, forma e estado; sem dado pessoal) e o índice `cobranca_intencoes_usuario`. **Caminho de
  volta (manual, com as APIs paradas e cópia do banco):** em `api/`, `python -m app.migracoes --reverter-ate 14`, que apaga a tabela e a
  linha da versão 15.

### 10.4 Migração 16: eventos do webhook (PLAN-015 C6, 11/12/2026)

- `eventos_webhook` ganha `situacao` (aplicado, pendente, falhou, ignorado), `subscription_id`, `tentativas` e `atualizado_em`, mais o índice
  `eventos_webhook_pendentes`; o corpo do evento não é guardado. **Caminho de volta (manual, com as APIs paradas e cópia do banco):** em
  `api/`, `python -m app.migracoes --reverter-ate 15`, que apaga o índice, as colunas (exige SQLite 3.35 ou mais) e a linha da versão 16.
  A rotina `reaplicar_eventos_webhook` (a cada 5 minutos) refaz os eventos pendentes ou que falharam, até 5 tentativas.

## 11. Ainda em aberto

- O domínio definitivo (os nomes `admin.` e `suporte.` dependem dele).
- ~~Lista de IPs ou VPN na frente do `admin.`.~~ **Decidido em 03/12/2026 (D-07): lista de IPs (`ADMIN_IPS`)**; VPN não
  entra na v1.
- ~~Se a API da equipe roda num processo separado ou na mesma API com rotas presas ao host.~~ **Decidido em
  30/11/2026: processo separado**, por segurança (`api/app/equipe/`, porta 8001 no desenvolvimento).
- Quais números o Suporte vê fora do Painel (sem nomes). O **Painel** em si é só do Admin (D-02); o total de usuários
  online dado ao Suporte em `suporte-e-admin.md`, seção 9, é uma proposta anterior a rever junto com o Painel.
- Banco compartilhado entre o processo do cliente e o da equipe (DN-14): registrado como risco futuro (ARES-QA-059);
  decidir antes da produção.
