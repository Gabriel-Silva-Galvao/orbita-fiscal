// Cliente da API da equipe, funções das telas 6 e 7 em modo real (PLAN-012, C4). Rodar: npm run test:site
// `fetch` injetado: nenhuma rede. Prova: credentials 'include', corpo e caminho certos, nenhuma repetição automática,
// "Não enviado" (antes de sair) × "Não confirmado" (rejeitado depois de sair, 202, 504), leitura com o texto de rede.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  MSG_NAO_CONFIRMADO,
  MSG_NAO_ENVIADO,
  MSG_SEM_REDE,
  buscarCliente,
  documentoCliente,
  encerrarSessoes,
  fichaCliente,
  idClienteValido,
  reautenticar,
} from '../../src/scripts/equipe-api.ts';

const BASE = 'http://127.0.0.1:8001';
const ID = '3f2b8c1e-5a7d-4e90-9b3c-1d2e3f4a5b6c';
const CONF = { senha: 'segredo', codigo: '123456' };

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

test('idClienteValido: só uuid4 (normaliza caixa e espaços); o resto é nulo', () => {
  assert.equal(idClienteValido(` ${ID.toUpperCase()} `), ID);
  for (const x of ['', 'cli_4d81a2', '../x', ID + '/x', '3f2b8c1e-5a7d-1e90-9b3c-1d2e3f4a5b6c', null, 7, undefined]) assert.equal(idClienteValido(x), null, String(x));
});

test('buscarCliente: POST /equipe/v1/clientes/busca com o termo no CORPO, credentials include, nunca na URL', async () => {
  const f = falso([json({ cliente: { id: ID, nome: 'Ana' } })]);
  const r = await buscarCliente(BASE, 'ana@exemplo.com.br', f.buscar, ONLINE);
  assert.equal(r.ok, true);
  assert.equal(f.chamadas.length, 1);
  const c = f.chamadas[0];
  assert.equal(c.url, `${BASE}/equipe/v1/clientes/busca`);
  assert.equal(c.init.method, 'POST');
  assert.equal(c.init.credentials, 'include');
  assert.deepEqual(JSON.parse(String(c.init.body)), { termo: 'ana@exemplo.com.br' });
  assert.ok(!c.url.includes('ana'), 'o e-mail foi para a URL');
  assert.equal((c.init.headers as Record<string, string>)['content-type'], 'application/json');
});

test('buscarCliente: "nada achado" é sucesso com cliente nulo (igual para qualquer termo)', async () => {
  const f = falso([json({ cliente: null })]);
  const r = await buscarCliente(BASE, 'ninguem', f.buscar, ONLINE);
  assert.ok(r.ok && r.dados.cliente === null);
});

test('fichaCliente: GET /clientes/{id}, credentials include, id inválido nem sai', async () => {
  const f = falso([json({ conta: { id: ID } })]);
  const r = await fichaCliente(BASE, ID, f.buscar, ONLINE);
  assert.equal(r.ok, true);
  assert.equal(f.chamadas[0].url, `${BASE}/equipe/v1/clientes/${ID}`);
  assert.equal(f.chamadas[0].init.method, 'GET');
  assert.equal(f.chamadas[0].init.credentials, 'include');
  const g = falso([json({})]);
  for (const ruim of ['cli_4d81a2', '../../x', `${ID}?a=1`, '']) {
    const x = await fichaCliente(BASE, ruim, g.buscar, ONLINE);
    assert.ok(!x.ok && x.erro.codigo === 'id_invalido', ruim);
  }
  assert.equal(g.chamadas.length, 0, 'id inválido saiu para a rede');
});

