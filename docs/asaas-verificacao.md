# Asaas: inventário dos fluxos de dinheiro e STRIDE por fluxo (PLAN-015, C2)

Data: 10/12/2026 · Run ARES-2026-006 · Tarefa T2 do `audit/plans/PLAN-015.md` (RF-03) · Autor: security-auditor (só leitura)

Este documento diz, fluxo por fluxo, o que o código da Órbita **já faz de verdade** com o Asaas, o que **só a simulação local**
(`api/app/asaas_sim`) faz e o que **não existe**, e lista as ameaças de cada fluxo de dinheiro. Ele não muda código, não roda nada contra
o Asaas e não atribui gravidade: nada aqui foi reproduzido, então pela metodologia `security-audit` (Cloudflare, modo guidance) toda lacuna
é **hipótese de fonte** ou **needs-validation, sem severidade**. A ordem de prioridade no fim é só indicativa.

Convenções:
- `arquivo:linha` = conferido lendo o código nesta tarefa, no HEAD de trabalho do projeto (C1 do PLAN-015 já commitado, `2723501`).
  Caminhos relativos a `workspace/projetos/orbita-fiscal/`; `api/app/` é omitido quando óbvio (ex.: `servicos/assinaturas.py:262`).
- **[a confirmar no sandbox, PLAN-016]** = fato do Asaas real que o código não mostra e só a conta do dono pode provar.
- **[a provar localmente]** = dá para provar sem rede, com a simulação ou o duplo de testes do C3.
- **NOVA** = lacuna que não está no PLAN-015 (§2, §8) nem numa ficha do `docs/seguranca/registro.json`.
- **não verificado** = não li a linha nesta tarefa; não afirmo nada sobre ela.

---

## 1. Peças e fronteiras de confiança

| Peça | Onde | O que faz |
|---|---|---|
| Cliente HTTP do Asaas | `asaas/client.py:56-124` | `httpx.Client(timeout=20)` (`:60`); chave no cabeçalho `access_token` (`:59`); falha certa × ambígua (`:16`, `:20`, `:62-79`); texto cru do corpo de erro em `description` (`:38`). Sem lista de endereços, sem novas tentativas, `trust_env` e `follow_redirects` no padrão do httpx (nenhum `follow_redirects`/`trust_env`/`verify=` em `api/app`, conferido por busca). |
| Regras de cobrança | `servicos/assinaturas.py` | assinar, trocar plano/forma, cancelar, reativar, pedir reembolso, decidir, estornar, efeito do webhook. |
| Rotas do cliente | `billing.py:142-244` | finas; pessoa pela sessão (`usuario_logado`); chamam o serviço com `Ator.cliente`. |
| Webhook | `billing.py:226-242` | token em tempo constante, formato, id gravado, `aplicar_evento`. |
| Decisão da equipe | `servicos/decisao_reembolso.py:177-336` (li `:170-337`; `:1-169` não verificado) | aprovar com estorno, "não confirmado", reconciliação. |
| Rotinas | `rotinas.py:86-116`, `:154-165` | aprovação por prazo (`:86-94`, a cada 3600 s, `:111`), reconciliação de reembolso (`:97-104`, a cada 120 s, `:112`). |
| API da equipe | `equipe/main.py:31-78` | processo separado; cria o próprio `AsaasClient` (`:39`). |
| Configuração | `config.py:9-122` | `problemas_de_producao` (`:89-122`). |
| Simulação | `asaas_sim/store.py`, `asaas_sim/router.py` | estado em memória + arquivo; webhook entregue **durante** a chamada que o gera (`store.py:115-118`). |

**Fronteiras** (mesma numeração do §8 do plano): (1) navegador → API do cliente; (2) Asaas → `/webhooks/asaas`; (3) API → Asaas (a resposta
é dado não confiável); (4) `api/.env` → processos (configuração); (5) navegador da equipe → API da equipe; (6) rotina → Asaas.
**Atores de menor confiança:** anônimo; cliente autenticado (duas abas, duas contas com o mesmo CPF); quem conhece o token do webhook;
Asaas fora do ar, lento ou respondendo fora do formato; proxy/rede no caminho; quem escreve o `.env` por engano (erro de configuração, não
atacante). Quem tem o servidor está fora do modelo.

**Ativos:** dinheiro (cobranças, estornos), acesso pago ao plugin, chave do Asaas, token do webhook, dados do pagador (nome, CPF/CNPJ,
e-mail; número do cartão em trânsito enquanto a S3 não muda), cota de pedidos da conta no Asaas.

---

## 2. Inventário fluxo por fluxo

Legenda: **Real** = o que o código de produção faz pelo `AsaasClient` (o mesmo código fala com a simulação, o sandbox ou a produção, só muda
`ASAAS_BASE_URL`, `client.py:1-5`); **Só simulação** = comportamento que existe só porque a ponta é o `asaas_sim`; **Não existe** = nem no
código nem na simulação.

### 2.1 Assinar (cliente + assinatura)
- **Rota:** `POST /billing/assinatura` (`billing.py:174-181`), corpo `NovaAssinatura` (`billing.py:61-67`: `nome`, `cpf_cnpj`, `plano`
  Literal, `forma` Literal, `cartao?`); **sem** `extra="forbid"` (campos extras são ignorados pelo Pydantic; nenhum extra chega ao serviço,
  que só recebe os campos nomeados em `billing.py:176-181`).
- **Real:** reserva por conta (`assinaturas.py:224`, `uma_operacao_por_vez :106-123`); CPF/CNPJ com dígito verificador (`:225-227`);
  recusa se já há assinatura não final (`:228-230`); preço só do servidor (`PLANOS :25-29`, usado em `:234`, `:249`); vencimento hoje
  (Pix/cartão) ou hoje + 3 (boleto) (`:236`); cria o cliente no Asaas só se não houver linha em `assinantes` (`:238-245`,
  `externalReference=usuario_id` em `:240`); grava o `cpfCnpj` **devolvido pelo Asaas** (`:243`); `POST /subscriptions` (`:246-262`) com
  `externalReference=usuario_id` (`:253`, igual para todas as assinaturas da pessoa); erro do Asaas vira `erro_asaas` (`:263-264`, que
  devolve `e.descricao` ao cliente, `:102-103`); copia a linha anterior para `assinaturas_anteriores` e grava com `INSERT OR REPLACE`
  numa transação (`:268-279`); só os 4 últimos dígitos do cartão (`:278`); histórico (`:280`); depois lê as cobranças e libera na hora se
  já pagas (`:283-285`) e devolve o `resumo` (`:286`). **As linhas `:283-286` ficam fora do `try` de `:237-264`.**
- **Só simulação:** a simulação cria **uma** cobrança por assinatura, só no momento da criação (`store.py:378`); no cartão confirma na
  hora (`store.py:379-380`, `:262-273`) e entrega `PAYMENT_CONFIRMED` antes de a API gravar a linha local (`store.py:115-118`), por isso
  existe o laço de `:283-285`.
