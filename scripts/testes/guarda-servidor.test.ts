// Regressão ARES-SEC-035 (redirect aberto no servidor estático do @astrojs/node, PLAN-008/PLAN-009 bloco S).
// Testa a guarda de servidor/guarda.mjs sem subir servidor e sem precisar do dist/. Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { alvoRecusado, protegerServidor } from '../../servidor/guarda.mjs';

test('R1 a R4: recusa caminho que começa com //, tem \\ ou %5c, ou não começa com /', () => {
  const recusados = [
    '//evil.example/..%5c_astro/', // candidato A1 do RESULTS.md (301 para //evil.example/..%5c_astro)
    '//evil.example/..%5C_astro/', // A2
    '//_astro/', // A5
    '//evil.example/../_astro/', // A4
    '/\\evil.example/', // R2: barra invertida crua
    '/..%5c_astro/', // R3
    '/%5C_astro/', // R3, maiúscula
    '/a%5Cb', // R3
    'http://evil.example/../../_astro/', // R4: forma absoluta (CAND-P8-01)
    'evil.example:443', // R4: forma de autoridade
    '//x?y=1', // a regra vale para o caminho, antes do ?
    '//x#y', // idem para #
    '?x=1', // sem caminho: não começa com /
  ];
  for (const alvo of recusados) {
    assert.equal(alvoRecusado(alvo), true, alvo);
  }
});

test('caminhos normais não são recusados (a query não é inspecionada)', () => {
  const aceitos = [
    '/',
    '/planos',
    '/planos/',
    '/_astro/',
    '/_astro/x.js',
    '/a//b', // // no meio não vira outro host
    '/entrar?next=%2F%2Fevil.example', // a query é da SEC-004, tratada em caminhoSeguro
    '/entrar?next=%5Cconta',
    '/entrar?next=\\conta',
    '/x#//y',
    '*', // OPTIONS * é válido e o adaptador trata
    '',
    undefined,
  ];
  for (const alvo of aceitos) {
    assert.equal(alvoRecusado(alvo), false, JSON.stringify(alvo));
  }
});

// ARES-QA-034 (REVIEW-014): hoje quem recusa TAB/VT/FF é o parser do Node; a guarda não pode depender disso.
// Teste contra servidor real não é possível (o parser do Node recusa antes), por isso o teste é unitário.
test('R5: recusa NUL, TAB, LF, VT, FF, CR, espaço e DEL no caminho', () => {
  const bytes: Array<[string, string]> = [
    ['NUL', '\x00'],
    ['TAB', '\x09'],
    ['LF', '\x0a'],
    ['VT', '\x0b'],
    ['FF', '\x0c'],
    ['CR', '\x0d'],
    ['espaço', '\x20'],
    ['DEL', '\x7f'],
  ];
  for (const [nome, b] of bytes) {
    assert.equal(alvoRecusado(`/a${b}b`), true, `${nome} no meio do caminho`);
    assert.equal(alvoRecusado(`/planos${b}`), true, `${nome} no fim do caminho`);
    assert.equal(alvoRecusado(`/${b}planos`), true, `${nome} logo depois da barra inicial`);
  }
});

test('R5: caminho válido continua aceito; bytes codificados e a query não são inspecionados; OPTIONS * aceito', () => {
  const aceitos = [
    '/planos',
    '/a%20b', // %20 codificado: não é o byte cru
    '/a%09b', // %09 codificado
    '/?q=a b', // espaço na query: só o caminho é inspecionado
    '/x?y=\x09', // TAB na query
    '/x#a\x20b', // espaço no fragmento
    '*',
  ];
  for (const alvo of aceitos) {
    assert.equal(alvoRecusado(alvo), false, JSON.stringify(alvo));
  }
});

test('mostra o que o adaptador deixava passar: a única conferência dele é decodeURI não lançar', () => {
  // standalone.js: createStandaloneHandler só devolve 400 se decodeURI(req.url) lançar.
  for (const alvo of ['//evil.example/..%5c_astro/', '//_astro/', '/\\evil.example/', 'http://evil.example/../../_astro/']) {
    assert.doesNotThrow(() => decodeURI(alvo), alvo); // passava na conferência antiga...
    assert.equal(alvoRecusado(alvo), true, alvo); // ...e a guarda nova recusa
  }
});

type Chamada = { codigo: number; cabecalhos: Record<string, string>; corpo: string };

function servidorFalso(nListeners: number) {
  const servidor = new EventEmitter();
  const originais: Array<{ req: unknown; res: unknown }> = [];
  for (let i = 0; i < nListeners; i++) {
    servidor.on('request', (req: unknown, res: unknown) => originais.push({ req, res }));
  }
  return { servidor, originais };
}

function respostaFalsa() {
  const chamadas: Chamada[] = [];
  let atual: Chamada | null = null;
  const res = {
    writeHead(codigo: number, cabecalhos: Record<string, string>) {
      atual = { codigo, cabecalhos, corpo: '' };
      chamadas.push(atual);
    },
    end(corpo: string) {
      if (atual) atual.corpo = corpo;
    },
  };
  return { res, chamadas };
}

test('protegerServidor falha fechada com 0 ou 2 ouvintes de request (o adaptador mudou por dentro)', () => {
  assert.throws(() => protegerServidor(servidorFalso(0).servidor as never), Error);
  assert.throws(() => protegerServidor(servidorFalso(2).servidor as never), Error);
});

test('protegerServidor: caminho recusado vira 400 sem Location e o original não é chamado', () => {
  const { servidor, originais } = servidorFalso(1);
  protegerServidor(servidor as never);
  assert.equal(servidor.listenerCount('request'), 1);
  const { res, chamadas } = respostaFalsa();
  servidor.emit('request', { url: '//evil.example/..%5c_astro/' }, res);
  assert.equal(originais.length, 0);
  assert.equal(chamadas.length, 1);
  assert.equal(chamadas[0].codigo, 400);
  assert.equal(chamadas[0].cabecalhos['Content-Type'], 'text/plain; charset=utf-8');
  assert.equal(chamadas[0].corpo, 'Bad request.');
  assert.equal(
    Object.keys(chamadas[0].cabecalhos).some((k) => k.toLowerCase() === 'location'),
    false,
  );
});

test('protegerServidor: caminho normal chega ao ouvinte original com (req, res)', () => {
  const { servidor, originais } = servidorFalso(1);
  protegerServidor(servidor as never);
  const { res, chamadas } = respostaFalsa();
  const req = { url: '/planos/' };
  servidor.emit('request', req, res);
  assert.equal(chamadas.length, 0);
  assert.equal(originais.length, 1);
  assert.equal(originais[0].req, req);
  assert.equal(originais[0].res, res);
});

test('protegerServidor: a guarda vale em cada requisição (keep-alive: a 2ª também é conferida)', () => {
  const { servidor, originais } = servidorFalso(1);
  protegerServidor(servidor as never);
  const a = respostaFalsa();
  const b = respostaFalsa();
  servidor.emit('request', { url: '/planos' }, a.res);
  servidor.emit('request', { url: '//evil.example/x' }, b.res);
  assert.equal(originais.length, 1);
  assert.equal(a.chamadas.length, 0);
  assert.equal(b.chamadas[0].codigo, 400);
});
