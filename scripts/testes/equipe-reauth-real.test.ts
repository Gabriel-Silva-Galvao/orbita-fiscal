// Reautenticação com sessão real (PLAN-012, C0, ARES-QA-097). Rodar: npm run test:site
// Com sessão real (data-real) nenhuma tela mostra campo de senha nem de código ainda: a ligação real vem nas telas 6 e 7 (C4/C7).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, semComentarios } from './equipe-util.ts';

const dlg = ler('src/components/equipe/DialogoReauth.astro');
const corpo = dlg.replace(/^---[\s\S]*?\n---\n/, '');

test('DialogoReauth: o ramo de sessão real não tem campo de senha nem de código, mostra o aviso e o botão Confirmar desligado', () => {
  assert.match(dlg, /locals as Record<string, unknown>\)\.eqReal !== false/, 'o componente não falha fechado');
  assert.match(ler('src/layouts/Equipe.astro'), /\.eqReal = real;/, 'a moldura não grava o modo');
  assert.doesNotMatch(dlg, /equipe-api/, 'o componente não importa equipe-api (lista exata de importadores)');
  assert.match(dlg, /A confirmação com senha ainda não está ligada nesta tela\./);
  const real = corpo.indexOf('real ? ('), exemplo = corpo.indexOf(') : (');
  assert.ok(real >= 0 && exemplo > real, 'sem ramo real seguido do ramo de exemplo');
  const ramoReal = corpo.slice(corpo.indexOf('real ? ('), corpo.indexOf(') : ('));
  assert.ok(ramoReal.length > 40, 'ramo real não encontrado');
  assert.doesNotMatch(ramoReal, /type="password"|<input|name="senha"|name="codigo"|data-eq-codigo/i);
  assert.match(ramoReal, /A confirmação com senha ainda não está ligada nesta tela\./);
  assert.match(ramoReal, /<button[^>]*\bdisabled\b[^>]*>Confirmar<\/button>/);
  assert.match(ramoReal, /<button[^>]*type="submit"[^>]*\bdisabled\b|<button[^>]*\bdisabled\b[^>]*type="submit"/);
});

test('DialogoReauth: o ramo de exemplo continua como era (senha, código, nota do código de exemplo)', () => {
  const ramoExemplo = corpo.slice(corpo.indexOf(') : ('));
  assert.match(ramoExemplo, /type="password"/);
  assert.match(ramoExemplo, /data-eq-codigo/);
  assert.match(ramoExemplo, /Neste exemplo vale o código/);
});

test('dialogo.ts falha fechado: sem campo de senha ou de código a reautenticação não conclui nem fecha o motivo', () => {
  const js = semComentarios(ler('src/scripts/equipe/dialogo.ts'));
  const f = js.slice(js.indexOf('function enviarReauth'), js.indexOf('let ligado'));
  assert.match(f, /if \(!senha \|\| !codigo\) return;/);
  assert.ok(f.indexOf('if (!senha || !codigo) return;') < f.indexOf('avaliarReauth'), 'a guarda vem antes da avaliação');
  assert.ok(f.indexOf('if (!senha || !codigo) return;') < f.indexOf('anunciarResultado'), 'a guarda vem antes do resultado');
  // Motivo com passo seguinte ausente da página: para, nunca conclui (P7-SEC-C5).
  assert.match(js, /if \(form\.dataset\.eqSeguinte\) \{[\s\S]*?Não foi possível pedir a confirmação[\s\S]*?return;/);
});

test('controle: o ramo real do componente não pode conter o campo (sintético com password falha a mesma regra)', () => {
  const regra = /type="password"|<input|name="senha"|name="codigo"|data-eq-codigo/i;
  assert.match('<input type="PASSWORD">', regra);
  assert.match('<INPUT name="codigo">', regra);
});
