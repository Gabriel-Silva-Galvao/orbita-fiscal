// Regressão ARES-SEC-004 (open redirect no ?next= do Entrar). Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { caminhoSeguro } from '../../src/scripts/caminho-seguro.ts';

test('aceita caminhos deste site', () => {
  assert.equal(caminhoSeguro('/conta/plano'), '/conta/plano');
  assert.equal(caminhoSeguro('/assinar/ouro?forma=pix#topo'), '/assinar/ouro?forma=pix#topo');
});

test('recusa outro domínio, inclusive com TAB e quebra de linha (a falha da revisão)', () => {
  // searchParams.get já decodifica: "/%09/site" chega como "/\t/site".
  const ruins = [
    '/\t/evil.example',
    '/\n/evil.example',
    '/\r\n/evil.example',
    '//evil.example',
    '/\\evil.example',
    '/\\/evil.example',
    'https://evil.example',
    'javascript:alert(1)',
    '',
    null,
    undefined,
  ];
  for (const ruim of ruins) {
    assert.equal(caminhoSeguro(ruim), '/conta', JSON.stringify(ruim));
  }
});

test('mostra o que o código antigo deixava passar', () => {
  const antigo = (n: string) => n.startsWith('/') && !n.startsWith('//') && !n.startsWith('/\\');
  assert.equal(antigo('/\t/evil.example'), true); // passava na conferência antiga
  assert.equal(new URL('/\t/evil.example', 'https://orbita.invalid').host, 'evil.example'); // e o navegador ia para fora
});

// Regressão ARES-SEC-004 reapareceu (REVIEW-008/013, PLAN-008/009 S2b): a conferência olhava só a ENTRADA; a normalização
// de "." e ".." (e de %2e) pode transformar uma entrada aparentemente segura numa SAÍDA que começa com "//".
test('recusa saída que vira outro domínio depois da normalização (REVIEW-008)', () => {
  const ruins = [
    '/.//evil.example',
    '/x/..//evil.example',
    '/%2e//evil.example',
    '/%2E//evil.example',
    '/././/evil.example',
    '/a/b/../..//evil.example',
    '/.//evil.example?x=1#y',
    '/%2e%2e//evil.example',
  ];
  for (const ruim of ruins) {
    assert.equal(caminhoSeguro(ruim), '/conta', ruim);
    assert.equal(caminhoSeguro(ruim, '/entrar'), '/entrar', `${ruim} (com padrão próprio)`);
  }
});

test('a saída nunca começa com // nem /\\, e o caso seguro do REVIEW continua seguro', () => {
  const saida = caminhoSeguro('/.%2F%2Fevil.example');
  assert.ok(!saida.startsWith('//'), saida);
  assert.ok(!saida.startsWith('/\\'), saida);
  assert.equal(caminhoSeguro('/conta/plano'), '/conta/plano');
  assert.equal(caminhoSeguro('/assinar/ouro?forma=pix#topo'), '/assinar/ouro?forma=pix#topo');
  assert.equal(caminhoSeguro('/a/../conta'), '/conta'); // normalização que continua no mesmo caminho é aceita
});

test('mostra o porquê: /.//evil.example normaliza para o pathname //evil.example na mesma origem', () => {
  const u = new URL('/.//evil.example', 'https://orbita.invalid');
  assert.equal(u.origin, 'https://orbita.invalid'); // passava na checagem de origem...
  assert.equal(u.pathname, '//evil.example'); // ...mas a saída é URL relativa ao esquema (outro host no navegador)
});