- **Não existe:** intenção gravada antes da chamada (C5); `externalReference` por tentativa (C5); listagem de assinaturas por
  `externalReference` no cliente e na simulação (`router.py:62-83` só tem criar, obter, atualizar, apagar e listar cobranças); cancelar a
  assinatura anterior no Asaas antes de criar a nova (C5).

### 2.2 Pagar com Pix
- **Real:** só leitura para mostrar: `resumo` (`assinaturas.py:151-182`) lista as cobranças (`:156`) e, para cada `PENDING`/`OVERDUE`
  Pix, chama `GET /payments/{id}/pixQrCode` (`:141-144`, `client.py:108-109`). A liberação é do webhook (`PAYMENT_RECEIVED` em `LIBERA`,
  `assinaturas.py:53`, `:851-852`).
- **Só simulação:** `POST /billing/assinatura/simular-pagamento` (`billing.py:219-224`, 404 sem a simulação, `:222-223`) chama
  `confirmar_no_sandbox` (`assinaturas.py:807-819`, `client.py:118-120`); a simulação marca `RECEIVED` e entrega o evento
  (`store.py:302-311`). O BR Code é de simulação (`store.py:275-282`).
- **Não existe:** confirmação de pagamento sem webhook (consulta de reserva, C7).

### 2.3 Pagar com boleto
- **Real:** igual ao Pix, com `GET /payments/{id}/identificationField` (`assinaturas.py:145-147`, `client.py:111-112`) e o `bankSlipUrl`
  repassado como `pdf_url` (`assinaturas.py:147`).
- **Só simulação:** confirmação manual (`store.py:302-311`); linha digitável fictícia (`store.py:284-300`); `bankSlipUrl` e `invoiceUrl`
  apontam para `/asaas-sim/boleto/…` e `/asaas-sim/fatura/…` (`store.py:225`, `:231`), **rotas que não existem** em `router.py`.
- **Não existe:** liberação sem webhook (C7).

### 2.4 Pagar com cartão
- **Real:** dados do cartão vão no corpo da assinatura (`assinaturas.py:255-261`: número, validade, CVV, titular, CEP, número do
  endereço, telefone, `remoteIp` = IP visto pela API, `billing.py:180`); `Cartao` limita tamanhos (`billing.py:50-58`), CEP padrão
  `00000000` (`:56`). Só os 4 últimos no banco (`assinaturas.py:278`). O 422 de validação não devolve valores (`erros.py:78-84`). Liberação
  por `PAYMENT_CONFIRMED` (webhook) ou pelo laço `:283-285`.
- **Só simulação:** aprova qualquer número fora de dois "recusados" (`store.py:18-19`, `:247-260`), confirma na hora (`:262-273`).
- **Não existe:** página de pagamento do Asaas ou tokenização (S3 / ARES-ARC-001, Q-03, PLAN-016); trocar só o cartão.

### 2.5 Trocar a forma de pagamento
- **Real:** `PUT /billing/assinatura/forma` (`billing.py:200-202`), só `pix` ou `boleto` (`TrocaForma`, `billing.py:92-93`); serviço
  `trocar_forma` (`assinaturas.py:329-343`): reserva, recusa final e pedido em análise (`:334-336`), `PUT /subscriptions/{id}` com
  `billingType` e `updatePendingPayments=True` (`:338`), grava a forma (`:341`).
- **Só simulação:** `updatePendingPayments` troca forma e valor das `PENDING` e emite `PAYMENT_UPDATED` (`store.py:398-403`), evento que a
  Órbita não assina (`main.py:27-39`).
- **Não existe:** trocar para cartão (depende da S3).

### 2.6 Upgrade
- **Real:** `PUT /billing/assinatura/plano` (`billing.py:196-198`); `trocar_plano` (`assinaturas.py:309-326`): só para cima (`:317-318`),
  só com acesso e sem cancelamento (`:315-316`), `PUT` com `value`, `description` e `updatePendingPayments=True` (`:321`) e **muda o plano
  local na hora** (`:324`). Nenhuma cobrança da diferença (QA-008, Q-04).
- **Só simulação / não existe:** cobrança proporcional ou da diferença não existe em lugar nenhum.

### 2.7 Cancelar e reativar
- **Real:** `cancelar` (`assinaturas.py:346-375`): se `ativo` e já pago, calcula `fim = proxima_cobranca(primeira_paga_em)` (`:359`,
  função `:65-77`, mesmo dia do mês **da data em que foi pago**) e manda `endDate = fim - 1 dia` (`:360`), gravando `cancelada_em` e
  `acesso_ate` (`:361-364`); senão `DELETE /subscriptions/{id}` e `cancelado` na hora (`:366-371`). `reativar` (`:378-390`) manda
  `endDate=None` (`:385`, vira `null` no JSON) e limpa as datas (`:388`). O acesso termina pela data (`tem_acesso`, `:80-84`).
- **Só simulação:** aceita `endDate: null` (`store.py:395-397`); o `DELETE` apaga as cobranças `PENDING`/`OVERDUE` e emite
  `PAYMENT_DELETED` + `SUBSCRIPTION_DELETED` (`store.py:407-416`); `SUBSCRIPTION_INACTIVATED` só com `status: INACTIVE` num `PUT`
  (`store.py:404`), nunca quando o `endDate` chega.
- **Não existe:** regra para `SUBSCRIPTION_INACTIVATED` e `PAYMENT_DELETED` (assinados em `main.py:36-38`, ignorados por
  `aplicar_evento`, `assinaturas.py:845-859`); a simulação nunca gera a cobrança do mês seguinte, então o efeito do `endDate` sobre uma
  cobrança já gerada não pode ser visto localmente (ver L-03).

### 2.8 Reembolso total (pedido do cliente, decisão da equipe ou da rotina)
- **Real:** o cliente só **pede** (`reembolsar`, `assinaturas.py:487-535`: prazo de 7 dias pela `primeira_paga_em`, `:504-507`; pedido
  `em_analise`, acesso `reembolso_em_analise`, `status_anterior` guardado, `:513-527`). Quem estorna é `decidir_reembolso`
  (`:538-594`, rotina por prazo `aprovar_vencidos :784-804`) ou a decisão da equipe (`decisao_reembolso._aprovar`, `:177-207`), as duas
  por `executar_estorno` (`assinaturas.py:635-659`): lê as cobranças, estorna **só** `CONFIRMED`/`RECEIVED` (`:56`, `:613-623`, `:647-650`)
  com `POST /payments/{id}/refund` **sem valor** (total, `:649`, `client.py:114-116`), depois cancela (`:651-652`, 404 = sucesso,
  `:626-632`). Garantia contra estorno em dobro: `UPDATE` condicional antes do Asaas (`reservar_intencao :675-685`); escrita ambígua
  nunca é repetida (`client.py:41-45`, `:69-74`); "não confirmado" + reconciliação só de leitura (`decisao_reembolso.py:255-336`).
- **Só simulação:** estorno com status `DONE` na hora e `PAYMENT_REFUNDED` imediato (`store.py:321-337`); o webhook chega com o pedido
  ainda `em_analise`, e `_registrar_reembolso_externo`/`mudar_status` o ignoram (`assinaturas.py:827`, `:201`).
