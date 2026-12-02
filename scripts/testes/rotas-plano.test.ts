// PLAN-009 F3: regra de destino de /assinar/<x> e /upgrade/<x> (antes inline em src/middleware.ts). Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { destinoDoPedido, destinoJaLogado, type PlanoAtual } from '../../src/scripts/rotas-plano.ts';

const pago = (plano: 'bronze' | 'prata' | 'ouro', extra: Partial<PlanoAtual> = {}): PlanoAtual => ({
  plano,
  status_acesso: 'ativo',
  tem_acesso: true,
  ...extra,
});
const sem: PlanoAtual = { plano: null, status_acesso: null, tem_acesso: false };
const demoVigente: PlanoAtual = { plano: 'demo', status_acesso: 'demo', tem_acesso: true, demo: { termina_em: '2026-12-09T00:00:00Z', encerrado: false } };
const demoEncerrado: PlanoAtual = { plano: null, status_acesso: null, tem_acesso: false, demo: { termina_em: '2026-12-01T00:00:00Z', encerrado: true } };

// Regressão: os casos que o middleware já tinha.
test('regressão: pagamento pendente vai para o aviso, em qualquer pedido', () => {
  const p: PlanoAtual = { plano: 'prata', status_acesso: 'pendente', tem_acesso: false };
  assert.equal(destinoDoPedido('assinar', 'ouro', p), '/conta/plano?aviso=pendente');
  assert.equal(destinoDoPedido('upgrade', 'ouro', p), '/conta/plano?aviso=pendente');
});

test('regressão: mesmo plano = ja-assina; plano menor = menor', () => {
  assert.equal(destinoDoPedido('assinar', 'prata', pago('prata')), '/conta/plano?aviso=ja-assina');
  assert.equal(destinoDoPedido('upgrade', 'prata', pago('prata')), '/conta/plano?aviso=ja-assina');
  assert.equal(destinoDoPedido('assinar', 'bronze', pago('prata')), '/conta/plano?aviso=menor');
  assert.equal(destinoDoPedido('upgrade', 'bronze', pago('ouro')), '/conta/plano?aviso=menor');
});

test('regressão: assinar plano maior vira upgrade; upgrade maior segue', () => {
  assert.equal(destinoDoPedido('assinar', 'ouro', pago('bronze')), '/upgrade/ouro');
  assert.equal(destinoDoPedido('upgrade', 'ouro', pago('bronze')), null);
});

test('regressão: sem plano, assinar segue e upgrade vira compra nova', () => {
  assert.equal(destinoDoPedido('assinar', 'prata', sem), null);
  assert.equal(destinoDoPedido('upgrade', 'prata', sem), '/assinar/prata');
  assert.equal(destinoDoPedido('assinar', 'prata', undefined), null);
  assert.equal(destinoDoPedido('upgrade', 'prata', undefined), '/assinar/prata');
});

test('regressão: plano sem acesso (cancelado) é tratado como sem plano', () => {
  const cancelado: PlanoAtual = { plano: 'ouro', status_acesso: 'cancelado', tem_acesso: false };
  assert.equal(destinoDoPedido('assinar', 'bronze', cancelado), null);
  assert.equal(destinoDoPedido('upgrade', 'bronze', cancelado), '/assinar/bronze');
});

// Demo.
test('Demo: sem plano e sem Demo anterior, /assinar/demo segue', () => {
  assert.equal(destinoDoPedido('assinar', 'demo', sem), null);
  assert.equal(destinoDoPedido('assinar', 'demo', undefined), null);
});

test('Demo: quem tem plano pago vai para ja-assina', () => {
  for (const p of ['bronze', 'prata', 'ouro'] as const) {
    assert.equal(destinoDoPedido('assinar', 'demo', pago(p)), '/conta/plano?aviso=ja-assina');
  }
});

test('Demo: Demo já usado (encerrado) vai para demo-usado', () => {
  assert.equal(destinoDoPedido('assinar', 'demo', demoEncerrado), '/conta/plano?aviso=demo-usado');
});

test('Demo: Demo vigente reabre a página (a API é idempotente)', () => {
  assert.equal(destinoDoPedido('assinar', 'demo', demoVigente), null);
});

test('Demo: pagamento pendente continua indo para o aviso pendente', () => {
  const p: PlanoAtual = { plano: 'bronze', status_acesso: 'pendente', tem_acesso: false };
  assert.equal(destinoDoPedido('assinar', 'demo', p), '/conta/plano?aviso=pendente');
});

test('Demo: /upgrade/demo não existe e volta para /planos', () => {
  assert.equal(destinoDoPedido('upgrade', 'demo', sem), '/planos');
});

test('Demo: /upgrade/<x> vindo do Demo vira compra nova em /assinar/<x>', () => {
  assert.equal(destinoDoPedido('upgrade', 'bronze', demoVigente), '/assinar/bronze');
  assert.equal(destinoDoPedido('upgrade', 'ouro', demoVigente), '/assinar/ouro');
});

test('Demo: /assinar/<x> vindo do Demo segue (não é upgrade)', () => {
  assert.equal(destinoDoPedido('assinar', 'prata', demoVigente), null);
});

// /entrar já logado.
test('destinoJaLogado: plano=demo e planos pagos levam ao Checkout; o resto passa por caminhoSeguro', () => {
  assert.equal(destinoJaLogado('demo', ''), '/assinar/demo');
  assert.equal(destinoJaLogado('ouro', ''), '/assinar/ouro');
  assert.equal(destinoJaLogado(null, '/conta/plano'), '/conta/plano');
  assert.equal(destinoJaLogado('xyz', '/conta/plano'), '/conta/plano');
  // A falha da revisão ARES-SEC-004: next externo nunca vira destino.
  assert.equal(destinoJaLogado(null, '//evil.example'), '/conta');
  assert.equal(destinoJaLogado(null, '/\t/evil.example'), '/conta');
});
