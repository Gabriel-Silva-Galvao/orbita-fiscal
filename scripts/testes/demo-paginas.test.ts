// PLAN-009 F2: telas do Demo e dos aparelhos (modo demonstracao). Le os fontes; sem servidor. Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { resolve } from 'node:path';

const raiz = resolve(import.meta.dirname, '../..');
const ler = (p: string) => readFileSync(resolve(raiz, p), 'utf8');
const NOVO = 'src/pages/assinar/demo.astro';
const ALTERADOS = [
  NOVO, 'src/pages/conta/plugin.astro', 'src/pages/conta/configuracoes.astro', 'src/pages/conta/plano.astro',
  'src/pages/entrar.astro', 'src/pages/boas-vindas.astro', 'src/pages/index.astro', 'src/pages/planos.astro', 'src/pages/ajuda.astro',
  'src/pages/termos.astro', 'src/pages/privacidade.astro', 'src/layouts/Portal.astro', 'src/scripts/portal.ts',
];

test('assinar/demo.astro existe, e responde 404 sem PUBLIC_DEMO_HABILITADO === "true"', () => {
  assert.ok(existsSync(resolve(raiz, NOVO)), 'arquivo ausente');
  const s = ler(NOVO);
  assert.match(s, /export const prerender = false/);
  assert.match(s, /PUBLIC_DEMO_HABILITADO\s*!==\s*'true'/);
  assert.match(s, /return new Response\(null,\s*\{\s*status:\s*404\s*\}\)/);
  assert.match(s, /<Focus/);
  assert.match(s, /PUBLIC_DEMO_API_PRONTA/);
  assert.match(s, /\/demo\/ativar/);
  assert.match(s, /nenhum acesso real foi liberado/i);
});

test('index e planos so mostram o Demo via vitrineAtual (flag), nunca por referencia direta', () => {
  for (const f of ['src/pages/index.astro', 'src/pages/planos.astro']) {
    const s = ler(f);
    assert.ok(!/planoDemo/.test(s), `${f} usa planoDemo direto`);
    assert.ok(/vitrineAtual|PUBLIC_DEMO_HABILITADO/.test(s), `${f} nao usa a flag`);
  }
  assert.match(ler('src/pages/index.astro'), /PUBLIC_DEMO_HABILITADO\s*===\s*'true'/);
});

test('ajuda: a pergunta do Demo so existe com a flag ligada', () => {
  const s = ler('src/pages/ajuda.astro');
  assert.match(s, /Como funciona o Demo\?/);
  assert.match(s, /PUBLIC_DEMO_HABILITADO\s*===\s*'true'/);
});

test('conta/plugin: aparelhos de exemplo, limites por plano e regra de desconexao', () => {
  const s = ler('src/pages/conta/plugin.astro');
  assert.match(s, /Aparelhos conectados ao plugin/);
  assert.match(s, /Exemplo/);
  assert.match(s, /Desconectar/);
  assert.match(s, /Desconecte um para conectar este\./);
  assert.match(s, /3 em 30 dias/);
});

test('configuracoes: a secao de sessoes se chama "Sessões no site"', () => {
  assert.match(ler('src/pages/conta/configuracoes.astro'), /Sessões no site/);
});

test('entrar aceita plano=demo e o "Trocar" usa ORDEM_PAGOS', () => {
  const s = ler('src/pages/entrar.astro');
  assert.match(s, /Demo grátis por 7 dias/);
  assert.match(s, /ORDEM_PAGOS/);
});

test('plano/boas-vindas: variante Demo', () => {
  assert.match(ler('src/pages/conta/plano.astro'), /Você está no Demo até/);
  assert.match(ler('src/pages/conta/plano.astro'), /Assinar um plano/);
  assert.match(ler('src/pages/boas-vindas.astro'), /demo/i);
});

test('termos e privacidade: trechos do Demo e de aparelhos marcados para o advogado', () => {
  for (const f of ['src/pages/termos.astro', 'src/pages/privacidade.astro']) {
    const s = ler(f);
    assert.match(s, /Demo/);
    assert.match(s, /aparelhos/i);
    assert.match(s, /<Pending kind="confirmar"/);
  }
  assert.match(ler('docs/revisao-oficial.md'), /PLAN-009[\s\S]*Demo/);
});

test('nenhum set:html nos arquivos novos ou alterados pelo F2', () => {
  for (const f of ALTERADOS) assert.ok(!/set:html/.test(ler(f)), `${f} usa set:html`);
});