- **Não existe:** acompanhamento de estorno que fica pendente ou é negado depois [nomes de status e eventos a confirmar no sandbox,
  PLAN-016]; QA-103, QA-111, QA-113 seguem para o PLAN-016.

### 2.9 Reembolso parcial
- **Real:** nenhum caminho do código pede estorno parcial (`executar_estorno` sempre total, `assinaturas.py:649`). O cliente HTTP aceita
  `valor` (`client.py:114-116`), sem uso.
- **Só simulação:** estorno com `value` menor gera `PAYMENT_PARTIALLY_REFUNDED` (`store.py:327-336`).
- **Não existe:** regra para `PAYMENT_PARTIALLY_REFUNDED` (assinado, `main.py:33`; ignorado, `assinaturas.py:845-859`); como completar um
  parcial (QA-106).

### 2.10 Estorno feito no painel do Asaas
- **Real:** só pelo webhook `PAYMENT_REFUNDED`: `_registrar_reembolso_externo` grava um pedido `externo` aprovado e marca os irmãos do
  mesmo CPF/CNPJ (`assinaturas.py:822-842`), depois `reembolsado` (`:855-857`). **Um** estorno de **uma** cobrança encerra a assinatura
  inteira (`:855-857`, sem olhar qual cobrança).
- **Não existe:** recuperação se o evento se perder (QA-046; C6/C7); efeito se o estorno no painel acontece com o acesso em
  `reembolso_em_analise` (`:827` sai cedo; ver L-05 e QA-113).

### 2.11 Chargeback e análise de risco
- **Real:** `PAYMENT_CHARGEBACK_REQUESTED` e `PAYMENT_REPROVED_BY_RISK_ANALYSIS` suspendem (`SUSPENDE`, `assinaturas.py:54`, `:853-854`).
  Qualquer `PAYMENT_CONFIRMED`/`PAYMENT_RECEIVED` posterior da mesma assinatura reativa (`:851-852`), de qualquer cobrança.
- **Só simulação:** nada; a simulação não gera disputa nem análise de risco.
- **Não existe:** outros eventos da disputa (ganha, perdida, em contestação) [nomes a confirmar no sandbox, PLAN-016]; registro do
  chargeback no histórico de reembolsos (reincidência por CPF/CNPJ, SEC-021; ver L-06).

### 2.12 Cobrança vencida e renovação mensal
- **Real:** `PAYMENT_OVERDUE` suspende na hora (`assinaturas.py:54`, `:853-854`), sem carência — o `docs/planejamento.md:244` dizia
  "`PAYMENT_OVERDUE` (com carência)". Qualquer pagamento posterior reativa (`:851-852`). A "próxima cobrança" mostrada no Portal é
  calculada localmente pela data do primeiro pagamento (`:176`, `:65-77`), não lida do Asaas.
- **Só simulação:** vencimento só à mão (`store.py:313-319`, rota extra `router.py:107-111`); **nenhuma cobrança do segundo mês é criada**
  (`_nova_cobranca` só é chamada em `criar_assinatura`, `store.py:378`). Segundo `docs/planejamento.md:223`, no Asaas real "cada cobrança
  nasce 40 dias antes do vencimento" [a confirmar no sandbox, PLAN-016].
- **Não existe:** fluxo de renovação testado em qualquer lugar (o plano não o lista no §2.2; ver L-04); ordem dos eventos (D-D, C6).

### 2.13 Webhook
- **Real:** `billing.py:226-242`: token comparado em bytes e tempo constante antes de ler o corpo (`:231-234`); formato validado
  (`_ler_evento :108-139`: objeto, `id`/`event` texto, `payment`/`subscription` objetos, ids texto, `paymentDate` por
  `date.fromisoformat`); corpo ≤ 64 KB global (`main.py:59`); id gravado com `INSERT OR IGNORE` em commit próprio **antes** do efeito
  (`billing.py:239-240`); efeito em `aplicar_evento` (`assinaturas.py:845-859`) com vários commits (`mudar_status :198-216`,
  `_registrar_reembolso_externo :822-842`). Assinatura desconhecida: nada acontece e o id fica gasto (`:200-202`). Acesso em
  `cancelado`, `reembolsado` ou `reembolso_em_analise`: o evento é descartado (`TRAVADOS :35-37`, `:201`). Tabela `eventos_webhook` só com
  `id`, `evento`, `recebido_em` (`db.py:47-51`, aplicada pela migração 1, `migracoes.py:38`) e **sem limpeza** (`rotinas.py:39-62` não a
  apaga). JSON muito aninhado: só `ValueError` é tratado (`billing.py:112-115`), então `RecursionError` vira 500 (ARES-QA-027, aberta).
- **Só simulação:** o webhook nasce cadastrado com o token da configuração (`main.py:103-114`); entrega síncrona, só 200 conta, 15 falhas
  pausam (`store.py:67-72`, `:120-132`, `FALHAS_PARA_PAUSAR :21`); sem reenvio automático.
- **Não existe:** reaplicar evento que falhou (QA-046, C6); guardar evento de assinatura ainda desconhecida (C6); leitura no Asaas antes de
  mudar o acesso (Q-02 b, C6); cadastro do webhook no Asaas real (o comentário em `main.py:101-102` manda fazer pelo painel ou
  `POST /v3/webhooks`, `client.py:123-124`).

### 2.14 Consulta de reserva (situação lida no Asaas)
- **Real:** `GET /billing/assinatura` já lê as cobranças no Asaas (`assinaturas.py:151-182`) e, por cobrança aberta, mais uma leitura
  (Pix ou boleto, `:141-147`), **só para mostrar**: nunca muda `status_acesso`. Falha 404 vira lista vazia, outra falha vira `erro_asaas`
  (`:158-161`). Sem limite por conta nessa rota (nenhum limitador em `billing.py`). A equipe também lê cobranças na ficha do cliente
  (`servicos/clientes_equipe.py:298-323`) e no detalhe do reembolso (`servicos/reembolsos_equipe.py:361-365`, `:420-423`) — linhas vistas
  por busca, corpo das funções não verificado.
- **Não existe:** corrigir a situação pelo que o Asaas mostra (C7); rotina `reconciliar_assinaturas` (C7). Hoje a única reconciliação é a
  de reembolso (`rotinas.py:97-104`).

### 2.15 Configuração e processos que falam com o Asaas
- **API do cliente:** `create_app` roda `problemas_de_producao` (`main.py:46-48`) e cria `AsaasClient(settings.asaas_base_url, …)`
  (`main.py:71`). `problemas_de_producao` (`config.py:89-122`): simulação proibida em produção (`:98-100`) e fora de localhost
  (`:111-112`); sem simulação, token do webhook ≥ 32 e diferente do exemplo (`:114-115`) e chave diferente da de simulação (`:116-117`).
  **Não** confere `ASAAS_BASE_URL` (esquema, host, produção do Asaas). `/saude` devolve o endereço a qualquer um (`main.py:84-86`).
