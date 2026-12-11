# Órbita: progresso do site

Atualizado em 25/11/2026. As 7 páginas do MVP existem e o fluxo completo funciona em **modo de demonstração**: nada é cobrado, nenhum e-mail é enviado e a “conta” fica só no navegador. Para ir ao ar, faltam decisões da empresa, a revisão jurídica e a parte de servidor.

Painel interativo (status, bloqueios e etapas editáveis): https://claude.ai/artifact/RZyCZu36bXRPF2BjgKmySc (publicado de novo em 06/12/2026, com a etapa do PLAN-012; o link anterior ExDnSrxKMBgHBUrDG3Xskm não abre mais por aqui). Guia: https://claude.ai/artifact/A3kQQ8L66aZ4gZJpR1MMnS. Segurança: https://claude.ai/artifact/45WMoT5mST4oYkXvdt1kV1.

## Situação das páginas

| Página | Rota | Situação | O que falta |
| --- | --- | --- | --- |
| 1. Landing | `/` | Pronta | Revisão jurídica dos exemplos e das 125 citações em revezamento; contatos reais |
| 2. Entrar e criar conta | `/entrar` | Tela pronta, demonstração | Servidor de autenticação (Google ou e-mail e senha + código por e-mail) |
| 3. Checkout | `/assinar/bronze`, `/assinar/prata`, `/assinar/ouro` | Tela pronta, demonstração | Provedor de pagamento, campos seguros do cartão, Pix, nota fiscal |
| 4. Instalar o plugin | `/instalar` | Tela pronta, demonstração | Arquivo real do plugin, link expirável, código de conexão real, nomes dos menus do Claude |
| 5. Portal do cliente | `/conta` e `/conta/*` (7 páginas) | Telas prontas, com a API local | Dados reais em produção, notas fiscais, troca de plano no meio do mês |
| 6. Ajuda | `/ajuda` | Pronta | Canal de suporte e prazo de resposta definitivos |
| 7. Textos legais | `/privacidade`, `/termos`, `/reembolso` | Rascunho | Revisão por advogado; razão social, CNPJ, prazos |
| 8. Para equipes | `/equipes` | Depois do MVP | Só depois do fluxo individual no ar |

## Passo a passo

124 de 182 subtarefas feitas. Cada etapa separa o que já foi feito do que falta. O mesmo conteúdo, com caixas que dá para marcar, está no painel interativo. A fonte das etapas é `docs/etapas.json`.

| Etapa | Feito | Situação |
| --- | --- | --- |
| 1. Base do projeto | 7 de 7 | Concluída |
| 2. Landing | 14 de 17 | Em andamento |
| 3. Movimento | 9 de 10 | Em andamento |
| 4. Fotos reais | 4 de 5 | Em andamento |
| 5. Auditoria de traços de IA | 6 de 6 | Concluída |
| 6. Textos legais | 4 de 9 | Em andamento |
| 7. Entrar e criar conta | 9 de 10 | Em andamento |
| 8. Checkout | 6 de 11 | Em andamento |
| 9. Instalar o plugin | 5 de 11 | Em andamento |
| 10. Portal do cliente | 10 de 18 | Em andamento |
| 11. Ajuda | 3 de 4 | Em andamento |
| 12. Arquitetura e servidor | 9 de 10 | Em andamento |
| 13. Artefatos e entregas | 5 de 5 | Concluída |
| 14. Entrega do plugin (loja do Claude e outras IAs) | 2 de 10 | Em andamento |
| 15. Área do assinante | 4 de 9 | Em andamento |
| 16. Pagamentos (Asaas) | 7 de 8 | Em andamento |
| 17. Ranqueamento no Google | 6 de 9 | Em andamento |
| 18. Landing de vendas (reformulação) | 12 de 12 | Concluída |
| 19. Animação da explosão do átomo | 1 de 3 | Em andamento |
| 20. Publicação | 1 de 6 | Em andamento |
| 21. Para equipes (depois do MVP) | 0 de 2 | Não iniciada |

### 1. Base do projeto (7 de 7)

**Feito**

- [x] Importar briefings, persona e mapa de páginas
- [x] Importar o design system Limiar Esmeralda
- [x] Criar o projeto em Astro com os tokens da marca
- [x] Temas claro e escuro, com escolha salva
- [x] Fontes Newsreader e Hanken Grotesk servidas pelo site
- [x] Repositório no GitHub (privado)
- [x] Repositório movido para Gabriel-Silva-Galvao/orbita-fiscal

**Falta**

- Nada pendente.

### 2. Landing (14 de 17)

**Feito**

- [x] Cabeçalho com logo, links e botão
- [x] Topo com título, frase de apoio e átomo
- [x] Exemplo em três abas, marcado como ilustrativo
- [x] O dia a dia: texto e moldura fixa que troca de foto
- [x] Como funciona: três passos
- [x] Planos Pro e Max, diferença por tarefa
- [x] Confiança com garantias do CDC e da LGPD
- [x] Dúvidas: perguntas frequentes
- [x] Contato com formulário validado
- [x] Rodapé revelado ao final, com tema e cookies
- [x] Reembolso só em letra miúda abaixo dos planos
- [x] Logo e átomo do topo sem o disco verde
- [x] Imagem de compartilhamento (Open Graph)
- [x] Header fixo e nav com botão Assinar

**Falta**

- [ ] Revisão jurídica das 8 citações dos exemplos
- [ ] Revisão jurídica das 125 citações em revezamento
- [ ] Trocar contatos provisórios pelos reais

### 3. Movimento (9 de 10)

**Feito**

- [x] GSAP e ScrollTrigger
- [x] Rolagem suave com Lenis
- [x] Logo com órbita sozinha e no mouse
- [x] Entradas em cascata e títulos palavra por palavra
- [x] Parallax nas cenas com foto
- [x] Página completa e parada com movimento reduzido (no código)
- [x] Cartões de lei em revezamento no topo, nos livros e em Brasília
- [x] Trocas automáticas a cada 6 s: órbita, página e carimbo
- [x] Virada do cartão no hover

**Falta**

- [ ] Conferir na tela com movimento reduzido ativado

### 4. Fotos reais (4 de 5)

**Feito**

- [x] 8 fotos do Unsplash escolhidas pela folha de contato
- [x] Créditos no código e no rodapé
- [x] Foto da base em duotone, sem lente que segue o mouse
- [x] Foto de Brasília que acende do desfoque e respira (sem cartões)

**Falta**

- [ ] Baixar as fotos para o próprio site

### 5. Auditoria de traços de IA (6 de 6)

**Feito**

- [x] Instalar 4 skills de auditoria de design
- [x] Relatório com achados e prioridades
- [x] Remover sobretítulos, ícones decorativos e laços de flutuação
- [x] Nada que tenha ação se move sob o cursor; preço fixo
- [x] Tipografia em rem e alturas sem unidade
- [x] Design system atualizado com as regras

**Falta**

- Nada pendente.

### 6. Textos legais (4 de 9)

**Feito**

- [x] Layout com índice lateral, vigência e aviso de rascunho
- [x] Rascunho da Política de privacidade (LGPD, Marco Civil)
- [x] Rascunho dos Termos de uso (CDC)
- [x] Rascunho da Política de reembolso (CDC art. 49)

**Falta**

- [ ] Revisão por advogado
- [ ] Razão social, CNPJ, endereço e encarregado de dados
- [ ] Prazos de guarda de dados e de estorno
- [ ] Decidir se as consultas são guardadas e se treinam modelos
- [ ] Definir a data de vigência

### 7. Entrar e criar conta (9 de 10)

**Feito**

- [x] Tela com abas Entrar e Criar conta
- [x] E-mail e senha, com mostrar senha e Esqueci a senha
- [x] Verificação em duas etapas por código no e-mail, no cadastro e no login
- [x] Faixa do plano escolhido, com troca
- [x] Estados: código enviado, reenvio, código errado, expirado, já cadastrado, erro
- [x] Volta para a página pedida depois de entrar
- [x] Servidor de autenticação na API FastAPI
- [x] Login pelo Google retirado (só e-mail e senha)
- [x] Envio do código 2FA por SMTP (falta só configurar o provedor)

**Falta**

- [ ] Envio do link de senha nova

### 8. Checkout (6 de 11)

**Feito**

- [x] Resumo do plano com próxima cobrança
- [x] Cartão com conferência de número, validade e código
- [x] Pix com código copia e cola e contagem
- [x] Dados da nota com CPF ou CNPJ validados
- [x] Estados: processando, recusado, aguardando Pix, aprovado
- [x] Conta antes da compra: só abre com login

**Falta**

- [ ] Escolher o provedor de pagamento
- [ ] Trocar os campos do cartão pelos campos seguros do provedor
- [ ] Confirmar pagamentos pelo provedor (webhooks)
- [ ] Pix Automático para a renovação
- [ ] Emissão de nota fiscal

### 9. Instalar o plugin (5 de 11)

**Feito**

- [x] Quatro passos marcáveis com barra de progresso
- [x] Download com estados preparando e link expirado
- [x] Código de conexão (demonstração)
- [x] Pergunta de teste com botão de copiar
- [x] Deu certo? levando ao Portal ou à Ajuda certa

**Falta**

- [ ] Arquivo real do plugin e formato de entrega
- [ ] Link de download que expira em 15 minutos
- [ ] Código de conexão real
- [ ] Confirmar os nomes dos menus do Claude
- [ ] Confirmar quais planos do Claude aceitam plugins
- [ ] Imagem curta do caminho no Claude

### 10. Portal do cliente (10 de 18)

**Feito**

- [x] Quatro abas com endereço próprio
- [x] Plano, próxima cobrança e forma de pagamento
- [x] Reembolso com prazo de 7 dias à vista e acompanhamento
- [x] Cancelar e reativar a assinatura
- [x] Nome, sair e excluir conta
- [x] Dados reais da assinatura vindos do servidor
- [x] Portal em 7 páginas próprias (Início, Plugin, Plano, Alertas, Novidades, Suporte, Conta)
- [x] Menu lateral no computador e barra inferior no celular
- [x] Pix ou boleto pendente e faturas em Plano e pagamento
- [x] Visual mais vivo: saudação, plano com selo, anel de instalação, entrada em cascata

**Falta**

- [ ] Notas fiscais para baixar
- [ ] Novidades da base com data
- [ ] Regra de troca de plano no meio do mês
- [ ] Aviso de pagamento atrasado
- [ ] Seletor de tema claro/escuro no Portal
- [ ] Pergunte agora no Início, com exemplos por público
- [ ] Formulário de suporte dentro do Portal
- [ ] Prévia de alerta para quem não é Ouro

### 11. Ajuda (3 de 4)

**Feito**

- [x] Seis artigos curtos
- [x] Link direto para cada artigo
- [x] Voltar à página de origem

**Falta**

- [ ] Canal de suporte e prazo de resposta definitivos

### 12. Arquitetura e servidor (9 de 10)

**Feito**

- [x] Pesquisa Astro ou React, publicada como artefato
- [x] Decisão: site todo em Astro e backend em Python com FastAPI
- [x] React e adaptador Node instalados (Plano A)
- [x] Rotas do assinante e Checkout renderizadas no servidor
- [x] Middleware que protege as rotas pela sessão da API
- [x] Contrato da API de login documentado
- [x] Criar a API em FastAPI
- [x] GET /auth/sessao e rotas de cadastro, login e código
- [x] Servidor MCP: só o "buraco" documentado, liga depois

