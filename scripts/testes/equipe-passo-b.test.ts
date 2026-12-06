// Passo B (PLAN-011; direção do dono, 04/12/2026): Início e Chamados mais interativos para o Admin e o endurecimento VA-SEC-C9.
// Funções puras (href seguro, seleção em lote, contagem dos chips) e varreduras estáticas. O HTML por visão fica em
// scripts/testes-equipe/equipe-dev.test.ts. Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, listar, semComentarios, textosDe, VISOES } from './equipe-util.ts';
import { hrefSeguro } from '../../src/scripts/equipe/href-seguro.ts';
import { textoSelecionados, estadoDoTodos, alternarSelecao, selecionarVisiveis, textoResultadoLote, textoResultadoLinha } from '../../src/scripts/equipe/chamados-lote.ts';
import { contarPorSituacao } from '../../src/scripts/equipe/chamados.ts';

const PAGINA_INICIO = 'src/equipe/paginas/index.astro';
const PAGINA_CHAMADOS = 'src/equipe/paginas/chamados.astro';
const dadosInicio = (v: string) => JSON.parse(ler(`src/equipe/dados/area-suporte/${v}/inicio.json`));
const dadosChamados = (v: string) => JSON.parse(ler(`src/equipe/dados/area-suporte/${v}/chamados.json`));

// ---- VA-SEC-C9: href seguro --------------------------------------------------------------------------------------------

test('hrefSeguro: aceita só #trecho e /caminho do site', () => {
  assert.equal(hrefSeguro('#kpi-chamados'), '#kpi-chamados');
  assert.equal(hrefSeguro('/equipe/chamados'), '/equipe/chamados');
  assert.equal(hrefSeguro('/equipe/chamados?como=admin&situacao=aberto#conversa'), '/equipe/chamados?como=admin&situacao=aberto#conversa');
  assert.equal(hrefSeguro('/'), '/');
});

test('hrefSeguro: recusa javascript:, //host, /\\host, esquemas, controle, vazio e não-texto', () => {
  const ruins: unknown[] = [
    'javascript:alert(1)', 'JaVaScRiPt:alert(1)', ' javascript:alert(1)', 'data:text/html,<b>x</b>', 'vbscript:x', 'https://evil.example', 'http://evil.example/x',
    '//evil.example', '//evil.example/x', '/\\evil.example', '/\\\\evil.example', '\\evil.example', '/x\\y', '/%09/evil.example'.replace('%09', '\t'),
    '/\t/evil.example', '/\n/evil.example', '/x\u0000y', '/x\u007fy', '/.//evil.example', '/x/..//evil.example', '/%2e//evil.example',
    '#', '#a b', '#"><img src=x onerror=alert(1)>', '#javascript:alert(1)', 'chamados', './chamados', '../x', '?como=admin', '',
    null, undefined, 3, {}, [], true, '/' + 'a'.repeat(3000),
  ];
  for (const x of ruins) assert.equal(hrefSeguro(x), null, JSON.stringify(x));
});

test('VB-SEC-C4: hrefSeguro com %2F%2F e %5C codificados fica no próprio site', () => {
  const base = 'https://orbita.exemplo.com.br/equipe';
  for (const x of ['/%2F%2Fevil.example', '/%2f%2fevil.example/x', '/%5Cevil.example', '/%5c%5cevil.example', '/x/%2F%2Fevil.example']) {
    const s = hrefSeguro(x);
    if (s === null) continue;
    assert.ok(s.startsWith('/') && !s.startsWith('//') && !s.includes('\\'), `${x} -> ${s}`);
    assert.equal(new URL(s, base).origin, 'https://orbita.exemplo.com.br', `${x} -> ${s}`);
  }
});

