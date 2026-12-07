// Cliente da API da equipe, tela 7 (Reembolsos) em modo real (PLAN-012, C7). Rodar: npm run test:site
// `fetch` injetado: nenhuma rede. Prova: credentials 'include', caminho e consulta só de lista fechada, `Idempotency-Key` igual nos
// reenvios de um diálogo e diferente entre diálogos, nenhuma repetição automática de POST, "Não enviado" × "Não confirmado".
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  MSG_NAO_CONFIRMADO,
  MSG_NAO_ENVIADO,
  MSG_SEM_REDE,
  chaveDeDecisaoValida,
  consultaDaFila,
  decidirReembolso,
  detalheReembolso,
  filaReembolsos,
  idPedidoValido,
  novaChaveDeDecisao,
} from '../../src/scripts/equipe-api.ts';

const BASE = 'http://127.0.0.1:8001';
const CHAVE = '3f2b8c1e-5a7d-4e90-9b3c-1d2e3f4a5b6c';

interface Chamada {
  url: string;
  init: RequestInit;
}

function falso(respostas: Array<Response | Error>): { buscar: typeof fetch; chamadas: Chamada[] } {
  const chamadas: Chamada[] = [];
  const buscar = (async (url: string | URL | Request, init?: RequestInit) => {
    chamadas.push({ url: String(url), init: init ?? {} });
    const r = respostas[Math.min(chamadas.length - 1, respostas.length - 1)];
    if (r instanceof Error) throw r;
    return r.clone();
  }) as typeof fetch;
  return { buscar, chamadas };
}

const json = (corpo: unknown, status = 200) => new Response(JSON.stringify(corpo), { status, headers: { 'content-type': 'application/json' } });
const ONLINE = () => false;
const OFFLINE = () => true;
const CORPO_APROVAR = { acao: 'aprovar' as const, motivo: 'Dentro do prazo' };
const CORPO_RECUSAR = { acao: 'recusar' as const, motivo: 'Pagamento não achado', motivoRecusa: 'pagamento_nao_identificado' as const };
const cab = (c: Chamada) => c.init.headers as Record<string, string>;

test('idPedidoValido: só 1 a 12 dígitos (número ou texto); o resto é nulo', () => {
  assert.equal(idPedidoValido(42), '42');
  assert.equal(idPedidoValido(' 17 '), '17');
  for (const x of ['', '0', '-1', '1.5', '../x', '12a', '1234567890123', null, undefined, {}, 1.5, Number.NaN]) assert.equal(idPedidoValido(x), null, String(x));
});

test('consultaDaFila: só lista fechada, limite de 1 a 50 e cursor no formato da API', () => {
  assert.equal(consultaDaFila({ aba: 'para_decidir' }), '?aba=para_decidir');
  assert.equal(consultaDaFila({ aba: 'decididos', revisao: true, vencido: true, limite: 25 }), '?aba=decididos&revisao=1&vencido=1&limite=25');
  assert.equal(consultaDaFila({ aba: 'em_analise', revisao: false, vencido: false }), '?aba=em_analise');
  assert.equal(consultaDaFila({ aba: 'para_decidir', cursor: 'abc_-.def_-' }), '?aba=para_decidir&cursor=abc_-.def_-');
  for (const ruim of [
    { aba: 'todas' }, { aba: 'para_decidir', limite: 0 }, { aba: 'para_decidir', limite: 51 }, { aba: 'para_decidir', limite: 1.5 },
    { aba: 'para_decidir', cursor: 'sem-ponto' }, { aba: 'para_decidir', cursor: 'a b.c' }, { aba: 'para_decidir', cursor: 'a.b&aba=x' }, { aba: 'para_decidir', cursor: `${'a'.repeat(300)}.b` },
  ]) assert.equal(consultaDaFila(ruim as never), null, JSON.stringify(ruim).slice(0, 80));
});

test('filaReembolsos: GET /equipe/v1/reembolsos?aba=…, credentials include, sem corpo; consulta inválida nem sai', async () => {
  const f = falso([json({ itens: [], contagens: {}, proximoCursor: null })]);
  const r = await filaReembolsos(BASE, { aba: 'para_decidir', vencido: true }, f.buscar, ONLINE);
  assert.equal(r.ok, true);
  assert.equal(f.chamadas.length, 1);
  assert.equal(f.chamadas[0].url, `${BASE}/equipe/v1/reembolsos?aba=para_decidir&vencido=1`);
  assert.equal(f.chamadas[0].init.method, 'GET');
  assert.equal(f.chamadas[0].init.credentials, 'include');
  assert.equal(f.chamadas[0].init.redirect, 'error');
  assert.equal(f.chamadas[0].init.body, undefined);
  const g = falso([json({})]);
  const x = await filaReembolsos(BASE, { aba: 'zzz' as never }, g.buscar, ONLINE);
  assert.ok(!x.ok && x.erro.codigo === 'consulta_invalida');
  assert.equal(g.chamadas.length, 0);
});