**Falta**

- [ ] Escolher onde hospedar o servidor Node e a API

### 13. Artefatos e entregas (5 de 5)

**Feito**

- [x] Design system publicado e atualizado
- [x] Briefings e pendências publicados
- [x] Painel de progresso interativo, republicado na conta atual
- [x] Zips do projeto e dos artefatos
- [x] Projeto no GitHub

**Falta**

- Nada pendente.

### 14. Entrega do plugin (loja do Claude e outras IAs) (2 de 10)

**Feito**

- [x] Decidir o formato: conector MCP remoto + skills
- [x] Pesquisar requisitos da loja do Claude, ChatGPT, Copilot e Gemini

**Falta**

- [ ] Servidor MCP na API com OAuth (PKCE, CIMD e DCR com client_secret)
- [ ] Ferramentas de pesquisa anotadas como leitura e testadas no MCP Inspector
- [ ] Conta de teste para revisão, compatível com a verificação em duas etapas
- [ ] Repositório público do plugin com skills, README e licença
- [ ] Textos, ícone, slug, documentação e suporte da listagem
- [ ] Submeter conector e plugin no diretório do Claude
- [ ] Submeter no diretório do ChatGPT
- [ ] Guia para o TI do cliente no Copilot Studio e no Gemini Enterprise

### 15. Área do assinante (4 de 9)

**Feito**

- [x] Definir as abas e as diferenças entre Pro e Max
- [x] Tutoriais de instalação: Claude, ChatGPT, Copilot e Gemini
- [x] As quatro IAs na landing, com animação
- [x] Status do plugin na tela, em demonstração (espera o servidor MCP)

**Falta**

- [ ] Status do plugin: conexão por IA, uso do mês, versão
- [ ] Novidades (painel de admin na API: integração ainda em aberto)
- [ ] Alertas por tema (Max)
- [ ] Resumo semanal por área (Max)
- [ ] Acesso antecipado e suporte prioritário (Max)

### 16. Pagamentos (Asaas) (7 de 8)

**Feito**

- [x] Mapear a API do Asaas
- [x] Integração real suspensa até haver CNPJ
- [x] Simulação da API do Asaas no backend (clientes, assinaturas, cobranças, webhooks)
- [x] Cartão, Pix e boleto no Checkout
- [x] Formas de pagamento e faturas no Portal
- [x] Liberar acesso só com pagamento confirmado (simulado)
- [x] Ajustar Termos, Reembolso, Ajuda e landing para as três formas

**Falta**

- [ ] Trocar a simulação pela API real (quando houver CNPJ)

### 17. Ranqueamento no Google (6 de 9)

**Feito**

- [x] Pesquisa aprofundada de SEO
- [x] Sitemap, robots.txt e noindex na área logada
- [x] Canonical, títulos, descrições e Open Graph por página
- [x] Dados estruturados: Organization, WebSite, SoftwareApplication
- [x] Página 404 real e domínio único com redirecionamentos
- [x] Core Web Vitals: topo sem atraso no LCP, imagens e fontes

**Falta**

- [ ] Banner de cookies LGPD e GA4 com Consent Mode v2
- [ ] Search Console, Bing Webmaster e IndexNow na publicação
- [ ] Página Sobre com autores e conteúdo revisado

### 18. Landing de vendas (reformulação) (12 de 12)

**Feito**

- [x] Pesquisa aprofundada: o que uma landing de vendas precisa ter
- [x] Plano da nova landing (ordem e papel das seções), aprovado
- [x] Tirar efeitos visuais desnecessários, inclusive no topo
- [x] Tirar o carrossel vertical e resumir numa linha
- [x] Exemplos como respostas do Claude Opus 5.5, com e sem o plugin
- [x] Reformular o visual para vender o máximo
- [x] Apresentação visual: IA gerando as respostas e átomo de lítio de volta
- [x] Respostas geradas ao vivo com e sem a Órbita e átomo de volta na landing
- [x] Bloco "O que a Órbita consulta" no lugar da cena da biblioteca
- [x] Foto de Brasília sem cartões, entrada suave
- [x] Formulário de contato na Ajuda e prévia na inicial
- [x] Átomo mais lento no topo e na logo

**Falta**

- Nada pendente.

### 19. Animação da explosão do átomo (1 de 3)

**Feito**

- [x] Definir quando toca: uma vez, na confirmação do pagamento

**Falta**

- [ ] Explosão do átomo e elétrons virando as abas novas
- [ ] Versão para movimento reduzido e botão Pular

### 20. Publicação (1 de 6)

**Feito**

- [x] sitemap.xml e robots.txt

**Falta**

- [ ] Escolher hospedagem e domínio
- [ ] Formulário de contato enviando de verdade
- [ ] Teste com leitor de tela
- [ ] Tirar o modo de demonstração
- [ ] Publicar o site

### 21. Para equipes (depois do MVP) (0 de 2)

**Feito**

- Nada concluído ainda.

**Falta**

- [ ] Página /equipes
- [ ] Formulário de interesse

## Rodada de testes (25/11/2026)

Os pedidos da rodada, com diagnóstico, decisões e testes, estão em [docs/rodada-de-testes.md](docs/rodada-de-testes.md).

**Feito**

