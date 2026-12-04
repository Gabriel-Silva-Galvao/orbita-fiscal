// Rotas das telas da equipe (PLAN-011, T1a): fonte única e integração só no dev. Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { RAIZ, listar } from './equipe-util.ts';
import { ROTAS_EQUIPE, equipeSoNoDev } from '../../src/equipe/rotas.mjs';

const SVGS = ['/equipe/ana.svg', '/equipe/joao.svg', '/equipe/mauro.svg'];

test('ROTAS_EQUIPE não está vazia e padrões e arquivos são únicos', () => {
  assert.ok(ROTAS_EQUIPE.length >= 10);
  const padroes = ROTAS_EQUIPE.map((r) => r.padrao);
  assert.equal(new Set(padroes).size, padroes.length, 'padrão duplicado');
  const arquivos = ROTAS_EQUIPE.map((r) => r.arquivo);
  assert.equal(new Set(arquivos).size, arquivos.length, 'arquivo usado por duas rotas');
});

test('todo padrão é um caminho exato sob /equipe: sem curinga, sem parâmetro, sem ponto, sem barra final', () => {
  for (const { padrao } of ROTAS_EQUIPE) {
    assert.match(padrao, /^\/equipe(\/[a-z0-9-]+)*$/, `padrão suspeito: ${padrao}`);
    assert.ok(!/[[\]*:.]/.test(padrao), `curinga/parâmetro em ${padrao}`);
  }
});

test('nenhum padrão pode casar /equipe/ana.svg, /equipe/joao.svg nem /equipe/mauro.svg', () => {
  const padroes = new Set(ROTAS_EQUIPE.map((r) => r.padrao));
  for (const svg of SVGS) assert.ok(!padroes.has(svg), `${svg} é uma rota`);
  for (const { padrao } of ROTAS_EQUIPE) {
    const re = new RegExp(`^${padrao.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`);
    for (const svg of SVGS) assert.ok(!re.test(svg), `${padrao} casa ${svg}`);
  }
});

test('o arquivo de cada rota existe e fica em src/equipe/paginas/ (ou paginas/admin/)', () => {
  for (const { arquivo } of ROTAS_EQUIPE) {
    assert.match(arquivo, /^\.\/src\/equipe\/paginas\/(admin\/)?[a-z0-9-]+\.astro$/, arquivo);
    assert.ok(existsSync(path.resolve(RAIZ, arquivo)), `não existe: ${arquivo}`);
  }
});

test('cada página em src/equipe/paginas/ tem rota (nenhuma página órfã)', () => {
  const declaradas = new Set(ROTAS_EQUIPE.map((r) => r.arquivo.replace(/^\.\//, '')));
  for (const f of listar('src/equipe/paginas', /\.astro$/)) assert.ok(declaradas.has(f), `${f} sem rota`);
});

type Chamada = { pattern: string; entrypoint: string; prerender?: boolean };
function rodar(command: string): Chamada[] {
  const reg: Chamada[] = [];
  const hook = equipeSoNoDev().hooks['astro:config:setup'] as unknown as (a: unknown) => void;
  hook({ command, injectRoute: (r: Chamada) => reg.push(r) });
  return reg;
}

test('integração registra todas as rotas só com command "dev", sem prerender', () => {
  const reg = rodar('dev');
  assert.equal(reg.length, ROTAS_EQUIPE.length);
  assert.deepEqual(reg.map((r) => r.pattern), ROTAS_EQUIPE.map((r) => r.padrao));
  assert.deepEqual(reg.map((r) => r.entrypoint), ROTAS_EQUIPE.map((r) => r.arquivo));
  for (const r of reg) assert.equal(r.prerender, false);
});

for (const cmd of ['build', 'preview', 'sync', '', 'DEV', 'check']) {
  test(`integração não registra nada com command "${cmd}"`, () => {
    assert.deepEqual(rodar(cmd), []);
  });
}

test('a integração tem nome estável e o astro.config a usa', () => {
  assert.equal(equipeSoNoDev().name, 'equipe-so-no-dev');
  assert.match(readFileSync(path.resolve(RAIZ, 'astro.config.mjs'), 'utf8'), /equipeSoNoDev\(\)/);
});
