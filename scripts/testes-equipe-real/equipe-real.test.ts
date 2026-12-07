// Telas da equipe no `astro dev` em MODO REAL (PLAN-012, C0, ARES-QA-097). Rodar: npm run test:equipe-real
// Sobe `astro dev` só em 127.0.0.1, numa porta livre (nunca a 4321), COM PUBLIC_EQUIPE_API_URL apontando para uma API FALSA em Node (node:http, 127.0.0.1; PLAN-012 C4) que conta os pedidos: o servidor das páginas nunca chega à API (o navegador é quem fala) e sem --force.
// O servidor é sempre encerrado no `after`, mesmo se um teste falhar.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import net from 'node:net';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ROTAS_EQUIPE } from '../../src/equipe/rotas.mjs';

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const ASTRO = path.resolve(RAIZ, 'node_modules/astro/bin/astro.mjs');
const HOST = '127.0.0.1';

let filho: ChildProcess | null = null;
let base = '';
let saida = '';
let falsa: http.Server | null = null;
let baseFalsa = '';
const pedidosFalsa: { metodo: string; url: string; corpo: string }[] = [];

const ID_FALSO = '3f2b8c1e-5a7d-4e90-9b3c-1d2e3f4a5b6c';

/** API falsa mínima: responde o suficiente para provar que `equipe-api.ts` fala o contrato certo por HTTP de verdade. */
function subirApiFalsa(): Promise<void> {
  return new Promise((resolve, reject) => {
    falsa = http.createServer((req, res) => {
      let corpo = '';
      req.on('data', (d) => (corpo += d));
      req.on('end', () => {
        pedidosFalsa.push({ metodo: req.method ?? '', url: req.url ?? '', corpo });
        const json = (status: number, o: unknown) => {
          res.writeHead(status, { 'content-type': 'application/json', 'cache-control': 'no-store' });
          res.end(JSON.stringify(o));
        };
        if (req.method === 'POST' && req.url === '/equipe/v1/clientes/busca') return json(200, { cliente: JSON.parse(corpo).termo === 'ana@exemplo.com.br' ? { id: ID_FALSO, nome: 'Ana' } : null });
        if (req.method === 'GET' && req.url === `/equipe/v1/clientes/${ID_FALSO}`) return json(200, { conta: { id: ID_FALSO, nome: 'Ana' }, acoes: [] });
        if (req.method === 'POST' && req.url === `/equipe/v1/clientes/${ID_FALSO}/sessoes/encerrar`) return json(200, { encerradas: 1 });
        return json(404, { detail: { codigo: 'nao_achei', mensagem: 'Sem esta rota.' } });
      });
    });
    falsa.once('error', reject);
    falsa.listen(0, HOST, () => {
      baseFalsa = `http://${HOST}:${(falsa!.address() as net.AddressInfo).port}`;
      resolve();
    });
  });
}

function portaLivre(): Promise<number> {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.once('error', reject);
    s.listen(0, HOST, () => {
      const p = (s.address() as net.AddressInfo).port;
      s.close(() => resolve(p));
    });
  });
}