test('filaReembolsos e detalheReembolso: sem rede é o texto de rede (leitura), sem "Não enviado"; 403 papel chega com o código', async () => {
  const f = falso([json({})]);
  const r = await filaReembolsos(BASE, { aba: 'para_decidir' }, f.buscar, OFFLINE);
  assert.ok(!r.ok && r.erro.codigo === 'rede' && r.erro.mensagem === MSG_SEM_REDE);
  assert.equal(f.chamadas.length, 0);
  const g = falso([json({ detail: { codigo: 'papel', mensagem: 'Seu papel não permite esta ação.' } }, 403)]);
  const d = await detalheReembolso(BASE, 7, g.buscar, ONLINE);
  assert.ok(!d.ok && d.erro.status === 403 && d.erro.codigo === 'papel');
  assert.equal(g.chamadas[0].url, `${BASE}/equipe/v1/reembolsos/7`);
});

test('detalheReembolso: id inválido nem sai para a rede', async () => {
  const g = falso([json({})]);
  for (const ruim of ['abc', '../../x', '7?a=1', '', '0', null]) {
    const x = await detalheReembolso(BASE, ruim, g.buscar, ONLINE);
    assert.ok(!x.ok && x.erro.codigo === 'id_invalido', String(ruim));
  }
  assert.equal(g.chamadas.length, 0);
});

test('novaChaveDeDecisao: UUID v4 por crypto.randomUUID; duas chamadas dão chaves diferentes; um valor que não é v4 é recusado', () => {
  const a = novaChaveDeDecisao();
  const b = novaChaveDeDecisao();
  assert.ok(chaveDeDecisaoValida(a) && chaveDeDecisaoValida(b));
  assert.notEqual(a, b);
  assert.throws(() => novaChaveDeDecisao(() => 'abc'));
  assert.throws(() => novaChaveDeDecisao(() => CHAVE.toUpperCase()));
  assert.equal(chaveDeDecisaoValida('3f2b8c1e-5a7d-1e90-9b3c-1d2e3f4a5b6c'), false);
});

test('decidirReembolso: POST /reembolsos/{id}/decisao com Idempotency-Key, corpo mínimo da aprovação e credentials include', async () => {
  const f = falso([json({ pedido: { id: 7, situacao: 'aprovado' } })]);
  const r = await decidirReembolso(BASE, 7, CORPO_APROVAR, CHAVE, f.buscar, ONLINE);
  assert.ok(r.ok && r.dados.pedido?.situacao === 'aprovado');
  const c = f.chamadas[0];
  assert.equal(c.url, `${BASE}/equipe/v1/reembolsos/7/decisao`);
  assert.equal(c.init.method, 'POST');
  assert.equal(c.init.credentials, 'include');
  assert.equal(cab(c)['idempotency-key'], CHAVE);
  assert.equal(cab(c)['content-type'], 'application/json');
  assert.deepEqual(JSON.parse(String(c.init.body)), { acao: 'aprovar', motivo: 'Dentro do prazo' });
});

test('decidirReembolso: a recusa leva motivoRecusa da lista; aprovar com motivoRecusa, recusar sem ou com motivo fora da lista nem saem', async () => {
  const f = falso([json({ pedido: { id: 7, situacao: 'recusado' } })]);
  await decidirReembolso(BASE, 7, CORPO_RECUSAR, CHAVE, f.buscar, ONLINE);
  assert.deepEqual(JSON.parse(String(f.chamadas[0].init.body)), { acao: 'recusar', motivo: 'Pagamento não achado', motivoRecusa: 'pagamento_nao_identificado' });
  const g = falso([json({})]);
  for (const ruim of [
    { acao: 'aprovar', motivo: 'x y z', motivoRecusa: 'pedido_repetido' }, { acao: 'recusar', motivo: 'x y z' }, { acao: 'recusar', motivo: 'x y z', motivoRecusa: 'uso' },
    { acao: 'apagar', motivo: 'x y z' }, { acao: 'aprovar', motivo: 12 },
  ]) {
    const x = await decidirReembolso(BASE, 7, ruim as never, CHAVE, g.buscar, ONLINE);
    assert.ok(!x.ok && x.erro.codigo === 'decisao_invalida', JSON.stringify(ruim));
  }
  assert.equal(g.chamadas.length, 0);
});

