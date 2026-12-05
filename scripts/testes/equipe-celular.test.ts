// Tela 11 (Celular), PLAN-011: barra inferior, cartões, regras de 767,98 px, sem rede. Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, listar, semComentarios } from './equipe-util.ts';
import { ROTAS_EQUIPE } from '../../src/equipe/rotas.mjs';
import { BARRA_INFERIOR, itensDaBarra, VISOES, podeAbrir } from '../../src/scripts/equipe/visao.ts';
import { MSG_SEM_REDE, semConexao } from '../../src/scripts/equipe/sem-rede.ts';

const CSS = ler('src/styles/equipe.css');
const BLOCO = CSS.slice(CSS.indexOf('Tela 11 (PLAN-011): celular'));
const CEL = BLOCO.slice(BLOCO.indexOf('@media (max-width: 767.98px)'));
const SCRIPTS = listar('src/scripts/equipe', /\.ts$/);

test('celular: o mapa da barra é fechado, com 3 itens por visão, e cada item é uma tela que a visão abre', () => {
  assert.deepEqual(Object.keys(BARRA_INFERIOR).sort(), [...VISOES].sort());
  assert.ok(Object.isFrozen(BARRA_INFERIOR));
  assert.deepEqual(BARRA_INFERIOR.suporte, ['inicio', 'chamados', 'clientes']);
  assert.deepEqual(BARRA_INFERIOR.financeiro, ['inicio', 'reembolsos', 'clientes']);
  assert.deepEqual(BARRA_INFERIOR.admin, ['inicio', 'chamados', 'reembolsos']);
  for (const v of VISOES) {
    assert.equal(BARRA_INFERIOR[v].length, 3);
    for (const id of BARRA_INFERIOR[v]) {
      const rota = ROTAS_EQUIPE.find((r) => r.menu?.id === id);
      assert.ok(rota, `${v}: ${id} não é rota do menu`);
      assert.ok(podeAbrir(rota.papeis, v), `${v} não abre ${id}`);
    }
    const { barra, mais } = itensDaBarra(ROTAS_EQUIPE, v);
    assert.equal(barra.length, 3, v);
    for (const i of [...barra, ...mais]) {
      assert.ok(podeAbrir(ROTAS_EQUIPE.find((r) => r.padrao === i.padrao)?.papeis, v), `${v}: ${i.padrao} sem permissão`);
      assert.equal(i.href, `${i.padrao}?como=${v}`);
    }
    const ids = [...barra, ...mais].map((i) => i.id);
    assert.equal(new Set(ids).size, ids.length, `${v}: item repetido`);
  }
});

test('celular: o mapa fica no código, nunca em JSON', () => {
  assert.match(ler('src/scripts/equipe/visao.ts'), /BARRA_INFERIOR/);
  for (const j of listar('src/equipe/dados', /\.json$/)) assert.doesNotMatch(ler(j), /BARRA_INFERIOR|barraInferior/, j);
});

