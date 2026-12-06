// Peças compartilhadas do visual de dashboard, passo A (PLAN-011; direção do dono, 04/12/2026). Rodar: npm run test:site
// Funções puras (ordenação por data, filtro rápido, abas, gráfico, toast, ficha) e varreduras estáticas dos arquivos novos.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, listar, semComentarios } from './equipe-util.ts';
import { comparar, ordenar } from '../../src/scripts/equipe/tabela.ts';
import { normalizar, corresponde, textoContagem } from '../../src/scripts/equipe/filtro-rapido.ts';
import { proximaAba } from '../../src/scripts/equipe/abas.ts';
import {
  eixoLinear, escalar, caminhoLinha, caminhoArea, caminhoBarra, geometriaBarras, indiceMaisProximo, proximoIndice, posicaoDica, lerLista, textoDelta, tomDoDelta,
} from '../../src/scripts/equipe/grafico.ts';
import { tomValido, textoToast, limitarFila, MAX_TOASTS } from '../../src/scripts/equipe/toast.ts';
import { valorAria } from '../../src/scripts/equipe/lateral.ts';
import { textoParaCopiar, mensagemCopia, rotuloExpandir } from '../../src/scripts/equipe/ficha-cliente.ts';

const NOVOS_TS = ['grafico', 'abas', 'filtro-rapido', 'toast', 'lateral', 'ficha-cliente', 'tabela'].map((n) => `src/scripts/equipe/${n}.ts`);
const NOVOS_ASTRO = ['CartaoKpi', 'Sparkline', 'GraficoBarras', 'Abas', 'TabelaDados', 'FiltroRapido', 'Toasts', 'FichaCliente'].map((n) => `src/components/equipe/${n}.astro`);

// ---- Ordenação ----------------------------------------------------------------------------------------------------------

test('ordenação por data: ISO em ordem cronológica, inválida antes de todas, estável nos empates', () => {
  assert.ok(comparar('2026-01-02', '2026-03-12', 'data') < 0);
  assert.ok(comparar('2026-11-09', '2026-03-12', 'data') > 0);
  assert.equal(comparar('2026-03-12', '2026-03-12', 'data'), 0);
  assert.ok(comparar('lixo', '2026-03-12', 'data') < 0);
  const itens = [{ d: '2026-05-18', n: 1 }, { d: '2026-01-02', n: 2 }, { d: '2026-05-18', n: 3 }];
  assert.deepEqual(ordenar(itens, (x) => x.d, 'data', 'ascending').map((x) => x.n), [2, 1, 3]);
  assert.deepEqual(ordenar(itens, (x) => x.d, 'data', 'descending').map((x) => x.n), [1, 3, 2]);
});

test('ordenação por texto usa a ordem do português e por número é numérica', () => {
  assert.deepEqual(ordenar(['Zilda', 'Ágata', 'Abel', 'Ítalo'], (x) => x, 'texto', 'ascending'), ['Abel', 'Ágata', 'Ítalo', 'Zilda']);
  assert.deepEqual(ordenar(['9', '1042', '128'], (x) => x, 'numero', 'ascending'), ['9', '128', '1042']);
});

// ---- Filtro rápido ------------------------------------------------------------------------------------------------------

test('filtro rápido: sem acento nem caixa, todas as palavras, vazio casa com tudo', () => {
  assert.equal(normalizar('  Órbita   Fiscal '), 'orbita fiscal');
  assert.ok(corresponde('Heloísa Ramos heloisa.ramos@exemplo.com.br', 'HELOISA ramos'));
  assert.ok(corresponde('Heloísa Ramos', ''));
  assert.ok(corresponde('Heloísa Ramos', '   '));
  assert.ok(!corresponde('Heloísa Ramos', 'heloisa souza'));
  assert.ok(!corresponde('Prata', 'ouro'));
  assert.equal(textoContagem(3, 6), '3 de 6');
});

// ---- Abas ---------------------------------------------------------------------------------------------------------------