test('decidirReembolso: sem chave UUID v4 ou com id ruim, nada sai', async () => {
  const g = falso([json({})]);
  for (const chave of [undefined, '', 'abc', CHAVE.toUpperCase(), `${CHAVE} `]) {
    const x = await decidirReembolso(BASE, 7, CORPO_APROVAR, chave, g.buscar, ONLINE);
    assert.ok(!x.ok && x.erro.codigo === 'chave_invalida', String(chave));
  }
  const y = await decidirReembolso(BASE, 'x', CORPO_APROVAR, CHAVE, g.buscar, ONLINE);
  assert.ok(!y.ok && y.erro.codigo === 'id_invalido');
  assert.equal(g.chamadas.length, 0);
});

test('decidirReembolso: a MESMA chave em reenvios do mesmo diálogo (cada chamada é uma tentativa só, nada repete sozinho)', async () => {
  const f = falso([new TypeError('rede'), json({ codigo: 'nao_confirmado' }, 202), json({ pedido: { id: 7, situacao: 'aprovado' } })]);
  const a = await decidirReembolso(BASE, 7, CORPO_APROVAR, CHAVE, f.buscar, ONLINE);
  assert.equal(f.chamadas.length, 1, 'repetiu sozinha depois da rede caída');
  assert.ok(!a.ok && a.erro.codigo === 'nao_confirmado');
  const b = await decidirReembolso(BASE, 7, CORPO_APROVAR, CHAVE, f.buscar, ONLINE);
  assert.equal(f.chamadas.length, 2);
  assert.ok(!b.ok && b.erro.codigo === 'nao_confirmado' && b.erro.status === 202);
  const c = await decidirReembolso(BASE, 7, CORPO_APROVAR, CHAVE, f.buscar, ONLINE);
  assert.ok(c.ok);
  assert.deepEqual(f.chamadas.map(cab).map((h) => h['idempotency-key']), [CHAVE, CHAVE, CHAVE]);
  assert.equal(new Set(f.chamadas.map((x) => String(x.init.body))).size, 1, 'o corpo mudou entre os reenvios');
});

test('decidirReembolso: chaves de diálogos diferentes são diferentes no cabeçalho', async () => {
  const f = falso([json({ pedido: { id: 7, situacao: 'aprovado' } })]);
  await decidirReembolso(BASE, 7, CORPO_APROVAR, novaChaveDeDecisao(), f.buscar, ONLINE);
  await decidirReembolso(BASE, 7, CORPO_APROVAR, novaChaveDeDecisao(), f.buscar, ONLINE);
  const [a, b] = f.chamadas.map((c) => cab(c)['idempotency-key']);
  assert.notEqual(a, b);
});

test('decidirReembolso: sem rede ANTES de enviar = "Não enviado" (nada sai); rede rejeitada, 202 e 504 = "Não confirmado"', async () => {
  const f = falso([json({})]);
  const off = await decidirReembolso(BASE, 7, CORPO_APROVAR, CHAVE, f.buscar, OFFLINE);
  assert.ok(!off.ok && off.erro.codigo === 'nao_enviado' && off.erro.mensagem === MSG_NAO_ENVIADO);
  assert.equal(f.chamadas.length, 0, 'saiu pedido sem rede');
  for (const resp of [new TypeError('falhou'), json({ codigo: 'nao_confirmado' }, 202), new Response('', { status: 504 })]) {
    const g = falso([resp]);
    const r = await decidirReembolso(BASE, 7, CORPO_APROVAR, CHAVE, g.buscar, ONLINE);
    assert.ok(!r.ok && r.erro.codigo === 'nao_confirmado' && r.erro.mensagem === MSG_NAO_CONFIRMADO);
    assert.equal(g.chamadas.length, 1, 'repetiu sozinha');
  }
});

test('decidirReembolso: 403 reautenticar, 409 ja_decidido/em_andamento e 502 asaas_recusou chegam com o código e a mensagem da API', async () => {
  const casos: [number, string][] = [[403, 'reautenticar'], [409, 'ja_decidido'], [409, 'em_andamento'], [502, 'asaas_recusou'], [422, 'motivo_indisponivel']];
  for (const [status, codigo] of casos) {
    const g = falso([json({ detail: { codigo, mensagem: `msg ${codigo}` } }, status)]);
    const r = await decidirReembolso(BASE, 7, CORPO_APROVAR, CHAVE, g.buscar, ONLINE);
    assert.ok(!r.ok && r.erro.status === status && r.erro.codigo === codigo && r.erro.mensagem === `msg ${codigo}`, codigo);
    assert.equal(g.chamadas.length, 1);
  }
});

test('decidirReembolso: 429 é genérico e sem tempo', async () => {
  const g = falso([json({ detail: { codigo: 'x', mensagem: 'Espere 30 segundos' } }, 429)]);
  const r = await decidirReembolso(BASE, 7, CORPO_APROVAR, CHAVE, g.buscar, ONLINE);
  assert.ok(!r.ok && r.erro.muitasTentativas && !/\d/.test(r.erro.mensagem));
});
