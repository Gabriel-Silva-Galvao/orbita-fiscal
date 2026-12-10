# Design das telas de suporte e admin

Plano de 30/11/2026 para desenhar as telas da equipe antes de construí-las de verdade. As regras de acesso, dados e
segurança estão em `docs/suporte.md` e `docs/admin.md`; aqui fica só o design.

## 1. Decisões (30/11/2026)

| Tema | Decisão |
|---|---|
| Estilo | **Marca + ferramenta:** cores, fontes e logo da Órbita, mas denso e direto (tabelas, filtros, atalhos), sem animação nem fotos. |
| Telas | **Computador primeiro.** No celular, só consultas rápidas (ver um chamado, aprovar um reembolso), sem tabelas largas. |
| Tema | **Segue o sistema** (claro ou escuro), com botão para trocar. |
| Aprovação | **Nas telas de `/equipe`** (só no `astro dev`, com dados de exemplo): uma tela por vez, aprovada antes da próxima. |

Ainda valem as decisões anteriores: subdomínios `suporte.` e `admin.`, app autenticador, sem "entrar como o cliente",
reembolso decidido pela equipe, chamados próprios pelo Portal e por e-mail, só uma pessoa na equipe em dias úteis.

## 2. Passo a passo

Cada passo termina com a tela aberta em `/equipe/...` para você aprovar, e um commit.

1. **Base visual.** Cores do tema escuro, escala de texto mais compacta e os componentes comuns: tabela com filtro e
   ordenação, pílula de situação, ficha de dados, diálogo de motivo (toda ação da equipe pede motivo), aviso de
   reautenticação (desde a D-15, "Confirme que é você" a cada ação, sem janela de 5 minutos), estados vazio, carregando e erro. Uma página `/equipe/componentes` mostra todos.
2. **Moldura.** Menu lateral por área (Suporte ou Admin), barra de cima com a área, a pessoa, o papel, a busca de
   cliente e o botão de tema; a troca "Ver como" para revisar os três papéis.
3. **Entrar.** E-mail e senha, código do app, códigos de recuperação, sessão expirada.
4. **Início do suporte.** A fila do dia e os números que importam ao abrir.
5. **Chamados.** Lista com filtros e a conversa com o cliente.
6. **Clientes.** Busca e ficha (conta, assinatura, plugin, histórico), com as ações permitidas a cada papel.
7. **Reembolsos.** Pedidos em análise com prazo, foto de uso, questionário, aprovar ou recusar com motivo da lista.
8. **Painel (admin).** Assinantes, receita, online nas últimas 24 h, alertas.
9. **Equipe e papéis.** Convidar, mudar papel, remover, resetar o segundo fator.
10. **Auditoria e Segurança.** Registro filtrável, conferência da cadeia, alertas e configuração da API.
11. **Celular.** As consultas rápidas no telefone.
12. **Revisão final.** Acessibilidade (teclado, contraste, leitores de tela), consistência e limpeza de excessos.

## 3. Perguntas que ficam para cada passo

Feitas na hora do passo, porque dependem de ver a tela:

- **Início (4):** quais números aparecem ao abrir; aviso de chamado novo (e-mail, som ou nada); meta de tempo de
  resposta.
- **Chamados (5):** situações (aberto, aguardando cliente, resolvido; falta alguma?); anexos (tipos e tamanho, F-04).
- **Clientes (6):** o Suporte vê datas e perguntas por IA ou só ativo e inativo; quais ações o Suporte faz sozinho.
- **Reembolsos (7):** oferta de retenção aqui ou no pop-up do cliente; validação do texto com o jurídico.
- **Painel (8):** quais números entram; o Suporte vê os online sem nomes.
- **Equipe (9):** lista de IPs para o `admin.`. A v1 usa só o app autenticador (D-07); a chave física fica para depois.
- **Auditoria e Segurança (10):** exportação em CSV; resposta ao pedido da LGPD de quem viu os dados; alertas por
  e-mail na hora.

## 4. Decisões por tela

### Tela 1 (04/12/2026)

Componentes (`/equipe/componentes`), decididas pelo dono:

