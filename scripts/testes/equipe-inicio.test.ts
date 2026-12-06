// Tela 4, Início do suporte (PLAN-011): varredura estática e dados por visão. Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, listar, caminhosDeChaves, VISOES, semComentarios } from './equipe-util.ts';
import { visaoDaRequisicao } from '../../src/scripts/equipe/visao.ts';

const PAGINA = 'src/equipe/paginas/index.astro';
const dados = (v: string) => JSON.parse(ler(`src/equipe/dados/area-suporte/${v}/inicio.json`));

test('tela 4: há um inicio.json por visão e só esses', () => {
  // Lista fechada de TODOS os arquivos da pasta: cada tela que acrescentar dados por visão entra aqui (tela 5: chamados.json).
  // Um JSON a mais sem teste dele falha aqui.
  const POR_VISAO = ['chamados.json', 'clientes.json', 'inicio.json'];
  assert.deepEqual(
    listar('src/equipe/dados/area-suporte'),
    VISOES.flatMap((v) => POR_VISAO.map((a) => `src/equipe/dados/area-suporte/${v}/${a}`))
      // Tela 7 (Reembolsos): só Financeiro e Admin têm o arquivo; o Suporte não tem (a visão nem abre a tela).
      .concat(['src/equipe/dados/area-suporte/financeiro/reembolsos.json', 'src/equipe/dados/area-suporte/admin/reembolsos.json'])
      .sort(),
  );
});

test('tela 4: o JSON do suporte não tem a chave "reembolsos" nem a contagem (nem texto de reembolso)', () => {
  const bruto = ler('src/equipe/dados/area-suporte/suporte/inicio.json');
  assert.doesNotMatch(bruto, /reembolso/i);
  assert.doesNotMatch(bruto, /revis(ão|ões|ao|oes) manua/i);
  const chaves = caminhosDeChaves(dados('suporte'));
  assert.deepEqual(chaves.filter((c) => /reembols|revisoes|decidir/i.test(c)), []);
  assert.deepEqual(dados('suporte').numeros.map((n: { id: string }) => n.id), ['abertos', 'espera']);
});

test('tela 4: financeiro e admin têm os 4 números; o cartão de reembolso aponta para os pedidos', () => {
  for (const v of ['financeiro', 'admin']) {
    assert.deepEqual(dados(v).numeros.map((n: { id: string }) => n.id), ['abertos', 'espera', 'decidir', 'revisoes']);
    assert.match(JSON.stringify(dados(v).numeros), /reembolsos a decidir/);
  }
});

test('tela 4: nenhuma contagem de online em dados nem na página', () => {
  for (const v of VISOES) assert.doesNotMatch(ler(`src/equipe/dados/area-suporte/${v}/inicio.json`), /online/i);
  assert.doesNotMatch(semComentarios(ler(PAGINA)), /online|equipe-exemplo/i);
});

test('tela 4: sem timer, sem rede, sem script próprio e sem HTML escrito à mão', () => {
  const t = semComentarios(ler(PAGINA));
  assert.doesNotMatch(t, /setInterval|setTimeout|requestAnimationFrame|fetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon/);
  assert.doesNotMatch(t, /<script|is:inline|set:html|innerHTML/i);
});

test('tela 4: carimbo "Atualizado às" tem aria-live e há botão "Atualizar" (formulário GET)', () => {
  const t = ler(PAGINA);
  assert.match(t, /<p[^>]*aria-live="polite"[^>]*>Atualizado às/);
  assert.match(t, /<form method="get"[^>]*>[\s\S]*?<button type="submit" class="eq-bt">Atualizar<\/button>/);
});

test('tela 4: tabela com caption e th scope; cada número é <a> com aria-label', () => {
  // Reapontado no passo B (decisão do dono, 05/12/2026): a fila virou `TabelaDados`, então caption e `th scope` vêm do
  // componente; a página tem que usá-lo com as 6 colunas. O HTML renderizado é conferido em equipe-dev.test.ts.
  const t = ler(PAGINA);
  const tab = ler('src/components/equipe/TabelaDados.astro');
  assert.match(tab, /<caption>/);
  const ths = tab.match(/<th[\s>][^>]*>/g) ?? [];
  assert.ok(ths.length >= 1);
  for (const th of ths) assert.match(th, /scope="col"/);
  assert.match(t, /<TabelaDados id="ini-fila-tab" legenda=\{.+?\} colunas=\{COLUNAS\}/);
  const colunas = t.match(/const COLUNAS = \[([\s\S]*?)\n\];/)?.[1] ?? '';
  assert.equal((colunas.match(/\{ chave: '/g) ?? []).length, 6);
  assert.match(t, /<a class="eq-num"[^>]*aria-label=/);
});

test('tela 4: nomes e e-mails de exemplo (nenhum e-mail fora de @exemplo.com.br)', () => {
  for (const v of VISOES) for (const e of ler(`src/equipe/dados/area-suporte/${v}/inicio.json`).match(/[\w.+-]+@[\w.-]+/g) ?? []) assert.match(e, /@exemplo\.com\.br$/);
});

test('tela 4: a página importa de equipe-api só `modoReal` (para escolher a visão antes da moldura), sem chamar a API', () => {
  const t = semComentarios(ler(PAGINA));
  assert.deepEqual([...t.matchAll(/import \{([^}]*)\} from '[^']*equipe-api'/g)].map((m) => m[1].trim()), ['modoReal']);
  // Nenhuma outra forma de trazer equipe-api (namespace, padrão, import dinâmico ou require): só a linha acima cita o módulo.
  assert.equal((t.match(/equipe-api/g) ?? []).length, 1, 'equipe-api citado mais de uma vez');
});

test('visaoDaRequisicao: real = suporte; maquete valida ?como= por lista fechada', () => {
  const q = (s: string) => new URLSearchParams(s);
  assert.equal(visaoDaRequisicao(q('como=admin'), true), 'suporte');
  assert.equal(visaoDaRequisicao(q('como=admin'), false), 'admin');
  assert.equal(visaoDaRequisicao(q('como=financeiro'), false), 'financeiro');
  assert.equal(visaoDaRequisicao(q('como=lixo'), false), 'suporte');
  assert.equal(visaoDaRequisicao(q(''), false), 'suporte');
});

test('tela 4: com sessão real o ?estado= de exemplo não vale (P4-SEC-C08)', () => {
  const t = semComentarios(ler(PAGINA));
  assert.match(t, /const estado = real \? 'normal' : estadoDe\(/);
});