- [x] Bloco A, correções: login que "não salvava" e sessão com "manter conectado", rodapé, QR do Pix, download do plugin (pacote de demonstração), cards vivos, títulos sem ponto, topo sem o átomo, seções removidas, header igual em todo o site e botão do header conforme o plano
- [x] Bloco B, landing: exemplos sorteados no topo e a página `/bases` (O que a Órbita cobre)
- [x] Bloco E: planos Bronze, Prata e Ouro, área empresarial com o envelope animado e o público "advogados, contadores e empresários"
- [x] Item 17: documentação do backend e da segurança, com os riscos críticos S1 e S2 corrigidos
- [x] Itens 5 e 8: Portal em 7 páginas, com layout de produto (detalhe abaixo)
- [x] Item 53 (26/11/2026): correções da revisão de segurança ARES, um commit por achado, com teste de regressão (S4, S6, S8 e S18 corrigidos; S5, S7 e S9 em parte). Registro de todas as vulnerabilidades no artefato [Vulnerabilidades da Órbita](https://claude.ai/artifact/UqJWvjZsAcGB94uDhCssjD); detalhe em [docs/ciberseguranca.md](docs/ciberseguranca.md). A API de desenvolvimento agora precisa de `ORBITA_ENV=development`.

- [x] Fase de segurança encerrada (27/11/2026): registro único de vulnerabilidades em `docs/seguranca/registro.json` (61 fichas em quatro situações: corrigidas, em observação, futuras e não necessárias), painel [Segurança da Órbita](https://claude.ai/artifact/HPpHTMdkdzKGD2T5Xr41d6) e checklist obrigatório para toda funcionalidade nova (`docs/ciberseguranca.md`, seções 0 e 8, e `CLAUDE.md`). O que ficou é para antes de publicar.
- [x] Suporte e administração, fase de planejamento (27/11/2026): estrutura das telas em `/equipe` (só no desenvolvimento), plano do suporte em [docs/suporte.md](docs/suporte.md) e plano da administração em [docs/admin.md](docs/admin.md). Próximo passo: login da equipe com app autenticador, papéis e auditoria.

**Suporte e administração: decisões (27/11/2026)**

- Endereço: subdomínios próprios, `admin.<domínio>` e `suporte.<domínio>`; nada da equipe abre pelo site.
- Chamados em sistema próprio, abertos pelo Portal e por e-mail; chat no site documentado como ideia.
- O Suporte vê o resumo do plugin (ativo, se baixou, última conexão, IAs); a foto completa de uso fica para depois.
- Atendimento: uma pessoa, em dias úteis, sem prazo prometido no Portal.
- Equipe entra com app autenticador; não haverá "entrar como o cliente"; auditoria guardada por 5 anos.
- Reembolso passará a ser aprovado pela equipe (prazo de 2 dias úteis, recusa só por motivo de lista fechada); questionário opcional e foto de uso do plugin já são gravados em cada pedido.

**Portal do assinante (itens 5 e 8, 25/11/2026)**

- Layout `src/layouts/Portal.astro`: menu lateral com o plano e as 7 páginas; no celular, barra inferior (Início, Plugin, Novidades, Plano) e a folha "Mais"; cabeçalho com o nome da página, busca na Ajuda, avatar com menu e "Voltar ao site".
- Páginas em `src/pages/conta/`: Início, Plugin e conexões, Plano e pagamento, Alertas e resumo (Ouro), Novidades da base, Suporte e Conta e segurança. Novidades, Suporte e Conta abrem mesmo sem plano.
- Plano e pagamento mostra o Pix (QR e copia e cola) ou o boleto da cobrança pendente e a tabela de faturas da API.
- Visual mais vivo, dentro das regras do projeto: saudação pelo nome, cartão do plano com o átomo e o selo de situação que pulsa ao abrir, anel de progresso da instalação com os 4 passos, entrada das páginas em cascata, esqueleto que respira enquanto carrega e o destaque da página atual deslizando no menu na troca de página. Com movimento reduzido, tudo fica parado.
- Endereços antigos (`/conta#plano`, `#cancelar` etc.) levam às páginas novas.
- Não verificado na tela: o modo de demonstração sem a API, o deslizar do menu entre páginas e o movimento reduzido.

**Falta**

- [ ] Bloco C: item 9 (Conta e segurança completa), item 11 (Checkout branco) e item 3 (boas-vindas)
- [ ] Bloco F: 30 (FAQ), 31 (/bases), 32 (rodapé), 33 (compra só do que faz sentido e comparação de planos), 29 (Sandbox do Asaas) e 28 (avaliações)
- [ ] Bloco G (ideias da revisão do Portal, aguardando decisão): ver abaixo
- [ ] Segurança, decisões pendentes antes de publicar (`docs/ciberseguranca.md`, seção 4.2): cobrança do upgrade no meio do mês, cartão pela página ou tokenização do Asaas (S3), 409 do cadastro, reembolso depois de cancelar e proxy de produção (limite por IP, CAPTCHA, cabeçalhos das páginas estáticas)

**Bloco G: ideias da revisão do Portal (25/11/2026), para decidir**

1. Seletor de tema claro/escuro no Portal (hoje só existe no rodapé do site), no menu do avatar.
2. "Pergunte agora" no Início: 3 perguntas de exemplo, uma por público, com botão para copiar e abrir o Claude.
3. Plugin e conexões: trocar os números zerados por uma frase até haver dados do servidor MCP, ou manter.
4. Alertas para quem não é Ouro: prévia de um alerta, marcada como exemplo, ao lado do upgrade.
5. Suporte: formulário dentro do Portal, com e-mail e plano já preenchidos, em vez de levar a `/ajuda#contato`.
6. Novidades: filtro por tribunal ou órgão (depende das novidades terem esse dado).
7. Esconder o selo "Ouro" do menu para quem já é Ouro.
8. Levar o visual novo do Início para Plano, Plugin e Suporte.
9. Fora do Portal, já no item 33: o Checkout ainda deixa quem assina o Prata comprar o Prata de novo.

## 03/12/2026: PLAN-009 e remediação (ciclo 1)

- [x] **Demo e aparelhos (API):** plano Demo de 7 dias, credencial por plano, limite de 2 aparelhos (1 no Demo); desligado por padrão. Nenhuma rota pública emite credencial (depende do OAuth).
- [x] **Nossa história no ar** (decisão do dono, sem trava de 404), com o "até 10x" como estimativa interna em gráfico interativo, sem frases pessoais, Ana "Engenheira de computação"; fotos só com autorização.
- [x] **Segurança corrigida e verificada (REVIEW-014):** SEC-035 (guarda do servidor; produção só por `npm start`) e SEC-004 (`?next=`; precisa de `npm run build`).
- [x] **Corrigidas na remediação (verificadas no REVIEW-015, FINAL-REVIEW-7 aprovada):** SEC-045 (ex-assinante recriando conta), QA-034 (bytes de controle na guarda), QA-040 (prazo de guarda de `demos`), QA-041 (e-mail fora dos logs), QA-036 (alegação "até 10x" sob checagem de fonte).
- [x] **Registro de segurança:** 120 fichas, com observações para os resíduos (OAuth, `/plugin/uso`, formato de erro, autorizações da equipe).
- Testes (03/12/2026): API 910, site 107, servidor 31 (por `npm start`).
- Concluído: o REVIEW-015 e a revisão final (FINAL-REVIEW-7) fecharam o PLAN-009; o admin e o suporte, Fase 0 e Fase 1, vêm a seguir (abaixo).

## 03/12/2026: PLAN-010, admin e suporte, Fase 0 e Fase 1

- [x] **Base segura entre processos (Fase 0):** migrações e cadeia de auditoria sob `BEGIN IMMEDIATE`, formato de erro único nas duas APIs, sem eco da entrada no 422, API da equipe com o cliente do Asaas injetável e varredura de todas as rotas da equipe.
- [x] **Login da equipe (Fase 1, API):** `/equipe/v1` com senha e app autenticador (TOTP) ou código de recuperação, cookie por área, bloqueio por conta e por área (5 em 15 min) e 20 por IP, tabela de permissões que nega por padrão, `ADMIN_IPS`, comandos `primeiro-admin` e `resetar-fator`.
- [x] **Telas:** o entrar e a moldura de `/equipe` falam com a API quando `PUBLIC_EQUIPE_API_URL` existe; configurações `site-suporte` e `site-admin`. Sem a variável, continuam maquete.
- [x] **Revisão do F1-T4:** corrigidas ARES-QA-050 (bloqueio valia para as duas áreas) e ARES-QA-051; QA-052 a QA-056 ficaram como observação.
- [x] **Registro de segurança:** 145 fichas (QA-057 a QA-068: R6, R13, banco compartilhado `futura`, topologia de cookies `needs_validation` e resíduos).
- [x] **Documentos:** `docs/decisoes-admin-suporte.md` (D-01 a D-08 e DN-01 a DN-14, com o que foi feito) e `docs/admin.md` atualizado.
- Testes (03/12/2026): API 1453 (1452 passaram e 1 xfail esperado), site 128, servidor 31.
- Falta: a verificação 3x de QA-050 a QA-052 e a revisão de segurança da execução; o teste manual do dono (primeiro Admin e as telas nas portas 4322 e 4323); nada foi aberto num navegador nem contra a API ao vivo.

## 04/12/2026: PLAN-010, remediação (ciclo 1)

- [x] **Achados do REVIEW-016 corrigidos:** SEC-046 (um anônimo trancava o membro no `suporte.`: o bloqueio passa a ser por conta, área e rede de origem, /24 no IPv4 e /64 no IPv6; o teto de 20 por conta só avisa os Admins; um e-mail de bloqueio por conta e área por janela), QA-069 (o relógio do `primeiro-admin` e do `resetar-fator` anda junto com a digitação), QA-070 (comando novo `desbloquear --email` no servidor), QA-071 (`ADMIN_IPS` conferido a cada pedido do `admin.`, 403 `ip_recusado`, sessão mantida), QA-077 (413 em corpo grande sem Content-Length) e QA-076 (cabeçalhos de segurança no preflight CORS da API da equipe; a API do cliente segue com a ordem antiga, ainda aberta).
- [x] **Registro de segurança:** 158 fichas. Novas: SEC-046 e QA-069 a QA-079 (QA-072 a 075 e 078 como `futura`/`observacao`, QA-079 precisa de validação) e a OBS-010, de processo (edição por shell no security_review e `record-tests` antes da documentação commitada).
- [x] **Documentos:** `docs/decisoes-admin-suporte.md` (DN-09, D-07 e DN-10 reescritas), `docs/admin.md`, `docs/ciberseguranca.md` (5.1, décima rodada) e o guia.
- Testes (04/12/2026, depois de todas as correções): API 1532 (1531 passaram e 1 xfail esperado), corridas 41, site 128, servidor 31 (por `npm start`).
- Verificação: o REVIEW-017 verificou as 6 corrigidas do ciclo 1, com 3 concordâncias cada, e achou três pontos novos (SEC-047, QA-080 e QA-082), tratados no ciclo 2. Nenhum risco foi aceito pelo dono neste ciclo.

## 04/12/2026: PLAN-010, remediação (ciclo 2)

- [x] **SEC-047 (média):** com a senha certa, o limite de chutes do segundo fator valia por rede; agora há um contador por conta e área, em todas as redes (`EQUIPE_LIMITE_FATOR`, padrão 10 em 15 min), com bloqueio de 900 s, auditoria `bloqueou_conta_fator` e e-mail só aos Admins. Commit `b1a7af5`.
- [x] **QA-080:** `ADMIN_IPS` só com separadores (por exemplo `","`) passava na partida em produção; agora é recusado. Commit `63d08ad`.
- [x] **QA-082:** o preflight CORS da API do cliente sai com os cabeçalhos de segurança, como na API da equipe. Commit `1f3a176`.
- [x] **Registro de segurança:** 163 fichas. Novas: QA-080 a QA-083; a QA-081 (resíduos pequenos, observação) e a QA-083 (`futura`: troca de senha da equipe antes do uso real, resíduo Q1 da SEC-047).
- [x] **Documentos:** `docs/decisoes-admin-suporte.md` (3.2), `docs/admin.md`, `docs/ciberseguranca.md` (5.1, décima primeira rodada) e o guia.
- Testes (04/12/2026, depois de todas as correções): API 1569 (1568 passaram e 1 xfail esperado), corridas 42, site 128, servidor 31 (por `npm start`).
- Verificação: o REVIEW-018 verificou a SEC-047, a QA-080 e a QA-082, com 3 concordâncias cada, e achou a SEC-048 (tempo do 401), tratada no ciclo 3. Nenhum risco foi aceito pelo dono neste ciclo.

## 04/12/2026: PLAN-010, remediação (ciclo 3)

- [x] **SEC-048 (baixa):** o 401 de quem acertava a senha e errava o código demorava 1,6 a 2,0 ms a mais que o de quem errava a senha, porque só ele gravava uma linha na finalização. Agora a fase 1 grava uma linha provisória e a fase 3 a fecha com um comando (`UPDATE` ou `DELETE`) em todo 401, no login e na reautenticação. Commit `8eb6626`. Resíduos por desenho: só a tentativa que faz cair um limite escreve mais, a igualdade foi medida só em processo e a fase 1 de e-mail inexistente grava uma linha a menos.
- [x] **Registro de segurança:** 170 fichas. Novas: SEC-048 (causa raiz corrigida em `8eb6626`, resíduo aceito pelo dono em 04/12/2026), QA-084, QA-085 e QA-086 (informativas, abertas) e, do REVIEW-019, QA-087, QA-088 e QA-089. Por decisão do dono em 04/12/2026, as três ficam fora do ciclo 3, para depois das telas. A QA-086 teve o item 5 (docstrings) resolvido no `8eb6626`.
- [x] **Documentos:** `docs/decisoes-admin-suporte.md` (3.3), `docs/admin.md`, `docs/ciberseguranca.md` (5.1, décima segunda rodada) e o guia.
- Testes (04/12/2026, depois da última edição de código): API 1601 (1600 passaram e 1 xfail esperado), corridas 42, site 128, build e servidor 31.
- Verificação: o REVIEW-019 confirmou a causa raiz (invariante de linhas 3/3, 8 de 9 células de tempo; R x W da rodada 3 não passou). O dono aceitou o resíduo da SEC-048 em 04/12/2026; o aceite não cobre a medida só em processo (pela rede, nunca medido).
- Falta: a revisão final do ciclo 3 e o PLAN-011 (telas da equipe com dados de exemplo); o teste manual do dono (QA-068), republicar o guia e o painel e decidir se a troca de senha da equipe vem antes (QA-083); QA-084 a QA-089 depois das telas.

## 04/12/2026: PLAN-011, telas da equipe com dados de exemplo

- [x] **C0:** só texto, commit `9f4fed8` (registro do aceite da SEC-048 e do REVIEW-019).
- [x] **Base da tela 1:** as telas da equipe saíram de `src/pages/equipe/` e agora só existem no `astro dev` (rotas em `src/equipe/rotas.mjs`, páginas em `src/equipe/paginas/`); no build de produção `/equipe/*` dá 404 e o `dist/` não leva dados de exemplo.
- [x] **Tela 1, `/equipe/componentes`:** pronta e aprovada pelo dono em 04/12/2026. Decisões: cores de situação opção A (D-11, vermelho só em `.eq`, fora de `tokens.json`/`tokens.css`), densidade única (36 px, 44 px no celular), sem ferramenta nova de acessibilidade (Q-P4), nomes de exemplo mantidos. A opção B foi removida do CSS e da página.
- Testes (04/12/2026, depois da opção A): `npm run test:site` 240, `npm run build`, `npm run test:servidor` 45 e `npm run test:equipe` 20 (sobe o `astro dev` numa porta livre); evidência: `audit/evidence/api-tests/plan011/20261204-1550*-p1c-*.txt`.
- [x] **Tela 2, Moldura (aprovada pelo dono em 04/12/2026; decisões em `docs/design-equipe.md` §4):** menu lateral por área e por visão (item que a visão não abre não existe no HTML), barra com área, pessoa, papel, busca (só e-mail completo ou id), tema Sistema/Claro/Escuro (`of-theme`), "Sessão 27 min", "Reautenticado 4:32" (simulado), aviso de expiração por "Simular aviso", atalhos (`/`, `g c`, `g l`, `?`) e caminho "Órbita › Área › Página". Área Admin em `/equipe/admin/*` (Q-P2); "Ver como" é `?como=` validado no servidor de dev, sem `localStorage` (Q-P3, que por decisão do dono de 04/12/2026 vale mais que a cláusula "sem mudar asserção": o teste `maquete intacta` de `equipe-api.test.ts` foi reescrito). O campo "Perguntas" do plugin saiu da área Suporte (matriz do PLAN-011 §7). Testes (depois da última edição): `test:site` 259, `test:equipe` 34, `build`, `test:servidor` 46; evidência: `audit/evidence/api-tests/plan011/20261204-1631*-p2b-*.txt`.
- [x] **Tela 3, Entrar (aprovada pelo dono em 04/12/2026; decisões em `docs/design-equipe.md` §4):** só o ramo de exemplo de `/equipe/entrar` mudou (o ramo real, com `PUBLIC_EQUIPE_API_URL`, ficou igual). Estados por `?passo=` (lista fechada) e `?motivo=` (lista fechada): passo da senha, código do app, código de recuperação, erro único "E-mail, senha ou código incorretos." (igual nos três casos e, para senha e código, sempre no passo 2, como no login real), bloqueio genérico sem tempo, sessão expirada com motivo e "Entrar de novo" com volta segura (`caminhoSeguro`, só caminho de `/equipe`), convite (senha de 12+ caracteres, quadro do QR sem segredo, códigos de exemplo com "Guardei os códigos" obrigatório, convite vencido e usado). Dados em `src/equipe/dados/comum/entrar.json`. Nenhuma requisição na maquete. Aprovar a tela não prova o login real (QA-068). Testes (depois da última edição): `test:site` 267, `test:equipe` 43, `build`, `test:servidor` 48; evidência: `audit/evidence/api-tests/plan011/20261204-*-p3c-*.txt`.
- [x] **Tela 4, Início do suporte (aprovada pelo dono em 04/12/2026; decisões em `docs/design-equipe.md` §4):** `/equipe` refeito. Dados por visão em `src/equipe/dados/area-suporte/<visao>/inicio.json` (o do suporte não tem reembolsos nem a contagem); 4 números como links com nome completo (os 2 de reembolso só Financeiro e Admin), fila "Esperando resposta há mais tempo" (nome e plano, id na 1ª coluna, marca depois de 1 dia útil), carimbo "Atualizado às" com `aria-live` e botão "Atualizar" (GET, sem timer nem rede), estados por `?estado=` (erro e conflito só no bloco da fila). Padrões aplicados: aviso de chamado novo só por e-mail, sem meta pública, nome + plano, total de online não mostrado. Com sessão real o `?estado=` de exemplo não vale. Testes (depois da última edição): `test:site` 278, `test:equipe` 49, `build`, `test:servidor` 48; evidência: `audit/evidence/api-tests/plan011/20261204-1733*-p4b-*.txt`.
- [x] **Tela 5, Chamados (aprovada pelo dono em 04/12/2026; decisões em `docs/design-equipe.md` §4):** `/equipe/chamados` refeito, sem o âmbar `#d98a00` (a exceção do legado acabou). Dados por visão em `src/equipe/dados/area-suporte/<visao>/chamados.json` (7 chamados, as 5 situações de `docs/suporte.md`; o do suporte não tem o link nem o texto do pedido de reembolso) e textos comuns em `comum/chamados-textos.json`. Fila com filtros Situação, IA e Responsável ("Sem responsável" é uma opção), em lista fechada espelhada na URL e conferida no servidor (valor fora da lista vira o padrão e nada é ecoado); conversa em `<ol>` de `<article>` com a nota interna marcada pelo texto "Nota interna (o cliente não vê)"; mensagens hostis literais aparecem como texto; resposta pronta, caixa com rótulo e contador de 5.000, "Responder", "Nota interna" e "Marcar resolvido" sem efeito (resultado de exemplo); faixa de conta suspensa (o link do pedido só para Financeiro e Admin); chamado sem conta com a ação na conta desabilitada ("confirme a identidade antes", F-13); anexo só como item "Baixar" de exemplo. Estados por `?estado=` (erro na fila, conflito na conversa); com sessão real o `?estado=` de exemplo não vale. Padrões: 5 situações + filtro, anexos PNG/JPG/PDF até 5 MB e 3 por mensagem, Financeiro e Admin veem os chamados, faixa mais link só para fin/admin. Os testes estáticos passaram a tirar comentários sem confundir o `/*` de um glob entre aspas (antes parte da moldura e das telas 4 e 5 ficava fora das varreduras). Testes (depois da última edição): `test:site` 297, `test:equipe` 58, `build`, `test:servidor` 48; evidência: `audit/evidence/api-tests/plan011/20261204-175*-p5b-*.txt`.
- [x] **Visual de dashboard (passo A) — aprovado pelo dono em 04/12/2026** (EVID: `test:site` 338, `test:equipe` 61, `build`, `test:servidor` 48 em `audit/evidence/api-tests/plan011/20261204-18*-vA-*.txt`; revisão de segurança `AUDIT-PLAN011-VA-security.json`, 0 confirmados). Padrão da Órbita (tema pelo sistema, sem fundo branco forçado), mais intuitivo: resumo sob o título, menu recolhível, cartões KPI, gráficos SVG com tabela alternativa, abas, tabela ordenável com filtro rápido, avisos (toast) e a ficha de cliente interativa, tudo em `/equipe/componentes`. O passo B liga a interação do admin em Início e Chamados.
- As 12 telas do PLAN-011 estão aprovadas (05/12/2026); a ligação real fica para o PLAN-012..016.
- [x] **Interação do admin em Início e Chamados (passo B) — aprovado pelo dono em 05/12/2026** (EVID: `test:site` 357, `test:equipe` 70, `build`, `test:servidor` 48, 0 falhas, em `audit/evidence/api-tests/plan011/20261205-03*-vB2-*.txt`; revisão de segurança `AUDIT-PLAN011-VB-security.json`, 0 confirmados). Início: números em `CartaoKpi` (variação e minigráfico) e fila em `TabelaDados`; só no Admin, gráfico "Chamados por dia" (abas 7/30 dias) e "Atalhos do admin". Chamados: chips com a contagem por situação (todas as visões); só no Admin, caixas de seleção, barra de lote e responsável por linha, com resultado de exemplo em aviso. VA-SEC-C9: `TabelaDados` e `CartaoKpi` só aceitam `#trecho` ou `/caminho` (`hrefSeguro`). Duas asserções antigas supunham a fila como única tabela do Início; o dono decidiu reapontá-las para a tabela da fila (05/12/2026, `docs/design-equipe.md` §4). O link da faixa de conta suspensa também passa por `hrefSeguro` (VB-SEC-C6).
- [x] **Tela 6 (Clientes) — aprovada pelo dono em 05/12/2026** (EVID: `test:site` 377, `test:equipe` 83, `build`, `test:servidor` 48, 0 falhas, em `audit/evidence/api-tests/plan011/20261205-1541*-v6c-*.txt`; revisão de segurança `AUDIT-PLAN011-P6-security.json`, 15 candidatos, 0 confirmados; P6-SEC-C6 aplicada: o documento sempre pede reautenticação). `/equipe/clientes` (área Suporte) e `/equipe/admin/clientes` (ficha completa, só a visão admin) com busca `role="search"` por e-mail completo ou id ("Nada encontrado para esse e-mail", igual para qualquer texto), um cartão interativo (`CartaoCliente`) com abas, copiar, aparelhos, chamados, faturas (Financeiro e Admin, sem QR nem linha digitável), linha do tempo e ações por papel (sem "trocar plano" e sem "entrar como o cliente"). Documento inteiro inválido só na área Admin, depois de motivo e reautenticação, por 60 s. Dados em `area-suporte/<visao>/clientes.json` e `area-admin/admin/clientes.json`. Padrões aplicados: Suporte sozinho reenvia a verificação e encerra sessões; suspender não cancela a cobrança; o cliente é avisado quando a equipe encerra as sessões.
- [x] **Tela 7 (Reembolsos) — aprovada pelo dono em 05/12/2026** (EVID: `test:site` 392, `test:equipe` 89, `build`, `test:servidor` 48, 0 falhas, em `audit/evidence/api-tests/plan011/20261205-160*-v7b-*.txt`; revisão de segurança `AUDIT-PLAN011-P7-security.json`, 12 candidatos, 0 confirmados; P7-SEC-C5 aplicada: o diálogo de motivo para se a reautenticação pedida não existir). `/equipe/reembolsos` (área Suporte; só Financeiro e Admin, o Suporte vê "Seu papel não abre esta tela" e não recebe dado nenhum): resumo da fila em cartões, abas Para decidir / Em análise / Decididos, cartão do pedido (revisão manual, dia N de 7, prazo, escalonamento do vencido, questionário, foto de uso, pagamentos sem QR), filtro rápido, lista dos decididos ordenável, conflitos 409 e "mesmo CPF/CNPJ" como pedidos de exemplo, diálogos de aprovar e recusar (4 motivos da lista, sem "por uso") sempre seguidos da reautenticação. Sem "Fazer oferta" (D-14, padrão). Tudo de exemplo.
- [x] **Tela 8 (Painel) — aprovada pelo dono em 05/12/2026** (EVID: `test:site` 401, `test:equipe` 92, `build`, `test:servidor` 48, 0 falhas, em `audit/evidence/api-tests/plan011/20261205-161*-v8b-*.txt`; revisão de segurança `AUDIT-PLAN011-P8-security.json`, 10 candidatos, 0 confirmados). `/equipe/admin/painel` só para o Admin: 6 números com definição e período (só "Online agora" e "Reembolsos com valor" com valor; o resto "a definir"), fuso America/Sao_Paulo escrito, online em 24 h e 7 dias com resumo para leitor de tela e tabela, "Quem está online" com motivo e reautenticação (sem lista no exemplo).
- [x] **Tela 9 (Equipe e papéis) — aprovada pelo dono em 05/12/2026** (EVID: `test:site` 410, `test:equipe` 96, `build`, `test:servidor` 48, 0 falhas, em `audit/evidence/api-tests/plan011/20261205-163*-v9b-*.txt`; revisão de segurança `AUDIT-PLAN011-P9-security.json`, 14 candidatos, 0 confirmados, 1 a validar no PLAN-015). `/equipe/admin/equipe` só para o Admin: tabela da equipe (2º fator só app), convites pendente/vencido/usado com papel fixo, mudar papel, resetar 2º fator, encerrar sessões e remover, todos com motivo e reautenticação; recusas de exemplo na própria linha; matriz de papéis só de leitura.
- [x] **Tela 10 (Auditoria e Segurança) — aprovada pelo dono em 05/12/2026** (EVID: `test:site` 422, `test:equipe` 102, `build`, `test:servidor` 48, 0 falhas, em `audit/evidence/api-tests/plan011/20261205-165*-v10b-*.txt`; revisão de segurança `AUDIT-PLAN011-P10-security.json`, 15 candidatos, 0 confirmados, 1 a validar no PLAN-015). `/equipe/admin/auditoria` e `/equipe/admin/seguranca` só para o Admin. Auditoria: faixa da cadeia (conferida / quebrada na linha N), filtros de listas fechadas, páginas anunciadas, cliente só por id, linha `ver_auditoria`, "Exportar CSV" com motivo e reautenticação, 31 dias e aviso de fórmula, sem gerar arquivo. Segurança: tentativas de login sem IP, bloqueios, sessões da equipe, "Encerrar sessões da equipe" com motivo e reautenticação, avisos de configuração só com o estado, alertas e o link do painel.
- [x] **Tela 11 (Celular) — aprovada pelo dono em 05/12/2026** (EVID: `test:site` 433, `test:equipe` 110, `build`, `test:servidor` 48, 0 falhas, em `audit/evidence/api-tests/plan011/20261205-175*-v11b-*.txt`; revisão de segurança `AUDIT-PLAN011-P11-security.json`, 12 candidatos, 0 confirmados, 1 a validar no PLAN-012..016). Abaixo de 768 px nas telas 4 a 7: barra inferior com 3 itens + "Mais" por visão, tabelas em cartões, ficha só leitura com "Encerrar sessões", Reembolsos só com "Aprovar" e "Para recusar, use o computador.", Chamados sem lote, telas Admin com "Use o computador", campos 16 px e alvos 44 px. Sem rede: "Não enviado", o texto fica no campo e nada vai para fila. A fila do Início perto de 800 px não rola mais para o lado.
- [x] **Tela 12 (Revisão final) — aprovada pelo dono em 05/12/2026** (EVID: `test:site` 442 (`audit/evidence/api-tests/plan011/20261205-201900-tv-test-site.txt`), `test:equipe` 120 (`…-201901-tv-test-equipe.txt`), `build` (`…-201925-tv-build.txt`), `test:servidor` 48 (`…-201929-tv-test-servidor.txt`), 0 falhas, no TV do PLAN-011; API 1601 = 1600 passando + 1 xfail (`audit/evidence/pytest/20261205-201900-plan011-tv-suite`) e corridas 42 (`audit/evidence/pytest/20261205-202439-plan011-tv-corridas`); `origin/main` = `87e4adb` (enviado em 05/12/2026 com o OK do dono; antes `1476825`); revisão de segurança `AUDIT-PLAN011-P12-security.json`, 10 candidatos, 0 confirmados). Checklist §8.2 nas 11 telas em `docs/design-equipe.md` §5 (ressalvas nas telas 5, 7 e 9, abertas com o dono); seletor de 5 estados de exemplo (`?estado=`, lista fechada, ignorado no modo real) em Início, Chamados, Clientes, Painel, Equipe, Auditoria e Segurança; título dentro de `<main id="conteudo">`; "Reenviar verificação" com motivo e "Trocar forma de pagamento" com motivo e reautenticação; "Atribuir" por linha em Chamados; `src/data/equipe-exemplo.ts` e a lista `LEGADO` removidos; ARES-QA-090 (R11) e ARES-QA-091 (R12) no registro. NVDA e alto contraste do Windows ficam com o dono.

## 05/12/2026: PLAN-012, Clientes e Reembolsos ligados à API (concluído em 08/12/2026)

- [x] **C0 (`21c0b29`)**: correções do PLAN-011 (QA-092, QA-096, QA-097: com a conta real os pop-ups de confirmação não mostram campo de senha). EVID: `test:site` 454, `test:equipe` 121, `test:equipe-real` 15, `build`, `test:servidor` 48 em `audit/evidence/api-tests/plan012/20261205-2159*-c0c-*.txt` e `…-2200*-c0c-*.txt`; revisão `AUDIT-PLAN012-C0-security.json` (0 vulnerabilidades).
- [x] **C1**: migração 12 (colunas da decisão de reembolso pela equipe, `equipe_idempotencia`, `equipe_uso`; reversão recusa com decisão em curso ou não confirmada) e o comando `python -m app.equipe.comando semente-exemplo` (6 clientes fictícios `@exemplo.com.br`, CPF/CNPJ inválidos de propósito, 6 casos de reembolso; recusa em produção, sem a simulação do Asaas, em banco com usuário real e na segunda vez). EVID: API 1632 = 1631 passando + 1 xfail (`audit/evidence/pytest/20261205-222846-plan012-c1b-suite`), corridas 42 (`…/20261205-223422-plan012-c1b-corridas`); revisão `AUDIT-PLAN012-C1-security.json` (0 vulnerabilidades; reversão e semente reforçadas).
- [x] **C2**: ação `ver_reembolsos` na matriz (Financeiro e Admin no `suporte.`), limites por pessoa (`api/app/equipe/limites.py`: busca 60/10 min, ficha 120/10 min, documento inteiro 10/h, decisão 20/h; 429 `limite_excedido`; registros apagados em 2 dias pela rotina `limpeza`), CORS da API da equipe aceita `Idempotency-Key`, e o cliente do Asaas separa falha certa (não conectou, 4xx) de falha ambígua (tempo esgotado depois de enviar, 5xx e 408/409/423/425/429 numa escrita, resposta ilegível; decisão do dono de 06/12/2026). EVID: API 1698 = 1697 passando + 1 xfail (`audit/evidence/pytest/20261206-140238-plan012-c2b-suite`), corridas 42 (`…/20261206-140824-plan012-c2b-corridas`); revisão `AUDIT-PLAN012-C2-security.json` (0 vulnerabilidades), vermelho antes em `…/20261206-134033-plan012-c2-antes2`.
- [x] **C3**: API de Clientes da equipe: `POST /equipe/v1/clientes/busca` (e-mail ou id exatos, no corpo, nunca `LIKE`; o termo não é guardado), `GET /clientes/{id}` (ficha montada por lista de campos permitidos por papel e área; documento mascarado; faturas sem link, QR ou linha digitável; falha do Asaas só tira as faturas), `POST /clientes/{id}/documento` (só Admin no `admin.`, com reautenticação, motivo, 10 por hora, auditado antes de devolver, vale 60 s) e `POST /clientes/{id}/sessoes/encerrar` (motivo, auditado, e-mail ao cliente pela fila). Leituras auditadas (Q-04); 403 e 429 auditados com uma linha por pessoa, ação e minuto (Q-14). EVID: API 2048 = 2046 passando + 1 xfail + 1 pulado de propósito (`audit/evidence/pytest/20261206-183104-plan012-c3b-suite`), corridas 48 (`…/20261206-183746-plan012-c3b-corridas`), contrato 226 testes (`…/20261206-182913-plan012-c3-contrato`); revisão `AUDIT-PLAN012-C3-security.json` (0 vulnerabilidades); fichas QA-098 e QA-099 no registro (180).
- [x] **C4**: tela Clientes no modo real (com `PUBLIC_EQUIPE_API_URL`): busca por POST (o e-mail nunca vai para a URL), ficha desenhada no navegador só com `textContent` a partir da API, blocos por papel, "Encerrar sessões" com motivo, "Mostrar documento inteiro" com motivo e a confirmação com senha de verdade (o documento some em 60 s), menu e barra inferior pelo que o papel pode (`acoes` do `/eu`), faixa "Sessão real" só nas telas 6 e 7; o que o banco não tem aparece como "Ainda não ligado" ou fica de fora. O modo de exemplo não muda. Depois da revisão de segurança (`AUDIT-PLAN012-C4-security.json`, 0 vulnerabilidades): o documento e o pop-up de senha somem ao sair da página (voltar não traz o documento), a ficha só abre sozinha vindo da própria busca (recarregar mostra "Abrir a ficha", sem leitura auditada), as chamadas à API não seguem redirecionamento. EVID: `test:site` 496, `test:equipe` 121, `test:equipe-real` 20, `build`, `test:servidor` 48 em `audit/evidence/api-tests/plan012/20261206-2301*-c4c-*.txt` e `…-2302*-c4c-*.txt`. Abrir no navegador: ponto P1, com o dono.
- [x] **P1** (07/12/2026): o dono testou Clientes real no navegador e aprovou sem ajustes ("Clientes funcionou"). Os passos do roteiro não foram relatados um a um, e a conferência das linhas de auditoria no banco não foi feita. Roteiro e resultado: `audit/evidence/api-tests/plan012/20261206-2310-manual-clientes.md`. Com o OK do dono, C0 a C4 e `44266ac` foram enviados ao GitHub (`87e4adb..44266ac`, registro `audit/evidence/git/plan012-push.txt`). A seguir: C5 (API de Reembolsos, fila e detalhe).
- [x] **C6** (07/12/2026): decisão de reembolso pela equipe, `POST /equipe/v1/reembolsos/{id}/decisao` (Financeiro e Admin no `suporte.`, reautenticação, motivo; `Idempotency-Key` UUID v4 reservada junto com a intenção condicional e a auditoria, antes do Asaas; 200 aprovado ou recusado, 202 `nao_confirmado`, 502 `asaas_recusou` só quando é certo que nada saiu). Rotina `reconciliar_reembolsos` (2 min, só lê e cancela) e limpeza das chaves em 30 dias; a rotina de prazo usa o mesmo núcleo. Revisão: C6-1 (reconferência atrasada apagava decisão mais nova) e C6-4 (rotina de prazo parava num erro) confirmados por dois verificadores e corrigidos com teste; QA-103 a QA-106 no registro (187 fichas). EVID: suíte `audit/evidence/pytest/20261207-153206-plan012-c6r-suite` (2403: 2401 + 2 pulados conhecidos), corridas `…-153210-plan012-c6r-corridas` (66), `test:site` 496; RT `audit/evidence/api-tests/plan012/20261207-1545-rt-c6.md`.
- [x] **C7** (07/12/2026): tela de Reembolsos no modo real (`src/scripts/equipe/reembolsos-real.ts`, `ReembolsosReal.astro`): fila em 3 abas com filtros e "carregar mais", detalhe só com `textContent`, motivos de recusa da lista fechada; decisão com uma `Idempotency-Key` por diálogo (criada ao abrir, a mesma em reautenticação, "Não enviado" e "Conferir de novo", apagada ao fechar); 202, 504, rede caída e, depois da revisão, todo 5xx que não é 502 `asaas_recusou` = "Não confirmado". MD-10 (desvio do plano, decisão do dono): aprovar e recusar só a partir de 768 px, sem olhar User-Agent. Revisão `AUDIT-PLAN012-C7-security.json` (0 vulnerabilidades): C7-1, C7-2 e C7-3 confirmados por dois verificadores e corrigidos com teste; C7-4 (bytes U+0008 em dois testes antigos, do C0 e do C4) espera a decisão do dono; fichas QA-107 a QA-109 (190). O DOM não tem teste automático. EVID: `test:site` 541, `test:equipe` 121, `test:equipe-real` 23, `build`, `test:servidor` 48 em `audit/evidence/api-tests/plan012/20261207-1714*-c7r-*.txt` e `…-1715*-c7r-*.txt`; RT `audit/evidence/api-tests/plan012/20261207-1720-rt-c7.md`. A seguir: P2 com o dono.
- [x] **P2** (07/12/2026, ponto do dono): teste manual de Reembolsos no navegador. O dono aprovou 2 pedidos e recusou 1, tudo correto, com dados fictícios `@exemplo.com.br` criados pelo Claude com o OK dele; a conferência no banco (só leitura) mostrou 1 linha de auditoria por leitura, `reembolso_decisao_iniciada` antes de cada estorno, 3 chaves `concluido` e nenhum pedido preso. O segundo pedido foi aprovado sem pedir senha e código de novo (janela de 5 minutos), o que gerou a decisão D-15. Não foram relatados o texto com `<b>`, a janela abaixo de 768 px, o Esc repetido (QA-109 segue needs_validation) nem a busca em Clientes; o simulador do Asaas não provoca falha de estorno, então o "não confirmado" só está coberto pelos testes automáticos. Pedidos novos do dono: D-12 a D-16 em `docs/decisoes-admin-suporte.md`, para um plano curto depois do PLAN-012. EVID: `audit/evidence/api-tests/plan012/20261207-1735-manual-reembolsos.md`.
- [x] **C8** (07/12/2026): documentação de fechamento, só texto (nenhum código nem teste mudou). `docs/seguranca/registro.json` (190 fichas, só 5 linhas alteradas): SEC-021 (o aceite do dono de 01/12/2026 deixou de valer porque a API e a tela decidem pedidos em revisão manual; continua `observacao`, sem aceite, com os resíduos e a frase `aceito risco ARES-SEC-021 <motivo>` para a revisão final), F-05 e QA-095 `corrigida`, QA-090 (parcial: leitura de clientes e reembolsos auditada; faltam lista online, chamados e a tela de Auditoria com filtro "leituras", D-16) e QA-091 (MD-10; falta a D-15 e a decisão sobre teto de valor) `futura`. `docs/ciberseguranca.md` (linha da SEC-021, 5.3 e resumo), "API das telas" em `docs/admin.md` (seção 10) e `docs/suporte.md` (seção 12), guia, `etapas.json` e `progresso.html` (cerca de 86%), CLAUDE.md. O contrato vale pelos testes `test_equipe_clientes_contrato.py` e `test_equipe_reembolsos_contrato.py` e por `contrato_equipe.json`; o `test_equipe_contrato_plan012.py` do plano nunca existiu. EVID: `audit/evidence/api-tests/plan012/20261207-220550-c8-registro-check.txt`. A seguir: verificação final do ARES (TV, REC, SAST, DEP, PT, REV, FIN).
- [x] **C5** (07/12/2026): API de Reembolsos da equipe, só leitura: `GET /equipe/v1/reembolsos` (abas Para decidir, Em análise e Decididos com contagens e vencidos, filtros `revisao` e `vencido`, cursor assinado com HMAC, até 50 por página, sem chamar o Asaas) e `GET /reembolsos/{id}` (revisão manual mesma conta ou mesmo CPF/CNPJ sem o documento, questionário, foto de uso, pagamentos do Asaas com códigos fechados e valor a estornar só em pedido aberto, motivos de recusa com `disponivel`). Só Financeiro e Admin no `suporte.`; cada leitura gera uma linha de auditoria antes da resposta. `fora_do_prazo` só para pedido feito mais de 7 dias depois do pagamento (mesma regra do Portal; achado C5-1 da revisão, corrigido). EVID: API 2264 = 2262 + 2 pulados conhecidos (`audit/evidence/pytest/20261207-133254-plan012-c5b-suite`), corridas 48 (`…/20261207-134001-plan012-c5b-corridas`), `test:site` 496; revisão `AUDIT-PLAN012-C5-security.json` (0 vulnerabilidades; C5-1, C5-3 e C5-7 corrigidos; fichas QA-100 a QA-102). RT: `audit/evidence/api-tests/plan012/20261207-1345-rt-c5.md`.
- Decisões do dono sobre o contrato (05/12/2026): texto do aviso de prazo corrigido (a rotina aprova vencidos fora de revisão manual), valor pago só no detalhe, id real (UUID) do cliente, campos sem dado ficam "Ainda não ligado". Registro: `audit/plans/PLAN-012.aprovacao.md` (repositório ARES).
- [x] **Verificação final do ARES** (08/12/2026, ARES-2026-003): TV com API 2403 (2401 e 2 pulados conhecidos) em `audit/evidence/pytest/20261208-012704-plan012-tv-suite` e corridas 66 em `…/20261208-013413-plan012-tv-corridas`; SAST e dependências sem achado novo no código do projeto; REVIEW-021 (`audit/findings/REVIEW-021.json`) com teste de invasão local em 3 rodadas num banco descartável, com o OK do dono: nada crítico nem alto, três fichas novas (SEC-049, QA-110, QA-111); revisão final aprovada em `audit/reports/FINAL-REVIEW-PLAN012.md`.

## 08/12/2026: PLAN-013, correções do REVIEW-021 (concluído em 09/12/2026)

Aprovado pelo dono (`aprovo PLAN-013`), execução ARES-2026-004. Sem resposta às perguntas Q-01 a Q-05, valeram as recomendações do plano: incluir o reembolso externo, renumerar +2, três commits, sem teste de invasão, envio só com OK.

- [x] **C1 (`dafbd48`)**: ARES-SEC-049 (baixa). Ao aprovar um reembolso (equipe, rotina por prazo, reconciliação) e ao registrar um reembolso feito no painel do Asaas, os outros pedidos em análise da mesma conta ou do mesmo CPF/CNPJ ganham `revisao_manual = 1` na mesma transação (`assinaturas.marcar_irmaos_em_revisao`); a aprovação continua permitida e nada muda para o cliente. Testes `api/tests/test_reembolso_irmaos_sec049.py` (16) e `test_corridas_plan013.py` (3 rodadas), vermelhos antes. EVID: `audit/evidence/pytest/20261208-101818-plan013-sec049-antes`, `…-101929-plan013-sec049-suite` (2422: 2420 e 2 pulados), `…-102642-plan013-sec049-corridas`. Registro: SEC-049 corrigida, QA-110 e QA-111 novas (193 fichas).
- [x] **C2 (`5ba7e6c`)**: ARES-QA-110. O diálogo de motivo de Clientes não fecha (fundo, ×, Cancelar, Esc) nem reabre enquanto envia, e fechar por qualquer caminho zera o motivo. Teste estático em `scripts/testes/equipe-clientes-real.test.ts`, vermelho antes. EVID: `audit/evidence/api-tests/plan013/20261208-194717-b1-red-qa110.txt`; depois `test:site` 542, `test:equipe` 121, `test:equipe-real` 23, build, `test:servidor` 48 em `…/plan013/20261208-1947*-b2-*.txt`.
- [x] **P** (08/12/2026, ponto do dono): o dono conferiu o diálogo no navegador e aprovou ("Testei, tudo certo"); o Esc duas vezes não foi descrito à parte. EVID: `audit/evidence/api-tests/plan013/20261208-1955-manual-clientes-motivo.md`.
- [x] **C3 (`c356f44`)**: documentação (este arquivo, o contexto do projeto, painel de progresso, guia) e renumeração dos planos (Q-02): o plano curto com MD-2, D-12, D-14, D-15 e D-16 é o **PLAN-014**; Equipe e papéis (D-13) passa a PLAN-015, Chamados a PLAN-016, Painel a PLAN-017, builds e produção a PLAN-018. EVID: `audit/evidence/api-tests/plan013/20261208-223009-d1-renumeracao.txt`.
- [x] Verificação final do ARES (09/12/2026): TV com API 2422 (2420 e 2 pulados conhecidos) em `audit/evidence/pytest/20261209-065656-plan013-tv-suite`, corridas 69 em `…/20261209-070356-plan013-tv-corridas`, site 542, equipe 121, equipe-real 23, build e servidor 48 (`audit/evidence/api-tests/plan013/20261209-0708-tv-resumo.md`; a primeira rodada de `test:equipe` e `test:equipe-real` falhou na partida por um `astro dev` do ponto P ainda aberto, e passou depois de pará-lo); SAST `audit/evidence/sast/20261209-070804-orbita-fiscal` (nada nos arquivos alterados); DEP `audit/evidence/deps/20261209-070805-orbita-fiscal` (0 vulnerabilidades); REVIEW-022 (`audit/findings/REVIEW-022.json`, 3×, sem crítico nem alto; SEC-049 e QA-110 confirmadas como corrigidas; novas SEC-050, baixa, e QA-112 a QA-115); revisão final aprovada (`audit/reports/FINAL-REVIEW-PLAN013.md`).

## 09/12/2026: roteiro dos planos finais (pedido do dono)

Durante o PLAN-014 o dono pediu três planos no fim do roteiro: **PLAN-018** Asaas real com o máximo de verificação de segurança,
**PLAN-019** revisão completa de design e UX (principalmente admin e suporte: simetria, leitura fácil, mapa de tudo o que cada pessoa
pode fazer) e **PLAN-020** deploy e produção (o antigo "builds e produção", que era PLAN-018). Esboço, ordem e porquê em
`docs/planos-finais.md`; etapas e27 a e29 no painel de progresso. As menções a "PLAN-018" no sentido de produção (registro,
`ciberseguranca.md`, `decisoes-admin-suporte.md`, guia) passaram a PLAN-020. Nenhum código mudou.

## 09/12/2026: PLAN-014, login único, confirmação por ação, Auditoria real e ficha do Suporte (em andamento)

Aprovado pelo dono (`aprovo PLAN-014`), execução ARES-2026-005, com as recomendações das perguntas Q-01 a Q-12 (escopo inteiro, correção da SEC-050, datas das faturas do Asaas na ficha do Suporte, código repetido sem contar como erro, "Mostrar documento" continua pedindo senha e código, "Sair" fecha as duas áreas, sem IP na Auditoria, carimbo da cadeia, QA-112 no C7, cópia de trabalho para o P5, teste de invasão local, envio só com OK). Plano: `audit/plans/PLAN-014.md`. Linha de base: `audit/evidence/git/plan014-antes-20261209-1320.txt` (HEAD `c356f44`, 2422 testes da API, 193 fichas).

- [x] **C0 (`cc11bdf`)**: registro com os achados do REVIEW-022 (198 fichas: SEC-050, QA-112 a QA-115; QA-114 e QA-115 corrigidas aqui), resíduos na SEC-049, hashes `dafbd48`/`5ba7e6c` e ligações; `docs/ciberseguranca.md` 5.1; contexto do projeto; este arquivo; etapas; guia.
- [x] **C1**: ARES-SEC-050 (estorno "não confirmado" ou preso conta como reincidência). A consulta de reincidência conta o pedido em análise com a aprovação em curso ou "não confirmada", e `marcar_nao_confirmado` marca os irmãos na mesma transação; o trecho "mesma conta ou mesmo documento" ficou num lugar só. Testes `api/tests/test_reembolso_nao_confirmado_sec050.py` (8) e `test_corridas_plan014.py` (3 rodadas), vermelhos antes por asserção. Assertiva mais estrita e declarada: `test_reembolso_irmaos_sec049.py:131` (0 → 1). EVID: `audit/evidence/pytest/20261209-135621-plan014-sec050-antes`, `…-135641-plan014-sec050-corridas-antes`, `…-135743-plan014-sec050-depois`, `…-135808-plan014-sec050-suite` (2433: 2431 e 2 pulados conhecidos), `…-140518-plan014-sec050-corridas` (72).
- [x] **C1 (`cba0f63`)** commitado.
- [x] **C2** + P1: D-14 (tela de entrar: contorno colado e erro único novo). `_credenciais_invalidas()` passa a "Não deu para entrar com esses dados. Confira e tente de novo." (mesmo 401 e código; nenhuma outra linha de `identidade_equipe.py`); `entrar.json` `erroUnico` igual; regra local `.ent-form .field input:focus-visible { outline-offset: 0 }` em `entrar.astro` (`forms.css` e `global.css` sem mudança). Teste novo `scripts/testes/equipe-entrar-d14.test.ts` (3), vermelho antes. As 7 assertivas de texto declaradas no §9.7 trocaram só o texto. EVID: `audit/evidence/pytest/20261209-143045-plan014-d14-antes` (5 falhas) e `…-143258-plan014-d14-depois` (110), `…-143539-plan014-c2-suite` (2433: 2431 e 2 pulados conhecidos), `…-144344-plan014-c2-corridas` (72); `audit/evidence/api-tests/plan014/20261209-143210-d14-antes-test-site.txt` (3 falhas), `…-143443-c2-test-site.txt` (545), `…-143445-c2-test-equipe.txt` (121), `…-143513-c2-test-equipe-real.txt` (23), `…-143424-c2-build.txt`, `…-143431-c2-test-servidor.txt` (48), `…-144545-c2-assertivas.txt`. **P1 feito (09/12/2026):** o dono testou a tela de entrar no navegador (`suporte.`, porta 4322, API da equipe reiniciada com o texto novo) e aprovou sem ajustes.
- [x] **C2 (`6483629`)** commitado.
- [x] **C3** + P2: MD-2 (ficha do Suporte com situação de pagamento, sem documento). Matriz: ações novas `ver_documento_mascarado` (Financeiro e Admin no `suporte.`, Admin no `admin.`) e `ver_quitacao` (só Suporte no `suporte.`), negando por padrão. A ficha do Suporte não traz mais `conta.documento` e ganha `quitacao` {situação, próxima cobrança, último pagamento, faturas só com vencimento, pago em e situação, no máximo 24; Asaas fora derruba só a lista}. Situação: `ativo` sem cancelamento = em dia, `ativo` cancelado = cancelada, `atrasado` = pendente, status desconhecido = pendente (nunca "em dia"). Financeiro e Admin iguais. Tela: aba "Pagamento" com "Situação de pagamento" só para o Suporte, por `textContent`. Testes novos `api/tests/test_equipe_clientes_md2.py` (47) e `scripts/testes/equipe-clientes-md2.test.ts` (10), vermelhos antes. Assertivas do §9.7: `test_equipe_clientes.py` (CHAVES do Suporte, máscara conferida pelo Financeiro, Suporte chama o Asaas 1 vez por decisão Q-03 a), `test_permissoes.py` (só adições) e `test_equipe_clientes_contrato.py:292` (a linha "contrato, papel a verificar" do §9.7: era a ficha do Suporte; o conjunto exato ganha `quitacao`; o `:570` citado é a visão do Financeiro e não mudou). EVID: `audit/evidence/pytest/20261209-145234-plan014-md2-antes` (29 falhas), `…-145351-plan014-md2-depois` (47), `…-150811-plan014-md2-clientes2` (656), `…-150911-plan014-md2-suite2` (2494: 2492 e 2 pulados conhecidos), `…-150411-plan014-md2-corridas` (72); `audit/evidence/api-tests/plan014/20261209-151632-c3-test-site.txt` (555), `…-151640-c3-test-equipe.txt` (121), `…-151703-c3-test-equipe-real.txt` (23), `…-151633-c3-build.txt`, `…-151638-c3-test-servidor.txt` (48), `audit/evidence/api-tests/plan014/*-c3-assertivas.txt`. **P2 feito (09/12/2026):** o dono testou a ficha no navegador (`suporte.`, porta 4322, API da equipe reiniciada com o código do C3) e aprovou sem ajustes, mantendo "atrasado" como pendente.
- [x] **C3 (`aece9a8`)** commitado.
- [x] **C4**: D-16, API da Auditoria (só Admin no `admin.`): `GET /equipe/v1/auditoria` (filtros pessoa, ação, cliente, pedido e período; paginação por id), `GET /auditoria/opcoes` e `POST /auditoria/cadeia` (conferência em lotes de 5 000 numa leitura separada, orçamento de 20 s, uma por vez, carimbo Q-08). Ações `ver_auditoria` e `conferir_cadeia_auditoria`; limites 120 em 10 min e 6 por hora (tabela `LIMITES_AUDITORIA`, para não mexer na trava exata de `LIMITES`); migração **13** (só índices, com reversão `--reverter-ate 12`); `registro.conferir_auditoria` em lotes, mesma assinatura e mesmo retorno. O filtro `pedido` acha a conta dona (a decisão grava a conta, não o pedido). `opcoes` não grava linha. Testes `api/tests/test_equipe_auditoria.py` (98) e corrida nova em `test_corridas_plan014.py`, vermelhos antes. Assertivas antigas: contagem e lista de rotas (12 → 15), números da migração (12 → 13) e matriz (só acréscimos); o retrato `contrato_equipe.json` ganhou as 3 rotas. EVID: `audit/evidence/pytest/20261209-154015-plan014-d16api-antes` (93 falhas e 9 erros de fixture que afirma o módulo ausente), `…-154517-plan014-d16api-depois` (98), `…-154905-plan014-d16api-registro2` (1360), `…-155202-plan014-d16api-suite` (2611: 2609 e 2 pulados conhecidos), `…-155934-plan014-d16api-corridas` (75); `audit/evidence/api-tests/plan014/20261209-160333-c4-test-site.txt` (555), `…-160334-c4-build.txt`, `…-160340-c4-test-servidor.txt` (48), `…-160332-c4-assertivas.txt`.
- [x] **C4 (`e563dc8`)** commitado.
- [x] **C5** + P3: D-16, tela Auditoria real no `admin.` (`AuditoriaReal.astro` e `auditoria-real.ts`, novos; `AuditoriaTela.astro` só ganhou o ramo real, a maquete e o JSON de exemplo ficaram intactos; em modo real nenhum JSON de exemplo é carregado). Filtros por lista fechada (pessoa e ação vindas de `/auditoria/opcoes`; cliente, pedido e período validados antes de sair, com `URLSearchParams`), tabela Quando, Pessoa, Ação, Cliente e Motivo (sem IP, aparelho nem hash, Q-07; sem CSV), "Carregar mais" por `proximo`, "Conferir a cadeia" com faixa `role="status"` e carimbo só na íntegra (Q-08); tudo por `textContent`. Fora da lista do T5, por necessidade: `src/layouts/Equipe.astro` ganhou `'auditoria'` em `TELAS_REAIS` (sem isso a tela real não abre), e duas listas exatas de testes ganharam o item novo (`equipe-estatico.test.ts`, importadores de `equipe-api.ts`; `equipe-reembolsos-real.test.ts:454`, `TELAS_REAIS`). Testes `scripts/testes/equipe-auditoria-real.test.ts` (14; antes falhava ao carregar o módulo, que ainda não existia) e 2 casos novos em `test:equipe-real` com as 3 rotas na API falsa. EVID: `audit/evidence/api-tests/plan014/20261209-161000-d16tela-antes-test-site.txt`, `…-161809-d16tela-test-site.txt` (570), `…-161704-d16tela-test-equipe.txt` (121), `…-161727-d16tela-test-equipe-real.txt` (25), `…-161748-d16tela-build.txt`, `…-161751-d16tela-test-servidor.txt` (48), `…-161820-c5-assertivas.txt`. **P3 feito (09/12/2026):** o dono testou a Auditoria no navegador (`admin.`, porta 4323, banco na migração 13) e aprovou sem ajustes (`…/plan014/20261209-1625-manual-p3.md`).
- [x] **C5 (`1a51937`)** commitado; roteiro dos planos finais (`2dae50b`).
- [x] **C6** (D-15, só a API): fim da janela de 5 minutos. Novo `api/app/servicos/confirmacao_equipe.py` (`exigir`, `limite_da_acao`,
  `confirmar`) com as três fases da reautenticação (reserva com limite por IP e por conta+área+rede e linha provisória da SEC-048; scrypt e
  TOTP fora de transação; finalização com `registrar_passo` atômico e o orçamento do fator da área da sessão, SEC-047), sem trocar o token
  nem gravar `reauth_ate`. `confirmacao: {senha, codigo}` no corpo de `/documento`, `/sessoes/encerrar` e `/reembolsos/{id}/decisao`; sem
  ela 403 `reautenticar`, errada 403 `confirmacao_recusada`, código já usado com a senha certa 409 `codigo_repetido` sem contar no fator
  (Q-04); a confirmação sai do corpo antes do serviço (fora do hash da chave de idempotência, da auditoria e do log). Validação barata e o
  limite da ação antes de gastar o código. `encerrar_sessoes_cliente` passou a pedir confirmação. **Falha fechada** (ajuste do orquestrador
  na revisão): `exige` recusa com 403 `reautenticar` toda ação `reauth=True` cuja rota não declare `confirmacao_na_rota=True`, nem a janela
  libera; protege as ações ainda sem rota (`suspender_reativar_apagar`, `equipe_auditoria_seguranca_painel`). O código sem `pattern` no
  modelo, de propósito: formato errado é o mesmo 403 e conta no fator (D15-3). Testes `api/tests/test_equipe_confirmacao_d15.py` (26),
  3 corridas novas em `test_corridas_plan014.py` e o teste de falha fechada em `test_equipe_v1.py`. EVID: vermelhos antes
  `audit/evidence/pytest/20261209-173819-plan014-d15api-antes` e `…-173847-plan014-d15api-corridas-antes`; suíte **2647** (2645 + os 2
  pulados conhecidos) em `…/20261209-181300-plan014-d15api-suite2`; corridas **84** em `…/20261209-182339-plan014-d15api-corridas2`;
  assertivas `audit/evidence/api-tests/plan014/20261209-182630-c6-assertivas.txt` (15 linhas, todas da §9.7 ou mais estritas).
  Até o C7 as telas não mandam a confirmação: as três ações ficam recusadas no `astro dev`.
- [x] **C6 (`d1a4b4c`)** commitado.
- [x] **C7** + P4: D-15 nas telas e QA-112. Em Clientes (mostrar documento, encerrar sessões) e Reembolsos (aprovar, recusar, "Conferir de
  novo"), depois do motivo abre "Confirme que é você" (senha e código do app, `autocomplete` `current-password`/`one-time-code`,
  `inputmode` numérico) e a ação sai uma vez, de dentro desse diálogo, com `confirmacao` no mesmo corpo; os campos são zerados logo depois
  de montar o pedido e em todo caminho (sucesso, erro, fechar, Esc, 401), nunca em armazenamento, URL ou console; ocupado durante o envio
  (Esc, × e Cancelar desligados); erros da confirmação (403 `confirmacao_recusada`, 409 `codigo_repetido`, 429) mantêm o diálogo aberto com
  a mensagem da API por `textContent`; se o navegador fechar no meio do envio, o resultado real é esperado (nunca "cancelado" para ação que
  saiu). Sem "Vale 5 min". QA-112 (Q-09): a resposta só escreve a mensagem e só fecha o diálogo de motivo se ele continua aberto na mesma
  ação, e `abrirMotivo` limpa a mensagem; ficha `corrigida` no registro. A API falsa de `test:equipe-real` passou a exigir `confirmacao`
  como a real. Testes `scripts/testes/equipe-confirmacao-d15.test.ts` (18; 17 vermelhos antes por falta da função, do tipo ou do texto) e
  1 caso novo em `test:equipe-real`; 19 linhas antigas trocadas, todas só para passar a `confirmacao` (§9.7). **P4 feito (09/12/2026):** o
  dono testou no navegador (`suporte.`, 4322, API com o C6) e aprovou sem ajustes; para isso, com o OK dele, 2 clientes fictícios
  `@exemplo.com.br` com reembolso aberto foram criados pela API local (`…/plan014/20261209-2400-manual-p4.md`). EVID:
  `audit/evidence/api-tests/plan014/20261209-235350-d15tela-test-site.txt` (588), `…-235351-d15tela-test-equipe.txt` (121),
  `…-235416-d15tela-test-equipe-real.txt` (26), `…-235436-d15tela-build.txt`, `…-235441-d15tela-test-servidor.txt` (48),
  `…-235443-c7-assertivas.txt`.
- [x] **C7 (`7d6b407`)** commitado.
- [x] **C8** (D-12, só a API): migração 14 (`login_id` nas sessões e tabela `equipe_trocas_area`, com volta `--reverter-ate 13` em
  `docs/admin.md` §10.2); `POST /equipe/v1/sessao/area` (ação nova `trocar_area`) devolve um bilhete de uso único (32 bytes, só hash,
  60 s, preso à área de destino, à rede, ao `login_id` vivo; destino `admin` só Admin e `ADMIN_IPS`; 10 em 15 min por pessoa) e a URL
  `/equipe/entrar/area#b=…`; `POST /equipe/v1/sessao/area/resgate` (público: quem autentica é o bilhete) cria a sessão da área de
  destino com `criada_em` herdado, audita `trocou_area` e responde 403 `troca_recusada` com texto único em toda falha; limite por IP no
  resgate (20 falhas em 15 min, só falhas, antes de tocar o bilhete; pedido do orquestrador na revisão, o §6 previa 429). "Sair"
  derruba as sessões do mesmo login (Q-06). Listas exatas que cresceram por necessidade: rotas públicas (`ROTAS_PUBLICAS` e os testes
  que a fixam) ganharam o resgate, com teste que trava que só ele entrou; rotas da matriz 15 → 17; pins de migração 13 → 14. Testes
  `api/tests/test_equipe_troca_area_d12.py` (49) e a corrida D12-C (6 resgates ao mesmo tempo, 3 rodadas: exatamente 1 sessão). EVID:
  vermelhos antes `audit/evidence/pytest/20261210-000542-plan014-d12api-antes`, `…-000608-plan014-d12api-corridas-antes` e
  `…-003603-plan014-d12api-ip-antes`; suíte **2708** (2706 + os 2 pulados conhecidos) em `…/20261210-003707-plan014-d12api-suite3`;
  corridas **87** em `…/20261210-004518-plan014-d12api-corridas2`; assertivas `audit/evidence/api-tests/plan014/20261210-004756-c8-assertivas.txt`.
- [x] **C8 (`0ceb504`)** commitado.
- [x] **C9 (`5aff26a`)** commitado.
- [x] **C9** + **P5** (D-12 nas telas; P5 aprovado pelo dono no navegador em 10/12/2026, 4322 + 4323 ao mesmo tempo pela cópia de
  trabalho da Q-10): depois do login o Admin escolhe "Suporte" ou "Administração" (só visual; Suporte e Financeiro entram direto);
  página nova `/equipe/entrar/area` apaga o `#b=` da barra com `history.replaceState` antes de qualquer pedido, manda o bilhete só no
  corpo e não o guarda; a URL devolvida pela API só é seguida se a origem for exatamente a configurada para a área
  (`PUBLIC_EQUIPE_SUPORTE_URL` e `PUBLIC_EQUIPE_ADMIN_URL`, novas; sem elas a troca recusa) e o caminho for o da página de resgate;
  botão "Trocar de área" na moldura, só para Admin; "Sair" com a dica de que fecha as áreas do mesmo login. Arquivos novos
  `src/scripts/equipe/troca-area.ts`, `src/equipe/paginas/entrar-area.astro`, `scripts/testes/equipe-troca-area-d12.test.ts` (29).
  Lista exata que cresceu: importadores de `equipe-api` em `equipe-estatico.test.ts` (+ `troca-area.ts`). EVID: site **617**, equipe
  **122**, equipe-real **31**, build ok e servidor **49** em `audit/evidence/api-tests/plan014/20261210-0102*-d12tela-*.txt`;
  assertivas `…/20261210-010304-c9-assertivas.txt`; P5 `…/20261210-0110-manual-p5.md`.
- [x] **C10**: documentação de fechamento (10/12/2026, só documentação, sem código nem teste novo). D-12, D-14, D-15, D-16 e MD-2
  marcadas como feitas, com commits e data, em `docs/decisoes-admin-suporte.md`; login único, bilhete de troca de área e
  confirmação por ação em `docs/admin.md` (seções 2, 9 e 10) e `docs/suporte.md`; `docs/design-orbita.md` (DialogoReauth agora é
  "Confirme que é você", sem "Vale 5 min") e `docs/design-equipe.md`; cinco fichas novas no `docs/seguranca/registro.json`
  (198 → 203, nada aceito): ARES-QA-116 (bilhete no fragmento da URL, baixa), QA-117 (rota `/sessao/reautenticar` sem uso e
  "Vale 5 min" na maquete), QA-118 (resíduos da D-15), QA-119 (resíduos da D-12) e QA-120 (`PUBLIC_EQUIPE_*_URL` no deploy,
  `futura`); a cadeia da auditoria sem âncora (QA-075), o 403 `papel` (QA-052), a SEC-042, a SEC-021 e a QA-113 já tinham ficha;
  seção 5.1 de `docs/ciberseguranca.md` e `CLAUDE.md` atualizados. EVID: registro válido (203 fichas, ids únicos, CRLF, uma por
  linha) em `audit/evidence/api-tests/plan014/20261210-011431-registro-check-c10.txt`.
- [x] Depois do C10 (10/12/2026): TV (API 2708, corridas 87, site 617, equipe 122, equipe-real 31, build ok e servidor 49, `audit/evidence/pytest/20261210-121330-plan014-tv-suite` e `audit/evidence/api-tests/plan014/20261210-1225-tv-resumo.md`), SAST e DEP (nada novo no código), teste de invasão local em 3 rodadas (`audit/evidence/api-tests/plan014/pt023`, 0 falhas), REVIEW-023 3× (`audit/findings/REVIEW-023.json`, nada crítico nem alto; SEC-051, QA-121, QA-122 e DEP-009 novas) e revisão final aprovada (`audit/reports/FINAL-REVIEW-PLAN014.md`). PLAN-014 fechado; `origin/main` = `d6e6377`.

## 10/12/2026: PLAN-015, Asaas: verificação e preparação sem rede externa (em andamento)

Aprovado pelo dono (`aprovo PLAN-015`), execução ARES-2026-006. Plano: `audit/plans/PLAN-015.md`. Nenhuma chamada à rede externa: tudo contra a simulação local ou um duplo de testes; a conta e a chave do sandbox do Asaas só entram no PLAN-016. Um commit por item e o OK do dono em cada um.

**Numeração nova dos planos (decidida pelo dono em 10/12/2026; `docs/planos-finais.md`):** PLAN-015 verificação e preparação do Asaas, PLAN-016 Asaas no sandbox, PLAN-017 Equipe e papéis (D-13; antes 015), PLAN-018 Chamados (antes 016), PLAN-019 Painel real (antes 017), PLAN-020 revisão de design e UX (antes 019), PLAN-021 deploy e produção (antes 020; o Asaas de produção entra aqui). Por último, a animação do átomo. As menções antigas a "PLAN-020" no sentido de produção viram PLAN-021 no registro, no `ciberseguranca.md` e no `CLAUDE.md`; os textos mais antigos deste arquivo e dos documentos de decisão continuam com a numeração da época.

- [x] **C0** (`2c75fc2`, 10/12/2026): registro com o REVIEW-023 (203 → 207 fichas: SEC-051, QA-121, QA-122, DEP-009; QA-046 ampliada; QA-119 com o pivô REV023-X1; hashes de SEC-050, QA-112, QA-114 e QA-115; QA-103, QA-111, QA-113 e SEC-021 apontando o PLAN-016), numeração nova, `CLAUDE.md`, `ciberseguranca.md` (décima sexta rodada). EVID: `audit/evidence/api-tests/plan015/20261210-170749-registro-check-c0.txt`.
- [x] **C1** (`2723501`, 10/12/2026): ARES-SEC-051 corrigida (o "Sair" derruba a outra área mesmo com a aba parada; a sessão parada só some depois de 8 h). P1 feito pelo dono ("tudo deu certo"). API 2731 (`audit/evidence/pytest/20261210-172142-plan015-sec051-suite`).
- [x] **C2** (`d773fe5`, 10/12/2026): inventário e STRIDE de cada fluxo de dinheiro do Asaas, `docs/asaas-verificacao.md` (lacunas L-01 a L-16, perguntas Q-S01 a Q-S21).
- [x] **C3** (`a028787`, 10/12/2026): duplo de testes do Asaas e bateria de contrato (simulação × duplo, guarda de rede). API 2770.
- [x] **C4** (`9f28cbe`, 11/12/2026): cliente e configuração blindados (lista de endereços, TLS, sem redirecionamento nem proxy, tempos curtos, só GET repete, frases de erro fechadas; produção do Asaas recusada até o PLAN-021). API 2858.
- [x] **C5** (`5b352a9`, 11/12/2026): assinar sem assinatura órfã, item 37 (intenção gravada antes, `externalReference`, migração 15). API 2875.
- [x] **C6** (`46cfd8d`, 11/12/2026): webhook à prova de falha, ARES-QA-046 corrigida (situação por evento, o corpo só dispara a leitura no Asaas, migração 16). API 2918.
- [x] **C7** (`ef606c4`, 11/12/2026): consulta de reserva ao abrir Plano e pagamento e rotina `reconciliar_assinaturas`. P2 feito pelo dono ("P2 deu certo"). API 2935 (`audit/evidence/pytest/20261211-163000-plan015-reserva-suite`), corridas 99.
- [x] **C8** (11/12/2026, documentação pronta na árvore, **falta o seu P3 e o commit**): `docs/asaas-sandbox-preparacao.md` (a lista do dono e o roteiro do PLAN-016), 17 fichas de resíduo (ARES-QA-123 a ARES-QA-139, nenhuma aceita; registro com **224 fichas**), `ciberseguranca.md` (décima oitava rodada e §4.1), `backend-e-seguranca.md`, `rodada-de-testes.md` (itens 29 e 37), `CLAUDE.md`, este arquivo, `etapas.json` e o guia. EVID: `audit/evidence/api-tests/plan015/20261211-161059-registro-check-c8.txt` (`test:site` não rodado: há `astro dev` aberto nas portas 4321 a 4323). Nada disso prova o Asaas real.
- [ ] **Falta:** P3 (sua leitura da lista), commit do C8, TV, SAST, DEP, teste de invasão local, REVIEW-024 com 3 verificações e revisão final. `origin/main` segue em `d6e6377` (nada do PLAN-015 foi enviado).

## Onde está cada coisa

| Caminho | O que é |
| --- | --- |
| `src/pages/` | Páginas: `index`, `entrar`, `assinar/[plano]`, `instalar`, `conta/` (7 páginas do Portal), `ajuda`, `privacidade`, `termos`, `reembolso` |
| `src/components/` | Peças da landing e do site (Hero, Nav, Footer, Contact, Story, cenas, PlanCard, Icon, Photo…) |
| `src/layouts/` | `Base` (tema e movimento), `Legal` (textos legais), `Focus` (Entrar e Checkout), `Portal` (área do assinante) |
| `src/scripts/` | `motion.ts` (GSAP, Lenis), `orbit.ts` (logo), `hero-chips.ts` (cartões de lei em revezamento), `validate.ts` (CPF, CNPJ, cartão), `demo.ts`, `portal.ts` (estado do Portal) |
| `src/data/` | `plans.ts`, `photos.ts` (créditos), `site.ts` (contatos provisórios), `ajuda.ts` (artigos para a busca do Portal), `examples.ts`, `citacoes.ts` (125 citações) |
| `src/middleware.ts` | Porta das rotas do assinante e do Checkout, pela sessão da API FastAPI |
| `src/styles/` | `tokens.css` (marca), `global.css`, `forms.css` |
| `docs/` | Briefings, mapa, análise de animações, auditoria de IA, painel de progresso (`progresso.html`), cibersegurança (`ciberseguranca.md`), suporte (`suporte.md`), administração (`admin.md`) |
| `docs/seguranca/` | Registro único de vulnerabilidades (`registro.json`) e o painel Segurança da Órbita (`painel.html`) |
| `src/equipe/` | Telas de suporte e admin com dados de exemplo (só no `astro dev`; rotas em `rotas.mjs`, páginas em `paginas/`, dados por visão em `dados/`; layout `src/layouts/Equipe.astro`). O antigo `src/data/equipe-exemplo.ts` saiu na tela 12 do PLAN-011 |
| `design-system/` | Design system exportado (tokens, componentes, regras) |
| `.claude/skills/` | Skills de auditoria de design usadas no projeto |