before(async () => {
  let porta = await portaLivre();
  while (porta === 4321) porta = await portaLivre();
  base = `http://${HOST}:${porta}`;
  await subirApiFalsa();
  const env: NodeJS.ProcessEnv = { ...process.env, ASTRO_TELEMETRY_DISABLED: '1', PUBLIC_EQUIPE_API_URL: baseFalsa };
  delete env.API_URL;
  filho = spawn(process.execPath, [ASTRO, 'dev', '--host', HOST, '--port', String(porta)], { cwd: RAIZ, env, stdio: ['ignore', 'pipe', 'pipe'] });
  filho.stdout?.on('data', (d) => (saida += d));
  filho.stderr?.on('data', (d) => (saida += d));
  let saiu = false;
  filho.once('exit', () => (saiu = true));
  const limite = Date.now() + 120_000;
  while (Date.now() < limite) {
    if (saiu) throw new Error(`astro dev saiu antes de responder:\n${saida}`);
    try {
      const r = await fetch(`${base}/equipe/componentes`, { redirect: 'manual' });
      await r.arrayBuffer();
      if (r.status === 200) return;
    } catch {
      /* ainda subindo */
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`astro dev não respondeu em 120 s:\n${saida}`);
});

after(async () => {
  falsa?.close();
  const f = filho;
  if (!f || f.exitCode !== null) return;
  const saiu = new Promise<void>((resolve) => f.once('exit', () => resolve()));
  // No Windows, kill() não derruba os netos: encerra a árvore.
  if (process.platform === 'win32' && f.pid) spawnSync('taskkill', ['/pid', String(f.pid), '/T', '/F'], { stdio: 'ignore' });
  else f.kill('SIGTERM');
  await Promise.race([saiu, new Promise((r) => setTimeout(r, 10_000))]);
});

const pegar = (caminho: string) => fetch(`${base}${caminho}`, { redirect: 'manual' });
const SEM_SENHA = /type\s*=\s*["']?password/i;

test('modo real: o servidor sobe só em 127.0.0.1 e a moldura marca data-real', async () => {
  assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
  const h = await (await pegar('/equipe/clientes')).text();
  assert.match(h, /data-real/, 'a moldura não entrou em modo real');
});

for (const { padrao } of ROTAS_EQUIPE) {
  test(`modo real: ${padrao} não tem campo de senha (type="password"), salvo /equipe/entrar`, async () => {
    const r = await pegar(padrao);
    const h = await r.text();
    assert.equal(r.status, 200, `status ${r.status} em ${padrao}`);
    if (padrao === '/equipe/entrar') return assert.match(h, SEM_SENHA, 'controle: a tela de entrar precisa ter o campo de senha');
    assert.doesNotMatch(h, SEM_SENHA, `${padrao}: campo de senha fora da tela de entrar`);
    assert.doesNotMatch(h, /data-eq-codigo|name="senha"/i, `${padrao}: campo de senha ou código`);
  });
}

// Nota: com sessão real a visão é sempre "suporte" (Q-P5) e nenhuma tela ainda pede reautenticação real; os diálogos só
// aparecem no HTML quando a tela abre uma ficha ou um pedido. O texto do aviso e o botão desligado são provados no teste
// estático (equipe-reauth-real.test.ts); aqui vale o que sai de fato no HTML de cada rota.
test('modo real: nenhuma rota traz o formulário de reautenticação de exemplo nem a nota do código de exemplo', async () => {
  for (const { padrao } of ROTAS_EQUIPE) {
    const h = await (await pegar(padrao)).text();
    assert.doesNotMatch(h, /data-eq-reauth(?!-real)/, `${padrao}: formulário de reautenticação de exemplo`);
    assert.ok(!h.includes('Neste exemplo vale o código'), `${padrao}: nota do código de exemplo no modo real`);
  }
});

// Reforço do orquestrador (C0): /equipe/componentes não usa a moldura; com sessão real o diálogo de reautenticação dela
// aparece no HTML e precisa mostrar o aviso, sem campo (aqui o aviso é provado no HTML, não só no teste estático).
test('modo real: /equipe/componentes mostra o aviso "ainda não está ligada" e o Confirmar desligado', async () => {
  const h = await (await pegar('/equipe/componentes')).text();
  assert.match(h, /data-eq-reauth-real/);
  assert.ok(h.includes('A confirmação com senha ainda não está ligada nesta tela.'));
  assert.match(h, /<button type="submit" class="eq-bt principal" disabled[^>]*>Confirmar<\/button>/);
});

test('controle: a regra pega um type="PASSWORD" escrito em maiúsculas ou sem aspas', () => {
  assert.match('<input type="PASSWORD">', SEM_SENHA);
  assert.match('<input type=password>', SEM_SENHA);
});

// ---- PLAN-012 C4: telas de Clientes ligadas à API (o desenho no navegador é conferido à mão, no ponto P1) -----------------

const EXEMPLOS = ['Helena Barros', 'cli_4d81a2', 'helena.barros@exemplo.com.br', '123.456.789-00', 'data-eq-documento-valor', 'Cliente de exemplo aberto', 'Só nesta maquete'];

for (const caminho of ['/equipe/clientes', '/equipe/admin/clientes']) {
  test(`modo real: ${caminho} não traz dado de exemplo e traz a faixa, os modelos e o esqueleto da tela real`, async () => {
    const h = await (await pegar(caminho)).text();
    for (const e of EXEMPLOS) assert.ok(!h.includes(e), `${caminho}: dado de exemplo "${e}" no HTML`);
    assert.match(h, /data-eq-clientes-real/);
    assert.match(h, /<template[^>]*data-eq-real-ficha/);
    assert.match(h, /<template[^>]*data-eq-modelo-resultado/);
    assert.ok(h.includes('Sessão real.') && h.includes('mostra dados reais da API'), 'faixa da tela real');
    assert.ok(!h.includes('O conteúdo das telas ainda é de exemplo'), 'faixa de exemplo numa tela real');
    assert.doesNotMatch(h, SEM_SENHA);
    assert.doesNotMatch(h, /data-eq-demo/, 'formulário de exemplo numa tela real');
    // Falha fechada: menu e barra inferior nascem escondidos e só abrem pelo /eu.
    assert.match(h, /<li[^>]*data-eq-menu-acao="[a-z_]+"[^>]*hidden/);
  });
}

test('modo real: as outras telas seguem com a faixa "conteúdo de exemplo"', async () => {
  const h = await (await pegar('/equipe/chamados')).text();
  assert.ok(h.includes('O conteúdo das telas ainda é de exemplo'));
});

test('modo real: o servidor das páginas nunca falou com a API (quem fala é o navegador)', () => {
  assert.equal(pedidosFalsa.length, 0, `a API falsa recebeu: ${JSON.stringify(pedidosFalsa)}`);
});

test('equipe-api contra um servidor HTTP de verdade: busca pelo corpo, ficha e encerrar sessões', async () => {
  const api = await import('../../src/scripts/equipe-api.ts');
  const sem = () => false;
  const achou = await api.buscarCliente(baseFalsa, 'ana@exemplo.com.br', fetch, sem);
  assert.ok(achou.ok && achou.dados.cliente?.id === ID_FALSO);
  const nada = await api.buscarCliente(baseFalsa, 'ninguem@exemplo.com.br', fetch, sem);
  assert.ok(nada.ok && nada.dados.cliente === null);
  const ficha = await api.fichaCliente(baseFalsa, ID_FALSO, fetch, sem);
  assert.ok(ficha.ok && ficha.dados.conta?.nome === 'Ana');
  const enc = await api.encerrarSessoes(baseFalsa, ID_FALSO, 'Pedido do cliente', fetch, sem);
  assert.ok(enc.ok && enc.dados.encerradas === 1);
  assert.ok(pedidosFalsa.every((p) => !p.url.includes('@') && !p.url.includes('ana')), 'e-mail na URL');
  const busca = pedidosFalsa.filter((p) => p.url.endsWith('/clientes/busca'));
  assert.equal(busca.length, 2);
  assert.equal(JSON.parse(busca[0].corpo).termo, 'ana@exemplo.com.br');
  const re = await api.reautenticar(baseFalsa, { senha: 'x', codigo: '123456' }, fetch, sem);
  assert.ok(!re.ok && re.erro.status === 404);
  const caida = await api.encerrarSessoes('http://127.0.0.1:9', ID_FALSO, 'Pedido do cliente', fetch, sem);
  assert.ok(!caida.ok && caida.erro.codigo === 'nao_confirmado');
});