test('documentoCliente e encerrarSessoes: POST com o motivo e a confirmação no corpo, no caminho do id', async () => {
  const d = falso([json({ tipo: 'CPF', documento: '123.456.789-00', validoAte: '2026-12-06T12:01:00Z' })]);
  const rd = await documentoCliente(BASE, ID, 'Pedido do cliente', CONF, d.buscar, ONLINE);
  assert.ok(rd.ok && rd.dados.documento === '123.456.789-00');
  assert.equal(d.chamadas[0].url, `${BASE}/equipe/v1/clientes/${ID}/documento`);
  assert.equal(d.chamadas[0].init.method, 'POST');
  assert.equal(d.chamadas[0].init.credentials, 'include');
  assert.deepEqual(JSON.parse(String(d.chamadas[0].init.body)), { motivo: 'Pedido do cliente', confirmacao: CONF });
  const e = falso([json({ encerradas: 2 })]);
  const re = await encerrarSessoes(BASE, ID, 'Conta em risco', CONF, e.buscar, ONLINE);
  assert.ok(re.ok && re.dados.encerradas === 2);
  assert.equal(e.chamadas[0].url, `${BASE}/equipe/v1/clientes/${ID}/sessoes/encerrar`);
  assert.deepEqual(JSON.parse(String(e.chamadas[0].init.body)), { motivo: 'Conta em risco', confirmacao: CONF });
});

test('reautenticar: POST /sessao/reautenticar com senha e código; dados ruins nem saem', async () => {
  const f = falso([json({ reauth_ate: 1780000000 })]);
  const r = await reautenticar(BASE, { senha: 'segredo', codigo: '123456' }, f.buscar, ONLINE);
  assert.ok(r.ok && r.dados.reauth_ate === 1780000000);
  assert.equal(f.chamadas[0].url, `${BASE}/equipe/v1/sessao/reautenticar`);
  assert.equal(f.chamadas[0].init.credentials, 'include');
  assert.deepEqual(JSON.parse(String(f.chamadas[0].init.body)), { senha: 'segredo', codigo: '123456' });
  const g = falso([json({})]);
  for (const ruim of [{ senha: '', codigo: '123456' }, { senha: 'x', codigo: '12345' }, { senha: 'x', codigo: '12345a' }, { senha: 'x'.repeat(129), codigo: '123456' }]) {
    const x = await reautenticar(BASE, ruim, g.buscar, ONLINE);
    assert.ok(!x.ok && x.erro.codigo === 'dados_invalidos');
  }
  assert.equal(g.chamadas.length, 0);
});

test('sem rede ANTES de enviar: escrita vira "Não enviado" e nada sai; leitura mantém o texto de rede', async () => {
  const f = falso([json({})]);
  for (const chamar of [
    () => buscarCliente(BASE, 'a@b.co', f.buscar, OFFLINE),
    () => documentoCliente(BASE, ID, 'motivo', CONF, f.buscar, OFFLINE),
    () => encerrarSessoes(BASE, ID, 'motivo', CONF, f.buscar, OFFLINE),
    () => reautenticar(BASE, { senha: 'x', codigo: '123456' }, f.buscar, OFFLINE),
  ]) {
    const r = await chamar();
    assert.ok(!r.ok);
    assert.equal(r.erro.codigo, 'nao_enviado');
    assert.equal(r.erro.mensagem, MSG_NAO_ENVIADO);
  }
  const l = await fichaCliente(BASE, ID, f.buscar, OFFLINE);
  assert.ok(!l.ok && l.erro.codigo === 'rede' && l.erro.mensagem === MSG_SEM_REDE);
  assert.equal(f.chamadas.length, 0, 'saiu pedido sem rede');
});

test('escrita rejeitada depois de sair: "Não confirmado", UMA chamada só (sem repetir sozinho)', async () => {
  for (const chamar of [
    (b: typeof fetch) => buscarCliente(BASE, 'a@b.co', b, ONLINE),
    (b: typeof fetch) => documentoCliente(BASE, ID, 'motivo', CONF, b, ONLINE),
    (b: typeof fetch) => encerrarSessoes(BASE, ID, 'motivo', CONF, b, ONLINE),
    (b: typeof fetch) => reautenticar(BASE, { senha: 'x', codigo: '123456' }, b, ONLINE),
  ]) {
    const f = falso([new TypeError('Failed to fetch')]);
    const r = await chamar(f.buscar);
    assert.ok(!r.ok);
    assert.equal(r.erro.codigo, 'nao_confirmado');
    assert.equal(r.erro.mensagem, MSG_NAO_CONFIRMADO);
    assert.equal(f.chamadas.length, 1, 'repetiu sozinho');
  }
  assert.equal(MSG_NAO_CONFIRMADO, 'Não confirmado: pode ter sido feito. Confira a situação antes de repetir.');
});

