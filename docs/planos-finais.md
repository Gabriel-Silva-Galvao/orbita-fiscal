# Planos finais: Asaas real, revisão de design e produção

Pedido do dono em 09/12/2026, durante o PLAN-014: acrescentar ao fim do roteiro um plano só para o **Asaas de verdade**, com o
máximo de verificação de segurança; um plano de **revisão completa do design** (principalmente o admin e o suporte); e um plano de
**deploy em servidor**, com o banco funcionando, tudo ligado e todas as verificações de segurança.

Este arquivo é o **esboço** de cada plano. O plano de verdade (`audit/plans/PLAN-NNN.md`, com modelo de ameaças, testes, tarefas e
critérios) é escrito pelo ARES quando a vez dele chegar, a partir deste esboço e do que estiver construído na hora, e só vale depois
do `aprovo PLAN-NNN` do dono. Nada aqui muda código.

## Ordem do roteiro

| Plano | Conteúdo | Situação |
|---|---|---|
| PLAN-014 | Login único, confirmação por ação, Auditoria real, ficha do Suporte | Em andamento (C0 a C5 feitos) |
| PLAN-015 | Equipe e papéis pela tela (D-13) | A planejar |
| PLAN-016 | Chamados (espera MD-15 "DT" e MD-19 e-mail) | A planejar |
| PLAN-017 | Painel real | A planejar |
| **PLAN-018** | **Asaas real (sandbox, depois produção), segurança máxima** | Novo (09/12/2026) |
| **PLAN-019** | **Revisão completa de design e UX (site, Portal, Checkout, suporte e admin)** | Novo (09/12/2026) |
| **PLAN-020** | **Deploy e produção (antes "builds e produção", PLAN-018)** | Novo número (09/12/2026) |
| Último | Animação da explosão do átomo | Regra do projeto: sempre a última etapa |

**Por que essa ordem.** O Asaas vem antes do design porque a tokenização do cartão muda o formulário do Checkout e as telas de
pagamento. O design vem depois de todas as telas existirem (as do PLAN-015 a 017 ainda não existem), para a revisão cobrir o produto
inteiro de uma vez. O deploy vem por último porque publica o que estiver pronto, com cobrança real e o design final. Se o dono preferir
outra ordem, só os números mudam.

**Números.** "Builds e produção" era o PLAN-018 e agora é o **PLAN-020**. O PLAN-014 (aprovado e travado) cita "até o PLAN-018" para a
rota `/sessao/reautenticar` ficar: leia como o plano de produção, agora PLAN-020. As fichas e os documentos que diziam "PLAN-018" no
sentido de produção foram trocados para PLAN-020 em 09/12/2026.

---

## PLAN-018: Asaas real, com segurança máxima

**Objetivo.** Trocar a simulação local (`api/app/asaas_sim`) pelo Asaas de verdade, primeiro no **sandbox** e, só no PLAN-020, na
produção. Cada fluxo de dinheiro testado de ponta a ponta, sem dinheiro real, antes de ir ao ar.

**O que depende do dono (antes de começar).**
1. Criar a conta no sandbox (`sandbox.asaas.com`). A produção do Asaas espera o CNPJ (etapa "Integração real suspensa até haver CNPJ").
2. Gerar a chave do sandbox e colocá-la **só** no `api/.env` (`ASAAS_BASE_URL=https://api-sandbox.asaas.com/v3`, `ASAAS_API_KEY`,
   `ASAAS_SIM_ENABLED=false`, `ASAAS_WEBHOOK_TOKEN` com 32 caracteres ou mais). Claude nunca vê nem digita a chave.
3. Escolher como o webhook alcança a máquina local: túnel (Cloudflare Tunnel ou ngrok, decisão e instalação do dono) e/ou só a
   consulta de reserva (a API confere a cobrança no Asaas quando o Portal abre). Recomendação: as duas.
4. Responder as perguntas abertas: S3 (cartão por página do Asaas ou tokenização), cobrança do upgrade (D-06), reembolso depois de
   cancelar, MD-9 (suspender conta cancela a cobrança?).

**Escopo.**
- Cliente, assinatura, Pix, boleto e cartão no sandbox; troca de forma; upgrade; cancelamento; reembolso com estorno total e parcial.
- **Webhook** do Asaas: rota própria, token conferido em tempo constante, corpo limitado, evento processado uma vez só (id do evento
  guardado), fora de ordem e repetido sem efeito duplo, resposta rápida e processamento pela fila.
- **Consulta de reserva** quando o webhook não chega (Portal aberto e rotina), pela `externalReference`.
- **Cartão sem passar pelo nosso servidor** (tokenização ou página do Asaas): o número do cartão nunca chega à API (escopo PCI mínimo).
- Fechar o que ficou do item 37 (`docs/rodada-de-testes.md`): trocar o `INSERT OR REPLACE`, rede de segurança pela `externalReference`,
  assinatura anterior encerrada e erro do Asaas no meio.
