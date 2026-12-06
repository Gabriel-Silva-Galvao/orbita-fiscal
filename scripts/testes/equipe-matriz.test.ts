// Matriz por papel, varrida em TODO JSON da equipe (PLAN-012, C0, ARES-QA-092). Rodar: npm run test:site
// Percorre cada JSON de `src/equipe/dados/area-suporte/<visão>/` e de `src/equipe/dados/area-admin/admin/` contra
// AUSENTES_POR_VISAO[<visão>] (equipe-util.ts). Arquivo novo na pasta entra na varredura sem mudar este teste.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, listar, caminhosDeChaves, AUSENTES_POR_VISAO, VISOES, type Visao } from './equipe-util.ts';

// EXCEÇÕES da matriz (PLAN-011 §7: "Plugin: perguntas e dias de uso", só em reembolsos.json para financeiro e admin).
// Cada exceção é um arquivo e um caminho exatos; qualquer outro caminho que case a regra falha.
const EXCECOES: Record<string, string[]> = {
  'src/equipe/dados/area-suporte/financeiro/reembolsos.json': ['pedidos[].fotoUso.perguntas', 'pedidos[].fotoUso.diasDeUso'],
  'src/equipe/dados/area-suporte/admin/reembolsos.json': ['pedidos[].fotoUso.perguntas', 'pedidos[].fotoUso.diasDeUso'],
};

/** Caminhos de chave que violam a matriz da visão, descontadas as exceções nomeadas daquele arquivo. */
export function violacoes(visao: Visao, arquivo: string, json: unknown, excecoes: Record<string, string[]> = EXCECOES): string[] {
  const permitidos = new Set(excecoes[arquivo] ?? []);
  const achados: string[] = [];
  for (const caminho of new Set(caminhosDeChaves(json))) {
    if (permitidos.has(caminho)) continue;
    for (const re of AUSENTES_POR_VISAO[visao]) if (re.test(caminho)) achados.push(`${arquivo}: ${caminho} (${re})`);
  }
  return achados;
}

const ARQUIVOS: { visao: Visao; arquivo: string }[] = [
  ...VISOES.flatMap((v) => listar(`src/equipe/dados/area-suporte/${v}`, /\.json$/).map((arquivo) => ({ visao: v, arquivo }))),
  ...listar('src/equipe/dados/area-admin/admin', /\.json$/).map((arquivo) => ({ visao: 'admin' as Visao, arquivo })),
];

test('a varredura da matriz enxerga os JSON das três visões e da área Admin (guarda contra glob vazio)', () => {
  assert.ok(ARQUIVOS.length >= 14, `arquivos: ${ARQUIVOS.length}`);
  for (const v of VISOES) assert.ok(ARQUIVOS.some((a) => a.visao === v && a.arquivo.includes('area-suporte')), `sem JSON de ${v}`);
  assert.ok(ARQUIVOS.some((a) => a.arquivo.includes('area-admin/admin/')), 'sem JSON da área Admin');
});

test('toda chave de todo JSON respeita AUSENTES_POR_VISAO da sua visão (exceção: fotoUso de reembolsos.json no financeiro e no admin)', () => {
  const todos = ARQUIVOS.flatMap(({ visao, arquivo }) => violacoes(visao, arquivo, JSON.parse(ler(arquivo))));
  assert.deepEqual(todos, []);
});

test('as exceções da matriz existem de verdade nos arquivos citados (exceção sem uso é removida)', () => {
  for (const [arquivo, caminhos] of Object.entries(EXCECOES)) {
    const reais = new Set(caminhosDeChaves(JSON.parse(ler(arquivo))));
    for (const c of caminhos) assert.ok(reais.has(c), `${arquivo}: exceção ${c} não existe mais`);
  }
});

test('controle negativo: JSON sintético com chave proibida falha no mesmo percurso, em cada visão', () => {
  const sintetico = { itens: [{ id: 1, perguntas: 3, documentoInteiro: 'x' }], notas: { auditoria: [], seguranca: 1 } };
  assert.ok(violacoes('suporte', 'sintetico.json', sintetico).length >= 4, 'suporte deveria falhar');
  assert.deepEqual(violacoes('financeiro', 'sintetico.json', sintetico).map((v) => v.split(' ')[1]), ['itens[].perguntas', 'itens[].documentoInteiro', 'notas.auditoria', 'notas.seguranca']);
  assert.deepEqual(violacoes('admin', 'sintetico.json', sintetico), [], 'admin não tem chave proibida na matriz');
});

test('controle negativo: a exceção vale só para o arquivo e o caminho nomeados, e só para quem a tem', () => {
  const foto = { pedidos: [{ fotoUso: { perguntas: 4, diasDeUso: 9 } }] };
  const ref = 'src/equipe/dados/area-suporte/financeiro/reembolsos.json';
  assert.deepEqual(violacoes('financeiro', ref, foto), []);
  assert.ok(violacoes('financeiro', 'src/equipe/dados/area-suporte/financeiro/chamados.json', foto).length === 2, 'outro arquivo não herda a exceção');
  assert.ok(violacoes('suporte', 'src/equipe/dados/area-suporte/suporte/reembolsos.json', foto).length === 2, 'o suporte nunca tem a exceção');
  assert.ok(violacoes('financeiro', ref, { pedidos: [{ fotoUso: { perguntas: 4 }, perguntas: 1 }] }).length === 1, 'outro caminho no mesmo arquivo falha');
});
