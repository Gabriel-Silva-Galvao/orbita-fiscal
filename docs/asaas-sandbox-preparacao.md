# Asaas no sandbox: o que você faz antes do PLAN-016 e o que o PLAN-016 vai provar

Fechamento do PLAN-015 (C8, 11/12/2026, ARES-2026-006). Este documento é a lista do dono e o roteiro do PLAN-016. Ele não pede senha,
chave nem token em lugar nenhum: **a chave do Asaas só entra no `api/.env`, digitada por você, nunca no chat, nunca no git.**

Documentos ligados: `docs/asaas-verificacao.md` (inventário, STRIDE, lacunas L-01 a L-16 e perguntas Q-S01 a Q-S21),
`docs/planos-finais.md` (ordem dos planos) e `audit/plans/PLAN-015.md`.

## 1. Onde estamos (leia primeiro)

**Feito e testado no PLAN-015 (só com a simulação local e com o Asaas falso de testes; nenhuma chamada à internet):**
- Duplo de testes do Asaas e bateria de contrato que roda a mesma sequência na simulação e no duplo (C3).
- Cliente do Asaas blindado: só aceita a simulação local ou `https://api-sandbox.asaas.com/v3`; o Asaas de produção é recusado até o PLAN-021;
  TLS conferido, sem redirecionamento, sem proxy do ambiente, tempos curtos, repete só leituras; frases de erro fixas (C4).
- Assinar sem assinatura órfã (item 37): intenção gravada antes, `externalReference`, assinatura anterior cancelada primeiro (C5, migração 15).
- Webhook à prova de falha (QA-046): situação por aviso, reaplicação, aviso antes da assinatura fica pendente, o acesso vem da leitura no
  Asaas e não do corpo do aviso (C6, migração 16).
- Consulta de reserva (a API confere no Asaas quando o webhook não chega) e a rotina `reconciliar_assinaturas` (C7).

**NÃO está provado contra o Asaas real.** Tudo acima foi provado contra a simulação e contra um duplo que segue o formato
**documentado** da API v3. Nada garante que o Asaas de verdade responda assim. O marcador de testes `sandbox` existe e fica
**desligado** (pulado) até o PLAN-016. Nenhum estorno, chargeback, renovação ou webhook de verdade foi visto. O PLAN-015 também **não**
torna nada "pronto para produção".

## 2. O que você precisa fazer antes do PLAN-016

1. **Criar a conta no sandbox do Asaas** (`sandbox.asaas.com`, não a de produção). Confira no cadastro se o sandbox pede CNPJ.
2. **Gerar a chave do sandbox sozinho** e colá-la só no `api/.env` como `ASAAS_API_KEY=...`. Não me mostre a chave, não a cole no
   chat, não a coloque em nenhum arquivo que vá para o git. Eu não leio o `api/.env`.
3. **Escrever no `api/.env` o endereço do sandbox, explícito:** `ASAAS_BASE_URL=https://api-sandbox.asaas.com/v3` e `ASAAS_SIM_ENABLED=false`.
   Sem a simulação, o endereço agora é obrigatório (o padrão é o da simulação) e qualquer outro endereço faz a API recusar subir.
4. **Criar o `ASAAS_WEBHOOK_TOKEN`** com **32 caracteres ou mais**, inventado por você, no `api/.env`. Depois ele vai também no cadastro do
   webhook no painel do sandbox (cabeçalho `asaas-access-token`). A API recusa subir com token curto ou de exemplo.
5. **Decidir o webhook (Q-07):** (a) túnel (Cloudflare Tunnel ou ngrok, instalado por você; **é dependência nova, só com o seu OK**) para o
   Asaas alcançar a sua máquina; (b) só a consulta de reserva (já construída, funciona sem túnel); (c) as duas. Recomendação: **(c)**. Sem
   túnel, o PLAN-016 prova a consulta de reserva, mas não o webhook de verdade.
6. **Separar dados de teste fictícios:** um e-mail e um CPF de teste (o sandbox aceita documento de teste, a confirmar). Nada de dado real de
   cliente.
7. **Garantir que a máquina não tem `HTTPS_PROXY`/`ALL_PROXY` apontando para fora.** O cliente já ignora o proxy do ambiente, mas vale conferir.
8. **No sandbox, quem confirma Pix e boleto é o painel do sandbox**, não a rota `simular-pagamento` (ela só existe com a simulação). Combinar
   com antecedência quem clica no painel durante os testes.
9. **Responder as decisões da seção 3**, ou dizer "siga a recomendação".

## 3. Decisões que ficam com você

Nada abaixo foi aceito por ninguém; aceitar risco é só do dono, com a frase `aceito risco ARES-XXX-NNN <motivo>`.

