// Telas da equipe no `astro dev` em MODO REAL (PLAN-012, C0, ARES-QA-097). Rodar: npm run test:equipe-real
// Sobe `astro dev` só em 127.0.0.1, numa porta livre (nunca a 4321), COM PUBLIC_EQUIPE_API_URL apontando para uma porta local sem ninguém escutando (a página nunca chega à API) e sem --force.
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
  let portaMorta = await portaLivre();
  while (portaMorta === porta || portaMorta === 4321) portaMorta = await portaLivre();
  const env: NodeJS.ProcessEnv = { ...process.env, ASTRO_TELEMETRY_DISABLED: '1', PUBLIC_EQUIPE_API_URL: `http://${HOST}:${portaMorta}` };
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
