// Dados de exemplo das telas da equipe (PLAN-011, §8 LGPD/BOPLA e §9 item 1). Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import path from 'node:path';
import {
  RAIZ, ler, listar, caminhosDeChaves, textosDe, cpfDigitosValidos, cnpjDigitosValidos, RE_CPF, RE_CNPJ,
  VISOES, AUSENTES_POR_VISAO, CHAVES_PROIBIDAS,
} from './equipe-util.ts';

const JSONS = listar('src/equipe/dados', /\.json$/);
const carregar = (rel: string): unknown => JSON.parse(ler(rel));

test('há ao menos um JSON de dados e todos são JSON válido', () => {
  assert.ok(JSONS.length >= 1, 'nenhum JSON em src/equipe/dados');
  for (const rel of JSONS) assert.doesNotThrow(() => carregar(rel), `${rel} não é JSON válido`);
});

test('e-mails só no domínio @exemplo.com.br', () => {
  for (const rel of JSONS) {
    const bruto = ler(rel);
    const emails = bruto.match(/[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/g) ?? [];
    for (const e of emails) assert.match(e, /@exemplo\.com\.br$/, `${rel}: e-mail fora do domínio de exemplo: ${e}`);
  }
});

test('CPF/CNPJ no formato de documento têm dígitos verificadores INVÁLIDOS', () => {
  for (const rel of JSONS) {
    for (const t of textosDe(carregar(rel))) {
      for (const m of t.matchAll(RE_CNPJ)) {
        assert.equal(cnpjDigitosValidos(m[0].replace(/\D/g, '')), false, `${rel}: CNPJ com dígitos válidos: ${m[0]}`);
      }
      for (const m of t.matchAll(RE_CPF)) {
        assert.equal(cpfDigitosValidos(m[0].replace(/\D/g, '')), false, `${rel}: CPF com dígitos válidos: ${m[0]}`);
      }
    }
  }
  // Hoje só há documento mascarado; o laço cobre qualquer documento inteiro que entrar nas próximas telas.
});

test('o algoritmo de dígitos verificadores reconhece documentos válidos conhecidos (controle do próprio teste)', () => {
  assert.equal(cpfDigitosValidos('52998224725'), true);
  assert.equal(cpfDigitosValidos('52998224726'), false);
  assert.equal(cnpjDigitosValidos('11222333000181'), true);
  assert.equal(cnpjDigitosValidos('11222333000182'), false);
});

test('o CPF de exemplo conhecido 529.982.247-25 não aparece em dados, páginas, componentes nem scripts', () => {
  const arquivos = [
    ...JSONS,
    ...listar('src/equipe', /\.(astro|json|mjs|ts)$/),
    ...listar('src/components/equipe', /\.astro$/),
    ...listar('src/scripts/equipe', /\.ts$/),
    ...listar('src/layouts/Equipe.astro'),
  ];
  for (const rel of new Set(arquivos)) {
    const t = ler(rel);
    assert.ok(!/529\.?982\.?247-?25/.test(t), `${rel} contém o CPF válido 529.982.247-25`);
  }
});

test('nenhuma chave globalmente proibida (senha, token, segredo, totp, hash, ...) em qualquer JSON', () => {
  for (const rel of JSONS) {
    for (const caminho of caminhosDeChaves(carregar(rel))) {
      const nome = caminho.split('.').pop()!.replace(/\[\]/g, '');
      assert.ok(!CHAVES_PROIBIDAS.test(nome), `${rel}: chave proibida "${caminho}"`);
    }
  }
});

// `codigo` (código de erro "E-4102", "ja_decidido") e `codigoDeExemplo` (código de exemplo do 2º fator, "123456") existem
// em componentes.json de propósito: são valores de EXEMPLO e não o código real de ninguém. Ficam fora da lista de proibidas
// e são verificados aqui: nenhum `codigo*` pode ter cara de segredo real (6 dígitos só é aceito como `codigoDeExemplo`).
test('chaves "codigo*" só carregam código de erro ou o código de exemplo fixo', () => {
  for (const rel of JSONS) {
    const walk = (v: unknown, p: string): void => {
      if (Array.isArray(v)) return v.forEach((x) => walk(x, p));
      if (v && typeof v === 'object') {
        for (const [k, x] of Object.entries(v)) {
          if (/^codigo/i.test(k)) {
            if (k === 'codigoDeExemplo') assert.equal(x, '123456', `${rel}: ${p}.${k} deveria ser o código fixo de exemplo`);
            else assert.match(String(x), /^(E-\d{4}|[a-z_]+)$/, `${rel}: ${p}.${k} não parece código de erro: ${String(x)}`);
          }
          walk(x, `${p}.${k}`);
        }
      }
    };
    walk(carregar(rel), '$');
  }
});

test('textos hostis de exemplo estão presentes (senão o teste de escape não tem o que provar)', () => {
  const todos = JSONS.flatMap((rel) => textosDe(carregar(rel)));
  assert.ok(todos.includes('<b>x</b>'), 'falta <b>x</b>');
  assert.ok(todos.includes('<script>alert(1)</script>'), 'falta <script>alert(1)</script>');
  assert.ok(todos.some((t) => t.startsWith('"><img src=x onerror=')), 'falta "><img src=x onerror=...>');
});

test('matriz por papel: bem formada (3 visões) e cada JSON de visão respeita as chaves ausentes', () => {
  assert.deepEqual([...VISOES], ['suporte', 'financeiro', 'admin']);
  for (const v of VISOES) assert.ok(Array.isArray(AUSENTES_POR_VISAO[v]), `matriz sem a visão ${v}`);
  // Vale a partir da tela 2: `src/equipe/dados/visoes/<visao>.json` (ou <area>-<visao>.json). Hoje não há nenhum.
  const dir = 'src/equipe/dados/visoes';
  const arquivos = existsSync(path.resolve(RAIZ, dir)) ? listar(dir, /\.json$/) : [];
  for (const rel of arquivos) {
    const visao = VISOES.find((v) => path.basename(rel, '.json').endsWith(v));
    assert.ok(visao, `${rel}: nome não termina em uma visão (${VISOES.join(', ')})`);
    const caminhos = caminhosDeChaves(carregar(rel));
    for (const re of AUSENTES_POR_VISAO[visao!]) {
      const ruim = caminhos.filter((c) => re.test(c));
      assert.deepEqual(ruim, [], `${rel}: visão ${visao} traz chave que a matriz proíbe (${re})`);
    }
  }
});
