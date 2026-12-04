// Funções puras dos scripts das telas da equipe (PLAN-011, tela 1). Rodar: npm run test:site
// Só o que é exportado é testado. Não exportados (relatado ao orquestrador): mapa de atalhos de teclado e volta segura da
// sessão expirada (ainda não existem na tela 1).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { daLista, visaoDe, estadoDe, VISOES, ESTADOS } from '../../src/scripts/equipe/visao.ts';
import { temaValido, lerTema, aplicarTema } from '../../src/scripts/equipe/tema.ts';
import {
  contarMotivo, textoDoContador, acrescentar, avaliarReauth, MSG_REAUTH_ERRO, MOTIVO_MIN, MOTIVO_MAX,
} from '../../src/scripts/equipe/dialogo.ts';
import { comparar, ordenar, proximaDirecao } from '../../src/scripts/equipe/tabela.ts';

const LIXO: unknown[] = ['', ' ', 'ADMIN', 'Admin ', 'admin\0', 'admin,suporte', '../x', '<script>', "' OR 1=1", '__proto__', 'constructor', 'toString', null, undefined, 0, 1, true, {}, [], ['admin'], ['x'], 'a'.repeat(5000)];

// ---- ?como= e ?estado= ----------------------------------------------------------------------------------------------

test('?como=: só suporte, financeiro e admin passam; qualquer outra coisa vira suporte (menor privilégio)', () => {
  for (const v of VISOES) assert.equal(visaoDe(v), v);
  for (const x of LIXO) assert.equal(visaoDe(x), 'suporte', `lixo ${JSON.stringify(x)}`);
});

test('?como= não aceita variações de caixa nem espaços ao redor de "admin"', () => {
  for (const x of ['Admin', 'ADMIN', ' admin', 'admin ', 'admın']) assert.equal(visaoDe(x), 'suporte');
});

test('?estado=: os 6 estados valem; lixo vira "normal"', () => {
  assert.deepEqual([...ESTADOS], ['normal', 'vazio', 'carregando', 'erro', 'sem-permissao', 'conflito']);
  for (const e of ESTADOS) assert.equal(estadoDe(e), e);
  for (const x of LIXO) assert.equal(estadoDe(x), 'normal', `lixo ${JSON.stringify(x)}`);
});

test('daLista: nomes herdados de Object (__proto__, constructor) não passam; padrão é devolvido', () => {
  assert.equal(daLista('__proto__', ['a', 'b'], 'a'), 'a');
  assert.equal(daLista('constructor', ['a', 'b'], 'b'), 'b');
  assert.equal(daLista('b', ['a', 'b'], 'a'), 'b');
});

// ---- Tema (of-theme) ------------------------------------------------------------------------------------------------

test('tema: só light e dark passam; o resto vira auto', () => {
  assert.equal(temaValido('light'), 'light');
  assert.equal(temaValido('dark'), 'dark');
  for (const x of ['auto', 'Light', 'DARK', 'dark ', 'javascript:1', '', null, undefined, 1, {}]) assert.equal(temaValido(x), 'auto');
});

function falsoAmbiente(armazenado: Record<string, string>, quebra = false) {
  const atributos: Record<string, string> = {};
  const g = globalThis as Record<string, unknown>;
  const antes = { localStorage: g.localStorage, document: g.document };
  Object.defineProperty(g, 'localStorage', {
    configurable: true,
    value: {
      getItem: (k: string) => { if (quebra) throw new Error('bloqueado'); return k in armazenado ? armazenado[k] : null; },
      setItem: (k: string, v: string) => { if (quebra) throw new Error('bloqueado'); armazenado[k] = v; },
      removeItem: (k: string) => { if (quebra) throw new Error('bloqueado'); delete armazenado[k]; },
    },
  });
  Object.defineProperty(g, 'document', {
    configurable: true,
    value: { documentElement: { setAttribute: (k: string, v: string) => (atributos[k] = v), removeAttribute: (k: string) => delete atributos[k] } },
  });
  return {
    atributos,
    restaurar() {
      for (const [k, v] of Object.entries(antes)) {
        if (v === undefined) delete g[k];
        else Object.defineProperty(g, k, { configurable: true, value: v });
      }
    },
  };
}

test('lerTema usa a chave "of-theme" e ignora valor adulterado', () => {
  for (const [guardado, esperado] of [['dark', 'dark'], ['light', 'light'], ['<img onerror=1>', 'auto'], ['', 'auto'], ['DARK', 'auto']] as const) {
    const amb = falsoAmbiente({ 'of-theme': guardado });
    try { assert.equal(lerTema(), esperado, `guardado ${guardado}`); } finally { amb.restaurar(); }
  }
  const amb = falsoAmbiente({ 'outra-chave': 'dark' });
  try { assert.equal(lerTema(), 'auto'); } finally { amb.restaurar(); }
});

test('lerTema e aplicarTema sobrevivem a armazenamento bloqueado (try/catch)', () => {
  const amb = falsoAmbiente({}, true);
  try {
    assert.equal(lerTema(), 'auto');
    assert.doesNotThrow(() => aplicarTema('dark'));
    assert.equal(amb.atributos['data-theme'], 'dark');
  } finally { amb.restaurar(); }
});

test('aplicarTema grava em "of-theme" e auto remove a chave e o atributo', () => {
  const guardado: Record<string, string> = {};
  const amb = falsoAmbiente(guardado);
  try {
    aplicarTema('dark');
    assert.equal(guardado['of-theme'], 'dark');
    assert.equal(amb.atributos['data-theme'], 'dark');
    aplicarTema('auto');
    assert.ok(!('of-theme' in guardado));
    assert.ok(!('data-theme' in amb.atributos));
  } finally { amb.restaurar(); }
});

