# Órbita: contexto do projeto

Este arquivo é lido automaticamente no começo de toda conversa sobre o projeto. Ele diz o que é a Órbita, como
trabalhar aqui e em que ponto o projeto está. **Mantenha-o atualizado** (seção "Manter este arquivo").

Última atualização: 11/12/2026 (PLAN-015 em andamento, ARES-2026-006: C0 `2c75fc2`, C1 `2723501` (ARES-SEC-051), C2 `d773fe5`, C3 `a028787`, C4 `9f28cbe`, C5 `5b352a9`, C6 `46cfd8d` (ARES-QA-046), C7 `ef606c4` commitados e só locais; C8 (documentação e lista do dono, `docs/asaas-sandbox-preparacao.md`) pronto na árvore, sem commit; PLAN-014 fechado em 10/12/2026, ARES-2026-005: C0 `cc11bdf` (registro, REVIEW-022), C1 `cba0f63` (ARES-SEC-050), C2 `6483629` (D-14), C3 `aece9a8` (MD-2), C4 `e563dc8` e C5 `1a51937` (D-16, Auditoria real, migração 13), C6 `d1a4b4c` e C7 `7d6b407` (D-15, confirmação por ação, QA-112), C8 `0ceb504` e C9 `5aff26a` (D-12, login único e troca de área, migração 14; P5 aprovado em 10/12/2026), C10 `d6e6377` (documentação de fechamento); TV, REVIEW-023 (`audit/findings/REVIEW-023.json`, sem crítico nem alto; SEC-051 nova) e revisão final aprovada em `audit/reports/FINAL-REVIEW-PLAN014.md`; `origin/main` = `d6e6377`. **PLAN-015 (ARES-2026-006, `audit/plans/PLAN-015.md`), Asaas sem rede externa:** C0 a C7 commitados (hashes acima); o C8 grava 17 fichas de resíduo (**224 fichas**) e a lista do dono; `origin/main` segue em `d6e6377`. Faltam P3, TV, SAST, DEP, teste de invasão local, REVIEW-024 e a revisão final. **Numeração nova dos planos (10/12/2026, `docs/planos-finais.md`):** PLAN-015 verificação e preparação do Asaas, PLAN-016 Asaas no sandbox, PLAN-017 Equipe e papéis, PLAN-018 Chamados, PLAN-019 Painel real, PLAN-020 revisão de design e UX, PLAN-021 deploy e produção; por último a animação do átomo. PLAN-013 fechado em 09/12/2026: C1 `dafbd48` (ARES-SEC-049), C2 `5ba7e6c` (ARES-QA-110), C3 `c356f44` (documentação e renumeração dos planos); TV, REVIEW-022 e revisão final aprovada. PLAN-012 fechado em 08/12/2026: TV, REVIEW-021 e revisão final aprovada. Antes, no PLAN-012: C0 a C4 (Clientes) prontos e aprovados pelo dono no navegador (P1, 07/12/2026); C5 (API de Reembolsos, só leitura), C6 (decisão com estorno na API) e C7 (tela de Reembolsos real, aprovar e recusar só no computador) prontos; P2 feito (o dono aprovou 2 pedidos e recusou 1, tudo certo) e C8 (documentação de fechamento) feito; `44266ac` foi enviado em 07/12/2026 com o OK do dono (antes `87e4adb`); hoje `origin/main` = `d6e6377`. PLAN-011, tela 12 (Revisão final) aprovada pelo dono, as 12 telas aprovadas; tela 11 em `345b5d8`; tela 10 em `3478de7`; tela 9 em `b17be9c`; tela 8 em `e83cbc0`; tela 7 em `065b91c`; tela 6 em `37537e8`; passos A e B do visual de dashboard em `9b11ccf` e `3be55ef`; tela 5 em `d274fe1`; telas 1 a 4 em `e561782`, `0ce34f3`, `78a4c3c`, `d087512`; C0 em `9f4fed8`).

---

## 1. O que é

- **Órbita:** plugin que liga a IA do cliente (Claude, ChatGPT, Copilot, Gemini) a uma base de legislação e
  jurisprudência brasileira, sempre com a fonte. Público: advogados, contadores e empresários.
- **Este repositório:** o site de vendas, o Checkout, o Portal do assinante e a API de conta e cobrança.
- **O servidor MCP do plugin já existe em outro lugar e não é construído aqui;** aqui só se documenta e se integra
  (rota `POST /plugin/uso`).
- Planos: Bronze, Prata e Ouro (mensais; Pix, boleto e cartão) e Empresarial (sob consulta).
- Marca: só "Órbita". Domínio `orbitafiscal.com.br`, e-mails e @orbitafiscal são provisórios até comprar o domínio.

## 2. Pilha e como rodar

- **Site:** Astro 7 (páginas públicas estáticas; Portal e Checkout no servidor Node), ilhas React só quando
  preciso, GSAP e Lenis no movimento. Pastas: `src/pages`, `src/components`, `src/layouts`, `src/scripts`, `src/data`.
- **API:** Python + FastAPI em `api/`, SQLite em modo WAL. Mudança no banco = nova migração numerada em
  `api/app/migracoes.py` (nunca editar uma publicada). Regra de negócio nova vai para `api/app/servicos/` (sem FastAPI,
  recebendo o `Ator` de `servicos/base.py`); as rotas só validam a entrada e chamam o serviço. Toda mudança
  bem-sucedida chama `registro.registrar` (histórico da conta e, se for da equipe, auditoria). Toda regra de negócio fica na API; o Astro só protege rotas
  (`src/middleware.ts`) e repassa.