1. **Cores de situação (Q-P7, D-11): opção A.** Tokens `--warn`, `--danger` (vermelho) e `--info` só no escopo da equipe
   (`src/styles/equipe.css`, sob `.eq`), fora de `tokens.json` e `tokens.css`. Promover ao design system é decisão futura.
2. **Densidade:** uma só (linha de 36 px no computador, 44 px abaixo de 768 px), sem alternador.
   **Aprovação implícita da tela 1:** o dono escolheu a opção A (D-11) em 04/12/2026 («Decisão do dono (04/12/2026): opção A, com vermelho», no registro da revisão C1 do PLAN-011) e seguiu para a tela 2; não há a frase «Aprovo a tela 1».
3. **Acessibilidade (Q-P4):** sem ferramenta nova; testes estáticos, script de contraste e passada manual com teclado e
   NVDA na tela 12.
4. **Nomes de exemplo:** mantidos.

### Tela 2 (04/12/2026)

Moldura (todas as telas), aprovada pelo dono com os padrões do plano:

1. **Áreas por rota (Q-P2):** área Suporte em `/equipe/*`; área Admin em `/equipe/admin/*` (Painel, Clientes, Equipe e
   papéis, Auditoria, Segurança). As rotas antigas `/equipe/painel`, `/time`, `/auditoria` e `/seguranca` saíram (só no dev).
2. **"Ver como" (Q-P3):** `?como=suporte|financeiro|admin`, conferido no servidor de dev por lista fechada; sem parâmetro ou
   inválido = suporte. O papel não fica guardado no navegador (`equipe-papel` saiu). O recorte é feito no servidor
   (componente `SoPara`): o que a visão não vê não chega ao HTML.
   **Desvio do plano, decidido pelo dono em 04/12/2026:** o PLAN-011 pedia ao mesmo tempo a Q-P3 e "nenhuma asserção muda em
   `equipe-api.test.ts`", e um teste desse arquivo exigia o seletor e o `localStorage` antigos. O dono decidiu que a Q-P3 vale:
   só o teste `maquete intacta` foi reescrito, agora exigindo que o papel nunca fique no navegador e que o "Ver como" não
   apareça no modo real. Os outros 17 testes do arquivo não mudaram.
3. **Modo real (Q-P5):** mantido. Com a API ligada, o conteúdo é a visão de exemplo suporte e o "Ver como" e o "Simular aviso"
   somem; por isso um admin real vê só o menu do suporte até as telas serem ligadas à API.
4. **Tema (Q-P6):** chave `of-theme` e o script do `Base.astro`, sem script inline novo.
5. **Aviso ao Admin na área Suporte** ("ações de admin ficam em admin"): ligado.
6. **Perguntas do plugin:** fora da área Suporte em todas as visões (matriz do PLAN-011 §7); ficam em Reembolsos e na área Admin.
7. **Para o PLAN-012:** a busca leva o e-mail digitado no endereço (formulário GET). Sem dado real hoje; trocar antes de ligar
   a busca à API.

### Tela 3 (04/12/2026)

Entrar (`/equipe/entrar`, só o ramo de exemplo), aprovada pelo dono com os padrões do plano:

1. **Tempo de bloqueio:** não aparece no exemplo (nem depois da senha certa); o bloqueio é genérico.
2. **Senhas vazadas (D-20):** lista local, só como texto no convite.
3. **Convite:** os estados entram agora como exemplo (senha 12+, quadro do QR sem segredo, 10 códigos com "Guardei os códigos",
   vencido e usado). A troca de senha real é a QA-083.
4. **Erro único no passo 2:** senha errada e código errado aparecem iguais e no passo 2, porque a API decide tudo num pedido só
   no fim (DN-04); a tela nunca conta qual fator falhou. A tela real deve manter isso.
5. **Caixa de erro sem vermelho:** a página de entrar não usa o escopo `.eq` (opção A); o dono aprovou assim.
6. **Para a tela real:** o motivo da sessão expirada deve vir do servidor, não de `?motivo=` (um link montado poderia mostrar um
   "acesso removido" falso). Aprovar esta tela não prova o login real (QA-068).
