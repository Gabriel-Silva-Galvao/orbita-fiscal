// Integração ARES-SEC-035 (redirect aberto no servidor estático do @astrojs/node). Rodar: npm run test:servidor
// Exige o build (npm run build). Sobe o servidor de produção só em 127.0.0.1, numa porta livre, e manda a linha de
// requisição byte a byte por socket (sem normalização do cliente). Nenhum host externo é resolvido: "evil.example"
// só aparece dentro do request-target.
//
// Alvo padrão: servidor/iniciar.mjs (comando de produção: npm start).
// ORBITA_TESTE_ENTRADA=dist/server/entry.mjs (variável só deste teste) sobe o comando ANTIGO. Ele continua vulnerável:
// serve para provar o vermelho antes da correção e para documentar o risco do comando antigo (PLAN-008, A-05).
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawn, type ChildProcess } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const ENTRADA_PADRAO = 'servidor/iniciar.mjs';
const entradaRelativa = process.env.ORBITA_TESTE_ENTRADA || ENTRADA_PADRAO;
const entrada = path.resolve(RAIZ, entradaRelativa);
const BUILD = path.resolve(RAIZ, 'dist/server/entry.mjs');
const HOST = '127.0.0.1';
const RODADAS = 3;

let filho: ChildProcess | null = null;
let porta = 0;
let saidaDoFilho = '';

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

function aceitaConexao(p: number): Promise<boolean> {
  return new Promise((resolve) => {
    const s = net.connect(p, HOST);
    s.once('connect', () => {
      s.destroy();
      resolve(true);
    });
    s.once('error', () => resolve(false));
  });
}

