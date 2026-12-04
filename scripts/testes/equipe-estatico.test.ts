// Varredura estática das telas da equipe (PLAN-011, §8 e §9 item 1). Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, listar, semComentarios } from './equipe-util.ts';

const PAGINAS = listar('src/equipe/paginas', /\.astro$/);
const ARQUIVOS = [
  ...listar('src/equipe', /\.(astro|ts|mjs|json)$/),
  ...listar('src/components/equipe', /\.astro$/),
  ...listar('src/scripts/equipe', /\.ts$/),
  ...listar('src/layouts/Equipe.astro'),
];

// Telas do protótipo anterior, só MOVIDAS para src/equipe/paginas na tela 1 (T1a). Elas são refeitas nas telas seguintes
// do PLAN-011 e então saem desta lista. Cada exceção abaixo vale só para estes arquivos.
const LEGADO = new Set([
  'src/equipe/paginas/admin/auditoria.astro',
  'src/equipe/paginas/clientes.astro',
  'src/equipe/paginas/entrar.astro',
  'src/equipe/paginas/admin/painel.astro',
  'src/equipe/paginas/reembolsos.astro',
  'src/equipe/paginas/admin/seguranca.astro',
  'src/equipe/paginas/admin/equipe.astro',
]);
const NOVOS = ARQUIVOS.filter((f) => !LEGADO.has(f));

/** Remove comentários de bloco/HTML/linha de um fonte antes das varreduras de API (o texto de comentário não executa). */

const conta = (t: string, re: RegExp) => (t.match(re) ?? []).length;

test('a varredura enxerga arquivos (guarda contra glob vazio)', () => {
  assert.ok(PAGINAS.length >= 10, `páginas: ${PAGINAS.length}`);
  assert.ok(NOVOS.some((f) => f.includes('components/equipe')), 'sem componentes novos');
  assert.ok(NOVOS.some((f) => f.includes('scripts/equipe')), 'sem scripts novos');
  assert.ok(ARQUIVOS.includes('src/layouts/Equipe.astro'));
});

test('nenhum arquivo (inclusive legado) usa APIs que escrevem HTML (innerHTML, outerHTML, insertAdjacentHTML, document.write, set:html)', () => {
  const RE = /innerHTML|outerHTML|insertAdjacentHTML|document\.write|set:html/;
  for (const f of ARQUIVOS) assert.ok(!RE.test(semComentarios(ler(f))), `${f}: API de HTML proibida`);
});

test('nenhum arquivo usa is:inline', () => {
  for (const f of ARQUIVOS) assert.ok(!/is:inline/.test(ler(f)), `${f}: is:inline proibido`);
});

test('arquivos novos não têm fetch(, XMLHttpRequest, WebSocket, EventSource nem sendBeacon', () => {
  const RE = /fetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon/;
  for (const f of NOVOS) assert.ok(!RE.test(semComentarios(ler(f))), `${f}: chamada de rede proibida`);
});

test('chamadas de rede nos arquivos legado ficam no baseline (nenhuma nova)', () => {
  // Baseline medido na T1a: nenhum dos arquivos legado, incluindo Equipe.astro, chama fetch/XHR/WebSocket/EventSource/beacon
  // (a API real entra por `equipe-api.ts`, fora desta varredura). Qualquer chamada nova faz este teste falhar.
  const RE = /fetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon/g;
  const total = [...LEGADO].reduce((n, f) => n + conta(semComentarios(ler(f)), RE), 0);
  assert.equal(total, 0, `chamadas de rede nos arquivos legado: ${total} (baseline 0)`);
  assert.equal(conta(semComentarios(ler('src/layouts/Equipe.astro')), RE), 0, 'Equipe.astro (baseline 0)');
});

test('equipe-api.ts é importado só pelos arquivos que já o importavam (Equipe.astro e entrar.astro)', () => {
  const importadores = ARQUIVOS.filter((f) => /equipe-api/.test(semComentarios(ler(f)).replace(/^\s*\*.*$/gm, '')));
  // EXCEÇÃO (telas 4 e 5): index.astro e chamados.astro importam só `modoReal` para escolher o JSON da visão antes de a moldura
  // renderizar (mesma regra do layout, via `visaoDaRequisicao`). Os testes equipe-inicio.test.ts e equipe-chamados.test.ts
  // conferem que é o único nome importado.
  assert.deepEqual(importadores.sort(), ['src/equipe/paginas/chamados.astro', 'src/equipe/paginas/entrar.astro', 'src/equipe/paginas/index.astro', 'src/layouts/Equipe.astro']);
});

