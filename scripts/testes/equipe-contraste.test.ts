// Contraste WCAG das cores das telas da equipe (PLAN-011, tela 1, Q-P7 / D-11: opção A decidida em 04/12/2026). Rodar: npm run test:site
// Lê tokens.css (marca) e equipe.css (--warn, --danger, --info, só no escopo .eq).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler } from './equipe-util.ts';

type RGB = [number, number, number];
type Tema = 'claro' | 'escuro';

const hex = (h: string): RGB => {
  const m = /^#([0-9a-f]{6})$/i.exec(h.trim());
  assert.ok(m, `cor inválida: ${h}`);
  const n = parseInt(m![1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
};
const lin = (c: number) => { const s = c / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; };
const lum = ([r, g, b]: RGB) => 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
export function razao(a: RGB, b: RGB): number {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}
/** Cor `fg` com opacidade `alfa` sobre `fundo` (é o que color-mix(fg N%, transparent) produz sobre o fundo). */
const sobre = (fg: RGB, alfa: number, fundo: RGB): RGB => fg.map((c, i) => Math.round(c * alfa + fundo[i] * (1 - alfa))) as RGB;

/** Variáveis `--nome: #hex` de um bloco CSS que começa em `abertura` (texto literal do seletor). */
function bloco(css: string, abertura: RegExp): Record<string, string> {
  const m = abertura.exec(css);
  assert.ok(m, `bloco CSS não achado: ${abertura}`);
  const fim = css.indexOf('}', m!.index);
  const corpo = css.slice(m!.index, fim);
  const vars: Record<string, string> = {};
  for (const v of corpo.matchAll(/--([\w-]+):\s*([^;]+);/g)) vars[v[1]] = v[2].replace(/\/\*.*?\*\//g, '').trim();
  return vars;
}

const tokens = ler('src/styles/tokens.css');
const equipe = ler('src/styles/equipe.css');

const marca: Record<Tema, Record<string, string>> = {
  claro: bloco(tokens, /:root,\s*\[data-theme="light"\]\s*\{/),
  escuro: bloco(tokens, /\[data-theme="dark"\]\s*\{/),
};
const opcaoA: Record<Tema, Record<string, string>> = {
  claro: bloco(equipe, /^\.eq\s*\{/m),
  escuro: bloco(equipe, /^:root\[data-theme='dark'\] \.eq\s*\{/m),
};

function paleta(tema: Tema) {
  const base = Object.fromEntries(Object.entries(marca[tema]).map(([k, v]) => [k, v]));
  const tom: Record<string, string> = {};
  for (const nome of ['warn', 'danger', 'info']) tom[nome] = opcaoA[tema][nome];
  return { base, tom };
}

const TEMAS: Tema[] = ['claro', 'escuro'];

test('os blocos de cor foram lidos (guarda contra regex vazia)', () => {
  for (const t of TEMAS) {
    for (const k of ['bg', 'surface', 'ink', 'mute', 'brand', 'line-strong']) assert.match(marca[t][k], /^#[0-9a-f]{6}$/i, `${t} ${k}`);
    for (const k of ['warn', 'danger', 'info']) assert.match(opcaoA[t][k], /^#[0-9a-f]{6}$/i, `A ${t} ${k}`);
  }
});

test('D-11: a opção B não existe mais e os tokens novos não foram para o design system', () => {
  assert.doesNotMatch(equipe, /eq-opcao-b/);
  assert.doesNotMatch(equipe, /eq-opcao-a\s*[,{]/);
  assert.doesNotMatch(tokens, /--(warn|danger|info)\s*:/);
});

test('a fórmula WCAG bate com valores conhecidos (controle do próprio teste)', () => {
  assert.ok(Math.abs(razao([0, 0, 0], [255, 255, 255]) - 21) < 1e-9);
  assert.ok(Math.abs(razao([119, 119, 119], [255, 255, 255]) - 4.48) < 0.01);
  assert.equal(razao([10, 20, 30], [10, 20, 30]), 1);
});

for (const tema of TEMAS) {
  const { base } = paleta(tema);
  const fundos = { bg: hex(base.bg), surface: hex(base.surface) };

  for (const [nomeFundo, fundo] of Object.entries(fundos)) {
    test(`texto principal e de apoio sobre ${nomeFundo}, tema ${tema}: mínimo 4,5:1`, () => {
      for (const t of ['ink', 'mute', 'brand']) assert.ok(razao(hex(base[t]), fundo) >= 4.5, `${t} sobre ${nomeFundo} (${tema}): ${razao(hex(base[t]), fundo).toFixed(2)}`);
    });
    test(`borda de controle (--line-strong) sobre ${nomeFundo}, tema ${tema}: mínimo 3:1`, () => {
      const r = razao(hex(base['line-strong']), fundo);
      assert.ok(r >= 3, `line-strong sobre ${nomeFundo} (${tema}): ${r.toFixed(2)}`);
    });
    test(`anel de foco (outline 3px em --brand) sobre ${nomeFundo}, tema ${tema}: mínimo 3:1`, () => {
      const r = razao(hex(base.brand), fundo);
      assert.ok(r >= 3, `brand sobre ${nomeFundo} (${tema}): ${r.toFixed(2)}`);
    });
  }

  test(`texto sobre preenchimento brand (--on-brand), tema ${tema}: mínimo 4,5:1`, () => {
    assert.ok(razao(hex(base['on-brand']), hex(base.brand)) >= 4.5);
  });

  {
    const { base: b, tom } = paleta(tema);
    for (const [nomeFundo, fundoHex] of [['bg', b.bg], ['surface', b.surface]] as const) {
      const fundo = hex(fundoHex);
      // Pílula: texto na cor do tom, sobre fundo = tom a 14% sobre a superfície (equipe.css, .eq-pil).
      for (const nome of ['brand', 'warn', 'info', 'danger', 'mute'] as const) {
        const cor = hex(nome === 'brand' ? b.brand : nome === 'mute' ? b.mute : tom[nome]);
        test(`pílula "${nome}" texto sobre fundo tingido (sobre ${nomeFundo}), tema ${tema}, opção A: mínimo 4,5:1`, () => {
          const tinta = sobre(cor, 0.14, fundo);
          const r = razao(cor, tinta);
          assert.ok(r >= 4.5, `pílula ${nome} A/${tema}/${nomeFundo}: ${r.toFixed(2)}:1`);
        });
      }
      for (const nome of ['warn', 'danger', 'info'] as const) {
        test(`marcador/borda da pílula "${nome}" sobre ${nomeFundo}, tema ${tema}, opção A: mínimo 3:1`, () => {
          const r = razao(hex(tom[nome]), fundo);
          assert.ok(r >= 3, `${nome} A/${tema}/${nomeFundo}: ${r.toFixed(2)}:1`);
        });
      }
    }
  }
}

// ---- Visual de dashboard, passo A (direção do dono, 04/12/2026: padrão da Órbita, mais intuitivo) -------------------------------
// Pares novos nos DOIS temas: cores de série dos gráficos (--serie-1/--serie-2, validadas com validate_palette.js do dataviz),
// o item ativo do menu e a linha em hover (marca misturada sobre a superfície), o texto de apoio sobre o fundo das abas.
const escuroSistema = bloco(equipe, /^\s*:root:not\(\[data-theme='light'\]\) \.eq\s*\{/m);

test('dashboard: escuro pelo sistema e escuro escolhido têm as mesmas cores da equipe (inclusive as séries)', () => {
  for (const k of ['warn', 'danger', 'info', 'serie-1', 'serie-2']) {
    assert.match(opcaoA.escuro[k], /^#[0-9a-f]{6}$/i, `escuro ${k}`);
    assert.equal(escuroSistema[k], opcaoA.escuro[k], `escuro pelo sistema ${k}`);
  }
});

for (const tema of TEMAS) {
  const { base } = paleta(tema);
  const surface = hex(base.surface);
  for (const nome of ['serie-1', 'serie-2'] as const) {
    test(`gráfico: ${nome} sobre a superfície, tema ${tema}: mínimo 3:1 (marca, não texto)`, () => {
      const r = razao(hex(opcaoA[tema][nome]), surface);
      assert.ok(r >= 3, `${nome} (${tema}): ${r.toFixed(2)}:1`);
    });
    test(`gráfico: ${nome} sobre o fundo da página, tema ${tema}: mínimo 3:1`, () => {
      const r = razao(hex(opcaoA[tema][nome]), hex(base.bg));
      assert.ok(r >= 3, `${nome} sobre bg (${tema}): ${r.toFixed(2)}:1`);
    });
  }
  test(`gráfico: --serie-1 e --serie-2 são distintas entre si, tema ${tema}`, () => {
    const [a, b] = [hex(opcaoA[tema]['serie-1']), hex(opcaoA[tema]['serie-2'])];
    const dist = Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
    assert.ok(dist > 120, `distância RGB ${dist.toFixed(0)}`);
  });
  test(`menu: texto (--ink) sobre o item ativo (marca 12% sobre a superfície) e sobre o hover (7%), tema ${tema}: mínimo 4,5:1`, () => {
    for (const alfa of [0.12, 0.07]) {
      const fundo = sobre(hex(base.brand), alfa, surface);
      const r = razao(hex(base.ink), fundo);
      assert.ok(r >= 4.5, `ink sobre marca ${alfa} (${tema}): ${r.toFixed(2)}:1`);
    }
  });
  test(`tabela: texto (--ink e --mute) sobre linha em hover (marca 7% sobre a superfície), tema ${tema}: mínimo 4,5:1`, () => {
    const fundo = sobre(hex(base.brand), 0.07, surface);
    for (const t of ['ink', 'mute']) assert.ok(razao(hex(base[t]), fundo) >= 4.5, `${t} (${tema})`);
  });
  test(`abas e dica: --mute e --ink sobre --bg (fundo das abas) e --surface, tema ${tema}: mínimo 4,5:1`, () => {
    for (const f of ['bg', 'surface']) for (const t of ['ink', 'mute']) assert.ok(razao(hex(base[t]), hex(base[f])) >= 4.5, `${t}/${f} (${tema})`);
  });
  test(`toast: borda de erro (--danger) e de informação (--info) sobre a superfície, tema ${tema}: mínimo 3:1`, () => {
    for (const t of ['danger', 'info']) assert.ok(razao(hex(opcaoA[tema][t]), surface) >= 3, `${t} (${tema})`);
  });
}

test('dashboard: a única regra de preferência do sistema é o escuro automático (como no site)', () => {
  const medias = equipe.match(/@media \(prefers-color-scheme[^)]*\)/g) ?? [];
  assert.deepEqual(medias, ['@media (prefers-color-scheme: dark)']);
});