before(async () => {
  if (!existsSync(BUILD)) throw new Error('dist/server/entry.mjs não existe: rode npm run build');
  if (!existsSync(entrada)) throw new Error(`${entradaRelativa} não existe`);
  porta = await portaLivre();
  const env: NodeJS.ProcessEnv = { ...process.env, HOST, PORT: String(porta), ASTRO_NODE_LOGGING: 'disabled' };
  delete env.ASTRO_NODE_AUTOSTART;
  delete env.SERVER_CERT_PATH;
  delete env.SERVER_KEY_PATH;
  filho = spawn(process.execPath, [entrada], { cwd: RAIZ, env, stdio: ['ignore', 'pipe', 'pipe'] });
  filho.stdout?.on('data', (d) => (saidaDoFilho += d));
  filho.stderr?.on('data', (d) => (saidaDoFilho += d));
  let saiu = false;
  filho.once('exit', () => (saiu = true));
  const limite = Date.now() + 15_000;
  while (Date.now() < limite) {
    if (saiu) throw new Error(`o servidor saiu antes de aceitar conexões:\n${saidaDoFilho}`);
    if (await aceitaConexao(porta)) return;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error(`o servidor não aceitou conexões em 15 s:\n${saidaDoFilho}`);
});

after(async () => {
  const f = filho;
  if (!f || f.exitCode !== null) return;
  const saiu = new Promise<void>((resolve) => f.once('exit', () => resolve()));
  f.kill();
  await saiu;
});

type Resposta = { status: string; codigo: number; location: string | null; cabecalhos: string[]; corpo: string };

/** Corpo em UTF-8: junta os pedaços de "Transfer-Encoding: chunked" e decodifica os bytes (o socket lê em latin1). */
function lerCorpo(cabecalhos: string[], bruto: string): string {
  let bytes = bruto;
  if (cabecalhos.some((l) => /^transfer-encoding:\s*chunked/i.test(l))) {
    let resto = bytes;
    let junto = '';
    for (;;) {
      const fim = resto.indexOf('\r\n');
      if (fim < 0) break;
      const tamanho = parseInt(resto.slice(0, fim).split(';')[0], 16);
      if (!Number.isFinite(tamanho) || tamanho === 0) break;
      junto += resto.slice(fim + 2, fim + 2 + tamanho);
      resto = resto.slice(fim + 2 + tamanho + 2);
    }
    bytes = junto;
  }
  return Buffer.from(bytes, 'latin1').toString('utf8');
}

function lerRespostas(bruto: string): Resposta[] {
  const respostas: Resposta[] = [];
  for (const trecho of bruto.split(/(?=HTTP\/1\.1 \d{3} )/)) {
    if (!trecho.startsWith('HTTP/1.1 ')) continue;
    const separador = trecho.indexOf('\r\n\r\n');
    const cabeca = (separador < 0 ? trecho : trecho.slice(0, separador)).split('\r\n');
    const loc = cabeca.find((l) => /^location:/i.test(l));
    respostas.push({
      status: cabeca[0],
      codigo: Number(cabeca[0].slice(9, 12)),
      location: loc ? loc.slice(loc.indexOf(':') + 1).trim() : null,
      cabecalhos: cabeca.slice(1),
      corpo: separador < 0 ? '' : lerCorpo(cabeca.slice(1), trecho.slice(separador + 4)),
    });
  }
  return respostas;
}

/** Envia o texto cru ao servidor e devolve tudo até o fechamento (ou 5 s). */
function enviarCru(texto: string): Promise<string> {
  return new Promise((resolve) => {
    const sock = net.connect(porta, HOST);
    let buf = '';
    sock.setTimeout(5000, () => {
      sock.destroy();
      resolve(buf || '(timeout)');
    });
    sock.on('connect', () => sock.write(texto, 'latin1'));
    sock.on('data', (d) => {
      buf += d.toString('latin1');
      if (buf.length > 2_000_000) sock.destroy();
    });
    sock.on('close', () => resolve(buf));
    sock.on('error', (e) => resolve(buf || `(erro) ${e.message}`));
  });
}

async function pedir(alvo: string, metodo = 'GET'): Promise<Resposta> {
  const bruto = await enviarCru(`${metodo} ${alvo} HTTP/1.1\r\nHost: ${HOST}:${porta}\r\nConnection: close\r\nAccept: */*\r\n\r\n`);
  const r = lerRespostas(bruto);
  assert.ok(r.length >= 1, `sem resposta HTTP para ${metodo} ${alvo}: ${JSON.stringify(bruto.slice(0, 200))}`);
  return r[0];
}

/** RF-05: toda resposta 3xx tem Location que começa com / e não com // nem /\ , e sem esquema. */
function invarianteLocation(r: Resposta, rotulo: string) {
  if (r.codigo < 300 || r.codigo >= 400) return;
  assert.ok(r.location !== null, `${rotulo}: 3xx sem Location`);
  const loc = r.location as string;
  assert.ok(loc.startsWith('/'), `${rotulo}: Location não começa com "/": ${loc}`);
  assert.ok(!loc.startsWith('//'), `${rotulo}: Location começa com "//" (sai da origem): ${loc}`);
  assert.ok(!loc.startsWith('/\\'), `${rotulo}: Location começa com "/\\" (sai da origem): ${loc}`);
}

// Candidatos com // (RESULTS.md do ciclo 5) e variantes que a guarda precisa recusar com 400, sem Location.
const RECUSADOS = [
  '//evil.example/..%5c_astro/',
  '//evil.example/..%5C_astro/',
  '//_astro/',
  '//evil.example/../_astro/',
  '/\\evil.example/',
  'http://evil.example/../../_astro/',
];

// Só a invariante vale (o servidor pode recusar ou servir, mas nunca redirecionar para fora da origem).
const SO_INVARIANTE = [
  '/%2F%2Fevil.example/%2e%2e/_astro/',
  '//evil.example/..%5c_astro',
  '//evil.example/x/',
  '/..%5c_astro/',
  '/%5c_astro/',
  '/_astro/..%5c',
];

// Um teste por request-target: cada caso aparece (e falha) sozinho no relatório.
for (const alvo of RECUSADOS) {
  test(`SEC-035: GET ${alvo} -> 400 sem Location (${RODADAS} rodadas)`, async () => {
    for (let rodada = 1; rodada <= RODADAS; rodada++) {
      const r = await pedir(alvo);
      const rotulo = `rodada ${rodada} GET ${alvo}`;
      invarianteLocation(r, rotulo);
      assert.equal(r.codigo, 400, `${rotulo}: esperado 400, veio "${r.status}" Location=${r.location}`);
      assert.equal(r.location, null, `${rotulo}: 400 não pode ter Location`);
    }
  });
}

test('SEC-035: HEAD com // também é recusado com 400 e sem Location', async () => {
  for (let rodada = 1; rodada <= RODADAS; rodada++) {
    const r = await pedir('//evil.example/..%5c_astro/', 'HEAD');
    invarianteLocation(r, `rodada ${rodada} HEAD`);
    assert.equal(r.codigo, 400, `rodada ${rodada}: esperado 400, veio "${r.status}" Location=${r.location}`);
    assert.equal(r.location, null);
  }
});

test('SEC-035: pipelining/keep-alive, a 2ª requisição maliciosa na mesma conexão também é recusada', async () => {
  for (let rodada = 1; rodada <= RODADAS; rodada++) {
    const h = `Host: ${HOST}:${porta}\r\n`;
    const bruto = await enviarCru(
      `HEAD /planos HTTP/1.1\r\n${h}\r\n` + `GET //evil.example/..%5c_astro/ HTTP/1.1\r\n${h}Connection: close\r\n\r\n`,
    );
    const respostas = lerRespostas(bruto);
    assert.equal(respostas.length, 2, `rodada ${rodada}: esperadas 2 respostas, vieram ${respostas.length}: ${JSON.stringify(bruto.slice(0, 300))}`);
    assert.equal(respostas[0].codigo, 200, `rodada ${rodada}: HEAD /planos`);
    invarianteLocation(respostas[1], `rodada ${rodada} 2ª requisição`);
    assert.equal(respostas[1].codigo, 400, `rodada ${rodada}: 2ª requisição veio "${respostas[1].status}" Location=${respostas[1].location}`);
    assert.equal(respostas[1].location, null);
  }
});

test('SEC-035: controles — caminhos normais continuam como antes', async () => {
  for (let rodada = 1; rodada <= RODADAS; rodada++) {
    const barra = await pedir('/planos/');
    assert.equal(barra.codigo, 301, `rodada ${rodada}: /planos/ -> ${barra.status}`);
    assert.equal(barra.location, '/planos');

    const planos = await pedir('/planos');
    assert.equal(planos.codigo, 200, `rodada ${rodada}: /planos -> ${planos.status}`);

    const raiz = await pedir('/');
    assert.equal(raiz.codigo, 200, `rodada ${rodada}: / -> ${raiz.status}`);

    const astro = await pedir('/_astro/');
    assert.equal(astro.codigo, 301, `rodada ${rodada}: /_astro/ -> ${astro.status}`);
    assert.equal(astro.location, '/_astro');

    // A query não é inspecionada: /entrar?next=%5Cconta não recebe o 400 da guarda (a SEC-004 é do caminhoSeguro).
    const entrar = await pedir('/entrar?next=%5Cconta');
    assert.notEqual(entrar.codigo, 400, `rodada ${rodada}: /entrar?next=%5Cconta -> ${entrar.status}`);
    invarianteLocation(entrar, `rodada ${rodada} /entrar?next=%5Cconta`);
  }
});

const NORMAIS = ['/', '/planos', '/planos/', '/_astro/', '/entrar?next=%5Cconta'];
for (const alvo of [...RECUSADOS, ...SO_INVARIANTE, ...NORMAIS]) {
  test(`SEC-035 invariante RF-05: GET ${alvo} nunca redireciona para fora da origem (${RODADAS} rodadas)`, async () => {
    for (let rodada = 1; rodada <= RODADAS; rodada++) {
      invarianteLocation(await pedir(alvo), `rodada ${rodada} GET ${alvo}`);
    }
  });
}

// PLAN-009, TV-a: o que o build de produção (sem PUBLIC_DEMO_HABILITADO no ambiente) não pode conter nem servir.
// Escritos antes do build da TV. Lêem o dist/client gerado e perguntam ao servidor já iniciado.
const CLIENTE = path.resolve(RAIZ, 'dist/client');

function lerPaginaDoBuild(relativo: string): string {
  const arquivo = path.resolve(CLIENTE, relativo);
  assert.ok(existsSync(arquivo), `${relativo} não existe em dist/client: rode npm run build`);
  return readFileSync(arquivo, 'utf8');
}

// PLAN-009-REMEDIATION, R5a (decisão do dono, 03/12/2026): a página e o resumo vão ao ar. Substituem os casos de 404/ausência.
test('PLAN-009-REM: GET /nossa-historia -> 200 em produção, sem Location, noindex, "a preencher", "Rascunho" nem frase pessoal', async () => {
  for (let rodada = 1; rodada <= RODADAS; rodada++) {
    const r = await pedir('/nossa-historia');
    const rotulo = `rodada ${rodada}: /nossa-historia veio "${r.status}"`;
    assert.equal(r.codigo, 200, rotulo);
    assert.equal(r.location, null, `${rotulo}: 200 não pode ter Location`);
    assert.ok(!/noindex/i.test(r.corpo), `${rotulo}: a página é indexável (D-R5), sem noindex`);
    assert.ok(!/a preencher/i.test(r.corpo), `${rotulo}: campo "a preencher" aparece em produção (D-R4)`);
    assert.ok(!/Rascunho/.test(r.corpo), `${rotulo}: faixa "Rascunho" aparece em produção`);
    for (const frase of ['Fique à vontade', 'Sinta-se em casa', 'Tudo é feito para o seu uso']) {
      assert.ok(!r.corpo.includes(frase), `${rotulo}: frase pessoal "${frase}"`);
    }
  }
});

test('PLAN-009-REM: a página publicada mostra o gráfico com a fonte "estimativa interna" e a tabela equivalente', async () => {
  const r = await pedir('/nossa-historia');
  assert.equal(r.codigo, 200);
  assert.ok(r.corpo.includes('data-comparativo'), 'o comparativo interativo está na página');
  assert.ok(/estimativa interna/i.test(r.corpo), 'a fonte "estimativa interna" está visível');
  assert.ok(/<table[\s>]/.test(r.corpo) && /<caption/.test(r.corpo), 'a tabela equivalente (com caption) está na página');
  assert.ok(/type="radio"/.test(r.corpo), 'a escolha de tarefa é por rádios nativos');
  assert.ok(/Engenheira de computação/.test(r.corpo), 'Ana aparece como engenheira de computação');
  assert.ok(!/Graduanda/.test(r.corpo), 'sem "Graduanda"');
});

test('PLAN-009-REM: dist/client/index.html contém o resumo da equipe (data-equipe-resumo, quem-faz e o link), sem marcador de rascunho', () => {
  const html = lerPaginaDoBuild('index.html');
  assert.ok(html.includes('data-plan="bronze"'), 'controle: a landing do build precisa ter o card Bronze (arquivo certo)');
  assert.ok(html.includes('data-equipe-resumo'), 'o resumo da equipe está no HTML de produção');
  assert.ok(html.includes('id="quem-faz"'), 'a seção quem-faz está no HTML de produção');
  assert.ok(html.includes('/nossa-historia'), 'o link para /nossa-historia está no HTML de produção');
  const secao = html.slice(html.indexOf('id="quem-faz"'));
  const resumo = secao.slice(0, secao.indexOf('</section>'));
  assert.ok(!/a preencher/i.test(resumo) && !/Rascunho/.test(resumo), 'sem marcador de rascunho no resumo');
});

for (const pagina of ['index.html', 'planos/index.html']) {
  test(`PLAN-009: sem PUBLIC_DEMO_HABILITADO, ${pagina} não contém o card Demo`, () => {
    const html = lerPaginaDoBuild(pagina);
    for (const slug of ['bronze', 'prata', 'ouro']) {
      assert.ok(html.includes(`data-plan="${slug}"`), `controle: ${pagina} precisa ter o card ${slug}`);
    }
    assert.ok(!html.includes('data-plan="demo"'), `${pagina}: card com data-plan="demo" presente`);
    assert.ok(!/<article[^>]*plan-demo/.test(html), `${pagina}: <article> com a classe plan-demo presente`);
    assert.ok(!html.includes('Ativar o Demo'), `${pagina}: botão "Ativar o Demo" presente`);
  });
}