- **Cobrança:** Asaas. Hoje roda a **simulação local** (`api/app/asaas_sim`), guardada em `api/orbita-dev-asaas-sim.json`.
- **Rodar:** pelo `.claude/launch.json`, iniciar **"api"** e **"site-com-api"** (o "site" sozinho é modo
  demonstração, sem API). Site em http://localhost:4321, API em http://localhost:8000. Depois de mexer na API,
  reiniciar o "api". A API da equipe é outro processo: **"api-equipe"** (porta 8001, origens 4322 e 4323). Para ver o login
  da equipe de ponta a ponta: **"api-equipe"** + **"site-suporte"** (4322) e/ou **"site-admin"** (4323), que já levam
  `PUBLIC_EQUIPE_API_URL=http://localhost:8001`; sem essa variável as telas `/equipe` continuam maquete. Para a troca de área (D-12,
  PLAN-014 C9) os dois sites precisam também de `PUBLIC_EQUIPE_SUPORTE_URL=http://localhost:4322` e
  `PUBLIC_EQUIPE_ADMIN_URL=http://localhost:4323` (iguais ao `SUPORTE_URL`/`ADMIN_URL` da API; sem elas a troca recusa). Como o Astro só
  abre um `astro dev` por pasta, a segunda porta sobe de um `git worktree` (P5). Antes, o dono
  cria a `EQUIPE_CHAVE_TOTP` (32 caracteres ou mais) e, se quiser testar o `admin.`, o `ADMIN_IPS` no `api/.env` e roda o
  `python -m app.equipe.comando primeiro-admin --email … --nome …` (ver `docs/admin.md`, seção 9).
- **Dados de exemplo da equipe (PLAN-012 C1):** em `api/`, com a API parada e `ASAAS_SIM_ENABLED=true`,
  `python -m app.equipe.comando semente-exemplo` cria 6 clientes fictícios `@exemplo.com.br` e 6 pedidos de reembolso; recusa
  em produção, em banco com usuário real e na segunda vez. Migração atual: **16** (situação dos eventos do webhook, PLAN-015 C6; volta manual em `docs/admin.md` §10.4); a 15 (`cobranca_intencoes`, intenção de assinatura, PLAN-015 C5; volta manual em `docs/admin.md` §10.3); a 14 (`login_id` e bilhetes de troca de área, PLAN-014 C8; volta manual em `docs/admin.md` §10.2; a 13, índices da auditoria, em §10.1).
- **Conta de teste:** `fetch` em `/auth/cadastro` e `/auth/codigo` (o `codigo_dev` vem na resposta no
  desenvolvimento); `POST /billing/assinatura` com Pix e `POST /billing/assinatura/simular-pagamento`.
- **Testes da API** (**2935** em 11/12/2026, no C7 do PLAN-015 (consulta de reserva e rotina `reconciliar_assinaturas`, P2 aprovado pelo dono, `ef606c4`): 2932 passaram, 2 pulados (QA-098 e o marcador `sandbox`, reservado ao PLAN-016) e 1 xfail (QA-061); evidência `audit/evidence/pytest/20261211-163000-plan015-reserva-suite`; corridas 99 em `…/20261211-170000-plan015-reserva-corridas`; flag de desenvolvimento `ASAAS_SIM_WEBHOOK_PAUSADO` (só com a simulação); antes, **2918** no C6 (`…/20261211-150500-plan015-webhook-suite`); antes, **2875** no C5 (`…/20261211-141037-plan015-assinar-suite`); antes, **2858** no C4 (`…/20261211-020702-plan015-cliente-suite`); antes, **2770** no C3 (`audit/evidence/pytest/20261210-182649-plan015-contrato-suite`); antes, **2731** em 10/12/2026, no C1 do PLAN-015 (ARES-SEC-051): 2729 passaram, 1 pulado (QA-098) e 1 xfail (QA-061); evidência
  `audit/evidence/pytest/20261210-172142-plan015-sec051-suite`; corridas **90** em `…/20261210-172922-plan015-sec051-corridas`; antes, **2708** em 10/12/2026, no TV do PLAN-014: 2706 passaram, 1 pulado (QA-098) e 1 xfail (QA-061); evidência
  `audit/evidence/pytest/20261210-121330-plan014-tv-suite`; corridas **87** em `…/20261210-122141-plan014-tv-corridas`; no C8 do PLAN-014, 2708 em
  `…/20261210-003707-plan014-d12api-suite3` e corridas 87; no C6, 2647 em
  `…/20261209-181300-plan014-d15api-suite2` e corridas 84; no C4, 2611 em
  `…/20261209-155202-plan014-d16api-suite` e corridas 75; no C3 do PLAN-014, 2494 em
  `…/20261209-150911-plan014-md2-suite2`; no C1 do PLAN-014, 2433 em
  `…/20261209-135808-plan014-sec050-suite`; no TV do PLAN-013, 2422 em
  `…/20261209-065656-plan013-tv-suite` e corridas 69 em `…/20261209-070356-plan013-tv-corridas`; no C1 do PLAN-013, 2422 em
  `…/20261208-101929-plan013-sec049-suite` e corridas da SEC-049, 27, em `…/20261208-102642-plan013-sec049-corridas`;
  no TV do PLAN-012, 2403 em `…/20261208-012704-plan012-tv-suite` e corridas 66 em `…/20261208-013413-plan012-tv-corridas`; no C6 do PLAN-012, 2403: 2401 passaram e 2 pulados conhecidos, o xfail esperado da QA-061 (o OpenAPI da equipe sem 401/403/413/429) e o pulado de propósito da QA-098 (encerrar sessões não tem limite); evidência
  `audit/evidence/pytest/20261207-153206-plan012-c6r-suite`; corridas, 66 passando, em
  `audit/evidence/pytest/20261207-153210-plan012-c6r-corridas`; no C5, 2264; no C3, 2048; no C2, 1698; antes, no TV do PLAN-011, 1601): em `api/`,
  `.venv/Scripts/python -m pytest -q -p no:cacheprovider --basetemp="$TEMP/orbita-pt-$RANDOM$RANDOM" -W ignore`
  (sempre um `basetemp` novo; reaproveitar dá erro no Windows).