- **API da equipe:** roda só `problemas_da_equipe` (`equipe/main.py:33-35`, `config.py:125-180`, que não olha nada do Asaas) e cria o
  próprio `AsaasClient` (`equipe/main.py:39`). Este processo **estorna dinheiro** (`decisao_reembolso._aprovar`, `:181`).
- **Rotinas:** `python -m app.rotinas` cria `AsaasClient` direto (`rotinas.py:162-165`) sem rodar `problemas_de_producao` e liga o log em
  INFO (`rotinas.py:158`), o que faz o logger do httpx registrar método e URL de cada pedido (comportamento da biblioteca, não verificado
  na versão instalada). A rotina por prazo **estorna dinheiro** (`aprovar_vencidos`).

---

## 3. Lacunas encontradas (ids curtos usados no STRIDE)

Nenhuma tem gravidade (nada foi reproduzido). "Hipótese de fonte" = o caminho está no código, falta o teste que mostra o resultado.

| Id | Lacuna (1 linha) | Fronteira | Tipo | Novo? | Onde tratar |
|---|---|---|---|---|---|
| L-01 | A API da equipe (`equipe/main.py:33-39`) e as rotinas (`rotinas.py:154-165`), que **estornam**, não passam por `problemas_de_producao`: a trava do `ASAAS_BASE_URL` prevista no C4 "mora na configuração" e o D-B só cita `main.py:71` e `rotinas.py:162-165` para a fábrica | 4 → 3 | hipótese de fonte | **NOVA** (a API da equipe não aparece no D-B) | C4: a fábrica `criar_cliente_asaas` falha fechada sozinha, e os três processos a usam; teste que sobe a API da equipe e as rotinas com URL fora da lista |
| L-02 | A reserva por conta vence em 120 s (`assinaturas.py:55`, `:113`) mesmo com a operação ainda falando com o Asaas (até 5 chamadas por `assinar`, cada uma com `timeout=20` por fase, `client.py:60`); e o `finally` apaga a reserva pela conta, sem conferir de quem é (`:123`), podendo apagar a reserva de um segundo pedido | 1, 3 | hipótese de fonte [a provar localmente com o duplo lento] | **NOVA** | C4 (tempo total de uma operação < reserva) e C5 (`DELETE … AND iniciada = ?`); corrida 3× |
| L-03 | O `endDate` do cancelamento sai da data em que o cliente **pagou** (`assinaturas.py:359-360`, `:65-77`), não do vencimento que o Asaas usa; com a cobrança seguinte já gerada antes (`planejamento.md:223`), ela pode sobreviver ao `endDate` (cartão cobrado sozinho) e um boleto pago com atraso empurra o `endDate` para depois do próximo vencimento | 3 | needs-validation [a confirmar no sandbox, PLAN-016] | **NOVA** | PLAN-016 (roteiro de cancelamento); C3: o duplo modela a cobrança seguinte já criada; decisão: `endDate` a partir do `nextDueDate` lido no Asaas |
| L-04 | A renovação mensal não existe em nenhum teste: a simulação nunca cria a cobrança do segundo mês (`store.py:378`), não vence sozinha, não tem chargeback nem análise de risco, e o estorno é `DONE` na hora (`store.py:330`) | 3 | lacuna de inventário | **NOVA** (o §2.2 do plano não tem a linha "renovação") | C3 (duplo com a sequência de renovação); C6/C7 (D-D: a cobrança futura `PENDING` não pode virar "não pagou"); PLAN-016 |
| L-05 | Enquanto o acesso está `reembolso_em_analise`, todo evento é descartado com o id gasto (`TRAVADOS :37`, `:201`; `billing.py:239`); a recusa devolve o `status_anterior` (`:769`) mesmo que nesse meio tempo a cobrança tenha vencido, sofrido chargeback ou sido estornada no painel; e o webhook não usa a reserva por conta, então `reembolsar` pode gravar um `status_anterior` velho (`:513-527` × `mudar_status :198-216`) | 2, 3 | hipótese de fonte [a provar localmente] | **NOVA** (a QA-113 cobre só a marca dos irmãos; o C7 do plano "nunca mexe em TRAVADOS") | C6 (evento em `TRAVADOS` fica guardado, não descartado) e C7 (rodar a D-D logo depois de `concluir_recusa`) |
| L-06 | Chargeback só suspende (`:54`); não vira registro de reembolso, então não conta na reincidência por CPF/CNPJ (SEC-021): suspenso → cancelar (`:366-371`) → assinar de novo (`:229`); e um pagamento posterior de qualquer cobrança reativa quem está em disputa (`:851-852`) | 2, 3 | needs-validation [nomes e sequência dos eventos de disputa a confirmar no sandbox] | **NOVA** (a ordem é conhecida; o vínculo com a reincidência não) | decisão do dono + PLAN-016; D-D (C6) define o que reativa uma assinatura em disputa |
| L-07 | `invoiceUrl` e `bankSlipUrl` vindos do Asaas (`assinaturas.py:139`, `:147`) viram `href` no Portal sem conferir esquema nem host (`src/pages/conta/plano.astro:385`, `:407`) | 3 → 1 | hipótese de fonte; exige resposta adulterada (endereço errado, proxy) | **NOVA** | C4 (só `https` e hosts do Asaas na resposta; o resto vira `null`) [hosts das faturas a confirmar no sandbox] |
| L-08 | Com a Q-02 (b), o id da assinatura vem do **corpo do webhook** e iria para o caminho da URL (`client.py:93`, `f"/subscriptions/{sid}"`) | 2 → 3 | prospectiva (código ainda não existe) | **NOVA** | C6: só ler no Asaas o `subscription_id` da linha local achada pelo id do evento (nunca o texto do corpo no caminho) e conferir o formato |
| L-09 | `GET /billing/assinatura` não tem limite por conta e faz 1 + N leituras no Asaas por chamada (`:156-157`, `:141-147`): um cliente em laço gasta a cota da conta inteira no Asaas (25.000 a cada 12 h segundo `planejamento.md:216`) | 1 → 3 | hipótese de fonte; cota a confirmar no sandbox | parcial (o §8 do plano trata a consulta nova do C7, não a leitura que já existe) | C7: o limite de 1 leitura por conta a cada 30 s vale para o `resumo` inteiro |
| L-10 | `httpx.Client` com `trust_env` no padrão (`client.py:60`): variáveis `HTTPS_PROXY`/`ALL_PROXY` do servidor desviariam os pedidos com a chave para um proxy | 4 → 3 | nota de endurecimento | **NOVA** | C4 (`trust_env=False` na fábrica, teste) |
| L-11 | Em `assinar`, a leitura das cobranças e o `resumo` (`:283-286`) ficam fora do `try`: falha do Asaas ali, com a assinatura **já criada e gravada**, responde 500 genérico (`erros.py:98-103`) ou um erro do Asaas, e o cliente que pagou com cartão vê "erro" | 3 → 1 | hipótese de fonte [a provar localmente com o duplo] | parcial (o C5 fala de "erro no meio", não deste ponto) | C5 (resposta de sucesso com aviso "confira em Plano e pagamento"; teste) |
| L-12 | Cancelamento imediato (assinatura `suspenso` já paga, `:366-371`) seguido de pedido de reembolso: o estorno lista as cobranças de uma assinatura apagada; a simulação responde 404 (`store.py:383-387`, `:418-420`), o que torna o estorno impossível (falha "certa") | 3 | needs-validation [comportamento do Asaas real a confirmar no sandbox] | **NOVA** | PLAN-016; C3 (o duplo deve seguir o real, não a simulação, quando o real for conhecido) |
| L-13 | Pagamento de cobrança de assinatura já `cancelado` (boleto impresso antes) é descartado (`TRAVADOS`): o dinheiro entra e nada registra | 2, 3 | needs-validation [se o `DELETE` apaga as cobranças pendentes no Asaas real] | **NOVA** | PLAN-016; C6 (evento ignorado de propósito fica registrado como `ignorado`, para a equipe ver) |
| L-14 | `SUSPENDE` sem carência (`:54`) diverge do `planejamento.md:244` ("com carência") | — | divergência de especificação | **NOVA** | decisão do dono; D-D (C6) |
| L-15 | `cobrancas_da_assinatura` lê só a primeira página (100) e ignora `hasMore` (`client.py:101-102`) | 3 | nota (só importa com mais de 100 cobranças) | **NOVA** (baixa importância) | C4 ou resíduo |
| L-16 | `/asaas-sim/fatura/…` e `/asaas-sim/boleto/…` não existem (`store.py:225`, `:231`; `router.py` sem essas rotas): o "Ver fatura" da simulação dá 404 | — | só desenvolvimento | **NOVA** (sem efeito de segurança) | C3 ou resíduo |
| K-01 | `INSERT OR REPLACE` (`:276-279`), assinatura órfã depois de tempo esgotado, `externalReference` igual para todas (`:253`), anterior não encerrada | 1, 3 | conhecida | plano §2.1/§8 | C5 |
| K-02 | Id do evento gravado antes do efeito (`billing.py:239`), efeito em vários commits, evento antes da linha local perdido, ordem dos eventos, `PAYMENT_REFUNDED` de uma cobrança encerra tudo, `PARTIALLY_REFUNDED`/`DELETED`/`INACTIVATED` sem regra | 2 | conhecida | QA-046, plano §2.1/§8 | C6 |
| K-03 | Corpo do webhook decide o acesso: quem tem o token libera qualquer assinatura e escolhe o `paymentDate`, que vira `primeira_paga_em` (`:852`, `:204`) e decide o prazo de 7 dias (`:504-507`) e o `endDate` (`:359`) | 2 | conhecida | Q-02, QA-028 | C6 (Q-02 b) |
| K-04 | Sem lista de `ASAAS_BASE_URL`, `http://` aceito, produção do Asaas aceita, `/saude` com a URL, texto cru do erro no Portal, `timeout=20`, resposta sem validação de tipos (`_resumo_cobranca` usa `cob["…"]` direto, `:131-148`: campo faltando = 500) | 3, 4 | conhecida | plano §2.1/§8 | C4 |
| K-05 | `RecursionError` no webhook = 500 (`billing.py:112-115`) | 2 | conhecida | QA-027 | C6 (o plano já prevê rejeitar aninhamento) |
| K-06 | `eventos_webhook` cresce sem limpeza (`rotinas.py:39-62`) | — | conhecida (o plano pedia "a confirmar"): **confirmado que não existe** | plano §4 | C6 |
| K-07 | Número do cartão passa pela API (S3) | 1 → 3 | conhecida | ARES-ARC-001, Q-03 | PLAN-016 |
| K-08 | Upgrade sem cobrar a diferença (`:321-324`) | 1 | conhecida | QA-008, Q-04 | PLAN-016 |
| K-09 | Estornos reais: reconferência cedo demais, cancelar antes de conferir, estorno no painel com pedido aberto, reincidência | 3 | conhecidas | QA-103, QA-111, QA-113, SEC-021 | PLAN-016 |

