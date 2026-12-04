// Telas da equipe no `astro dev` (PLAN-011, §9 item 2). Rodar: npm run test:equipe
// Sobe `astro dev` só em 127.0.0.1, numa porta livre (nunca a 4321), SEM PUBLIC_EQUIPE_API_URL e sem --force. Nenhuma rede externa.
// O servidor é sempre encerrado no `after`, mesmo se um teste falhar.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import net from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ROTAS_EQUIPE } from '../../src/equipe/rotas.mjs';

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const ASTRO = path.resolve(RAIZ, 'node_modules/astro/bin/astro.mjs');
const HOST = '127.0.0.1';

let filho: ChildProcess | null = null;
let base = '';
let saida = '';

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
  const env: NodeJS.ProcessEnv = { ...process.env, ASTRO_TELEMETRY_DISABLED: '1', PUBLIC_EQUIPE_API_URL: '' };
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
  const f = filho;
  if (!f || f.exitCode !== null) return;
  const saiu = new Promise<void>((resolve) => f.once('exit', () => resolve()));
  // No Windows, kill() não derruba os netos: encerra a árvore.
  if (process.platform === 'win32' && f.pid) spawnSync('taskkill', ['/pid', String(f.pid), '/T', '/F'], { stdio: 'ignore' });
  else f.kill('SIGTERM');
  await Promise.race([saiu, new Promise((r) => setTimeout(r, 10_000))]);
});

const pegar = (caminho: string) => fetch(`${base}${caminho}`, { redirect: 'manual' });

test('o servidor de dev escuta só em 127.0.0.1 e a porta não é a 4321', () => {
  assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
  assert.ok(!base.endsWith(':4321'));
});

for (const { padrao } of ROTAS_EQUIPE) {
  test(`GET ${padrao} -> 200 com X-Robots-Tag noindex`, async () => {
    const r = await pegar(padrao);
    const html = await r.text();
    assert.equal(r.status, 200, `status ${r.status} em ${padrao}\n${html.slice(0, 300)}`);
    assert.match(r.headers.get('x-robots-tag') ?? '', /noindex/i, `sem X-Robots-Tag noindex em ${padrao}`);
    assert.match(r.headers.get('content-type') ?? '', /text\/html/);
  });
}

test('/equipe/componentes: textos hostis aparecem ESCAPADOS e nunca como HTML', async () => {
  const html = await (await pegar('/equipe/componentes')).text();
  assert.ok(html.includes('&lt;script&gt;alert(1)&lt;/script&gt;'), 'falta o <script> escapado');
  assert.ok(html.includes('&lt;b&gt;x&lt;/b&gt;'), 'falta o <b>x</b> escapado');
  assert.ok(!html.includes('<script>alert(1)'), 'script do cliente saiu cru no HTML');
  assert.ok(!html.includes('<b>x</b>'), '<b>x</b> saiu cru no HTML');
  assert.ok(!/<img[^>]*onerror=/i.test(html), 'img com onerror saiu como elemento');
  assert.ok(!html.includes('"><img src=x'), 'payload de atributo saiu cru');
});

test('/equipe/componentes: sem chamada à API real (sem PUBLIC_EQUIPE_API_URL) e com a faixa de dados de exemplo', async () => {
  const html = await (await pegar('/equipe/componentes')).text();
  assert.ok(!/\/equipe\/v1\//.test(html), 'referência à API da equipe na página');
  assert.match(html, /Dados de exemplo/);
});

test('?estado= com lixo -> 200 e a página normal (estado "normal")', async () => {
  const normal = await (await pegar('/equipe/componentes')).text();
  for (const lixo of ['xyz', '%3Cscript%3Ealert(1)%3C/script%3E', '__proto__', 'ADMIN', '', 'a'.repeat(3000)]) {
    const r = await pegar(`/equipe/componentes?estado=${lixo}`);
    const html = await r.text();
    assert.equal(r.status, 200, `estado=${lixo.slice(0, 20)}`);
    assert.ok(!html.includes('<script>alert(1)'), 'eco do parâmetro sem escape');
    assert.equal(html.includes('Nenhum chamado esperando'), normal.includes('Nenhum chamado esperando'), 'lixo mudou o estado');
  }
});

test('?estado= válido muda de fato a tela (controle: o parâmetro tem efeito)', async () => {
  const html = await (await pegar('/equipe/componentes?estado=vazio')).text();
  assert.ok(html.includes('Nenhum chamado esperando'));
});

test('?situacao= com lixo -> 200 e filtro "todas" (mesmas linhas da tela sem filtro)', async () => {
  const todas = await (await pegar('/equipe/componentes')).text();
  for (const lixo of ['xyz', '%3Cb%3Ex%3C/b%3E', '__proto__', 'constructor']) {
    const r = await pegar(`/equipe/componentes?situacao=${lixo}`);
    const html = await r.text();
    assert.equal(r.status, 200);
    assert.ok(html.includes('Carla Mendes') && html.includes('Marcelo Furtado'), 'filtro com lixo escondeu linhas');
    assert.equal((html.match(/<tr[\s>]/g) ?? []).length, (todas.match(/<tr[\s>]/g) ?? []).length);
  }
});

test('?situacao= válido filtra (controle)', async () => {
  const html = await (await pegar('/equipe/componentes?situacao=resolvido')).text();
  assert.ok(html.includes('Otávio Brandão'));
  assert.ok(!html.includes('Marcelo Furtado'));
});

test('/equipe/nada -> 404', async () => {
  const r = await pegar('/equipe/nada');
  await r.arrayBuffer();
  assert.equal(r.status, 404);
});

test('/equipe/joao.svg -> 200 (arquivo público da Nossa história continua servido)', async () => {
  const r = await pegar('/equipe/joao.svg');
  const corpo = await r.text();
  assert.equal(r.status, 200);
  assert.match(corpo, /<svg/);
});

test('/equipe/ana.svg e /equipe/mauro.svg -> 200', async () => {
  for (const f of ['ana', 'mauro']) {
    const r = await pegar(`/equipe/${f}.svg`);
    await r.arrayBuffer();
    assert.equal(r.status, 200, f);
  }
});