7. **Depois do PLAN-014 (10/12/2026):** o erro único agora diz "Não deu para entrar com esses dados. Confira e tente de novo." e o
   contorno de foco fica colado ao campo (D-14, C2). O Admin escolhe a área depois do login na página `/equipe/entrar/area`, e o menu
   lateral do modo real tem o botão "Trocar de área" acima de "Sair" (D-12, C9; a troca passa por um bilhete de uso único de 60 s,
   `admin.md` seção 10.2). Toda ação que muda algo abre o diálogo "Confirme que é você" (senha e código do app, a cada ação, sem
   janela de 5 minutos: D-15, C7). Na maquete (sem API) o "Vale 5 min" e o "Reautenticado 4:32" seguem como exemplo (ficha ARES-QA-117).

### Tela 4 (04/12/2026)

Início do suporte (`/equipe`), aprovada pelo dono com os padrões do plano:

1. **Números:** os 4 do desenho (chamados abertos, maior espera, reembolsos a decidir, revisões manuais); os 2 últimos só para
   Financeiro e Admin. O JSON do suporte não tem reembolsos.
2. **Aviso de chamado novo:** só por e-mail e no resumo das 9h, sem som.
3. **Meta de resposta:** sem meta pública; marca interna "Passou de 1 dia útil" (`--warn`).
4. **Fila:** nome e plano do cliente, id na coluna.
5. **Total de clientes online:** não aparece (conflito entre o conceito §4.4 e a D-12; menor dado até o dono decidir).
6. **Busca:** a caixa "buscar cliente" do protótipo saiu; a busca fica na barra do topo (tela 2).
7. **Largura:** perto de 800 px a fila rola para o lado e a marca de 1 dia útil fica cortada; fica para a tela 11 (celular).
8. Com sessão real o `?estado=` de exemplo é ignorado.

### Tela 5 (04/12/2026)

Chamados (`/equipe/chamados`), aprovada pelo dono com os padrões do plano:

1. **Situações (D-15):** as 5 de `docs/suporte.md`, com filtro; também filtros de IA, responsável e "Sem responsável".
2. **Anexos:** PNG, JPG ou PDF, 5 MB, 3 por mensagem, só desenho; o PDF só baixa e nunca abre na tela.
3. **Financeiro e Admin veem os chamados:** sim.
4. **Conta suspensa:** faixa para todos; o link do pedido de reembolso só para Financeiro e Admin (vem do JSON da visão).
5. **Para o PLAN-016:** o link do pedido deve vir de uma regra fixa por visão (ou `caminhoSeguro`), não do dado.

### Direção visual nova (04/12/2026, pedido do dono ao aprovar a tela 5)

"Usar a cor de fundo branca como padrão, com mais cara de dashboard; não precisa seguir TOTALMENTE o estilo do site; deixar
mais interativo para o admin; fazer nas últimas telas e aplicar nas próximas." Vale para as telas 1 a 5 (refeitas) e 6 a 12.

**Ajuste do dono no mesmo dia (substitui o fundo branco):** "Na página de clientes quero que deixe mais interativo também, em
que todas as informações do cliente fiquem em um card que seja especialmente interativo, e vamos voltar na parte visual do
dashboard coloque o padrão do orbita nessas páginas mas tente deixar mais intuitivo visualmente."

1. **Tema:** volta o padrão da Órbita (segue o sistema, com o seletor e a chave `of-theme`); nada de fundo branco forçado.
2. **Mais intuitivo, no visual da Órbita:** cabeçalho de página com título, uma linha dizendo para que serve e a ação principal
   em destaque; conteúdo em cartões; item ativo do menu marcado sem depender só de cor; situação sempre com forma e texto;
   número sempre com rótulo e comparação; estados vazio e de erro dizendo o próximo passo.
3. **Mais interação para o admin:** mantida (tabelas que ordenam, filtro na lista, avisos, cartões de número, gráficos com
   "ver como tabela", abas, menu que recolhe).