| Decisão | Pergunta | Recomendação do plano | Quando muda algo |
|---|---|---|---|
| **Q-03 (S3)** cartão | (a) página de pagamento do Asaas, o número nunca passa pela Órbita; (b) tokenização do Asaas com formulário próprio | **(a)**: a tokenização parece ser chamada do servidor, com a chave, e o número continuaria passando pela nossa API (a confirmar no sandbox) | PLAN-016 |
| **Q-04 (D-06, QA-008)** upgrade | (a) proporcional na hora; (b) o plano novo só vale depois de pagar a diferença; (c) só na próxima cobrança | **(b)**: fecha o "Ouro sem pagar" | PLAN-016 |
| **Q-05** reembolso depois de cancelar | (a) manter (arrependimento em 7 dias, CDC art. 49); (b) recusar depois do cancelamento | **(a)** até o jurídico responder | PLAN-016 (só o texto) |
| **Q-06 (MD-9)** suspender a conta cancela a cobrança no Asaas? | sim ou não | **Não, automaticamente**; cancelar a cobrança é outra ação, com motivo e confirmação | PLAN-016/017 |
| **L-06** chargeback | conta na reincidência por CPF/CNPJ (SEC-021)? E um pagamento posterior reativa quem está em disputa? | hoje: suspende, **não** reativa por outro pagamento e **não** entra na reincidência; a regra mais conservadora vale até você decidir | PLAN-016 |
| **L-14** carência da cobrança vencida | suspender no dia seguinte ao vencimento (hoje) ou dar uma carência (o `planejamento.md` diz "com carência")? | sem recomendação firme: decida o número de dias, ou "sem carência" | PLAN-016 |
| **L-03** fim da assinatura cancelada | o `endDate` sai da data em que o cliente pagou ou do vencimento lido no Asaas? | do vencimento lido no Asaas (a confirmar no sandbox) | PLAN-016 |
| **Q-S19** filtro por IP do webhook | se o Asaas publicar as faixas de IP de origem, filtrar além do token? | sim, se existirem | PLAN-016/021 |

As demais perguntas Q-S01 a Q-S21 não são decisões suas: só o sandbox responde (seção 4).

## 4. Roteiro do PLAN-016 (o que será provado no sandbox)

O PLAN-016 roda a **mesma bateria de contrato** do PLAN-015 com o marcador `sandbox` ligado, só contra o endereço do sandbox, com dados de teste e
sem produção. Cada item abaixo vira um teste ou uma anotação "provado / não provado".

| # | O que provar | Perguntas e fichas |
|---|---|---|
| 1 | **Reenvio depois de 500:** o Asaas reenvia o mesmo id de evento? em quanto tempo? a fila pausa depois de 15 falhas? | Q-S01, ARES-QA-046 |
| 2 | **Filtros de listagem:** `externalReference`, `customer` e `status` em `GET /subscriptions` existem e combinam (a adoção da assinatura do C5 depende disso) | Q-S08 |
| 3 | **Idempotência de escrita:** o Asaas aceita chave de idempotência em `POST /subscriptions` e no estorno? | Q-S09 |
| 4 | **Estorno:** estados e eventos pelos quais a cobrança passa; se uma reconferência cedo demais gera estorno em dobro; se a lista de cobranças vem vazia depois de cancelar; estorno no painel com pedido aberto | Q-S10, ARES-QA-103, QA-111, QA-113 |
| 5 | **Reincidência com estornos reais:** assinar, usar, reembolsar e assinar de novo, com o estorno e o chargeback de verdade | ARES-SEC-021, L-06 |
| 6 | **Nomes e ordem dos eventos de disputa** (pedido, disputa, ganho, perdido) e se `PAYMENT_RECEIVED` ainda chega em cartão em disputa | Q-S11, L-06 |
| 7 | **Prefixo da chave** (`$aact_hmlg_` no sandbox, `$aact_prod_` na produção) | Q-S15 |
| 8 | **Formato das respostas** (clientes, assinaturas, cobranças, Pix, boleto, estorno, listas e erros), códigos de erro (cartão recusado, CPF inválido) para fechar o mapa de frases, hosts de `invoiceUrl` e `bankSlipUrl`, `Retry-After` do 429, se há redirecionamento | Q-S13, Q-S14, Q-S16, Q-S17 |
| 9 | **Renovação e fim:** quando nasce a cobrança do mês seguinte; o que o `endDate` faz com ela; `endDate: null` reativa; o que chega quando o `endDate` chega; `DELETE` e as cobranças pendentes (boleto já impresso) | Q-S02 a Q-S07, L-03, L-12, L-13 |
| 10 | **Cartão:** a resposta síncrona vem confirmada? `remoteIp`, CEP `00000000` e telefone nulo são aceitos? (e a decisão Q-03) | Q-S12, Q-S18, S3 |
| 11 | **Ordem dos webhooks** (por assinatura ou só por conta) e faixas de IP | Q-S20, Q-S19 |
| 12 | **CNPJ alfanumérico** aceito? | Q-S21, ARES-QA-009 |
| 13 | **Webhook de verdade** (só com túnel) e a **consulta de reserva** sem webhook | Q-07 |
| 14 | **QA-103, QA-111, QA-113 e SEC-021** viram "validada" ou "corrigida" com o que o sandbox mostrar; hoje todas apontam o PLAN-016 | fichas citadas |

**Combinados de segurança do PLAN-016:** só o sandbox; só dados fictícios; a chave nunca em log, relatório nem commit; nenhum teste ativo fora do
`manifests/targets.yaml` sem o seu OK; antes de qualquer teste que mexa em dado, o impacto é dito e você aprova.

## 5. Resíduos que seguem abertos (fichas no `docs/seguranca/registro.json`)

Registrados no C8 como `observacao` ou `futura`, nenhum aceito: ARES-QA-123 a ARES-QA-139 (chargeback, carência, limite da consulta de reserva
por processo, aviso pendente sem assinatura, token como único fator do webhook, fatos do Asaas real não provados, frases de erro provisórias,
`invoiceUrl` e `bankSlipUrl` como link, reserva de 120 s, e as outras lacunas L-xx que o C4 a C7 não resolveram). Ver o registro para o plano de cada uma.