test('arquivos novos não têm URL externa https?://', () => {
  for (const f of NOVOS) assert.ok(!/https?:\/\//.test(ler(f)), `${f}: URL externa`);
});

// EXCEÇÃO (legado): seguranca.astro tem um link para claude.ai (artefato do painel). Sai quando a tela 10 refizer a página.
test('arquivos legado: a única URL externa é o link de seguranca.astro para claude.ai', () => {
  const achadas = [...LEGADO].flatMap((f) => (ler(f).match(/https?:\/\/[^\s"'<>)]+/g) ?? []).map((u) => `${f} ${u}`));
  assert.deepEqual(achadas, ['src/equipe/paginas/admin/seguranca.astro https://claude.ai/artifact/HPpHTMdkdzKGD2T5Xr41d6']);
});

const RE_HEX = /(?<![\w&])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b/g;

test('arquivos novos não têm cor hexadecimal (cores vêm de var(--...); hex só em equipe.css)', () => {
  for (const f of NOVOS) assert.deepEqual(ler(f).match(RE_HEX) ?? [], [], `${f}: hex de cor`);
});

// A exceção do âmbar #d98a00 (chamados.astro) acabou na tela 5: nenhum arquivo legado tem cor hexadecimal.
test('arquivos legado: nenhum tem cor hexadecimal (o âmbar #d98a00 saiu com a tela 5)', () => {
  const hex = [...LEGADO].flatMap((f) => (ler(f).match(/#[0-9a-fA-F]{6}\b/g) ?? []).map((h) => `${f} ${h.toLowerCase()}`));
  assert.deepEqual(hex.sort(), []);
});

test('cada página nova tem exatamente um <h1', () => {
  // Página nova que usa a moldura recebe o <h1> do layout (um só); as demais desenham o próprio.
  for (const f of PAGINAS.filter((p) => !LEGADO.has(p))) {
    const t = ler(f);
    const doLayout = /layouts\/Equipe\.astro/.test(t) ? 1 : 0;
    assert.equal(conta(t, /<h1[\s>]/g) + doLayout, 1, `${f}: precisa de um <h1`);
  }
});

// EXCEÇÃO (legado): as páginas movidas desenham o <h1> pelo layout Equipe.astro, não no arquivo da página.
test('páginas legado: h1 vem do layout Equipe.astro (um só, nenhuma página repete)', () => {
  assert.equal(conta(ler('src/layouts/Equipe.astro'), /<h1[\s>]/g) >= 1, true, 'layout sem <h1');
  for (const f of PAGINAS.filter((p) => LEGADO.has(p))) {
    const t = ler(f);
    // EXCEÇÃO: entrar.astro tem dois ramos que nunca aparecem juntos ({real && …} e a maquete), cada um com o seu <h1>.
    // O teste do astro dev (equipe-dev.test.ts, "cada estado de ?passo=") confere exatamente um <h1> renderizado por estado.
    const proprios = conta(t, /<h1[\s>]/g) - (f.endsWith('/entrar.astro') ? 1 : 0);
    const usaLayout = /layouts\/Equipe\.astro/.test(t);
    assert.ok(proprios + (usaLayout ? 1 : 0) === 1 || proprios === 1, `${f}: h1 próprio=${proprios}, usa layout=${usaLayout}`);
  }
});

/** Abre cada tag `<nome ...>` (atributos podem ter `>` dentro de {}), devolvendo o texto da tag. */
function tags(t: string, nome: string): string[] {
  const out: string[] = [];
  const re = new RegExp(`<${nome}(?=[\\s>/])`, 'g');
  for (let m = re.exec(t); m; m = re.exec(t)) {
    let i = m.index + m[0].length;
    let chaves = 0;
    let aspas = '';
    for (; i < t.length; i++) {
      const c = t[i];
      if (aspas) { if (c === aspas) aspas = ''; continue; }
      if (c === '"' || c === "'") aspas = c;
      else if (c === '{') chaves++;
      else if (c === '}') chaves--;
      else if (c === '>' && chaves <= 0) break;
    }
    out.push(t.slice(m.index, i + 1));
  }
  return out;
}

const FONTES_HTML = [...PAGINAS, ...listar('src/components/equipe', /\.astro$/), 'src/layouts/Equipe.astro'].filter((f) => !LEGADO.has(f));
const FONTES_LEGADO = PAGINAS.filter((f) => LEGADO.has(f));

test('toda <table> tem <caption> ou aria-label', () => {
  for (const f of FONTES_HTML) {
    const t = ler(f);
    for (const tab of tags(t, 'table')) {
      const depois = t.slice(t.indexOf(tab), t.indexOf('</table>', t.indexOf(tab)));
      assert.ok(/aria-label/.test(tab) || /<caption[\s>]/.test(depois), `${f}: <table> sem caption/aria-label`);
    }
  }
});

test('todo <th> tem scope', () => {
  for (const f of FONTES_HTML) for (const th of tags(ler(f), 'th')) assert.match(th, /\bscope=/, `${f}: ${th.slice(0, 60)}`);
});

test('todo <dialog> tem aria-labelledby', () => {
  let n = 0;
  for (const f of FONTES_HTML) for (const d of tags(ler(f), 'dialog')) {
    n++;
    assert.match(d, /aria-labelledby=/, `${f}: <dialog> sem aria-labelledby`);
  }
  assert.ok(n >= 2, 'esperava ao menos os 2 diálogos novos (motivo e reautenticação)');
});

test('todo input/select/textarea (exceto hidden) tem rótulo: for+id, aria-label(ledby) ou label que o envolve', () => {
  for (const f of FONTES_HTML) {
    const t = ler(f);
    for (const nome of ['input', 'select', 'textarea']) {
      for (const tag of tags(t, nome)) {
        if (/type="hidden"/.test(tag)) continue;
        const id = tag.match(/\bid=(?:"([^"]+)"|\{`([^`]+)`\})/);
        const idTxt = id ? (id[1] ?? id[2]) : null;
        const comAria = /aria-label(ledby)?=/.test(tag);
        const comFor = idTxt ? new RegExp(`<label[^>]*for=(?:"|\\{\`)${idTxt.replace(/[$.*+?^()[\]{}|\\]/g, '\\$&')}`).test(t) : false;
        const pos = t.indexOf(tag);
        const abre = t.lastIndexOf('<label', pos);
        const fecha = t.lastIndexOf('</label>', pos);
        const envolvido = abre > fecha && abre >= 0;
        assert.ok(comAria || comFor || envolvido, `${f}: <${nome}> sem rótulo: ${tag.slice(0, 80)}`);
      }
    }
  }
});

// EXCEÇÃO (legado): time.astro cita "Chave física para o Admin: fora da v1" como DECISÃO (D-07), não como exigência.
test('"chave física" não aparece como exigência (D-07): só a frase de decisão "fora da v1" em admin/equipe.astro (legado)', () => {
  for (const f of ARQUIVOS) {
    const t = ler(f);
    for (const m of t.matchAll(/chave f[ií]sica[^\n]*/gi)) {
      assert.equal(f, 'src/equipe/paginas/admin/equipe.astro', `${f}: "chave física" fora da exceção`);
      assert.match(m[0], /fora da v1/, `${f}: "chave física" sem a ressalva "fora da v1"`);
    }
  }
  for (const f of NOVOS) assert.ok(!/chave f[ií]sica/i.test(ler(f)), `${f}: "chave física" em arquivo novo`);
});

// Violações de acessibilidade no LEGADO (telas movidas, refeitas nas telas 2 a 11). A lista só pode ENCOLHER: uma violação
// nova, ou uma a mais num arquivo, derruba o teste; quando uma tela é refeita ela sai de LEGADO e destas listas.
function violacoesLegado(): string[] {
  const v: string[] = [];
  for (const f of FONTES_LEGADO) {
    const t = ler(f);
    for (const tab of tags(t, 'table')) {
      const depois = t.slice(t.indexOf(tab), t.indexOf('</table>', t.indexOf(tab)));
      if (!/aria-label/.test(tab) && !/<caption[\s>]/.test(depois)) v.push(`${f}: table sem caption/aria-label`);
    }
    for (const th of tags(t, 'th')) if (!/\bscope=/.test(th)) v.push(`${f}: th sem scope`);
    for (const d of tags(t, 'dialog')) if (!/aria-labelledby=/.test(d)) v.push(`${f}: dialog sem aria-labelledby`);
  }
  return v.sort();
}
const LEGADO_CONHECIDO: Record<string, number> = {
  'src/equipe/paginas/admin/auditoria.astro: table sem caption/aria-label': 1,
  'src/equipe/paginas/admin/auditoria.astro: th sem scope': 5,
  'src/equipe/paginas/clientes.astro: table sem caption/aria-label': 1,
  'src/equipe/paginas/clientes.astro: th sem scope': 3,
  'src/equipe/paginas/admin/seguranca.astro: table sem caption/aria-label': 1,
  'src/equipe/paginas/admin/seguranca.astro: th sem scope': 4,
  'src/equipe/paginas/admin/equipe.astro: table sem caption/aria-label': 2,
  'src/equipe/paginas/admin/equipe.astro: th sem scope': 9,
};

test('legado: violações de tabela/th/dialog não passam do que já existia (lista só encolhe)', () => {
  const atuais = violacoesLegado();
  const contagem = (l: string[]) => l.reduce<Record<string, number>>((m, x) => ((m[x] = (m[x] ?? 0) + 1), m), {});
  for (const [k, n] of Object.entries(contagem(atuais))) assert.ok((LEGADO_CONHECIDO[k] ?? 0) >= n, `violação nova no legado: ${k} (x${n}, conhecido x${LEGADO_CONHECIDO[k] ?? 0})`);
});


// ---- Tela 2: moldura -------------------------------------------------------------------------------------------------

const MOLDURA = [
  'src/layouts/Equipe.astro',
  ...['MenuLateral', 'BarraTopo', 'VerComo', 'SeletorTema', 'AvisoSessao', 'SoPara'].map((n) => `src/components/equipe/${n}.astro`),
  ...['tema', 'aviso-sessao', 'atalhos', 'visao'].map((n) => `src/scripts/equipe/${n}.ts`),
];

test('tela 2: a moldura tem todos os arquivos esperados e eles são varridos', () => {
  for (const f of MOLDURA) assert.ok(ARQUIVOS.includes(f) || listar(f).length === 1, `${f} não encontrado`);
});

test('tela 2: a chave antiga equipe-papel não existe em lugar nenhum de src/ da equipe (nem data-papel-sel)', () => {
  for (const f of [...ARQUIVOS, ...MOLDURA]) assert.doesNotMatch(ler(f), /equipe-papel|data-papel-sel/, `${f}: restou o papel no navegador`);
});

test('tela 2 e 5: nenhum arquivo da equipe tem #d98a00 (sem exceção desde a tela 5)', () => {
  for (const f of ARQUIVOS) assert.doesNotMatch(ler(f), /#d98a00/i, `${f}: âmbar fora de token`);
  assert.doesNotMatch(ler('src/styles/equipe.css').replace(/--warn:[^;]*;/g, ''), /#d98a00/i);
});

test('tela 2: nenhum script inline novo na moldura (a CSP planejada não aceita) e nenhum <script> escrito à mão fora do bundle do Astro', () => {
  for (const f of MOLDURA) {
    const t = ler(f);
    assert.doesNotMatch(t, /is:inline/, `${f}: is:inline`);
    // O único <script> permitido é o bundle `<script>` sem atributos (o Astro empacota) e só no layout.
    const scripts = t.match(/<script\b[^>]*>/g) ?? [];
    for (const s of scripts) assert.equal(s, '<script>', `${f}: ${s}`);
    if (f !== 'src/layouts/Equipe.astro') assert.equal(scripts.length, 0, `${f}: script em componente`);
  }
});

test('tela 2: o tema usa a chave of-theme e o seletor Sistema/Claro/Escuro (sem script inline novo)', () => {
  assert.match(ler('src/scripts/equipe/tema.ts'), /const CHAVE = 'of-theme'/);
  const s = ler('src/components/equipe/SeletorTema.astro');
  for (const v of ['auto', 'light', 'dark']) assert.match(s, new RegExp(`value="${v}"`));
  for (const rot of ['Sistema', 'Claro', 'Escuro']) assert.match(s, new RegExp(`<span>${rot}</span>`));
  assert.match(ler('src/components/equipe/BarraTopo.astro'), /<SeletorTema/);
});

test('tela 2: diálogo do aviso de sessão tem aria-labelledby, "Continuar sessão" é botão e não há timer que renove', () => {
  const a = ler('src/components/equipe/AvisoSessao.astro');
  assert.match(a, /<dialog[^>]*aria-labelledby="eq-aviso-sessao-t"/);
  assert.match(a, /<h2 id="eq-aviso-sessao-t"/);
  assert.match(a, /<button[^>]*data-eq-aviso-continuar[^>]*>Continuar sessão<\/button>/);
  const js = semComentarios(ler('src/scripts/equipe/aviso-sessao.ts'));
  assert.doesNotMatch(js, /setTimeout|setInterval|requestAnimationFrame/, 'relógio no aviso: a sessão não pode renovar sozinha');
  assert.doesNotMatch(js, /keydown|mousemove|focusin/, 'a sessão só continua por clique');
  // O foco volta a quem abriu: o evento close devolve o foco.
  assert.match(js, /addEventListener\('close'/);
  assert.match(js, /origem\.focus\(\)/);
});

test('tela 2: o botão "Simular aviso" fica na faixa de exemplo, só na maquete', () => {
  const l = ler('src/layouts/Equipe.astro');
  assert.match(l, /\{!real && \(\s*<div class="eq-faixa-acoes">[\s\S]*?data-eq-aviso-abrir[^>]*>Simular aviso<\/button>/);
});

test('tela 2: o menu é filtrado no servidor (sem hidden) e os links levam ?como=', () => {
  const m = ler('src/components/equipe/MenuLateral.astro');
  assert.doesNotMatch(m, /(?<!aria-)\bhidden(?![-\w])/);
  const v = ler('src/scripts/equipe/visao.ts');
  assert.match(v, /\?como=\$\{visao\}/);
  assert.doesNotMatch(ler('src/layouts/Equipe.astro'), /data-papeis|\[data-so\]/, 'recorte por papel no navegador');
});

test('tela 2: a moldura não chama a API além de equipe-api (mesmos importadores) e a busca é um formulário GET para Clientes', () => {
  const b = ler('src/components/equipe/BarraTopo.astro');
  assert.match(b, /<form[^>]*role="search"[^>]*method="get"/);
  assert.match(b, /<label[^>]*for="eq-busca-campo"/);
  assert.doesNotMatch(b, /equipe-api/);
});

test('tela 2: nenhuma página usa a moldura com papéis ou "pagina" na mão (a fonte é rotas.mjs)', () => {
  for (const f of PAGINAS) {
    const t = ler(f);
    if (!/layouts\/Equipe\.astro/.test(t)) continue;
    assert.doesNotMatch(t, /\bpapeis=|\bpagina=/, `${f}: papéis fora de rotas.mjs`);
  }
});

// Regressão (tela 5): um glob entre aspas com "/*" não pode esconder o resto do arquivo das varreduras.
test('semComentarios: glob entre aspas não abre comentário; comentários de verdade saem', () => {
  const t = "const a = import.meta.glob('../d/*/x.json');\nfetch('/proibido');\n/* bloco */ const b = 1; // linha\n<!-- html -->";
  const s = semComentarios(t);
  assert.ok(s.includes("fetch('/proibido')"), 'código depois do glob sumiu');
  assert.ok(s.includes("'../d/*/x.json'"));
  assert.ok(!s.includes('bloco') && !s.includes('linha') && !s.includes('html'));
  for (const f of ['src/layouts/Equipe.astro', 'src/equipe/paginas/index.astro', 'src/equipe/paginas/chamados.astro']) {
    const bruto = ler(f);
    // O fim do arquivo (fora de comentário) tem de continuar visível depois da limpeza.
    const ultima = bruto.trimEnd().split('\n').pop()!.trim();
    assert.ok(semComentarios(bruto).includes(ultima), `${f}: a limpeza engoliu o fim do arquivo`);
  }
});