4. **Clientes (tela 6):** todas as informações do cliente num só cartão interativo (ficha): abas Conta, Assinatura, Plugin e
   Histórico, botões de copiar, seções que abrem e fecham, linha do tempo e ações com resultado de exemplo. A peça nasce no
   passo A (página de componentes) e entra em `/equipe/clientes` na tela 6.
5. **Passo A aprovado pelo dono em 04/12/2026** ("Aprovo o passo A"): tema da Órbita, moldura mais intuitiva e as peças
   interativas em `/equipe/componentes`. O passo B leva as peças ao Início e aos Chamados.
6. **Passo B, testes antigos reapontados (decisão do dono, 05/12/2026):** com os minigráficos ("Ver como tabela") e a fila em
   `TabelaDados`, duas asserções da tela 4 contavam as tabelas da página inteira. O dono escolheu reapontá-las: os 6 `th` com
   `scope="col"` são contados só na tabela da fila (`ini-fila-tab`), o caption e o `scope` vêm do componente, e todo `th` da
   página continua exigindo `scope`. O link da faixa de conta suspensa passou a usar `hrefSeguro` (VB-SEC-C6).
   **Passo B aprovado pelo dono em 05/12/2026** ("Aprovo o passo B"), com as escolhas apresentadas: "1 selecionado" no
   singular, gráfico de 30 dias com rótulo a cada 5 dias, contagem dos filtros respeitando IA e responsável, e "Marina Lopes"
   como pessoa de exemplo na atribuição.
7. **Para a tela 6 (revisão do passo A, VA-SEC-C9):** `TabelaDados` e `CartaoKpi` aceitam `href` sem conferir; hoje só recebem
   `#…` de JSON de exemplo. Antes de receberem links de dado, aceitar só `#…` ou `/caminho` (nunca `//` nem `javascript:`), com teste.
   Feito no passo B (`hrefSeguro`); os links de dado da tela 6 também passam por ele.
8. **Tela 6 (Clientes) aprovada pelo dono em 05/12/2026** ("Aprovo a tela 6"), com os padrões do plano: o Suporte faz sozinho só
   reenviar verificação e encerrar sessões; suspender não cancela a cobrança; o cliente é avisado por e-mail quando a equipe encerra
   as sessões; do plugin, o Suporte vê ativo, quando baixou, última conexão e IAs (perguntas e dias de uso só na área Admin).
   Busca só por e-mail completo ou id, com a mesma resposta para qualquer texto sem resultado; um cartão (`CartaoCliente`) com abas,
   copiar e ações; documento inteiro (inválido, de exemplo) só na área Admin, depois de motivo e reautenticação, por 60 s.
   Revisão de segurança (P6-SEC-C6): "Mostrar documento" exige a reautenticação mesmo que o JSON perca `reauth: true`.
   **Para o PLAN-012:** a ficha só traz o documento mascarado; o inteiro vem de um POST próprio do Admin (papel, reautenticação no
   servidor, motivo, linha de auditoria antes de devolver, limite de uso, `no-store`, nada na URL), escrito por `textContent` e
   esquecido ao ocultar; o prazo de 60 s vira horário-limite e esconde também em `pagehide`; apagar confere id, motivo e
   reautenticação no servidor; a busca vai no corpo (não em `?q=`), com limite e auditoria.
   **Em aberto com o dono (não alterado):** (a) o teste antigo de `equipe-dev.test.ts` que exige "Suspender conta" e "Mostrar
   inteiro" para o Admin na área Suporte está verde por um aviso com link para a área Admin; proposta: apontá-lo para
   `/equipe/admin/clientes`; (b) `clientes.astro` segue nas listas `LEGADO` de `equipe-estatico.test.ts`; proposta: tirá-lo.