---

## 4. STRIDE por fluxo de dinheiro

Formato: ameaça · fronteira · ator de menor confiança · controle hoje (arquivo:linha) · lacuna · resultado esperado/observável · onde.
"Resultado observável" é o que um teste ou o dono veria se a lacuna for real; nada aqui foi observado.

### 4.1 Assinar
| STRIDE | Ameaça | Fronteira / ator | Controle hoje | Lacuna | Resultado observável | Onde |
|---|---|---|---|---|---|---|
| T | Preço, plano, cliente do Asaas ou `externalReference` vindos do corpo | (1) cliente autenticado | preço de `PLANOS` (`assinaturas.py:25-29`, `:249`); rota passa só campos nomeados (`billing.py:176-181`); `plano`/`forma` Literal (`billing.py:65-66`) | nenhuma no código lido; sem teste negativo de extras | corpo com `valor: 0.01` cria assinatura de 19,90 | C5 (A5-1, guarda) |
| T/D | Duas abas criam duas assinaturas | (1) cliente | reserva por conta (`:106-123`) | **L-02** (reserva vence com a operação em curso; `finally` apaga a reserva alheia) | com o Asaas lento (> 120 s somados), dois pedidos chegam ao `POST /subscriptions`: duas assinaturas, uma órfã cobrando | C4 + C5 |
| T | Tempo esgotado depois de enviar → assinatura órfã | (3) Asaas lento | escrita ambígua marcada (`client.py:69-74`) | nada local grava antes (K-01) | assinatura ativa no Asaas sem linha local; cliente cobrado sem acesso | C5 |
| T | `INSERT OR REPLACE` substitui linha viva | (1) | cópia para anteriores (`:268-275`); `ja_assinante` (`:229-230`) | K-01 | linha `ativo` trocada por `pendente` | C5 |
| E | Assinatura anterior ainda ativa no Asaas cobra junto | (3) | nenhum | K-01 | duas assinaturas cobrando a mesma pessoa | C5 |
| R/I | Erro depois de criar: cliente vê erro, mas foi cobrado | (3) → (1) | nenhum | **L-11** | 500 `erro_interno` com a assinatura gravada e o cartão confirmado | C5 |
| I | Dados do pagador a mais no Asaas | (3) | só nome, e-mail, CPF/CNPJ e id (`:240`) | nenhuma | — | guarda (RNF-04) |