- Validar no sandbox as fichas que esperam por ele: **ARES-QA-103**, **ARES-QA-111**, **ARES-QA-113** (e o reembolso pelo painel do
  Asaas), e reavaliar a **SEC-021** (reincidência) com estornos reais.
- Webhooks de estorno, chargeback e cobrança vencida mudando o acesso como o Portal promete (Termos e política de reembolso).

**Verificação de segurança (o máximo).**
- Modelo de ameaças STRIDE de cada fluxo de dinheiro (assinar, pagar, trocar, cancelar, reembolsar, estornar, webhook), com a fronteira
  de confiança e o resultado observado de cada candidato (metodologia `security-audit`).
- **Valores só do servidor:** preço, plano e desconto nunca vêm do navegador; teste tentando mudar valor, plano e cliente pelo corpo.
- **Corridas:** duas abas, cliques repetidos, duas compras ao mesmo tempo, webhook repetido e fora de ordem, webhook junto com a
  consulta de reserva, estorno junto com o webhook (testes de corrida em 3 rodadas, como nos planos anteriores).
- **Webhook falso:** sem token, token errado, token antigo, corpo forjado com id real, replay; nenhum muda acesso.
- **Segredos:** chave e token só no `.env`; varredura de segredos no git e nos logs; logs sem cartão, CPF inteiro, e-mail nem token.
- **Rede:** URL base fixa (sem SSRF), TLS verificado, tempo-limite e novas tentativas com teto; falha do Asaas nunca dá acesso.
- **Ferramentas:** Semgrep e CodeQL, `pip-audit` e OSV, testes de API, teste de invasão local contra a API ligada ao sandbox
  (só 127.0.0.1, banco descartável, com o OK do dono), revisão REVIEW com **verificação 3×** de cada achado e revisão final.
- **LGPD:** o que vai ao Asaas (nome, CPF/CNPJ, e-mail) é o mínimo; política de privacidade cita o Asaas como operador.

**Pronto quando.** Todos os fluxos rodaram no sandbox com evidência; nenhuma ficha crítica ou alta aberta; QA-103, 111 e 113
confirmadas ou descartadas com evidência; o dono testou compra, troca, cancelamento e reembolso no navegador.

---

## PLAN-019: revisão completa de design e UX

**Objetivo.** Deixar o produto inteiro mais suave, simétrico e fácil de ler, **principalmente o admin e o suporte**, e conferir se cada
coisa que cada pessoa pode fazer é intuitiva. Base obrigatória: `docs/design-orbita.md` e `docs/design-equipe.md`.

**Primeiro passo: o mapa de tudo o que cada pessoa pode fazer.**
- Visitante (site, planos, ajuda, Nossa história), assinante (Checkout, Portal: plano, pagamento, plugin, alertas, suporte, conta,
  segurança, reembolso), Suporte, Financeiro e Admin (cada tela e cada ação, nas duas áreas).
- Para cada ação: onde começa, quantos passos tem, o que a pessoa vê em cada passo (carregando, vazio, erro, sucesso, sem permissão,
  sem rede), como desfaz e como sabe que deu certo. Vira uma tabela no plano e um mapa visual para o dono conferir.

**Escopo da revisão.**
- **Simetria e ritmo:** grade e espaçamentos iguais entre telas, alinhamento de rótulos, campos, botões e colunas; cartões da mesma
  altura na mesma linha; filtros na mesma posição em todas as listas; títulos e ações no mesmo lugar.
- **Leitura fácil:** hierarquia de títulos, tamanho e contraste do texto, números alinhados (tabular), datas no mesmo formato,
  menos texto por tela, um destaque por tela.
- **Suavidade:** transições e estados de foco discretos e iguais em todo lugar (sem exuberância, regra do projeto), carregamento sem
  pular a tela, pop-ups centralizados.
- **Consistência:** os mesmos componentes para a mesma coisa (tabela, filtro, faixa de aviso, diálogo, toast); nomes iguais para a
  mesma ação ("Conferir", "Aprovar", "Recusar"); componente novo entra na seção 14 de `design-orbita.md`.
- **Celular e tela estreita:** cada tela em 375, 768, 1024 e 1440 px; nada cortado nem sobreposto.
- **Acessibilidade:** WCAG 2.2 AA (contraste, foco visível, ordem do teclado, rótulos, leitores de tela, `prefers-reduced-motion`);
  o item "Teste com leitor de tela" da etapa Publicação entra aqui.
- **Microtexto:** mensagens de erro e vazio que dizem o que fazer, parágrafos começando com maiúscula, sem jargão.