test('celular: o bloco novo do CSS tem as regras de 767,98 px (barra, cartões, recusa, lote, Admin, campos, alvos)', () => {
  assert.ok(CEL.startsWith('@media (max-width: 767.98px)'));
  for (const trecho of [
    '.eq .eq-barra-inf {', 'position: fixed', 'env(safe-area-inset-bottom', 'repeat(4, minmax(0, 1fr))',
    '.eq #eq-menu-lateral', '.eq .eq-tab:has(td[data-rotulo]) tbody tr:not([hidden]) td::before', 'content: attr(data-rotulo)', '.eq .eq-tab:has(td[data-rotulo]) thead',
    '.eq .eq-rb-recusar', '.eq .eq-rb-so-pc', "[data-eq-sel-todos]", '[data-eq-lote]', "[data-eq-acao='sessoes']",
    '.eq[data-so-pc] .eq-so-pc', '.eq[data-so-pc] .eq-main > :not(.eq-so-pc)', 'font-size: 1rem', 'min-height: 44px', 'min-width: 44px',
  ]) assert.ok(CEL.includes(trecho), `falta no bloco: ${trecho}`);
  assert.match(CEL, /\.eq \.eq-rb-recusar \{\s*display: none;/);
  assert.match(CEL, /\.eq \.eq-rb-so-pc \{\s*display: block;/);
  assert.match(BLOCO, /@media \(min-width: 768px\) and \(max-width: 860px\)/);
});

test('celular: o bloco novo só usa tokens, sem hex, sem animação, e não cita as palavras proibidas nos comentários', () => {
  assert.doesNotMatch(BLOCO, /#[0-9a-fA-F]{3,8}\b/);
  assert.doesNotMatch(BLOCO, /@keyframes|animation|transition/);
  assert.doesNotMatch(BLOCO, /reembolso|online/i);
});

test('celular: o bloco 1 do CSS (os únicos hex) não ganhou cor nova e o bloco antigo de 700 px continua lá', () => {
  const hex = CSS.match(/#[0-9a-fA-F]{6}\b/g) ?? [];
  assert.equal(hex.length, 15, 'quantidade de hex mudou');
  assert.match(CSS, /@media \(max-width: 700px\) \{\s*\.eq \.eq-rb-recusar \{\s*display: none;/);
});

test('celular: o texto de recusar só no computador é exatamente o definitivo nos dois JSON', () => {
  for (const v of ['financeiro', 'admin']) {
    const j = JSON.parse(ler(`src/equipe/dados/area-suporte/${v}/reembolsos.json`));
    assert.equal(j.textos.soNoComputador, 'Para recusar, use o computador.', v);
  }
});

test('celular: sem Service Worker, armazenamento, Push, Notification, Background Sync nem rede nos scripts da equipe', () => {
  for (const f of SCRIPTS) {
    const t = semComentarios(ler(f));
    // O tema (`tema.ts`) é o único que guarda algo (a escolha de tema, que já existia); nenhum script guarda envio.
    if (!f.endsWith('/tema.ts')) assert.doesNotMatch(t, /localStorage|sessionStorage|indexedDB/, f);
    assert.doesNotMatch(t, /serviceWorker|ServiceWorker|caches\.|PushManager|pushManager|Notification\b|SyncManager|sync\.register|periodicSync/, f);
    assert.doesNotMatch(t, /\bfetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon/, f.replace('src/scripts/equipe/', '') === 'tema.ts' ? 'tema' : f);
  }
  const layout = semComentarios(ler('src/layouts/Equipe.astro'));
  assert.doesNotMatch(layout, /serviceWorker|Notification\b|PushManager/);
});

test('celular: a mensagem de não enviado existe nos scripts e cada fluxo que conclui confere navigator.onLine === false antes', () => {
  assert.equal(MSG_SEM_REDE, 'Não enviado: sem conexão. Nada fica guardado para enviar depois; tente de novo quando a conexão voltar.');
  assert.match(ler('src/scripts/equipe/sem-rede.ts'), /navigator\.onLine === false/);
  for (const f of ['dialogo.ts', 'chamados.ts', 'chamados-lote.ts', 'toast.ts']) {
    const t = ler(`src/scripts/equipe/${f}`);
    assert.match(t, /semConexao\(\)/, f);
    assert.match(t, /MSG_SEM_REDE/, f);
  }
  // Nos diálogos a checagem vem antes de concluir (resultado + evento) e antes de avaliar a reautenticação.
  const d = ler('src/scripts/equipe/dialogo.ts');
  assert.ok(d.indexOf('semConexao()') < d.indexOf("anunciarResultado('ok', dialogo.dataset.eqResultadoOk)"));
  const reauth = d.slice(d.indexOf('function enviarReauth'));
  assert.ok(reauth.indexOf('semConexao()') < reauth.indexOf('avaliarReauth('));
  // Sentinelas que ficam.
  assert.match(d, /P7-SEC-C5/);
  assert.match(d, /const MOTIVO = 'textarea\[name="motivo"\]'/);
});

test('celular: semConexao só bloqueia com navigator.onLine === false', () => {
  const g = globalThis as Record<string, unknown>;
  const original = Object.getOwnPropertyDescriptor(g, 'navigator');
  try {
    for (const [valor, esperado] of [[false, true], [true, false], [undefined, false]] as const) {
      Object.defineProperty(g, 'navigator', { value: { onLine: valor }, configurable: true });
      assert.equal(semConexao(), esperado, String(valor));
    }
  } finally {
    if (original) Object.defineProperty(g, 'navigator', original);
    else delete g.navigator;
  }
});

test('celular: sem innerHTML, set:html nem is:inline nos arquivos novos', () => {
  for (const f of ['src/components/equipe/BarraInferior.astro', 'src/scripts/equipe/barra-inferior.ts', 'src/scripts/equipe/sem-rede.ts', 'src/layouts/Equipe.astro']) {
    assert.doesNotMatch(semComentarios(ler(f)), /innerHTML|outerHTML|insertAdjacentHTML|set:html|document\.write|is:inline/, f);
  }
});

// Revisão de segurança da tela 11 (AUDIT-PLAN011-P11-security.json), reforço do orquestrador.
test('P11-SEC: em enviarMotivo a ordem é reautenticação, P7-SEC-C5, sem rede e só então concluir', () => {
  const d = ler('src/scripts/equipe/dialogo.ts');
  const m = d.slice(d.indexOf('function enviarMotivo'), d.indexOf('function enviarReauth'));
  const pos = ['abrirDialogo(seguinte, botao)', 'P7-SEC-C5', 'semConexao()', "anunciarResultado('ok'"].map((s) => m.indexOf(s));
  assert.ok(pos.every((p) => p >= 0), JSON.stringify(pos));
  assert.deepEqual([...pos].sort((a, b) => a - b), pos);
});