### 4.2 Pagar (Pix, boleto, cartão)
| STRIDE | Ameaça | Fronteira / ator | Controle hoje | Lacuna | Resultado observável | Onde |
|---|---|---|---|---|---|---|
| S/E | Webhook forjado libera acesso | (2) quem tem o token | token ≥ 32 em tempo constante (`billing.py:231-234`, `config.py:114-115`) | K-03: o corpo decide | `PAYMENT_RECEIVED` forjado → `ativo` sem pagar | C6 (Q-02 b, A6-2) |
| T | `paymentDate` escolhido pelo remetente estica o prazo de reembolso e o `endDate` | (2) quem tem o token | `date.fromisoformat` (`billing.py:131-138`) | K-03 / QA-028 | `primeira_paga_em` no futuro: reembolso aceito fora dos 7 dias | C6 (Q-02 b) |
| I | Cartão em log, banco ou erro | (1) → (3) | 4 últimos (`:278`); 422 sem valores (`erros.py:78-84`); 500 sem texto (`erros.py:98-103`) | não verificado o log do httpx no processo da API (só a URL, por padrão da biblioteca) | número ou CVV no `caplog` ou no banco | C4 (A4-6) |
| I (PCI) | Número passa pela API | (1) → (3) | — | K-07 | — | PLAN-016 (Q-03) |
| T | URL de fatura ou boleto adulterada vira link no Portal | (3) → (1) | nenhum | **L-07** | `bankSlipUrl` `javascript:` executa no clique do Portal (o `href` de `plano.astro:385` não tem `target`) | C4 |
| D | Portal em laço gasta a cota do Asaas | (1) cliente | nenhum limite (`billing.py:183-185`) | **L-09** | 429 do Asaas para todas as contas | C7 |
| T | Pagamento confirmado sem webhook nunca libera | (2)/(3) Asaas não entrega | nenhum | C7 inexistente | cliente pagou e segue `pendente` | C7 (A7-1) |

### 4.3 Trocar forma e upgrade
| STRIDE | Ameaça | Fronteira / ator | Controle hoje | Lacuna | Resultado observável | Onde |
|---|---|---|---|---|---|---|
| E (negócio) | Ouro sem pagar a diferença | (1) cliente | só para cima (`:317-318`) | K-08 | plano `ouro` local antes de qualquer pagamento a mais | PLAN-016 (Q-04) |
| T | Banco e Asaas diferentes em trocas simultâneas | (1) | reserva por conta (`:313`, `:331`) | L-02 | — | C4/C5 |
| I | Texto cru do Asaas no Portal | (3) → (1) | — (`client.py:38`, `assinaturas.py:102-103`) | K-04 | corpo HTML de um proxy aparece na mensagem | C4 (D-F, A4-5) |

### 4.4 Cancelar e reativar
| STRIDE | Ameaça | Fronteira / ator | Controle hoje | Lacuna | Resultado observável | Onde |
|---|---|---|---|---|---|---|
| T | Evento atrasado desfaz o cancelamento | (2) | `TRAVADOS` (`:37`, `:201`) | só para `cancelado`; o cancelamento com `endDate` fica `ativo` com `cancelada_em` e aceita qualquer evento | — | C6 (A6-6) |
| T (dinheiro) | Cliente cancelado é cobrado de novo | (3) | `endDate = fim - 1` (`:359-360`) | **L-03** | cobrança do mês seguinte confirmada depois do cancelamento | PLAN-016 |
| T | `endDate: null` não reativa no Asaas real | (3) | — | needs-validation | Portal diz "reativada" e o Asaas encerra na data | PLAN-016 |
| R | Pagamento de assinatura cancelada some | (2)/(3) | — | **L-13** | dinheiro recebido sem registro nem acesso | PLAN-016 + C6 |

### 4.5 Reembolso total (pedido, decisão, rotina)
| STRIDE | Ameaça | Fronteira / ator | Controle hoje | Lacuna | Resultado observável | Onde |
|---|---|---|---|---|---|---|
| T | Estorno em dobro | (5)/(6) equipe, rotina, outra aba | `reservar_intencao` (`:675-685`); estorna só pagas (`:613-623`); escrita ambígua nunca repetida (`client.py:69-74`) | nenhuma nova; as novas tentativas do C4 só em GET (D-C) | — | guarda (A4-3) |
| E | Reembolso aprovado com estorno impossível | (3) | falha certa volta para "Para decidir" (`:723-731`) | **L-12** | pedido sempre "Asaas recusou" depois de cancelamento imediato | PLAN-016 |
| T | Estado do acesso errado depois de recusa | (2)/(3) | `status_anterior` (`:520-522`, `:769`) | **L-05** | recusa devolve `ativo` a quem venceu ou abriu chargeback durante a análise | C6 + C7 |
| R | Reincidência escapa | (3) | SEC-021/049/050 (`:422-473`) | K-09; **L-06** (chargeback) | segundo reembolso/chargeback do mesmo CPF sem revisão manual | PLAN-016 |
| T | Processos que estornam com endereço do Asaas errado | (4) | nenhum na API da equipe nem nas rotinas | **L-01** | API da equipe sobe com `ASAAS_BASE_URL` qualquer e manda a chave e o estorno para lá | C4 |

### 4.6 Reembolso parcial e estorno no painel
| STRIDE | Ameaça | Fronteira / ator | Controle hoje | Lacuna | Resultado observável | Onde |
|---|---|---|---|---|---|---|
| T | Parcial tratado como nada | (2) | evento assinado sem efeito (`main.py:33`) | K-02 / QA-106 | — | C6 (A6-7) |
| T | Estorno de **uma** cobrança encerra a assinatura | (2) | `:855-857` | K-02 | cortesia de um mês no painel → `reembolsado` + pedido `externo` (conta como reincidência) | C6 (D-D) |
| R | Evento do estorno no painel se perde | (2) | id antes do efeito (`billing.py:239`) | K-02 / QA-046 | reembolso não registrado | C6/C7 |

### 4.7 Chargeback e vencida (renovação)
| STRIDE | Ameaça | Fronteira / ator | Controle hoje | Lacuna | Resultado observável | Onde |
|---|---|---|---|---|---|---|
| E/T | Vencida velha suspende quem pagou a seguinte | (2) | `SUSPENDE` por nome (`:54`) | K-02 (ordem) | `suspenso` com tudo pago | C6 (A6-5) |
| E | Pagamento posterior reativa assinatura em disputa | (2) | — | **L-06** | `ativo` com chargeback aberto | decisão + C6 |
| R | Chargeback fora da reincidência | (3) | — | **L-06** | ciclo assina/contesta sem revisão manual | PLAN-016 |
| T | Cobrança futura `PENDING` tratada como "não pagou" pela D-D | (3) | — (código ainda não existe) | **L-04** | assinante em dia suspenso pela reconciliação | C6/C7 (teste com duas cobranças) |
| — | Corte sem carência | — | `:54` | **L-14** | suspensão no dia seguinte ao vencimento | decisão do dono |

### 4.8 Webhook
| STRIDE | Ameaça | Fronteira / ator | Controle hoje | Lacuna | Resultado observável | Onde |
|---|---|---|---|---|---|---|
| S | Sem token ou token errado | (2) anônimo | `billing.py:231-234` antes de ler o corpo | — | 401 e nada gravado | guarda (A6-4) |
| S | Replay de evento capturado | (2) quem viu um evento | id único (`:239`) | um id novo com o mesmo conteúdo passa (K-03) | — | C6 (Q-02 b) |
| R/T | Falha no meio perde a mudança | (2) | — | K-02 / QA-046 | reenvio responde `duplicado` e nada aplica | C6 (A6-1) |
| T | Evento descartado em `TRAVADOS` ou de assinatura desconhecida | (2) | — | K-02, **L-05**, **L-13** | id gasto sem efeito | C6 |
| T | Id do corpo no caminho da URL do Asaas | (2) → (3) | — (código futuro) | **L-08** | `sid` com `/` ou `?` muda o recurso lido | C6 |
| D | Corpo grande ou aninhado | (2) quem tem o token | 64 KB (`main.py:59`) | K-05 (QA-027) | 500; com 15 falhas seguidas o Asaas pausa a fila [a confirmar no sandbox] | C6 |
| D | Tabela de eventos sem limpeza | — | — | K-06 | crescimento sem teto | C6 |