test('abas: setas dão a volta, Home e End vão às pontas, outra tecla é ignorada', () => {
  assert.equal(proximaAba(0, 'ArrowRight', 4), 1);
  assert.equal(proximaAba(3, 'ArrowRight', 4), 0);
  assert.equal(proximaAba(0, 'ArrowLeft', 4), 3);
  assert.equal(proximaAba(2, 'Home', 4), 0);
  assert.equal(proximaAba(1, 'End', 4), 3);
  for (const t of ['Enter', ' ', 'a', 'Tab', '']) assert.equal(proximaAba(1, t, 4), null);
  assert.equal(proximaAba(0, 'ArrowRight', 0), null);
});

// ---- Gráficos: escala e geometria ----------------------------------------------------------------------------------------

test('eixo: números redondos a partir de 0, cobre o máximo, nunca negativo', () => {
  assert.deepEqual(eixoLinear(18).ticks, [0, 5, 10, 15, 20]);
  assert.equal(eixoLinear(18).max, 20);
  assert.deepEqual(eixoLinear(0), { max: 1, passo: 1, ticks: [0, 1] });
  assert.deepEqual(eixoLinear(-5).ticks, [0, 1]);
  assert.equal(eixoLinear(Number.NaN).max, 1);
  for (const m of [3, 7, 41, 96, 1042, 12345]) {
    const e = eixoLinear(m);
    assert.ok(e.max >= m, `max ${e.max} cobre ${m}`);
    assert.equal(e.ticks[0], 0);
    assert.equal(e.ticks.at(-1), e.max);
  }
});

test('escala linear: pontas, meio e domínio vazio', () => {
  assert.equal(escalar(0, 0, 20, 232, 12), 232);
  assert.equal(escalar(20, 0, 20, 232, 12), 12);
  assert.equal(escalar(10, 0, 20, 232, 12), 122);
  assert.equal(escalar(5, 3, 3, 40, 8), 40);
});

test('caminhos SVG: linha, área e barra com topo arredondado e base reta', () => {
  assert.equal(caminhoLinha([0, 10], [5, 6.26]), 'M0 5L10 6.3');
  assert.equal(caminhoLinha([], []), '');
  assert.ok(caminhoArea([0, 10], [5, 6], 40).endsWith('L10 40L0 40Z'));
  assert.equal(caminhoArea([], [], 40), '');
  assert.equal(caminhoBarra(10, 20, 24, 100, 4), 'M10 120V24a4 4 0 0 1 4 -4H30a4 4 0 0 1 4 4V120Z');
  assert.equal(caminhoBarra(10, 20, 24, 0, 4), '', 'valor 0 não desenha');
  assert.match(caminhoBarra(0, 0, 4, 2, 4), /a2 2 /, 'raio limitado à altura e à metade da largura');
});

test('barras agrupadas: no máximo 24 px, 2 px entre barras, grupo centrado na banda', () => {
  const g = geometriaBarras(4, 2, 588, 40);
  assert.equal(g.banda, 147);
  assert.equal(g.larguraBarra, 24);
  assert.equal(g.espaco, 2);
  assert.equal(g.inicioGrupo(0), 40 + (147 - (2 * 24 + 2)) / 2);
  assert.equal(g.inicioGrupo(1) - g.inicioGrupo(0), 147);
  const estreito = geometriaBarras(30, 2, 300);
  assert.ok(estreito.larguraBarra >= 1 && estreito.larguraBarra < 24);
  assert.ok(2 * estreito.larguraBarra + 2 <= estreito.banda, 'cabe na banda');
});

