// ComparativoTarefas (PLAN-009-REMEDIATION, R5b): lógica pura do "até 10x" interativo e regras de design do componente.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { valorNoProgresso, larguraPercentual, rotuloDoValor, passosDaContagem } from '../../src/scripts/comparativo-tarefas.ts';
import { dados } from '../../src/data/equipe-historia.ts';

const lerFonte = (caminho: string) => readFileSync(new URL(`../../${caminho}`, import.meta.url), 'utf8');
const escala = dados.solucao.comparativo.escala;

test('a contagem começa em 1, termina em 10 e nunca passa de 10 (nem de progresso fora de 0..1)', () => {
  assert.equal(valorNoProgresso(escala, 0), 1);
  assert.equal(valorNoProgresso(escala, 1), 10);
  assert.equal(valorNoProgresso(escala, 5), 10);
  assert.equal(valorNoProgresso(escala, -3), 1);
  assert.equal(valorNoProgresso(escala, Number.NaN), 1);
  for (let i = 0; i <= 100; i++) {
    const v = valorNoProgresso(escala, i / 100);
    assert.ok(v >= 1 && v <= 10, `valor ${v} fora de 1..10`);
  }
});

test('a contagem é crescente (não decresce) e os passos cobrem 1 a 10', () => {
  const passos = passosDaContagem(escala);
  assert.equal(passos[0], 1);
  assert.equal(passos[passos.length - 1], 10);
  for (let i = 1; i < passos.length; i++) assert.ok(passos[i] >= passos[i - 1]);
});

test('largura da barra: 1x vale um décimo, 10x vale 100%, e nunca passa de 100%', () => {
  assert.equal(larguraPercentual(escala, 1), 10);
  assert.equal(larguraPercentual(escala, 10), 100);
  assert.equal(larguraPercentual(escala, 99), 100);
  assert.equal(larguraPercentual(escala, 0), 0);
});

test('o rótulo mostra "até" só no valor final', () => {
  assert.equal(rotuloDoValor(escala, 4), '4x');
  assert.equal(rotuloDoValor(escala, 10), 'até 10x');
});

test('a mesma escala vale nas 4 tarefas (nenhuma tarefa traz escala ou número próprio)', () => {
  const c = dados.solucao.comparativo;
  assert.equal(c.tarefas.length, 4);
  for (const t of c.tarefas) {
    assert.equal('escala' in t, false, t.id);
    assert.deepEqual(Object.keys(t).sort(), ['descricao', 'id', 'rotulo'], t.id);
  }
});

const componente = lerFonte('src/components/ComparativoTarefas.astro');
const estilo = componente.slice(componente.indexOf('<style'));

test('componente: sem set:html/innerHTML e sem número de ganho literal (vem de dados.solucao.comparativo)', () => {
  assert.doesNotMatch(componente, /set:html|innerHTML/);
  assert.doesNotMatch(lerFonte('src/scripts/comparativo-tarefas.ts'), /innerHTML|insertAdjacentHTML/);
  assert.doesNotMatch(componente, /\b\d+\s?x\b(?!\s*[:;)])/, 'sem "10x" literal no componente');
});

test('componente: CSS sem hex, sem sombra, sem transform de hover; só tokens', () => {
  assert.ok(estilo.startsWith('<style'), 'componente tem <style>');
  assert.doesNotMatch(estilo, /#[0-9a-fA-F]{3,8}\b/);
  assert.doesNotMatch(estilo, /box-shadow|text-shadow|rotate|perspective|skew/);
  assert.match(estilo, /var\(--brand\)/);
  assert.match(estilo, /var\(--ease-out\)/);
  assert.match(estilo, /tabular-nums/);
  assert.match(estilo, /min-height:\s*44px/);
});

test('componente: prefers-reduced-motion presente, movimento só com html.anim, e nada some sem JS', () => {
  assert.match(estilo, /prefers-reduced-motion:\s*reduce/);
  assert.match(estilo, /:global\(html\.anim\)|\.anim\b/);
  assert.doesNotMatch(estilo, /\bopacity:\s*0\b|visibility:\s*hidden|display:\s*none/, 'sem JS nada pode ficar escondido');
});

test('componente: fieldset com rádios nativos, tabela equivalente com caption, aria-live e visual aria-hidden', () => {
  assert.match(componente, /<fieldset/);
  assert.match(componente, /<legend/);
  assert.match(componente, /type="radio"/);
  assert.match(componente, /<table/);
  assert.match(componente, /<caption/);
  assert.match(componente, /aria-live="polite"/);
  assert.match(componente, /aria-hidden="true"/);
  assert.match(componente, /checked=\{/);
});

test('script do componente usa só textContent/style.setProperty e as quebras do design (560/768/960)', () => {
  assert.match(componente, /textContent/);
  assert.doesNotMatch(componente, /insertAdjacentHTML|outerHTML/);
  for (const m of estilo.matchAll(/@media[^{]*?(\d+)px/g)) {
    assert.ok(['560', '768', '960'].includes(m[1]), `quebra fora do padrão: ${m[1]}px`);
  }
});