test('VB-SEC-C6: o link da faixa de conta suspensa em Chamados passa por hrefSeguro', () => {
  const t = semComentarios(ler('src/equipe/paginas/chamados.astro'));
  assert.match(t, /import \{ hrefSeguro \} from '\.\.\/\.\.\/scripts\/equipe\/href-seguro'/);
  assert.ok(!/href=\{comVisao\(atual\.faixa\.link\.href/.test(t), 'href bruto da faixa');
  assert.match(t, /href=\{comVisao\(hrefSeguro\(atual\.faixa\.link\.href\)!/);
});

test('VA-SEC-C9: TabelaDados e CartaoKpi usam hrefSeguro e nunca escrevem o href bruto', () => {
  for (const f of ['src/components/equipe/TabelaDados.astro', 'src/components/equipe/CartaoKpi.astro']) {
    const t = semComentarios(ler(f));
    assert.match(t, /import \{ hrefSeguro \} from '\.\.\/\.\.\/scripts\/equipe\/href-seguro'/, f);
    assert.match(t, /hrefSeguro\(/, f);
  }
  const k = semComentarios(ler('src/components/equipe/CartaoKpi.astro'));
  assert.doesNotMatch(k, /href=\{href\}/, 'CartaoKpi escreve o href bruto');
  const tab = semComentarios(ler('src/components/equipe/TabelaDados.astro'));
  assert.doesNotMatch(tab, /href=\{l\.href\}/, 'TabelaDados escreve o href bruto');
});

test('href-seguro.ts: puro (sem DOM, rede, timer nem armazenamento) e reaproveita caminhoSeguro', () => {
  const t = semComentarios(ler('src/scripts/equipe/href-seguro.ts'));
  assert.match(t, /caminhoSeguro/);
  assert.doesNotMatch(t, /document|window|fetch\(|localStorage|sessionStorage|setTimeout|innerHTML/);
});

// ---- Seleção em lote ---------------------------------------------------------------------------------------------------

test('lote: texto da contagem ("N selecionados"), com singular e zero', () => {
  assert.equal(textoSelecionados(0), '0 selecionados');
  assert.equal(textoSelecionados(1), '1 selecionado');
  assert.equal(textoSelecionados(2), '2 selecionados');
  assert.equal(textoSelecionados(12), '12 selecionados');
  for (const x of [-3, Number.NaN, Number.POSITIVE_INFINITY * 0]) assert.equal(textoSelecionados(x), '0 selecionados');
  assert.equal(textoSelecionados(2.9), '2 selecionados');
});

test('lote: estado do "selecionar todos" (nenhum, alguns, todos)', () => {
  assert.equal(estadoDoTodos(0, 5), 'nenhum');
  assert.equal(estadoDoTodos(2, 5), 'alguns');
  assert.equal(estadoDoTodos(5, 5), 'todos');
  assert.equal(estadoDoTodos(0, 0), 'nenhum');
  assert.equal(estadoDoTodos(3, 0), 'nenhum');
  assert.equal(estadoDoTodos(-1, 4), 'nenhum');
});

test('lote: marcar e desmarcar um id não repete nem muda a lista original; "todos" vale só para os visíveis', () => {
  const base = ['1040'];
  assert.deepEqual(alternarSelecao(base, '1041', true), ['1040', '1041']);
  assert.deepEqual(alternarSelecao(['1040', '1041'], '1041', true), ['1040', '1041']);
  assert.deepEqual(alternarSelecao(['1040', '1041'], '1040', false), ['1041']);
  assert.deepEqual(base, ['1040']);
  const visiveis = ['1040', '1041'];
  assert.deepEqual(selecionarVisiveis(['1099'], visiveis, true), ['1099', '1040', '1041']);
  assert.deepEqual(selecionarVisiveis(['1099', '1040', '1041'], visiveis, false), ['1099']);
});

test('lote: o resultado de exemplo diz que nada foi alterado, com plural e nome', () => {
  assert.equal(textoResultadoLote('resolver', 1, ''), 'Exemplo: 1 chamado seria marcado como resolvido. Nada foi alterado de verdade.');
  assert.equal(textoResultadoLote('resolver', 3, ''), 'Exemplo: 3 chamados seriam marcados como resolvidos. Nada foi alterado de verdade.');
  assert.equal(textoResultadoLote('atribuir', 2, 'Cecília Prado'), 'Exemplo: 2 chamados seriam atribuídos a Cecília Prado. Nada foi alterado de verdade.');
  assert.match(textoResultadoLote('atribuir', 1, 'Bruno Tavares'), /^Exemplo: 1 chamado seria atribuído a Bruno Tavares\./);
  assert.equal(textoResultadoLinha('1041', 'cecilia', 'Cecília Prado'), 'Exemplo: o chamado 1041 ficaria com Cecília Prado. Nada foi alterado de verdade.');
  assert.match(textoResultadoLinha('1040', 'sem', 'Sem responsável'), /ficaria sem responsável/);
  for (const t of [textoResultadoLote('resolver', 2, ''), textoResultadoLinha('1', 'sem', '')]) assert.ok(t.length <= 240, 'cabe num aviso');
});

test('chips: contagem por situação respeita IA e responsável; "todas" é o total; valor desconhecido não entra', () => {
  const linhas = [
    { situacao: 'aberto', ia: 'claude', responsavel: 'sem' },
    { situacao: 'aberto', ia: 'chatgpt', responsavel: 'cecilia' },
    { situacao: 'resolvido', ia: 'claude', responsavel: 'cecilia' },
    { situacao: 'estranha', ia: 'claude', responsavel: 'cecilia' },
  ];
  const valores = ['todas', 'aberto', 'resolvido', 'fechado'];
  assert.deepEqual(contarPorSituacao(linhas, valores, { situacao: 'todas', ia: 'todas', resp: 'todos' }), { todas: 4, aberto: 2, resolvido: 1, fechado: 0 });
  assert.deepEqual(contarPorSituacao(linhas, valores, { situacao: 'aberto', ia: 'claude', resp: 'todos' }), { todas: 3, aberto: 1, resolvido: 1, fechado: 0 });
  assert.deepEqual(contarPorSituacao([], valores, { situacao: 'todas', ia: 'todas', resp: 'todos' }), { todas: 0, aberto: 0, resolvido: 0, fechado: 0 });
});

test('chips: nos dados de exemplo a soma das 5 situações é o total de "todas" (nenhum chamado fora da lista)', () => {
  for (const v of VISOES) {
    const d = dadosChamados(v);
    const valores = d.filtros.situacao.map((o: { valor: string }) => o.valor);
    const c = contarPorSituacao(d.chamados, valores, { situacao: 'todas', ia: 'todas', resp: 'todos' });
    assert.equal(c.todas, d.chamados.length, v);
    assert.equal(valores.slice(1).reduce((n: number, k: string) => n + c[k], 0), c.todas, v);
  }
});

// ---- Dados: o que cada visão tem ----------------------------------------------------------------------------------------

test('passo B: só o JSON do Admin tem o gráfico, os atalhos e a lista da equipe; os outros nem têm as chaves', () => {
  for (const v of ['suporte', 'financeiro']) {
    const bruto = ler(`src/equipe/dados/area-suporte/${v}/inicio.json`) + ler(`src/equipe/dados/area-suporte/${v}/chamados.json`);
    assert.doesNotMatch(bruto, /"graficos"\s*:|"atalhos"\s*:|"equipe"\s*:|Chamados por dia|Atalhos do admin|\/equipe\/admin/, v);
  }
  const a = dadosInicio('admin');
  assert.ok(a.graficos.semana.categorias.length === 7 && a.graficos.mes.categorias.length === 30);
  for (const g of [a.graficos.semana, a.graficos.mes]) {
    assert.deepEqual(g.series.map((s: { nome: string }) => s.nome), ['Abertos', 'Resolvidos']);
    for (const s of g.series) assert.equal(s.valores.length, g.categorias.length);
  }
  assert.deepEqual(a.atalhos.itens.map((i: { href: string }) => i.href), ['/equipe/admin/painel', '/equipe/admin/clientes', '/equipe/admin/auditoria']);
  assert.ok(dadosChamados('admin').equipe.length >= 2);
});

test('passo B: cada número tem variação e minigráfico com os próprios números da visão (suporte não ganhou nenhum a mais)', () => {
  for (const v of VISOES) {
    for (const n of dadosInicio(v).numeros) {
      assert.equal(typeof n.delta.valor, 'number', `${v}/${n.id}`);
      assert.match(n.delta.contra, /^vs\. /);
      assert.ok(['subir', 'descer', 'neutro'].includes(n.delta.melhorQuando));
      assert.equal(n.serie.valores.length, n.serie.rotulos.length);
      assert.ok(n.serie.valores.length >= 5);
    }
  }
  assert.deepEqual(dadosInicio('suporte').numeros.map((n: { id: string }) => n.id), ['abertos', 'espera']);
});

test('passo B: os dados novos são só de exemplo (e-mails @exemplo.com.br, sem CPF/CNPJ, texto simples)', () => {
  for (const v of VISOES) {
    for (const t of [...textosDe(dadosInicio(v)), ...textosDe(dadosChamados(v))]) {
      assert.doesNotMatch(t, /(?<!\d)\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)|(?<!\d)\d{2}\.?\d{3}\.?\d{3}\/?\d{4}-?\d{2}(?!\d)/, `${v}: parece CPF ou CNPJ`);
    }
    for (const arq of ['inicio', 'chamados']) {
      for (const e of ler(`src/equipe/dados/area-suporte/${v}/${arq}.json`).match(/[\w.+-]+@[\w.-]+/g) ?? []) assert.match(e, /@exemplo\.com\.br$/);
    }
  }
});

// ---- Varreduras estáticas ------------------------------------------------------------------------------------------------

test('passo B: os arquivos novos existem e o script de lote só escreve texto e não usa rede, timer nem armazenamento', () => {
  for (const f of ['src/scripts/equipe/href-seguro.ts', 'src/scripts/equipe/chamados-lote.ts']) assert.equal(listar(f).length, 1, f);
  const t = semComentarios(ler('src/scripts/equipe/chamados-lote.ts'));
  assert.doesNotMatch(t, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|set:html|\beval\(|new Function/);
  assert.doesNotMatch(t, /fetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon|setInterval|setTimeout|requestAnimationFrame|localStorage|sessionStorage/);
  assert.match(t, /\.textContent =/);
  assert.match(t, /mostrarToast\(/);
});

test('passo B: Início usa CartaoKpi e TabelaDados, e o gráfico e os atalhos só dentro de SoPara do Admin', () => {
  const t = ler(PAGINA_INICIO);
  assert.match(t, /<CartaoKpi\b/);
  assert.match(t, /<TabelaDados\b[^>]*ordenavel filtroRapido/);
  assert.match(t, /<a class="eq-num" href=\{[^}]*\} aria-label=\{[^}]*\} data-numero=\{n\.id\} slot="link">/);
  const adm = t.slice(t.indexOf('<SoPara para="admin">'), t.indexOf('</SoPara>'));
  for (const marca of ['<GraficoBarras', '<Abas', 'ini-at-t', 'dados.atalhos']) assert.ok(adm.includes(marca), `${marca} fora do SoPara do Admin`);
  const fora = t.replace(adm, '');
  assert.doesNotMatch(fora, /<GraficoBarras|<Abas\b|dados\.atalhos/);
  assert.match(t, /hrefSeguro\(/);
  assert.doesNotMatch(semComentarios(t), /<script|is:inline|set:html|innerHTML|setTimeout|setInterval|fetch\(/i);
});

test('passo B: em Chamados, caixas, barra de lote e responsável por linha ficam só em SoPara do Admin', () => {
  const t = ler(PAGINA_CHAMADOS);
  const blocos = [...t.matchAll(/<SoPara para="admin">[\s\S]*?<\/SoPara>/g)].map((m) => m[0]).join('\n');
  for (const marca of ['data-eq-lote ', 'data-eq-sel-todos', 'data-eq-sel ', 'data-eq-linha-resp', 'data-eq-lote-atribuir', 'data-eq-lote-resolver', 'Atribuir a…', 'Marcar como resolvido', 'data-eq-lote-aviso']) {
    assert.ok(blocos.includes(marca), `${marca} fora do SoPara do Admin`);
  }
  const fora = t.replace(/<SoPara para="admin">[\s\S]*?<\/SoPara>/g, '');
  assert.doesNotMatch(fora, /data-eq-lote-atribuir|data-eq-sel|data-eq-linha-resp|type="checkbox"/);
  // O atributo que liga o lote na seção só existe para o Admin.
  assert.match(t, /data-eq-lote-raiz=\{ehAdmin \? '' : undefined\}/);
  assert.match(t, /aria-label="Selecionar todos os chamados visíveis"/);
  assert.match(t, /aria-label=\{`Responsável pelo chamado \$\{c\.id\}`\}/);
  assert.match(t, /aria-label=\{`Selecionar o chamado \$\{c\.id\}`\}/);
  assert.match(t, /aria-label="Ações em lote"/);
  assert.match(t, /<label for="ch-lote-quem">Atribuir a…<\/label>/);
  assert.match(t, /aria-live="polite" data-eq-lote-aviso/);
  assert.match(t, /class="eq-chip" href=\{hrefDe\(\{ situacao: o\.valor \}\)\}/);
});

test('passo B: o CSS novo não tem hex (só tokens) e a moldura liga a ordenação das tabelas', () => {
  const css = ler('src/styles/equipe.css');
  const trecho = css.slice(css.indexOf('Passo B (PLAN-011)'));
  assert.ok(trecho.length > 100, 'bloco do passo B não achado');
  assert.deepEqual(trecho.match(/#[0-9a-fA-F]{3,8}\b/g) ?? [], []);
  assert.match(semComentarios(ler('src/layouts/Equipe.astro')), /iniciarTabelas\(\)/);
});