**Como verificar.** Capturas de cada tela nos quatro tamanhos, antes e depois, lado a lado; heurísticas de usabilidade (Nielsen) tela
por tela; uma lista de achados de design com prioridade; o dono aprova **cada tela** no navegador (um ponto de teste por grupo de
telas, como no PLAN-011). Mudança de design não pode mudar regra de negócio nem afrouxar segurança: os testes de segurança das telas
(textos por `textContent`, listas fechadas, nada de dado de exemplo em modo real) continuam valendo e rodam a cada passo.

**Pronto quando.** Todas as telas aprovadas pelo dono; nenhuma falha de contraste ou de teclado; o mapa de ações sem passo confuso
apontado pelo dono; `design-orbita.md` e `design-equipe.md` atualizados.

---

## PLAN-020: deploy e produção (antes PLAN-018)

**Objetivo.** Colocar o site, o Portal, o Checkout, a API do cliente, a API da equipe e as rotinas num servidor de verdade, com o banco
funcionando, os endereços `suporte.` e `admin.` ligados, a cobrança real e todas as verificações de segurança, primeiro num ambiente de
**homologação** (staging) e só depois na produção.

**O que depende do dono.**
1. Hospedagem (servidor próprio/VPS ou plataforma gerenciada), domínio `orbitafiscal.com.br` e os subdomínios, e-mail organizacional
   com SPF, DKIM e DMARC (MD-19).
2. Decisões em aberto: banco compartilhado entre as duas APIs (DN-14, ARES-QA-059: SQLite com disco persistente ou PostgreSQL),
   proxy de produção (seção 4.2 de `docs/ciberseguranca.md`), cobrança do upgrade (D-06), CNPJ e chave de produção do Asaas.
3. O **OK do dono para cada push** e para cada publicação (regra do projeto). Hoje `origin/main` está em `44266ac` e os commits do
   PLAN-012 (C5 a C8), do PLAN-013 e do PLAN-014 esperam esse OK.

**Escopo.**
- **Processos separados:** site (`npm start` = `node servidor/iniciar.mjs`, nunca `dist/server/entry.mjs` nem `preview`, SEC-035), API do
  cliente, API da equipe (processo próprio) e as rotinas a cada minuto (`python -m app.rotinas`), cada um com usuário de sistema
  próprio, sem root, reiniciado sozinho.
- **Banco:** disco persistente, WAL, migrações aplicadas no deploy com cópia antes; **backup automático cifrado** fora do servidor e um
  **teste de restauração** de verdade antes de abrir ao público; a auditoria de 5 anos e o carimbo da cadeia (Q-08) anotados no dia.
- **Rede:** TLS com renovação automática, HSTS, só as portas 80/443 abertas, APIs atrás do proxy, `ADMIN_IPS` para o `admin.`,
  limite de pedidos também no proxy, cabeçalhos de segurança e CSP conferidos de fora.
- **Segredos:** fora do git e da imagem, com acesso só do processo que usa; chaves novas para produção (nada reaproveitado do
  desenvolvimento); `ASAAS_SIM_ENABLED` desligado, `COOKIE_SECURE` ligado, código do 2FA fora da resposta (as travas já recusam subir
  errado; o deploy confere de novo).
- **Pipeline antes de cada deploy:** todos os testes (API, site, telas, servidor), Semgrep, CodeQL, `pip-audit`, OSV, `npm audit`,
  varredura de segredos e SBOM; qualquer falha para o deploy.
- **Depois de cada deploy:** testes de fumaça (site, login do cliente, Portal, login da equipe nas duas áreas, compra no sandbox
  enquanto a produção do Asaas não abre), monitoramento de saúde, alertas e logs sem dado pessoal.
- **Volta atrás:** cada deploy com a versão anterior pronta para voltar e o caminho de volta das migrações escrito (como a 13 e a 14).
- **Fichas que esperam a produção:** reavaliar a **SEC-048** pela rede (o aceite não cobre a medida só em processo), a SEC-004 e a
  SEC-035 publicadas, a SEC-021 e as demais `futura`/`observacao` marcadas "produção" no registro; tirar o modo de demonstração
  (etapa Publicação).

**Verificação de segurança.** Teste de invasão contra a **homologação** (o host entra em `manifests/targets.yaml` só com o OK do dono),
ZAP de fora, conferência de TLS e cabeçalhos, tentativa de abrir o `admin.` fora de `ADMIN_IPS`, de usar a simulação do Asaas, de
reaproveitar cookie entre áreas e entre cliente e equipe; revisão REVIEW com **verificação 3×** e revisão final. Nenhum teste ativo
contra a produção sem o OK explícito do dono.

**Pronto quando.** Homologação aprovada pelo dono no navegador, restauração do backup testada, nenhuma ficha crítica ou alta aberta,
produção publicada com o OK do dono e os testes de fumaça verdes.