9. **Tela 7 (Reembolsos) aprovada pelo dono em 05/12/2026** ("Aprovo a tela 7"), com os padrões do plano: D-14 oferta no pop-up do
   cliente (sem "Fazer oferta" aqui); textos ao cliente marcados "a validar", sem bloquear o desenho; uma pessoa basta para recusar;
   D-10 recusar só no computador (o botão some abaixo de 700 px; conferido na tela 11). Só Financeiro e Admin abrem; resumo da fila,
   abas com contagem, filtro rápido, decididos em tabela; aprovar e recusar (4 motivos, "fora do prazo" só depois do 7º dia, nada
   "por uso") sempre com motivo e reautenticação; "já decidido" e "em andamento" com as ações desligadas. Revisão de segurança
   (P7-SEC-C5): se o passo seguinte pedido não existe, o diálogo de motivo para em vez de concluir (vale também para Clientes).
   **Para o PLAN-012** (`AUDIT-PLAN011-P7-security.json`, C7): papel e objeto conferidos no servidor; reautenticação no servidor;
   motivo interno 3 a 300; motivos numa lista no código (nunca "uso"); "fora do prazo" calculado pela data da compra guardada
   (America/Sao_Paulo); valor do pagamento guardado e chave de idempotência; 409 por atualização condicional e trava com dono e
   validade; auditoria na mesma transação, antes do estorno no Asaas; limite por pessoa da equipe.
   **Em aberto com o dono (não alterado):** no "mesmo CPF/CNPJ" (R-125) aprovar e recusar seguem ligados (o plano pede só o
   estado); `reembolsos.astro` segue nas listas `LEGADO` de `equipe-estatico.test.ts`.
10. **Tela 8 (Painel) aprovada pelo dono em 05/12/2026** ("Aprovo a tela 8"), com os padrões do plano: D-13 só "online" e
    "reembolsos com valor" têm número, o resto aparece "a definir" sem valor; "plugin ativo" = conexão do plugin nos últimos 7 dias;
    D-17 atendimento das 9h às 18h em dias úteis (America/Sao_Paulo). Só números somados; o gráfico de online (24 h e 7 dias) tem
    resumo em texto (`GraficoBarras` ganhou a prop opcional `resumo`, que dá `role="img"`) e tabela; "Quem está online" pede motivo
    e reautenticação e, no exemplo, não tem lista. Revisão de segurança (P8-SEC-C8): o cartão de número usa o id `pn-num-…`.
    **Para o PLAN-017:** papel e área Admin conferidos no servidor a cada pedido; somas no banco, horas em America/Sao_Paulo,
    número sem fonte sem a chave de valor, `no-store`; a lista nominal com motivo e reautenticação no servidor, linha de auditoria
    antes de devolver (falha se a auditoria falhar), sem IP, páginas nem navegador, limite por pessoa. **Decisão do dono quando
    ligar:** números pequenos de online (madrugada) somados à "última conexão" da ficha podem indicar quem está online; proposta
    "menos de 5".
11. **Tela 9 (Equipe e papéis) aprovada pelo dono em 05/12/2026** ("Aprovo a tela 9"), com os padrões do plano: matriz de papéis só
    de leitura (sim/não em texto); o único Admin sem o app recupera o acesso por comando no servidor (texto na tela). Tabela da
    equipe (2º fator só app), convites com papel fixo no botão, mudar papel (`<select>` nativo), resetar 2º fator, encerrar sessões e
    remover (foco em Cancelar), todos com motivo e reautenticação; na própria linha, recusas "não pode mudar o próprio papel", "não
    dá para remover o único Admin" e o próprio 2º fator (comando no servidor). `DialogoMotivo` ganhou `<slot />` e `focoCancelar`.
    Revisão de segurança: P9-SEC-C13 (a validar no PLAN-015) — o reset pela web promete **link de uso único, 24 h, sem entrar até
    lá** (nunca "registra o app no próximo acesso", que deixaria quem sabe a senha registrar o próprio app); usar o convite
    `refazer_fator`. Aplicadas também C5 (`dialogo.ts` lê só `textarea[name="motivo"]`), C6 (id do e-mail do convite) e C11
    (marcadores só do JSON no teste do `dist/`).
    **Para o PLAN-015:** ações só no `admin.` com `ADMIN_IPS`; reautenticação no servidor ligada à pessoa e ao papel novo (o papel
    escolhido entra no pedido); contagem de Admins dentro da mesma transação (teste de dois Admins se rebaixando juntos); ninguém
    muda o próprio papel; papel da lista permitida; convite guardado só como hash, 24 h, uso único atômico, papel vindo do convite;
    sessões apagadas ao mudar papel ou remover; auditoria na mesma transação, inclusive das recusas; limites e `no-store`.
    **Em aberto com o dono (não alterado):** os e-mails da equipe ficam como `usuario` + `dominioEquipe` (`orbita.exemplo`) porque
    `equipe-dados.test.ts` só aceita `@exemplo.com.br`; proposta: aceitar e-mails da equipe em `@orbita.test` nessa regra.