// ---- Contador do motivo (3 a 300) -------------------------------------------------------------------------------------

test('motivo: limites são 3 e 300', () => {
  assert.equal(MOTIVO_MIN, 3);
  assert.equal(MOTIVO_MAX, 300);
});

test('motivo: 2 caracteres inválido; 3 válido; 300 válido; 301 inválido', () => {
  assert.equal(contarMotivo('ab').valido, false);
  assert.equal(contarMotivo('abc').valido, true);
  assert.equal(contarMotivo('a'.repeat(300)).valido, true);
  assert.equal(contarMotivo('a'.repeat(301)).valido, false);
  assert.match(contarMotivo('a'.repeat(301)).mensagem, /300/);
  assert.match(contarMotivo('ab').mensagem, /3 a 300/);
  assert.equal(contarMotivo('abc').mensagem, '');
});

test('motivo: vazio e só espaços (inclusive tabulação e quebra de linha) são inválidos', () => {
  for (const t of ['', '   ', '\t\t\t', '\n\n\n', '   　 ']) assert.equal(contarMotivo(t).valido, false, JSON.stringify(t));
});

test('motivo: espaços nas pontas não contam ("  ab  " inválido, "  abc  " válido)', () => {
  assert.equal(contarMotivo('  ab  ').valido, false);
  assert.equal(contarMotivo('  abc  ').valido, true);
});

test('motivo: contador mostra tamanho/limite e o mínimo', () => {
  assert.equal(textoDoContador(''), '0/300 · mínimo 3');
  assert.equal(textoDoContador('abcd'), '4/300 · mínimo 3');
});

test('motivo: atalho (chip) junta com vírgula e nunca passa de 300', () => {
  assert.equal(acrescentar('', 'Duplicidade'), 'Duplicidade');
  assert.equal(acrescentar('Pedido do cliente', 'Duplicidade'), 'Pedido do cliente, Duplicidade');
  assert.equal(acrescentar('a'.repeat(299), 'xyz').length, 300);
});

// ---- Reautenticação: um só erro genérico ---------------------------------------------------------------------------

test('reauth: sucesso só com senha preenchida e código igual ao de exemplo', () => {
  assert.deepEqual(avaliarReauth('qualquer', '123456', '123456'), { ok: true, mensagem: '' });
  assert.equal(avaliarReauth('qualquer', ' 123456 ', '123456').ok, true);
});

test('reauth: senha vazia, código errado, código vazio e os dois dão a MESMA mensagem genérica', () => {
  const casos = [['', '123456'], ['senha', '000000'], ['senha', ''], ['', ''], ['', '000000']] as const;
  const mensagens = new Set(casos.map(([s, c]) => avaliarReauth(s, c, '123456').mensagem));
  assert.deepEqual([...mensagens], [MSG_REAUTH_ERRO]);
  for (const [s, c] of casos) assert.equal(avaliarReauth(s, c, '123456').ok, false);
  assert.equal(MSG_REAUTH_ERRO, 'Senha ou código incorretos.');
});

test('reauth: sem código esperado configurado nunca autentica', () => {
  assert.equal(avaliarReauth('senha', '', '').ok, false);
});

// ---- Ordenação estável ---------------------------------------------------------------------------------------------

test('ordenar: números por valor (não por texto), crescente e decrescente', () => {
  const v = ['10', '9', '100', '1'];
  assert.deepEqual(ordenar(v, (x) => x, 'numero', 'ascending'), ['1', '9', '10', '100']);
  assert.deepEqual(ordenar(v, (x) => x, 'numero', 'descending'), ['100', '10', '9', '1']);
});

test('ordenar: texto em ordem do português, sem diferenciar acento ou caixa', () => {
  assert.deepEqual(ordenar(['Ótavo', 'carla', 'Ana', 'bia'], (x) => x, 'texto', 'ascending'), ['Ana', 'bia', 'carla', 'Ótavo']);
});

test('ordenar é estável: iguais mantêm a ordem original nas duas direções', () => {
  const itens = [{ id: 1, k: '5' }, { id: 2, k: '5' }, { id: 3, k: '1' }, { id: 4, k: '5' }, { id: 5, k: '1' }];
  assert.deepEqual(ordenar(itens, (i) => i.k, 'numero', 'ascending').map((i) => i.id), [3, 5, 1, 2, 4]);
  assert.deepEqual(ordenar(itens, (i) => i.k, 'numero', 'descending').map((i) => i.id), [1, 2, 4, 3, 5]);
});

test('ordenar não altera o vetor de entrada e aceita vazio', () => {
  const v = ['b', 'a'];
  ordenar(v, (x) => x, 'texto', 'ascending');
  assert.deepEqual(v, ['b', 'a']);
  assert.deepEqual(ordenar([], (x: string) => x, 'texto', 'ascending'), []);
});

test('comparar: valor não numérico em coluna numérica vai para o começo; texto hostil é só texto', () => {
  assert.equal(comparar('abc', '1', 'numero'), -1);
  assert.equal(comparar('<b>x</b>', '<b>x</b>', 'texto'), 0);
});

test('proximaDirecao: sem ordem ou outra direção -> crescente; crescente -> decrescente', () => {
  assert.equal(proximaDirecao(null), 'ascending');
  assert.equal(proximaDirecao('none'), 'ascending');
  assert.equal(proximaDirecao('descending'), 'ascending');
  assert.equal(proximaDirecao('ascending'), 'descending');
});