test('202 e 504 em escrita: "Não confirmado"; a leitura rejeitada mantém o texto de rede', async () => {
  for (const status of [202, 504]) {
    const f = falso([json({ codigo: 'nao_confirmado' }, status)]);
    const r = await encerrarSessoes(BASE, ID, 'motivo', CONF, f.buscar, ONLINE);
    assert.ok(!r.ok && r.erro.codigo === 'nao_confirmado' && r.erro.status === status, String(status));
    assert.equal(f.chamadas.length, 1);
  }
  const g = falso([new TypeError('Failed to fetch')]);
  const l = await fichaCliente(BASE, ID, g.buscar, ONLINE);
  assert.ok(!l.ok && l.erro.codigo === 'rede' && l.erro.mensagem === MSG_SEM_REDE);
  assert.equal(g.chamadas.length, 1, 'a leitura também não repete');
});

test('erros da API: a mensagem da API prevalece; 429 é genérico; 401 e 403 chegam com o status', async () => {
  const e = (status: number, codigo: string, mensagem: string) => falso([json({ detail: { codigo, mensagem } }, status)]);
  const a = e(403, 'reautenticar', 'Confirme sua senha de novo.');
  const ra = await documentoCliente(BASE, ID, 'motivo', CONF, a.buscar, ONLINE);
  assert.ok(!ra.ok && ra.erro.status === 403 && ra.erro.codigo === 'reautenticar' && ra.erro.mensagem === 'Confirme sua senha de novo.');
  const b = falso([json({ detail: { codigo: 'x', mensagem: 'tempo 59 s' } }, 429)]);
  const rb = await buscarCliente(BASE, 'a@b.co', b.buscar, ONLINE);
  assert.ok(!rb.ok && rb.erro.muitasTentativas && !/59/.test(rb.erro.mensagem));
  const c = e(401, 'sem_sessao', 'Entre de novo.');
  const rc = await fichaCliente(BASE, ID, c.buscar, ONLINE);
  assert.ok(!rc.ok && rc.erro.status === 401);
  const d = e(404, 'cliente_inexistente', 'Não encontramos este cliente.');
  const rd = await fichaCliente(BASE, ID, d.buscar, ONLINE);
  assert.ok(!rd.ok && rd.erro.status === 404 && rd.erro.mensagem === 'Não encontramos este cliente.');
});

test('200 sem corpo legível numa escrita: "Não confirmado" (pode ter sido feito); numa leitura: erro genérico', async () => {
  const f = falso([new Response('<html>', { status: 200 })]);
  const r = await encerrarSessoes(BASE, ID, 'motivo', CONF, f.buscar, ONLINE);
  assert.ok(!r.ok && r.erro.codigo === 'nao_confirmado');
  const g = falso([new Response('<html>', { status: 200 })]);
  const l = await fichaCliente(BASE, ID, g.buscar, ONLINE);
  assert.ok(!l.ok && l.erro.codigo !== 'nao_confirmado');
});

test('C4-6: toda chamada real leva redirect "error" (um 307/308 nunca reenvia o corpo para outra origem)', async () => {
  const f = falso([json({ cliente: null }), json({}), json({ encerradas: 0 })]);
  await buscarCliente(BASE, 'a@b.co', f.buscar, ONLINE);
  await fichaCliente(BASE, ID, f.buscar, ONLINE);
  await encerrarSessoes(BASE, ID, 'motivo', CONF, f.buscar, ONLINE);
  assert.equal(f.chamadas.length, 3);
  for (const c of f.chamadas) assert.equal(c.init.redirect, 'error', c.url);
});