12. **Tela 10 (Auditoria e Segurança) aprovada pelo dono em 05/12/2026** ("Aprovo a tela 10"), com os padrões do plano: exportar CSV
    só para o Admin; pedido de dados pela LGPD (D-16) respondido por e-mail pelo Admin; alertas por e-mail na hora, agrupados a cada
    10 min. Auditoria: faixa da cadeia `role="status"` (conferida / quebrada na linha N; `?estado=quebrada` só no exemplo), filtros de
    ação, pessoa e período de listas fechadas, 6 linhas por página com "Página N de M" anunciado, cliente só por id, linha
    `ver_auditoria`; "Exportar CSV" com motivo e reautenticação, 31 dias no máximo, aviso de fórmula, sem gerar arquivo. Segurança:
    tentativas de login (sem IP; "IP novo" só em texto), bloqueios, sessões da equipe, "Encerrar sessões da equipe" (foco em
    Cancelar, motivo e reautenticação), avisos de configuração só com o estado, alertas e o link do painel (`rel="noreferrer"`).
    Revisão de segurança (`AUDIT-PLAN011-P10-security.json`): 15 candidatos, 0 confirmados, 1 a validar no PLAN-015 (P10-SEC-C15:
    o gerador do CSV neutraliza também células que começam com tabulação ou retorno de linha e põe toda célula entre aspas).
    Aplicadas C14 ("Cadeia conferida" não promete que nada foi apagado; ARES-QA-075), C13 (o aviso do motivo pede para não escrever
    e-mail), C9 (área fora da lista vira "Área desconhecida") e C5.
    **Para o PLAN-015:** ações só no `admin.` com `ADMIN_IPS` e `no-store`; registro só de acréscimo; toda leitura da lista grava
    `ver_auditoria` na mesma transação (se a gravação falhar, a leitura falha); faixa da cadeia só pelo resultado de
    `conferir_auditoria` (sem `?estado=`), cadeia com chave (HMAC) e âncora externa; página inteira com teto e paginação por chave;
    CSV por POST com motivo e reautenticação no servidor ligada ao período, teto de 31 dias nas datas, colunas fixas sem IP, aparelho
    nem e-mail de cliente, limite de pedidos e a linha `exportar_auditoria` gravada antes do arquivo; Segurança sem IP de ninguém nem
    identificador digitado, avisos de configuração só sim/não, encerrar sessões mantém a de quem pede e audita na mesma transação;
    D-16 confere que quem pede controla a conta, filtra só pelo id do cliente e audita a extração; e-mails de alerta sem IP nem dado
    de cliente; motivo com e-mail ou CPF/CNPJ recusado ou mascarado no servidor.
    **Em aberto com o dono (não alterado):** com auditoria e segurança refeitas, as entradas de LEGADO e a exceção do link claude.ai
    em `equipe-estatico.test.ts` podem sair (lista só encolhe); depende da decisão do dono.
