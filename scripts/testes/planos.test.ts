// PLAN-009 F1: vitrine com Demo, preço mínimo só dos pagos e comparação completa. Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { vitrine, planList, planoDemo, aPartirDe, comparacao, ORDEM_PAGOS, upgradeDe } from '../../src/data/plans.ts';

test('vitrine(true) = Demo, Bronze, Prata, Ouro; vitrine(false) sem Demo', () => {
  assert.deepEqual(vitrine(true).map((p) => p.slug), ['demo', 'bronze', 'prata', 'ouro']);
  assert.deepEqual(vitrine(false).map((p) => p.slug), ['bronze', 'prata', 'ouro']);
});

test('planList, upgradeDe e ORDEM_PAGOS continuam só com os pagos', () => {
  assert.deepEqual(planList.map((p) => p.slug), ['bronze', 'prata', 'ouro']);
  assert.deepEqual([...ORDEM_PAGOS], ['bronze', 'prata', 'ouro']);
  assert.deepEqual(upgradeDe, { bronze: 'prata', prata: 'ouro' });
});

test('aPartirDe é R$ 19,90 (o Demo fica fora) e nunca "R$ 0"', () => {
  assert.equal(aPartirDe, 'R$ 19,90');
  assert.ok(!aPartirDe.includes('R$ 0'));
});

test('o Demo é grátis por 7 dias, sem cartão, e não carrega preço em centavos', () => {
  assert.equal(planoDemo.slug, 'demo');
  assert.equal(planoDemo.name, 'Demo');
  assert.equal(planoDemo.preco, 'Grátis por 7 dias');
  assert.ok(planoDemo.items.some((i) => /cart/i.test(i.text)));
});

test('toda linha de comparacao tem valor para todo plano da vitrine', () => {
  const slugs = vitrine(true).map((p) => p.slug);
  for (const g of comparacao) {
    for (const l of g.linhas) {
      for (const s of slugs) assert.ok(s in l.valores && l.valores[s] !== undefined, `${l.nome} sem valor para ${s}`);
    }
  }
});

test('Duração, Aparelhos, Cartão e Reembolso têm o valor certo no Demo e nos pagos', () => {
  const linha = (nome: string) => comparacao.flatMap((g) => g.linhas).find((l) => l.nome.startsWith(nome))!;
  assert.equal(linha('Duração').valores.demo, '7 dias');
  for (const p of ORDEM_PAGOS) assert.equal(linha('Duração').valores[p], 'mensal');
  assert.equal(linha('Aparelhos conectados').valores.demo, '1');
  assert.deepEqual(linha('Aparelhos conectados').confirmar, ['demo']);
  for (const p of ORDEM_PAGOS) assert.equal(linha('Aparelhos conectados').valores[p], '2');
  assert.equal(linha('Cartão, Pix ou boleto').valores.demo, 'não precisa');
  assert.equal(linha('Reembolso').valores.demo, 'não se aplica');
});

test('nenhum campo ainda indefinido virou número sem decisão (DN-07)', () => {
  const linha = (nome: string) => comparacao.flatMap((g) => g.linhas).find((l) => l.nome === nome)!;
  // Limite de consultas: nenhum plano, Demo incluído, tem número.
  for (const s of ['demo', ...ORDEM_PAGOS] as const) assert.equal(linha('Consultas por mês').valores[s], 'definir');
  for (const nome of ['Recursos do Prata', 'Alertas por tema', 'Resumo semanal por área', 'Acesso antecipado às novidades']) {
    assert.equal(linha(nome).valores.demo, 'definir', `${nome} no Demo ainda não foi decidido`);
  }
  assert.equal(linha('Recursos do Prata').valores.prata, 'definir');
  // Itens do Demo: limite de perguntas pendente; nada de número no texto.
  const pend = planoDemo.items.filter((i) => i.pending === 'definir');
  assert.ok(pend.length >= 1, 'o limite de perguntas do Demo precisa ficar "definir"');
  for (const i of planoDemo.items.filter((x) => /limite|pergunta/i.test(x.text))) {
    assert.equal(i.pending, 'definir');
    assert.ok(!/\d/.test(i.text), `número inventado em "${i.text}"`);
  }
});