test('dica do gráfico: ponto mais próximo, teclado sem dar a volta, posição dentro da área', () => {
  assert.equal(indiceMaisProximo(12, [0, 10, 20]), 1);
  assert.equal(indiceMaisProximo(15, [0, 10, 20]), 1, 'empate fica com o primeiro');
  assert.equal(indiceMaisProximo(5, []), -1);
  assert.equal(proximoIndice(null, 'ArrowRight', 5), 0);
  assert.equal(proximoIndice(null, 'ArrowLeft', 5), 4);
  assert.equal(proximoIndice(4, 'ArrowRight', 5), 4);
  assert.equal(proximoIndice(0, 'ArrowLeft', 5), 0);
  assert.equal(proximoIndice(2, 'Home', 5), 0);
  assert.equal(proximoIndice(2, 'End', 5), 4);
  assert.equal(proximoIndice(2, 'Escape', 5), null);
  assert.equal(proximoIndice(0, 'ArrowRight', 0), null);
  assert.equal(posicaoDica(5, 300, 120), 60);
  assert.equal(posicaoDica(295, 300, 120), 240);
  assert.equal(posicaoDica(150, 300, 120), 150);
  assert.equal(posicaoDica(10, 100, 200), 50);
});

test('lerLista: só lista de textos; JSON ruim, objeto, número e mistura viram vazio ou só os textos', () => {
  assert.deepEqual(lerLista('["a","b"]'), ['a', 'b']);
  assert.deepEqual(lerLista('["a",1,null,"b"]'), ['a', 'b']);
  for (const x of ['', null, undefined, '{', '{"a":1}', '1', '"a"', 'javascript:1']) assert.deepEqual(lerLista(x), []);
  assert.equal(lerLista(JSON.stringify(Array.from({ length: 40 }, (_, i) => String(i)))).length, 12);
});

test('variação do KPI: seta e palavra além da cor; "melhor quando" decide só o tom', () => {
  assert.deepEqual(textoDelta(12.5), { sentido: 'alta', seta: '▲', palavra: 'Subiu', texto: '+12,5%' });
  assert.deepEqual(textoDelta(-2.1), { sentido: 'queda', seta: '▼', palavra: 'Caiu', texto: '−2,1%' });
  assert.deepEqual(textoDelta(0), { sentido: 'estavel', seta: '■', palavra: 'Estável', texto: '0%' });
  assert.equal(textoDelta(Number.NaN).sentido, 'estavel');
  assert.equal(textoDelta(8).texto, '+8%');
  assert.equal(tomDoDelta('alta', 'descer'), 'ruim');
  assert.equal(tomDoDelta('queda', 'descer'), 'bom');
  assert.equal(tomDoDelta('alta', 'subir'), 'bom');
  assert.equal(tomDoDelta('queda', 'subir'), 'ruim');
  assert.equal(tomDoDelta('alta', 'neutro'), 'neutro');
  assert.equal(tomDoDelta('estavel', 'subir'), 'neutro');
});

// ---- Toast, menu lateral, ficha -----------------------------------------------------------------------------------------

test('toast: tom por lista fechada, texto só string de até 240 caracteres, fila de no máximo 4', () => {
  for (const t of ['ok', 'erro', 'info']) assert.equal(tomValido(t), t);
  for (const x of ['OK', 'success', '', null, undefined, 1, {}, '<img onerror=1>']) assert.equal(tomValido(x), 'info');
  assert.equal(textoToast('  oi  '), 'oi');
  assert.equal(textoToast('a'.repeat(500)).length, 240);
  for (const x of [null, undefined, 1, {}, []]) assert.equal(textoToast(x), '');
  assert.equal(MAX_TOASTS, 4);
  assert.deepEqual(limitarFila([1, 2, 3]), { manter: [1, 2, 3], descartar: [] });
  assert.deepEqual(limitarFila([1, 2, 3, 4, 5, 6]), { manter: [3, 4, 5, 6], descartar: [1, 2] });
});

test('menu lateral: aria-expanded é o contrário de recolhido; o estado não é guardado', () => {
  assert.equal(valorAria(false), 'true');
  assert.equal(valorAria(true), 'false');
  assert.doesNotMatch(semComentarios(ler('src/scripts/equipe/lateral.ts')), /localStorage|sessionStorage|cookie/);
});