13. **Tela 11 (Celular) aprovada pelo dono em 05/12/2026** ("Aprovo a tela 11"), com os padrões do plano: sem push; sem rede o
    texto é "não enviado" e nada fica na fila. Abaixo de 768 px: barra inferior com 3 itens + "Mais" por visão (mapa fechado
    `BARRA_INFERIOR` em `visao.ts`; suporte Início/Chamados/Clientes, financeiro Início/Reembolsos/Clientes, admin
    Início/Chamados/Reembolsos; "Mais" só com o que a visão abre); tabelas das telas 4 a 7 em cartões (`data-rotulo` com o nome
    da coluna; ordenação some no celular); ficha do cliente só leitura com "Encerrar sessões"; Reembolsos só com "Aprovar" e
    "Para recusar, use o computador." (D-10 agora abaixo de 768 px, não mais 700 px); Chamados sem seleção em lote (o seletor de
    responsável por linha fica); telas Admin com "Use o computador"; campos 16 px e alvos 44 px. Sem rede (`navigator.onLine
    === false`), resposta, motivo, reautenticação e lote mostram "Não enviado…" e mantêm o que foi digitado; faixa `role="status"`
    quando a conexão cai e volta. Resolvida também a largura perto de 800 px da tela 4 (item 7 da tela 4). Tudo isso é UX: o
    esconder por CSS (recusar, ações da ficha, telas Admin) não é controle de acesso.
    Revisão de segurança (`AUDIT-PLAN011-P11-security.json`): 12 candidatos, 0 confirmados, 1 a validar no PLAN-012..016
    (P11-SEC-C11: falha de rede ambígua não pode virar "não enviado, tente de novo" num estorno ou num encerrar sessões).
    Aplicados testes de visão inválida e da página de recusa na barra (C1), da ordem das checagens em `enviarMotivo` e o marcador
    "A conexão voltou" no `dist/`.
    **Para o PLAN-012..016:** Idempotency-Key por diálogo aberto; atualização condicional (`WHERE situacao='para_decidir'`);
    estorno idempotente no Asaas; depois de falha ambígua o cliente diz "não confirmado, confira antes de repetir" (só
    `navigator.onLine === false` é "não enviado"); nunca repetir sozinho um pedido que não é GET; barra e "Mais" pelo papel da
    sessão e toda rota 403 para quem não abre; nenhuma autorização por largura de tela, User-Agent ou client hints (D-10 é só
    UX); lote com teto, checado e auditado por id; sem Service Worker, Background Sync, push nem armazenamento no cliente;
    `Cache-Control: no-store`; sair e "Encerrar sessões" invalidam no servidor na hora.

## 5. Revisão final (tela 12): checklist §8.2 do conceito

Feita em 05/12/2026, depois das correções da tela 12 (antes do commit C12). Fontes: leitura do código por um agente (critérios 1, 2,
3, 5, 6, 7, 9, 10 e contraste calculado pelos tokens), conferência do orquestrador no navegador (127.0.0.1:4321) e por `curl`
(critérios 1, 2, 4, 8), e as baterias de teste. Critérios: 1 papéis · 2 os 5 estados · 3 cor e contraste · 4 teclado · 5 leitor de
tela · 6 dado por visão · 7 motivo, reautenticação e "fica na auditoria" · 8 sem rolagem lateral em 1280 e 375 px · 9 texto de
cliente literal · 10 nenhum dado real.

| Tela | Resultado | Ressalvas |
|---|---|---|
| 1 Componentes | aprovada (implícita) | Aprovação implícita: o dono escolheu a opção A (D-11) em 04/12/2026 («Decisão do dono (04/12/2026): opção A, com vermelho», RT do C1) e seguiu para a tela 2; não há a frase «Aprovo a tela 1». |
| 2 Moldura | aprovada | Título agora dentro de `<main id="conteudo">`; uma faixa de exemplo por página, com o seletor "Estado". |
| 3 Entrar | aprovada | `<main id="conteudo">` (o "Pular para o conteúdo" agora tem destino); faixa "Dados de exemplo". |
| 4 Início | aprovada | — |
| 5 Chamados | ressalva | Os dois textos de resultado da atribuição (lote e linha, `chamados-lote.ts`) terminam em "Nada foi alterado de verdade." sem "Fica na auditoria.", porque `equipe-passo-b.test.ts` (linhas 103-108) fixa esses textos; mudar pede decisão do dono. Responder, nota e resolver já dizem "Fica na auditoria.". O responsável por linha agora só muda pelo botão "Atribuir". |
| 6 Clientes (e ficha Admin) | aprovada | Os 5 estados por `?estado=`; "Reenviar verificação" pede motivo; "Trocar forma de pagamento" pede motivo e reautenticação. |
| 7 Reembolsos | ressalva | Sem o seletor dos 5 estados: `equipe-dev.test.ts` (linha ~1106, tela 7 aprovada) exige que `?estado=` seja ignorado aqui. Vazio agora com `Estado`; conflito existe como pedidos de exemplo. Mudar pede decisão do dono. |
| 8 Painel | aprovada | Os 5 estados; "a definir" com `Pending`. |
| 9 Equipe e papéis | ressalva | E-mails da equipe em `@orbita.exemplo` (item 11 do §4, em aberto com o dono). Os 5 estados; vazio do filtro com `Estado`. |
| 10 Auditoria e Segurança | aprovada | Os 5 estados nas duas; "Cadeia quebrada" continua em `?estado=quebrada`. |
| 11 Celular | aprovada | Conferido na tela 11 (375x812, dois temas). |

