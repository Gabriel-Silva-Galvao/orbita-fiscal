// Tela 3 (Entrar), parte estática (PLAN-011, §11.3). Rodar: npm run test:site
// A parte que sobe o `astro dev` fica em scripts/testes-equipe/equipe-dev.test.ts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler } from './equipe-util.ts';

const PAGINA = 'src/equipe/paginas/entrar.astro';
const dados = JSON.parse(ler('src/equipe/dados/comum/entrar.json'));
const semComentarios = (t: string) => t.replace(/\/\*[\s\S]*?\*\//g, '').replace(/<!--[\s\S]*?-->/g, '').replace(/(^|[^:])\/\/[^\n]*/g, '$1');

test('entrar: a mensagem de erro é uma só e os três casos não têm texto próprio', () => {
  assert.equal(dados.erroUnico, 'E-mail, senha ou código incorretos.');
  const t = ler(PAGINA);
  assert.equal((t.match(/\{dados\.erroUnico\}/g) ?? []).length, 1, 'a mensagem única é usada num só lugar');
  assert.doesNotMatch(JSON.stringify(dados.telas), /incorret|inválid/i, 'o JSON tem mensagem de erro por campo');
});

test('entrar: ?passo= e ?motivo= vêm de lista fechada (find por igualdade, nunca indexação pelo valor pedido)', () => {
  const t = ler(PAGINA);
  assert.match(t, /PASSOS\.find\(\(p\) => p === pedidoPasso\) \?\? 'senha'/);
  assert.match(t, /MOTIVOS\.find\(\(m\) => m === pedidoMotivo\) \?\? 'ociosidade'/);
  assert.doesNotMatch(t, /(telas|motivos)\)?\[(pedido|busca)/, 'indexação direta pelo valor da URL');
  for (const p of Object.keys(dados.telas)) assert.match(t, new RegExp(`'${p}'`), `passo ${p} fora da lista`);
  assert.deepEqual(Object.keys(dados.motivos).sort(), ['ociosidade', 'oito-horas', 'removido', 'senha-trocada']);
});

test('entrar: a volta segura usa caminhoSeguro e só aceita caminho da própria equipe', () => {
  const t = ler(PAGINA);
  assert.match(t, /import \{ caminhoSeguro \} from '\.\.\/\.\.\/scripts\/caminho-seguro'/);
  assert.match(t, /caminhoSeguro\(busca\.get\('next'\), '\/equipe'\)/);
  assert.match(t, /\/\^\\\/equipe\(\?:\[\/\?#\]\|\$\)\/\.test\(proposto\)/);
});

test('entrar: o QR de exemplo é uma caixa desenhada, sem segredo, otpauth nem imagem', () => {
  const t = semComentarios(ler(PAGINA));
  const j = JSON.stringify(dados);
  for (const x of [t, j]) {
    assert.doesNotMatch(x, /otpauth/i);
    assert.doesNotMatch(x, /\b[A-Z2-7]{16,}\b/, 'sequência com cara de segredo base32');
  }
  assert.match(t, /<div class="ent-qr" role="img"/);
  assert.doesNotMatch(t, /<img\b|<canvas\b|qrcode/i);
  assert.equal(dados.recuperacaoExemplo.length, 10);
  for (const c of dados.recuperacaoExemplo) assert.match(c, /^EXEMPLO-/, 'código de exemplo deve ser óbvio');
});

test('entrar: a tela dos códigos exige o "Guardei os códigos" (botão nasce desabilitado e só o script libera)', () => {
  const t = ler(PAGINA);
  assert.match(t, /<button type="button" class="btn-main" data-seguir-convite[^>]*disabled>Continuar<\/button>/);
  assert.match(t, /guardei\.addEventListener\('change', \(\) => \(seguir\.disabled = !guardei\.checked\)\)/);
  assert.match(t, /if \(guardei\.checked\) location\.assign/);
  assert.equal(dados.convite.confirmacao, 'Guardei os códigos');
});

test('entrar: autocomplete e inputmode seguem no fonte (login e convite) e o convite não tem medidor de senha', () => {
  const t = ler(PAGINA);
  for (const a of ['autocomplete="username"', 'autocomplete="current-password"', 'autocomplete="one-time-code"', 'autocomplete="new-password"', 'inputmode="numeric"']) {
    assert.ok(t.includes(a), a);
  }
  assert.doesNotMatch(t, /zxcvbn|medidor|strength|<meter/i);
  assert.match(dados.convite.regraSenha, /12 caracteres/);
});

test('entrar: a maquete não faz requisição e os formulários de exemplo são data-demo', () => {
  const t = semComentarios(ler(PAGINA));
  // O único uso de rede é o ramo real, via equipe-api (entrar(...)); nenhum fetch/XHR escrito nesta página.
  assert.doesNotMatch(t, /fetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon/);
  assert.match(t, /<form method="post" class="ent-form" novalidate data-demo>/);
  assert.doesNotMatch(t, /innerHTML|set:html/);
});

test('entrar: o ramo real continua com o mesmo script de API e o mesmo gancho de HOME', () => {
  const t = ler(PAGINA);
  assert.match(t, /import \{ baseDoAmbiente, entrar, codigoValido \} from '\.\.\/\.\.\/scripts\/equipe-api'/);
  assert.match(t, /const HOME = '\/equipe';/);
  assert.match(t, /\{real && \(\s*<div class="ent-cx">/);
});