test('ficha do cliente: copiar só texto, até 254 caracteres; mensagens e rótulo de expandir', () => {
  assert.equal(textoParaCopiar('  a@exemplo.com.br '), 'a@exemplo.com.br');
  assert.equal(textoParaCopiar('x'.repeat(400)).length, 254);
  for (const x of [null, undefined, 3, {}]) assert.equal(textoParaCopiar(x), '');
  assert.equal(mensagemCopia(true, 'E-mail'), 'E-mail copiado.');
  assert.match(mensagemCopia(false, 'Id'), /Ctrl\+C/);
  assert.equal(rotuloExpandir(true), 'Recolher tudo');
  assert.equal(rotuloExpandir(false), 'Expandir tudo');
});

// ---- Varreduras estáticas -----------------------------------------------------------------------------------------------

test('dashboard: os arquivos novos existem', () => {
  for (const f of [...NOVOS_TS, ...NOVOS_ASTRO]) assert.equal(listar(f).length, 1, `${f} não existe`);
});

test('dashboard: nenhum script novo escreve HTML, usa rede, timer, eval ou armazenamento', () => {
  for (const f of NOVOS_TS) {
    const t = semComentarios(ler(f));
    assert.doesNotMatch(t, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|set:html/, `${f}: API de HTML`);
    assert.doesNotMatch(t, /fetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon/, `${f}: rede`);
    assert.doesNotMatch(t, /setInterval|setTimeout|requestAnimationFrame/, `${f}: timer`);
    assert.doesNotMatch(t, /\beval\(|new Function|localStorage|sessionStorage/, `${f}: eval ou armazenamento`);
  }
});

test('dashboard: componentes novos sem set:html, sem is:inline, sem script nem style inline, com os rótulos obrigatórios', () => {
  for (const f of NOVOS_ASTRO) assert.doesNotMatch(semComentarios(ler(f)), /set:html|is:inline|<script|\sstyle=/i, f);
  assert.match(ler('src/components/equipe/GraficoBarras.astro'), /Ver como tabela/);
  assert.match(ler('src/components/equipe/Sparkline.astro'), /Ver como tabela/);
  assert.match(ler('src/components/equipe/FiltroRapido.astro'), /Filtrar nesta lista/);
  assert.match(ler('src/components/equipe/Toasts.astro'), /role="status"/);
  assert.match(ler('src/components/equipe/Abas.astro'), /role="tablist"/);
});

test('dashboard: o CSS da equipe tem hex só no bloco 1 (antes da seção 2) e ele traz os tokens de série', () => {
  const css = ler('src/styles/equipe.css');
  const corte = css.indexOf(' * 2. Base, densidade');
  assert.ok(corte > 0, 'marca da seção 2 não achada');
  const RE = /#[0-9a-fA-F]{3,8}\b/g;
  assert.deepEqual(css.slice(corte).match(RE) ?? [], [], 'hex depois do bloco 1');
  assert.ok((css.slice(0, corte).match(RE) ?? []).length >= 14, 'o bloco 1 deveria ter 3 cores de situação e 2 de série, em claro e escuro');
  assert.match(css.slice(0, corte), /--serie-1:[\s\S]*--serie-2:/);
});

test('dashboard: o CSS não usa sombra colorida nem redefine os tokens do site (padrão da Órbita)', () => {
  const css = ler('src/styles/equipe.css');
  assert.doesNotMatch(css, /box-shadow:[^;]*(rgb|#)/, 'sombra com cor própria');
  assert.doesNotMatch(css, /(^|\n)\s*--(bg|surface|ink|brand|mute|line|line-strong|soft|on-brand):/, 'token do site redefinido na equipe');
});

test('dashboard: o seletor de tema continua Sistema, Claro e Escuro com a chave of-theme', () => {
  const s = ler('src/components/equipe/SeletorTema.astro');
  for (const v of ['auto', 'light', 'dark']) assert.match(s, new RegExp(`value="${v}"`));
  assert.match(ler('src/scripts/equipe/tema.ts'), /const CHAVE = 'of-theme'/);
});

test('dashboard: o frame tem o botão do menu recolhível com aria-expanded', () => {
  const l = ler('src/layouts/Equipe.astro');
  assert.match(l, /data-eq-lateral-alternar aria-expanded="true"/);
  assert.match(l, /data-eq-lateral-raiz/);
});