**Em todas as telas, manual e pendente:** leitor de tela (NVDA) nas 4 jornadas do conceito §8.4 (responder um chamado, abrir uma
ficha, aprovar um reembolso, recusar com motivo) e o alto contraste do Windows (`forced-colors`); o navegador do orquestrador não
emula os dois. Conferido no navegador: teclado por amostra ("Pular para o conteúdo" leva ao título; foco visível de 3 px; diálogo de
motivo abre no campo, `Esc` fecha e o foco volta ao botão; "Atribuir"), 1280, 640 (equivale a zoom de 200% em 1280) e 375 px sem
rolagem lateral nas 11 telas.

**Contraste (tokens, WCAG):** todos os pares em uso passam nos dois temas (texto 5,6 a 13,8:1; pílulas 4,64 a 6,23:1; bordas
`line-strong` 3,54 a 4,43:1; séries dos gráficos 3,28 a 4,52:1). O único par abaixo de 4,5:1 (`mute` sobre `soft` no claro, 4,22:1)
não está em uso.

**Limpeza:** `src/data/equipe-exemplo.ts` removido; bloco "Para decidir nesta tela" fora das 9 páginas; CSS morto do protótipo fora
de `Equipe.astro` e de `equipe.css`; "Estrutura para discussão" virou "Dados de exemplo"; sem `transform: scale` e sem
`backdrop-filter`; raios por token; a lista `LEGADO` saiu de `equipe-estatico.test.ts` (decisão do dono, 05/12/2026, "Limpar e
manter o link"): as 7 telas seguem as regras estritas e o link do painel em `seguranca.astro` é a única exceção nomeada.

**Riscos do conceito §6.4 no registro:** R3 (F-05), R4 (ARES-SEC-021), R6 (ARES-QA-057) e R13 (ARES-QA-058) já tinham ficha;
entraram ARES-QA-090 (R11, auditoria de leitura) e ARES-QA-091 (R12, aprovar no celular com o autenticador no mesmo aparelho),
como `futura`.

**Pode ficar para depois (auditoria visual):** um jeito só de mostrar resultado (hoje `ResultadoAcao` com exemplos fixos, um
`<template>` repetido em 6 telas e avisos); fileiras de números sem comparação em Equipe, Auditoria, Segurança e Reembolsos; escala
de texto com tamanhos quase iguais (0,75 / 0,78 / 0,81 rem); títulos "Pedidos de reembolso" e "Clientes (ficha completa)" diferentes
do menu; `Tabela.astro` e `FichaCliente.astro` só usados na página de componentes.

**Tela 12 aprovada pelo dono em 05/12/2026** ("Aprovo a tela 12"), com os padrões apresentados: Q-P4 sem ferramenta automática de
acessibilidade nova (nenhuma dependência; as conferências seguem manuais); as ressalvas das telas 5, 7 e 9 ficam como estão até o
dono decidir; NVDA e alto contraste do Windows ficam com o dono. A sugestão para o PLAN-012 (começar a ligação real pela leitura,
Início e Chamados, com as regras do §4 item 13) só vale quando o dono aprovar esse plano.