- **Produção do site:** `npm start` (= `node servidor/iniciar.mjs`, com `HOST`/`PORT` pelo ambiente) depois de `npm run build`.
  **Nunca** iniciar por `node dist/server/entry.mjs` nem expor `npm run preview`: não passam pela guarda do servidor
  (ARES-SEC-035; ver `docs/ciberseguranca.md`, 5.1, sexta rodada). A pasta `servidor/` vai junto com o `dist/`.
- **Testes do site:** `npm run test:site` (**617** passando no TV do PLAN-014, com equipe **122**, equipe-real **31**, build ok e servidor **49** (`audit/evidence/api-tests/plan014/20261210-1225-tv-resumo.md`); no C9 do PLAN-014, 617 passando, com equipe **122**, equipe-real **31**, build ok e servidor **49** em `audit/evidence/api-tests/plan014/20261210-0102*-d12tela-*.txt`; 588 no C7 do PLAN-014, `audit/evidence/api-tests/plan014/20261209-235350-d15tela-test-site.txt`, com equipe 121, equipe-real **26**, build ok e servidor 48 em `…/20261209-2354*-d15tela-*.txt`; 570 no C5 do PLAN-014; 555 no C3 do PLAN-014; 545 no C2 do PLAN-014; 542 no C2 do PLAN-013; evidência: `audit/evidence/api-tests/plan013/20261208-194751-b2-test-site.txt`; no C7 do PLAN-012, 541; no C4, 496). **Testes das telas da equipe:**
  `npm run test:equipe` (**122** no TV do PLAN-014, 121 no C4 do PLAN-012; sobe o `astro dev` numa porta livre; não roda com outro `astro dev` aberto no projeto; evidência: `audit/evidence/api-tests/plan012/20261206-230143-c4c-test-equipe.txt`; o build está em `…/20261206-230229-c4c-build.txt`). **Modo real das telas:**
  `npm run test:equipe-real` (**31** no TV do PLAN-014, 23 no C7 do PLAN-012, `astro dev` com uma API falsa em Node em 127.0.0.1; evidência: `…/20261207-171523-c7r-test-equipe-real.txt`). O controlador do DOM das telas reais não tem teste automático (o projeto não simula navegador); isso fica para os testes manuais P1 e P2. **Testes do servidor:**
  `npm run test:servidor` (**49** no TV do PLAN-014, 48 antes; passando contra `npm start`; evidência: `audit/evidence/api-tests/plan012/20261206-230233-c4c-test-servidor.txt`; exige `npm run build`;
  contra o comando antigo continuam vermelhos de propósito, 13 falhas). No C2 do PLAN-013 (08/12/2026) `test:equipe`,
  `test:equipe-real`, build e `test:servidor` rodaram de novo: 121, 23, ok e 48 (`audit/evidence/api-tests/plan013/20261208-1947*-b2-*.txt`).
  No TV do PLAN-013 (09/12/2026): site 542, equipe 121, equipe-real 23, build ok e servidor 48 (`audit/evidence/api-tests/plan013/20261209-0708-tv-resumo.md`).
  **Antes de rodar `test:equipe` ou `test:equipe-real`, pare qualquer `astro dev` aberto do projeto** (`npx astro dev stop`): com outro aberto, todos falham na partida.
- Estilos com escopo do Astro não pegam em elementos criados por JS: use `:global()`.
- Edições longas: script Python no scratchpad (heredoc com crase falha no bash).

## 3. Como trabalhar aqui (regras do usuário)

