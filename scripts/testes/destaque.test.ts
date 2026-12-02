// Funções de texto de "Nossa história" (PLAN-009): puras, sem HTML. Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { dividirFrases, extrairContraste } from '../../src/scripts/destaque.ts';
import { dados } from '../../src/data/equipe-historia.ts';

test('destacar foi removido: o grifo/marca-texto não existe mais (decisão do dono)', async () => {
  const mod = await import('../../src/scripts/destaque.ts');
  assert.equal('destacar' in mod, false);
});

test('dividirFrases: separa por ponto final e mantém a pontuação', () => {
  assert.deepEqual(dividirFrases('Primeira frase. Segunda frase: com dois pontos. Terceira.'), [
    'Primeira frase.',
    'Segunda frase: com dois pontos.',
    'Terceira.',
  ]);
  assert.deepEqual(dividirFrases(''), []);
  assert.deepEqual(dividirFrases('Sem ponto'), ['Sem ponto']);
});

test('extrairContraste: lê "25 fontes contra 10" de um texto; sem o padrão, devolve null', () => {
  assert.deepEqual(extrairContraste('As respostas citaram 25 fontes contra 10 sem ela.'), { com: 25, sem: 10 });
  assert.equal(extrairContraste(dados.solucao.eficiencia.texto), null);
  assert.equal(extrairContraste('Sem números aqui.'), null);
  assert.equal(extrairContraste('0 fontes contra 0'), null);
});
