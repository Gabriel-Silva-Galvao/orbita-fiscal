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

// ---- Tela 2: menu por visão, atalhos e aviso de sessão ---------------------------------------------------------------

import { itensDoMenu, podeAbrir, comVisao } from '../../src/scripts/equipe/visao.ts';
import { interpretarTecla, digitando, ESTADO_INICIAL, LISTA_DE_ATALHOS } from '../../src/scripts/equipe/atalhos.ts';
import { textoSessao, textoAviso, SESSAO_INICIAL_MIN, AVISO_AOS_MIN, SESSAO_MIN, RESTANTE_NO_AVISO } from '../../src/scripts/equipe/aviso-sessao.ts';
import { ROTAS_EQUIPE, rotaDe } from '../../src/equipe/rotas.mjs';

const ids = (area: 'suporte' | 'admin', v: 'suporte' | 'financeiro' | 'admin') => itensDoMenu(ROTAS_EQUIPE, area, v).map((i) => i.id);

test('menu da área Suporte por visão: o que a visão não abre nem entra na lista', () => {
  assert.deepEqual(ids('suporte', 'suporte'), ['inicio', 'chamados', 'clientes']);
  assert.deepEqual(ids('suporte', 'financeiro'), ['inicio', 'chamados', 'clientes', 'reembolsos']);
  assert.deepEqual(ids('suporte', 'admin'), ['inicio', 'chamados', 'clientes', 'reembolsos']);
});

test('menu da área Admin: só a visão admin tem itens (Q-P2)', () => {
  assert.deepEqual(ids('admin', 'suporte'), []);
  assert.deepEqual(ids('admin', 'financeiro'), []);
  assert.deepEqual(ids('admin', 'admin'), ['painel', 'admin-clientes', 'equipe', 'auditoria', 'seguranca']);
});

test('todo link do menu leva ?como= da visão', () => {
  for (const v of ['suporte', 'financeiro', 'admin'] as const) {
    for (const a of ['suporte', 'admin'] as const) {
      for (const i of itensDoMenu(ROTAS_EQUIPE, a, v)) assert.equal(i.href, `${i.padrao}?como=${v}`);
    }
  }
  assert.equal(comVisao('/equipe', 'financeiro'), '/equipe?como=financeiro');
});

test('rotas admin ficam só em /equipe/admin/*, com papel admin; o resto da área admin não existe fora dele', () => {
  for (const r of ROTAS_EQUIPE) {
    if (r.area === 'admin') {
      assert.match(r.padrao, /^[/]equipe[/]admin[/][a-z-]+$/);
      assert.deepEqual([...r.papeis], ['admin']);
    } else {
      assert.ok(!r.padrao.startsWith('/equipe/admin'), r.padrao);
    }
  }
  for (const antiga of ['/equipe/painel', '/equipe/time', '/equipe/auditoria', '/equipe/seguranca']) assert.equal(rotaDe(antiga), undefined, antiga);
});

test('podeAbrir nega por padrão (sem lista de papéis ou visão fora dela)', () => {
  assert.equal(podeAbrir(undefined, 'admin'), false);
  assert.equal(podeAbrir([], 'admin'), false);
  assert.equal(podeAbrir(['admin'], 'suporte'), false);
  assert.equal(podeAbrir(['admin'], 'admin'), true);
});

const tecla = (key: string, extra: Record<string, unknown> = {}) => ({ key, ...extra });

test('atalhos: / g c, g l e ? disparam fora de campos', () => {
  assert.equal(interpretarTecla(tecla('/')).acao, 'buscar');
  assert.equal(interpretarTecla(tecla('?')).acao, 'ajuda');
  const g = interpretarTecla(tecla('g'));
  assert.equal(g.acao, null);
  assert.equal(g.estado.aguardaG, true);
  assert.equal(interpretarTecla(tecla('c'), g.estado).acao, 'chamados');
  assert.equal(interpretarTecla(tecla('l'), g.estado).acao, 'clientes');
});

test('atalhos: nunca disparam dentro de campos de texto, seleção, área de texto ou editável', () => {
  const alvos = [{ tag: 'INPUT', tipo: 'text' }, { tag: 'INPUT', tipo: 'search' }, { tag: 'INPUT' }, { tag: 'TEXTAREA' }, { tag: 'SELECT' }, { tag: 'DIV', editavel: true }];
  for (const alvo of alvos) {
    for (const k of ['/', '?', 'g', 'c', 'l']) assert.equal(interpretarTecla(tecla(k, { alvo })).acao, null, `${JSON.stringify(alvo)} ${k}`);
    // "g" digitado num campo não arma o atalho.
    assert.equal(interpretarTecla(tecla('g', { alvo })).estado.aguardaG, false);
    // Com o "g" armado e o foco indo para um campo, "c" também não vale.
    assert.equal(interpretarTecla(tecla('c', { alvo }), { aguardaG: true }).acao, null);
  }
  assert.equal(digitando({ tag: 'INPUT', tipo: 'checkbox' }), false);
  assert.equal(digitando(null), false);
});

test('atalhos: com Ctrl, Alt ou Meta não disparam; outra tecla depois do g cancela; lista só navega', () => {
  for (const m of ['ctrlKey', 'altKey', 'metaKey']) assert.equal(interpretarTecla(tecla('/', { [m]: true })).acao, null);
  assert.equal(interpretarTecla(tecla('x'), { aguardaG: true }).estado.aguardaG, false);
  assert.equal(interpretarTecla(tecla('c')).acao, null, 'c sozinho não faz nada');
  assert.deepEqual(LISTA_DE_ATALHOS.map((a) => a.acao).sort(), ['ajuda', 'buscar', 'chamados', 'clientes']);
  assert.equal(ESTADO_INICIAL.aguardaG, false);
});

test('aviso de sessão: textos, 28 min e restante; valores fora do intervalo caem em 0', () => {
  assert.equal(textoSessao(SESSAO_INICIAL_MIN), 'Sessão 27 min');
  assert.equal(AVISO_AOS_MIN, 28);
  assert.equal(RESTANTE_NO_AVISO, SESSAO_MIN - AVISO_AOS_MIN);
  assert.equal(textoSessao(-1), 'Sessão 0 min');
  assert.equal(textoSessao(31), 'Sessão 0 min');
  assert.equal(textoSessao(1.5), 'Sessão 0 min');
  assert.match(textoAviso(2), /2 minutos/);
  assert.match(textoAviso(1), /1 minuto[.]|1 minuto /);
});