### 4.9 Consulta de reserva e rotinas
| STRIDE | Ameaça | Fronteira / ator | Controle hoje | Lacuna | Resultado observável | Onde |
|---|---|---|---|---|---|---|
| T | Reconciliação dá acesso por erro de leitura | (6) Asaas fora | — (código futuro) | — | falha nunca muda nada (plano) | C7 (A7-2) |
| D | Laço gasta a cota | (1) | — | **L-09** | 429 do Asaas | C7 (A7-3) |
| E | Rotina com configuração não conferida | (4) | — | **L-01** | rotina estorna contra endereço fora da lista | C4 |
| I | URL dos pedidos no log da rotina | (6) | `rotinas.py:158` liga INFO | só ids de cobrança e assinatura; a chave vai no cabeçalho (`client.py:59`), não na URL | — | C4 (A4-6 cobre o `caplog`) |

### 4.10 API → Asaas (cliente HTTP e configuração)
| STRIDE | Ameaça | Fronteira / ator | Controle hoje | Lacuna | Resultado observável | Onde |
|---|---|---|---|---|---|---|
| S/I (SSRF, chave) | `ASAAS_BASE_URL` para outro host, `http://`, produção do Asaas | (4) erro de configuração | só a simulação é travada (`config.py:98-112`) | K-04, **L-01** | chave enviada a outro host | C4 (A4-1) |
| I | Proxy do ambiente no caminho | (4) | — | **L-10** | pedidos com a chave passam por `HTTPS_PROXY` | C4 |
| T | Redirecionamento leva a chave junto | (3) | padrão do httpx não segue (não verificado na versão instalada; nenhum `follow_redirects=True` em `api/app`) | — | — | C4 (A4-2) |
| T | Resposta fora do formato vira estado errado ou 500 | (3) | `_pagas_a_estornar` (`:613-623`), `_classificar` (`decisao_reembolso.py:246-252`); resto lê `["…"]` direto (`:131-148`, `:243`, `:278`) | K-04 | `KeyError` → 500 genérico; `cpfCnpj` estranho gravado | C4 (A4-4) |
| D | Asaas lento prende a reserva e o processo | (3) | `timeout=20` (`client.py:60`) | K-04, **L-02** | reserva vencida com a operação em curso | C4 (A4-3) |
| I | `/saude` revela o endereço | (1) anônimo | — (`main.py:86`) | K-04 | URL na resposta | C4 (A4-7) |
| D | Só a primeira página de cobranças | (3) | `limit=100` (`client.py:101-102`) | **L-15** | — | C4 ou resíduo |

---

## 5. Mapa OWASP API Security Top 10 (2023)

| Risco | Aplica? | Onde nesta integração | Lacunas |
|---|---|---|---|
| API1 BOLA | Sim, controlado | rotas do cliente pela sessão, nunca id no corpo (`billing.py:8-10`, `:174-224`); `Ator.pode_agir_sobre` em cada serviço (`assinaturas.py:223`, `:312`, `:330`, `:347`, `:379`, `:495`) | nenhuma nova; L-08 é a forma futura (id do corpo do webhook) |
| API2 Autenticação | Sim | token do webhook (`billing.py:231-234`); chave do Asaas no cabeçalho (`client.py:59`) | K-03 (token = único fator); L-10 |
| API3 BOPLA / mass assignment | Sim, controlado | `NovaAssinatura` sem `extra="forbid"`, mas só campos nomeados chegam ao serviço (`billing.py:176-181`) | teste negativo de extras (C5, A5-1) |
| API4 Consumo de recursos | Sim | 64 KB (`main.py:59`); nenhuma cota por conta nas leituras ao Asaas | L-09, K-06, L-02 |
| API5 BFLA | Sim, controlado | `simular-pagamento` só com a simulação (`billing.py:222-223`); decisão de reembolso só equipe (`assinaturas.py:546-547`) | — |
| API6 Fluxos de negócio sensíveis | Sim | assinar, upgrade, reembolso, chargeback | K-08 (QA-008), L-05, L-06, SEC-021 |
| API7 SSRF | Sim (por configuração) | `ASAAS_BASE_URL` livre (`config.py:17`, sem checagem) | K-04, L-01, L-10 |
| API8 Configuração | Sim | `problemas_de_producao` só na API do cliente; `/saude` com URL | L-01, K-04 |
| API9 Inventário | Sim | eventos assinados × tratados (`main.py:27-39` × `assinaturas.py:845-859`); rotas só da simulação (`router.py:107-111`, `:126-129`); o cliente tem `confirmar_no_sandbox` e `cadastrar_webhook` sem uso no fluxo real (`client.py:118-124`) | K-02 (eventos sem regra), L-04 |
| API10 Consumo inseguro de API | **Sim, o maior** | toda resposta do Asaas é usada sem validação de tipo nem de URL (`:131-148`, `:243`, `:262`, `:278`) | K-04, L-07, L-11, L-12 |

---

## 6. Perguntas abertas que só o sandbox responde (PLAN-016)

Nenhuma delas pode ser respondida lendo este repositório. A última coluna diz que parte do código depende da resposta.