1. **Responder em português.**
2. **Um item por vez**, testado, e esperar o ok antes do próximo.
3. **Perguntar antes de todo commit e de todo push.** Antes de commitar: `git pull --rebase`.
4. **Em todo commit:** atualizar e republicar o guia interativo `docs/guia-de-uso.html`
   (https://claude.ai/artifact/A3kQQ8L66aZ4gZJpR1MMnS) e commitá-lo junto.
5. Commit termina com `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
6. **Nunca** digitar senhas ou chaves, nem colocar segredo no git ou no chat. A chave do Asaas fica só em `api/.env`.
7. **Dependência nova só com aprovação do usuário.**
8. Depoimentos só reais e autorizados. Não chamar rotas não documentadas de servidores com tokens.
9. Conta de revisão das lojas: só documentada, não executar sem ordem direta.
10. **A animação da explosão do átomo é a última etapa de todo o projeto.**
11. **Todo design novo (admin, suporte, telas futuras) segue `docs/design-orbita.md`**: só tokens, hover discreto,
    pop-up centralizado e sem imagem, parágrafos começando com maiúscula, sem exuberância. Componente novo entra na
    seção 14 do documento.

## 4. Segurança em toda funcionalidade nova

- Antes de construir, passe pelo checklist de `docs/ciberseguranca.md`, seção 0.1.
- Riscos que a funcionalidade traz e que não forem resolvidos na hora entram em `docs/seguranca/registro.json`
  (situação `futura` ou `observacao`) no mesmo commit.
- Vulnerabilidade encontrada ou corrigida: atualize a ficha no `registro.json` (situação, teste, commit), a seção 5.1
  de `docs/ciberseguranca.md` e republique o painel `docs/seguranca/painel.html` no mesmo link
  (https://claude.ai/artifact/45WMoT5mST4oYkXvdt1kV1), publicando o `registro.json` junto como `registro.json`.
- Toda correção de segurança tem teste de regressão e commit próprio.

## 5. Estado atual

**Pronto e funcionando (local, com a simulação do Asaas)**
- Site: landing, `/planos` (comparação antes do Empresarial), `/bases`, `/ajuda`, `/empresas`, textos legais
  (rascunho), 404. Header só com logo, Entrar e Assinar; barra de seções ao rolar; caminho ("Órbita › …") no topo.
- Conta: cadastro e login com código por e-mail, troca de senha e de e-mail, aparelhos conectados.
- Checkout e Portal (`/conta/*`, 7 páginas): plano e pagamento (Pix, boleto; trocar forma; upgrade; cancelar;
  reembolso em dois pop-ups com questionário opcional), plugin e conexões, alertas e resumo (Ouro), novidades,
  suporte, conta e segurança. Reembolso é pedido em análise (até 2 dias úteis, acesso suspenso); sem a tela da
  equipe, a rotina aprova por prazo.
- Plugin: download de demonstração, status ativo/inativo, contagem de perguntas por IA e downloads; cada reembolso
  grava a foto de uso do plugin.
- Segurança: fase encerrada em 27/11/2026 (`docs/ciberseguranca.md`, seção 8). 224 fichas no registro (17 de resíduo do C8 do PLAN-015, 11/12/2026, ARES-QA-123 a QA-139, `observacao`, nenhuma aceita: chargeback e carência da vencida (decisão do dono), limite da consulta de reserva por processo, evento pendente sem assinatura, token único do webhook, fatos do Asaas real não provados, frases de erro provisórias, `invoiceUrl` como link, reserva de 120 s, resumo sem limite, 100 cobranças, `endDate`, cancelar e estornar, recusa sem releitura, erro depois de criar; antes, 207 do REVIEW-023, 10/12/2026, nenhuma aceita pelo dono: SEC-051 (baixa, `corrigida` no C1 do PLAN-015, `2723501`, 10/12/2026, à espera do REVIEW-024: o "Sair" não derrubava a outra área do mesmo login se a aba clicada já expirou por inatividade; agora a sessão parada não é apagada antes de 8 h, o "Sair" derruba a outra área e a ociosa segue 401), QA-121 e QA-122 `futura` (limite em `/auditoria/opcoes`; auditoria e limite no bilhete de troca recusado; PLAN-017), DEP-009 `observacao` (css-what no build do Astro); QA-046 ampliada (o webhook grava o id antes de aplicar o evento e a mudança de situação pode se perder; PLAN-015 C6 e C7); QA-119 anotada com o pivô REV023-X1 (cookie do `suporte.` abre as leituras do `admin.`; decisão no PLAN-017); QA-103, QA-111, QA-113 e SEC-021 apontam o PLAN-016 (sandbox) para a validação; os hashes de SEC-050, QA-112, QA-114 e QA-115 foram gravados; QA-116 a QA-120 do C10 do PLAN-014, 10/12/2026, nenhuma aceita pelo dono: QA-116 `observacao` baixa, o bilhete de troca de área visível por até 60 s no fragmento da URL; QA-117 `observacao`, rota `/sessao/reautenticar` sem uso e "Vale 5 min" na maquete; QA-118 `observacao`, resíduos da confirmação por ação (D-15); QA-119 `observacao`, resíduos da troca de área (D-12); QA-120 `futura`, `PUBLIC_EQUIPE_SUPORTE_URL` e `PUBLIC_EQUIPE_ADMIN_URL` no deploy do PLAN-021; SEC-050 e QA-112 a QA-115 do REVIEW-022, 09/12/2026: SEC-050 (baixa) corrigida no C1 do PLAN-014 (estorno "não confirmado" ou preso agora conta como reincidência e marca os irmãos), QA-112 corrigida no C7 do PLAN-014 (P4 aprovado), QA-113 needs_validation, QA-114 e QA-115 corrigidas no C0 do PLAN-014; SEC-049, QA-110 e QA-111 do REVIEW-021, 08/12/2026: SEC-049 (baixa) e QA-110 corrigidas no PLAN-013, QA-111 `observacao`, needs_validation no sandbox do Asaas, ligada à QA-103; QA-107 a QA-109 do C7 do PLAN-012, `observacao`: dois testes antigos com byte U+0008 que nunca disparam, a correção espera o dono; reenvio de decisão concluída pode dar 500 (needs_validation); Esc repetido durante o envio, conferir no P2; QA-103 a QA-106 do C6 do PLAN-012, `observacao`: reconferência cedo demais depois de estorno sem resposta (needs_validation no sandbox do Asaas), decisão presa em "em curso", "Conferir de novo" gasta o limite, estorno parcial sem como completar; QA-100 a QA-102 do C5 do PLAN-012, `observacao`: fuso da rotina de prazo × fila, leituras de reembolso sem limite por pessoa, cursor por processo; QA-098 e QA-099 do PLAN-012, `observacao`: encerrar sessões sem limite, decisão do dono de 06/12/2026, e a semente de exemplo; QA-092 a QA-097 da revisão REVIEW-020 do PLAN-011, no C0 do PLAN-012: QA-092, QA-096 e QA-097 corrigidas, QA-093 e QA-094 `futura` para o PLAN-017 (antes PLAN-015), QA-095 `futura` para este plano; QA-090 e QA-091 da tela 12 do PLAN-011: R11 e R12 do conceito, `futura`; QA-087 a QA-089 do REVIEW-019; SEC-048 e QA-084 a QA-086 do REVIEW-018; QA-044 a QA-049 do REVIEW-015; QA-050 a QA-056 da F1-T4 e QA-057 a QA-068 da F1-T10 do PLAN-010: R6, R13, banco compartilhado `futura`, topologia de cookies e resíduos; SEC-046 e QA-069 a QA-079 do REVIEW-016, mais a OBS-010, de processo; SEC-047 e QA-080 a QA-083 do REVIEW-017). Em 03/12/2026
  (PLAN-009, bloco S) a SEC-035 (redirect do servidor estático) e a SEC-004 (`?next=`) foram corrigidas (commit `8355b5d`) e
  **verificadas no REVIEW-014** (3 concordâncias). A SEC-004 só chega ao site publicado depois de `npm run build`; a SEC-035
  só depois de a produção iniciar por `npm start`. Na remediação (ciclo 1) foram corrigidas a SEC-045 (ex-assinante
  recriando a conta ativava o Demo), a QA-034 (guarda recusa bytes de controle), a QA-040 (prazo de guarda de `demos`), a
  QA-041 (e-mail fora dos logs) e a QA-036 (alegação "até 10x" sob checagem de fonte): **verificadas no REVIEW-015** (FINAL-REVIEW-7 aprovada).
  QA-035, QA-037 e a revisão jurídica da Nossa história são observação (ficha OBS-001); resíduos em OBS-002 a OBS-009,
  QA-038, QA-039, QA-043 e DEP-008. Na remediação do PLAN-010 (ciclo 1, 04/12/2026) foram corrigidas a SEC-046 (um anônimo
  trancava o membro no `suporte.`: o bloqueio agora é por conta, área e rede), a QA-069 (relógio congelado no
  `primeiro-admin`), a QA-070 (comando `desbloquear --email`), a QA-071 (`ADMIN_IPS` conferido a cada pedido do `admin.`) e a
  QA-077 (413 em corpo grande sem Content-Length); a QA-076 foi corrigida na API da equipe. **Verificadas no REVIEW-017: 6
  corrigidas, 3 concordâncias cada.** No ciclo 2 (04/12/2026, PLAN-010-REMEDIATION-2) foram corrigidas a SEC-047 (limite de
  chutes do segundo fator por conta e área, em todas as redes, `EQUIPE_LIMITE_FATOR` padrão 10 em 15 min), a QA-080
  (`ADMIN_IPS` só com separadores é recusado em produção) e a QA-082 (preflight CORS da API do cliente com cabeçalhos de
  segurança). QA-072 a 075 e 078 são `futura`/`observacao`, a QA-079 precisa de validação, a QA-081 é observação e a QA-083
  é `futura`. **Resíduo Q1 da SEC-047:** quem tem a senha de um membro pode trancá-lo a cada janela, e `desbloquear` só libera
  até a próxima; a equipe não tem troca de senha até a Fase 3 (QA-083). **Verificada no REVIEW-018 (SEC-047, QA-080 e QA-082 corrigidas, 3 concordâncias cada).**
  **Ciclo 3 (04/12/2026, PLAN-010-REMEDIATION-3, enxuto):** o REVIEW-018 achou a SEC-048 (baixa: o 401 de senha certa e código
  errado demorava 1,6 a 2,0 ms a mais); causa raiz corrigida em `8eb6626` (linha provisória na fase 1, fechada na fase 3 por um
  comando em todo 401; resíduos por desenho: eventos de limite T-a, T-b e T-c, medida só em processo, fase 1 do e-mail
  inexistente). **REVIEW-019 verificou: 8 de 9 células de tempo, invariante de linhas 3/3, SEC-048 persists (baixa); resíduo
  aceito pelo dono em 04/12/2026** (motivo na ficha; o aceite não cobre a medida só em processo, o comportamento pela rede nunca foi
  medido; reavaliar antes da produção). Novas: QA-087 (needs_validation), QA-088 (futura), QA-089 (observação). Resíduos abertos: QA-083 (troca de senha da equipe) e QA-084, QA-085 e
  QA-086, **fora do ciclo 3 por decisão do dono em 04/12/2026, para depois das telas** (a QA-086 teve o item 5, docstrings,
  resolvido em `8eb6626`). Nenhum risco foi aceito pelo dono nos ciclos 1 e 2; no ciclo 3 o dono aceitou o resíduo da SEC-048.
- Rotinas: `python -m app.rotinas` (em `api/`) roda fila de e-mail, online, reembolsos vencidos e limpeza; em produção,
  agendar a cada minuto.
- **Login da equipe (PLAN-010, Fase 0 e Fase 1, construído e testado só por testes automáticos):** API da equipe em
  `/equipe/v1` (`POST` e `DELETE /sessao`, `/sessao/reautenticar`, `GET /eu`), senha mais app autenticador (TOTP) ou código
  de recuperação, cookie `__Host-orbita_<área>` e bloqueio por conta, área e rede de origem (5 em 15 min; 20 por IP; um teto
  de 20 por conta que só avisa; 10 erros do segundo fator com a senha certa trancam a conta na área em todas as redes),
  tabela de permissões que nega por padrão, `ADMIN_IPS` conferido a cada pedido do `admin.`,
  comandos `primeiro-admin`, `resetar-fator` e `desbloquear` no servidor, formato de erro único nas duas
  APIs. A tela de entrar e a moldura de `/equipe` falam com a API só com `PUBLIC_EQUIPE_API_URL`. Decisões em
  `docs/decisoes-admin-suporte.md`. **Não** foi aberto num navegador nem contra a API ao vivo.

**Planejado, não construído**
- Suporte e administração, além do login: telas de trabalho (clientes, reembolsos, auditoria, equipe), convite por link e
  troca de senha da equipe (Fases 2 e 3). Planos em `docs/suporte.md` e `docs/admin.md`; estrutura das telas para
  discussão em `/equipe` (só no `astro dev`, 404 em produção). Decisões: subdomínios `admin.` e `suporte.`, app autenticador
  para a equipe, sem "entrar como o cliente", auditoria por 5 anos, chamados próprios pelo Portal e por e-mail,
  reembolso aprovado pela equipe, API da equipe em processo separado (30/11/2026).

**Concluído (ARES-2026-002, PLAN-009 e PLAN-009-REMEDIATION, 03/12/2026; FINAL-REVIEW-7 aprovada, execução `done`):** a **Nossa história está no ar em produção**
(decisão do dono, sem trava de 404): página `/nossa-historia` com cartões, pop-up de currículo e gráfico interativo "até 10x"
(estimativa interna do escritório, sem medição formal, com a fonte visível sob o gráfico), sem frases pessoais, Ana como
"Engenheira de computação"; revisão do advogado e autorizações viraram observação, foto real só com `foto.autorizada: true`.
O plano Demo aparece ao lado de Bronze/Prata/Ouro só com `PUBLIC_DEMO_HABILITADO=true`. API pronta
(03/12/2026): migrações 9 e 10, `servicos/acesso_plugin.py` (credencial por plano com hash, rotação e reuso, limite de
2 aparelhos, Demo 1) e `servicos/demo.py` (Demo de 7 dias, uma vez por conta e e-mail), rotas `POST /billing/demo`,
`/plugin/aparelhos`, `/plugin/acesso`, `/plugin/credenciais/renovar`, rotinas `demos` e `aparelhos_parados`. Nenhuma rota
pública emite credencial (depende do OAuth). Para ligar o Demo: `DEMO_HABILITADO=true` e `ANTIABUSO_CHAVE` (≥ 32
caracteres) no `api/.env`, feitos pelo dono. Falta: telas do Portal lendo a API (a revisão REVIEW-015 e a revisão final já fecharam o PLAN-009).

**Próximo passo (11/12/2026):** (000) **PLAN-015** (ARES-2026-006), aprovado pelo dono em 10/12/2026 (plano em `audit/plans/PLAN-015.md`), Asaas: verificação e preparação **sem rede externa** (a conta e a chave do sandbox só entram no PLAN-016): C0 `2c75fc2` registro; C1 `2723501` ARES-SEC-051 (P1 feito); C2 `d773fe5` inventário e STRIDE (`docs/asaas-verificacao.md`); C3 `a028787` duplo e contrato; C4 `9f28cbe` cliente blindado; C5 `5b352a9` assinar sem órfã (migração 15); C6 `46cfd8d` webhook (ARES-QA-046 corrigida, migração 16); C7 `ef606c4` consulta de reserva (P2 feito); **C8 (documentação, 11/12/2026) pronto na árvore, sem commit:** `docs/asaas-sandbox-preparacao.md` (a lista do dono e o roteiro do PLAN-016), 17 fichas de resíduo (ARES-QA-123 a QA-139, registro com 224) e os documentos. **Próximo:** P3 (sua leitura da lista), commit do C8 (com o seu OK), depois TV, SAST, DEP, teste de invasão local, REVIEW-024 3× e revisão final; o PLAN-016 só começa com a conta e a chave do sandbox (só no `api/.env`). **Nada do PLAN-015 prova o Asaas real** (só simulação e duplo). (00) **PLAN-014** (ARES-2026-005) **fechado em 10/12/2026**: commits C0 a C10 na linha "Última atualização"; TV (API 2708, `audit/evidence/pytest/20261210-121330-plan014-tv-suite`), REVIEW-023 e `audit/reports/FINAL-REVIEW-PLAN014.md` aprovada; fichas novas SEC-051, QA-121, QA-122 e DEP-009, QA-046 ampliada. (0a) **PLAN-013** (ARES-2026-004) concluído em 09/12/2026: C1 `dafbd48` (ARES-SEC-049), C2 `5ba7e6c` (ARES-QA-110), C3 `c356f44` (documentação); TV (`audit/evidence/pytest/20261209-065656-plan013-tv-suite`), REVIEW-022 (`audit/findings/REVIEW-022.json`) e revisão final (`audit/reports/FINAL-REVIEW-PLAN013.md`). **Roteiro dos planos seguintes (numeração de 10/12/2026, `docs/planos-finais.md`):** PLAN-016 Asaas no sandbox (segurança máxima; precisa da conta e da chave do dono), PLAN-017 Equipe e papéis (D-13), PLAN-018 Chamados, PLAN-019 Painel real, PLAN-020 revisão de design e UX, PLAN-021 deploy e produção, por último a animação do átomo. Onde o PLAN-014 diz "até o PLAN-018", leia PLAN-021. (0b) **PLAN-012** concluído em 08/12/2026 (ARES-2026-003: TV, REVIEW-021
com teste de invasão local em 3 rodadas, revisão final aprovada em `audit/reports/FINAL-REVIEW-PLAN012.md`; Clientes + Reembolsos reais, ligação à API da equipe): C0 a C4 commitados e enviados (`21c0b29`, `1f71d73`, `df1ab1d`, `351e5e6`, `880d409`; documentação `44266ac`); **ponto P1 feito** (o dono testou Clientes real no navegador e aprovou sem ajustes em 07/12/2026); **C5 pronto** (`GET /equipe/v1/reembolsos` e `/reembolsos/{id}`, só leitura, Financeiro e Admin no `suporte.`, auditadas; `fora_do_prazo` só com o pedido mais de 7 dias depois do pagamento, a regra do Portal); **C6 pronto** (`POST /equipe/v1/reembolsos/{id}/decisao` com `Idempotency-Key`, intenção condicional e auditoria antes do Asaas, 202 `nao_confirmado`, rotina `reconciliar_reembolsos`; C6-1 e C6-4 da revisão corrigidos; QA-103 espera o sandbox do Asaas); **C7 pronto** (tela de Reembolsos real; aprovar e recusar só a partir de 768 px, MD-10, só visual; uma chave por diálogo; C7-1 a C7-3 da revisão corrigidos); **P2 feito** (07/12/2026: o dono aprovou 2 pedidos e recusou 1 no navegador, tudo certo; o segundo aprovado não pediu senha e código de novo por causa da janela de 5 minutos, e isso virou a D-15; evidência `audit/evidence/api-tests/plan012/20261207-1735-manual-reembolsos.md`); **C8 feito** (documentação: fichas SEC-021, F-05, QA-090, QA-091 e QA-095 do registro, "API das telas" em `docs/admin.md` e `docs/suporte.md`, `ciberseguranca.md`; o aceite da SEC-021 deixou de valer e a ficha segue em observação, sem aceite, com a frase `aceito risco ARES-SEC-021 <motivo>` à espera do dono na revisão final); a **verificação final do ARES** (TV, REC, SAST, DEP, PT, REV e FIN) foi feita em 08/12/2026. O Astro só abre um `astro dev` por vez no projeto: `site-suporte`, `site-admin` ou `site-com-api`, um de cada vez. Teste do modo real: `npm run test:equipe-real`. (1) **PLAN-011** (concluído, TV em `audit/evidence/pytest/20261205-201900-plan011-tv-suite`: 1601 = 1600 passando + 1 xfail; corridas, 42, em `…/20261205-202439-plan011-tv-corridas`), telas da equipe com dados de exemplo: C0 feito, tela 1
(Componentes) aprovada pelo dono (cores opção A, D-11; densidade única; sem ferramenta nova de acessibilidade); tela 2
(Moldura) aprovada (área Admin em `/equipe/admin/*`, "Ver como" por `?como=` conferido no servidor); tela 3
(Entrar, só o exemplo; erro único sempre no passo 2), tela 4 (Início do suporte; total de online não mostrado) e tela 5 (Chamados) aprovadas;
o visual de dashboard no padrão da Órbita (passo A, `9b11ccf`) e a interação do admin em Início e Chamados (passo B) aprovados
(`docs/design-equipe.md` §4); telas 6 (Clientes, cartão interativo), 7 (Reembolsos), 8 (Painel), 9 (Equipe e papéis), 10 (Auditoria e Segurança), 11 (Celular) e 12 (Revisão final, checklist em `docs/design-equipe.md` §5) aprovadas; próximo: as etapas de teste e revisão do ARES e depois o PLAN-012 (ligação real). As telas `/equipe/*` agora só existem no `astro dev` (rotas em `src/equipe/rotas.mjs`, páginas em
`src/equipe/paginas/`); (2) o **teste manual do
dono**: criar `EQUIPE_CHAVE_TOTP` e `ADMIN_IPS` no `api/.env`, rodar `primeiro-admin` (QR no console, 10 códigos de
recuperação), testar `desbloquear --email` e entrar pelas portas 4322 e 4323 (ficha ARES-QA-068), republicar o guia
(`docs/guia-de-uso.html`) e o painel (`docs/seguranca/painel.html` com o `registro.json`) no claude.ai e a **decisão do dono**
sobre antecipar a troca de senha da equipe (Q1, ficha ARES-QA-083); (3) QA-084 a QA-089 voltam depois das telas.
Decisões abertas: D-06 (upgrade) e DN-14 (banco compartilhado, ARES-QA-059) antes da produção. A preparação do app atual
(`docs/preparacao-suporte-admin.md`, seção 11) está concluída: migrações numeradas e WAL, cobrança e conta em
`servicos/` com `Ator`, `servicos/registro.py` (histórico e auditoria com cadeia de hashes), fila de e-mail, reembolso como
pedido e a API da equipe em processo separado (`api/app/equipe/`).

**Pendências que dependem de terceiros ou de decisão**
- Sandbox do Asaas (item 29; PLAN-015 prepara sem rede, PLAN-016 usa o sandbox) e o resto do item 37; cartão por página ou tokenização do Asaas (S3).
- Decisões da seção 4.2 de `docs/ciberseguranca.md`: cobrança do upgrade, 409 do cadastro, reembolso depois de
  cancelar, proxy de produção.
- Domínio, hospedagem, SMTP, item 28 (avaliações reais).
- Revisão jurídica: enviar `docs/revisao-juridica.docx` ao advogado; itens 3, 4 e 7 de `docs/revisao-oficial.md` esperam
  o plugin publicado no Claude.
- Por último: a animação do átomo.

## 6. Onde está cada coisa

| Arquivo | Para quê |
|---|---|
| `PROGRESSO.md` | Situação das páginas e histórico do que foi feito |
| `docs/rodada-de-testes.md` | Todos os itens pedidos (numerados), com diagnóstico e testes |
| `docs/ciberseguranca.md` | Segurança: sistema, checklist, controles, riscos, correções, encerramento da fase |
| `docs/seguranca/registro.json` e `painel.html` | Registro único de vulnerabilidades e o painel interativo |
| `docs/backend-e-seguranca.md` | Rotas da API e riscos S1 a S18 |
| `docs/design-orbita.md` | Hábitos e costumes de design da Órbita (cores, texto, botões, formulários, pop-ups, movimento) para todo design novo |
| `docs/suporte.md`, `docs/admin.md`, `docs/suporte-e-admin.md` | Planos do suporte e da administração (o login da equipe está na seção 9 do `admin.md`) |
| `docs/planos-finais.md` | Esboço dos planos finais e a numeração de 10/12/2026: PLAN-015/016 Asaas (verificação e preparação; sandbox), PLAN-017 a 019 equipe, PLAN-020 revisão de design e UX, PLAN-021 deploy e produção, com a ordem e o porquê |
| `docs/asaas-verificacao.md` | Inventário de cada fluxo de dinheiro do Asaas, STRIDE, lacunas L-01 a L-16 e as perguntas Q-S01 a Q-S21 que só o sandbox responde (PLAN-015 C2) |
| `docs/asaas-sandbox-preparacao.md` | A lista do que o dono faz antes do PLAN-016 (conta e chave só no `api/.env`, `ASAAS_BASE_URL`, token do webhook, túnel, decisões) e o roteiro do que o PLAN-016 prova no sandbox (PLAN-015 C8) |
| `docs/decisoes-admin-suporte.md` | Decisões do dono sobre o admin e o suporte (D-01 a D-08, DN-01 a DN-14) e o que já foi feito de cada uma; seção 6: respostas do dono ao Mapa de Design da Equipe (MD-1 a MD-22), base obrigatória de todo plano novo da equipe |
| `docs/historia-entrevista.md` | Roteiro da entrevista da página "Nossa história": uma pergunta por texto não revisado, autorizações e fontes |
| `docs/revisao-oficial.md` | Pedidos de revisão dos textos do site: o que mudou e o que fica para rever depois |
| `docs/revisao-juridica.docx` | Word para o advogado: Termos, Privacidade, Reembolso na íntegra, frases com efeito jurídico, decisões e exemplos |
| `docs/preparacao-suporte-admin.md` | O que muda no app atual (API e site) antes de construir suporte e admin |
| `docs/guia-de-uso.html` | Guia interativo de uso e testes (republicado a cada commit) |
| `docs/etapas.json` e `docs/progresso.html` | Etapas do painel de progresso |
| `artefatos/LEIA-ME.md` | Lista dos artefatos publicados no claude.ai |

**Artefatos (claude.ai)**
- Links novos desde 06/12/2026 (os antigos 7dMuyNgvf4dLt8BdcprgXp, ExDnSrxKMBgHBUrDG3Xskm e HPpHTMdkdzKGD2T5Xr41d6
  não abrem pelo servidor de artefatos desta conta):
- Guia de uso: https://claude.ai/artifact/A3kQQ8L66aZ4gZJpR1MMnS
- Painel de progresso: https://claude.ai/artifact/RZyCZu36bXRPF2BjgKmySc (banco: coleções `etapas`, `paginas`,
  `bloqueios` e `meta/info`; manter `docs/etapas.json` igual e gravar com `db_write`)
- Segurança da Órbita: https://claude.ai/artifact/45WMoT5mST4oYkXvdt1kV1 (a tela Segurança da equipe e 3 testes ainda
  apontam para o link antigo)
- Vulnerabilidades (histórico da revisão ARES): https://claude.ai/artifact/UqJWvjZsAcGB94uDhCssjD

## 7. Manter este arquivo

Atualize este CLAUDE.md **no mesmo commit** sempre que mudar algo que uma conversa nova precisa saber:

- uma funcionalidade fica pronta ou muda de situação (seção 5);
- o próximo passo muda (seção 5);
- o usuário cria ou muda uma regra de trabalho (seção 3);
- uma decisão de produto, de arquitetura ou de segurança é tomada (seções 1, 2 e 5);
- muda como rodar ou testar o projeto, ou o número de testes (seção 2);
- surge um documento ou artefato novo (seção 6).

Troque também a data e o commit em "Última atualização". Mantenha curto: detalhe vai para `PROGRESSO.md` e `docs/`;
aqui fica só o que orienta o trabalho.