| # | Pergunta | Código que depende |
|---|---|---|
| Q-S01 | O Asaas reenvia o **mesmo** id de evento depois de um 500 da Órbita? Em quanto tempo, quantas vezes, e a fila pausa depois de 15 falhas (`planejamento.md:239`)? | QA-046, C6 |
| Q-S02 | Quando nasce a cobrança do mês seguinte numa assinatura mensal (`planejamento.md:223`: 40 dias antes)? Ela aparece em `GET /subscriptions/{id}/payments` logo depois do primeiro pagamento? | L-03, L-04, D-D |
| Q-S03 | O `endDate` apaga ou mantém uma cobrança já gerada com vencimento depois dele? O cartão é cobrado nessa data? | L-03 |
| Q-S04 | `PUT /subscriptions/{id}` com `endDate: null` remove o fim (reativar)? | `assinaturas.py:385` |
| Q-S05 | O que o Asaas manda quando o `endDate` chega (`SUBSCRIPTION_INACTIVATED`? nada?) | C6 (regra do evento) |
| Q-S06 | `DELETE /subscriptions/{id}` apaga as cobranças pendentes? Um boleto já impresso ainda pode ser pago? | L-13 |
| Q-S07 | `GET /subscriptions/{id}/payments` de uma assinatura apagada responde 404 ou a lista? | L-12, `resumo :156` |
| Q-S08 | Filtros `externalReference`, `customer` e `status` em `GET /subscriptions` existem e combinam? | C5 |
| Q-S09 | Escrita idempotente: o Asaas aceita alguma chave de idempotência em `POST /subscriptions` e `/refund`? | C5, estorno |
| Q-S10 | Estorno de cartão: quais status a cobrança atravessa (`REFUND_REQUESTED`, `REFUND_IN_PROGRESS`, `REFUNDED`) e que eventos saem; existe estorno negado depois de aceito? | QA-103, QA-111, `STATUS_ESTORNADOS :57` |
| Q-S11 | Nomes e ordem dos eventos de chargeback (pedido, disputa, ganho, perdido) e se `PAYMENT_RECEIVED` ainda chega para cartão em disputa | L-06, D-D |
| Q-S12 | Cartão: a resposta síncrona da assinatura traz a cobrança `CONFIRMED` com `paymentDate`? (QA-047) | `assinaturas.py:283-285` |
| Q-S13 | Formato exato das respostas (`customers`, `subscriptions`, `payments`, `pixQrCode`, `identificationField`, `refund`, listas, erros) e os códigos de erro do cartão recusado, CPF inválido e afins | C3 (duplo), C4 (D-F) |
| Q-S14 | Hosts de `invoiceUrl`, `bankSlipUrl` e `transactionReceiptUrl` no sandbox e na produção | L-07 |
| Q-S15 | Prefixo das chaves (`$aact_hmlg_` sandbox, `$aact_prod_` produção, `planejamento.md:212`) | C4 |
| Q-S16 | Limite de pedidos (429, `planejamento.md:216`) e se o 429 traz `Retry-After` | C4 (D-C), L-09 |
| Q-S17 | O Asaas segue ou devolve redirecionamentos na API? Algum endpoint responde 3xx? | C4 (A4-2) |
| Q-S18 | `remoteIp`, `postalCode` `00000000` e `phone` nulo são aceitos no cartão? O IP visto atrás do proxy de produção serve ao antifraude? | `assinaturas.py:255-261`, `billing.py:56-58` |
| Q-S19 | O Asaas publica faixas de IP de origem dos webhooks (para um filtro extra além do token)? | C6 (opcional) |
| Q-S20 | O webhook `sendType` sequencial garante ordem por assinatura ou só por conta? | D-D |
| Q-S21 | CNPJ alfanumérico é aceito (QA-009)? | `documentos.normalizar_documento` (não verificado nesta tarefa) |

## 7. O que o dono precisa fazer antes do PLAN-016 (sem mostrar chave a ninguém)

1. Criar a conta no **sandbox** do Asaas (não a de produção) e gerar a chave de API do sandbox **sozinho**, colando-a só no `api/.env`
   (`ASAAS_API_KEY`). Claude nunca lê, digita nem recebe a chave; o `.env` não vai para o git.
2. Gerar um `ASAAS_WEBHOOK_TOKEN` próprio com 32 caracteres ou mais (`config.py:114-115`) e colá-lo no `api/.env` e, depois, no cadastro do
   webhook no painel do sandbox.
3. Decidir a Q-07 do plano: túnel (ferramenta nova, só com o seu OK) e/ou só a consulta de reserva do C7. Sem túnel, o webhook do sandbox
   não chega ao `localhost`.
4. Responder as decisões que este documento levantou: carência do vencido (L-14); se chargeback conta na reincidência (L-06); como fica o
   `endDate` (L-03); Q-03 (cartão), Q-04 (upgrade), Q-05 (reembolso depois de cancelar).
5. No sandbox, a confirmação de Pix e boleto **não** passa pela rota `simular-pagamento` (ela responde 404 sem a simulação,
   `billing.py:222-223`): é pelo painel do sandbox. Combinar no roteiro do PLAN-016 quem clica.
6. Separar um e-mail e um CPF de teste fictícios (o sandbox aceita documento de teste [a confirmar]); nada de dado real de cliente.
7. Garantir que a máquina onde o PLAN-016 roda não tem `HTTPS_PROXY`/`ALL_PROXY` apontando para fora (L-10), até o C4 desligar o
   `trust_env`.

---

## 8. O que este documento NÃO prova

| Não prova | Por quê |
|---|---|
| Que qualquer coisa funciona contra o Asaas real | Nenhuma chamada de rede foi feita; tudo é leitura de código. |
| Que as lacunas L-01 a L-16 acontecem | Nenhuma foi reproduzida; são hipóteses de fonte ou needs-validation, **sem gravidade**. As marcadas [a provar localmente] dependem do duplo do C3. |
| O formato real das respostas do Asaas | A simulação e o futuro duplo seguem o **formato documentado** (`planejamento.md:206-251`), que pode divergir do real. |
| O comportamento do httpx instalado (redirecionamento, `trust_env`, log em INFO) | Afirmado pelo padrão conhecido da biblioteca, não lido no código da versão instalada. |
| O nível de log do processo da API (uvicorn) | Não verificado; só a rotina liga INFO (`rotinas.py:158`). |
| O comportamento do site além de `src/pages/conta/plano.astro:370-414` | O resto do front não foi lido nesta tarefa. |
| Que a simulação é fiel | Ela não renova, não vence sozinha, não tem disputa, estorna na hora e entrega o webhook dentro da chamada (`store.py:115-118`, `:330`, `:378`). |
| Que o C1 (SEC-051) está correto | Fora do escopo deste documento. |
| "Pronto para produção" | Proibido pelo plano (§12, item 9). |

## 9. Não verificado nesta tarefa

- `servicos/decisao_reembolso.py:1-169` (`decidir`, `_iniciar`, idempotência da equipe) e os valores de `CONFERIR_APOS_SEGUNDOS` e
  `LOTE_DA_ROTINA`.
- Corpo de `servicos/clientes_equipe.py:298-370` e `servicos/reembolsos_equipe.py:361-423` (só as linhas mostradas pela busca).
- `documentos.normalizar_documento`, `servicos/registro.py`, `servicos/demo.py` e `servicos/base.py` (usados, não lidos).
- Os testes da API (`api/tests/`), inclusive os citados no plano (`test_billing.py:177`, `test_asaas_cliente_ambiguo.py:12`,
  `test_asaas_sim.py:170`).
- `docs/ciberseguranca.md` §4.1 e §4.2, `docs/rodada-de-testes.md` itens 29 e 37 e `docs/backend-e-seguranca.md` (S2), citados só pelo plano.
- A versão do Python e o quanto `date.fromisoformat` aceita formatos não canônicos (a QA-028 registra que aceita).

## 10. Prioridade indicativa (não é gravidade)

1. **C4:** L-01 (processos que estornam sem a trava), K-04, L-10, L-07, L-02 (tempo total).
2. **C5:** K-01, L-02 (`finally`), L-11.
3. **C6/C7:** K-02, K-03 (Q-02 b), L-05, L-08, L-04 (cobrança futura na D-D), L-09, K-06, K-05.
4. **PLAN-016:** L-03, L-06, L-12, L-13 e as perguntas Q-S01 a Q-S21; resíduos K-07, K-08, K-09.
5. **Decisão do dono:** L-14, L-06.
