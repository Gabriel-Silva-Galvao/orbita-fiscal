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

// Tela 12: não há mais lista LEGADO. As 7 telas refeitas seguem as mesmas regras de qualquer arquivo novo. Exceções nomeadas
// (só estas, cada uma com o motivo no teste que a usa): o link do painel em seguranca.astro (URL externa) e o segundo <h1> de
// entrar.astro (ramos que nunca aparecem juntos).
const NOVOS = ARQUIVOS;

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

test('equipe-api.ts é importado só pelos arquivos que já o importavam (Equipe.astro e entrar.astro)', () => {
  const importadores = ARQUIVOS.filter((f) => /equipe-api/.test(semComentarios(ler(f)).replace(/^\s*\*.*$/gm, '')));
  // EXCEÇÃO (telas 4 e 5): index.astro e chamados.astro importam só `modoReal` para escolher o JSON da visão antes de a moldura
  // renderizar (mesma regra do layout, via `visaoDaRequisicao`). Os testes equipe-inicio.test.ts e equipe-chamados.test.ts
  // conferem que é o único nome importado. PLAN-012 C4: clientes-real.ts e reauth-real.ts (modo real das telas 6 e 7) também importam; PLAN-012 C7: reembolsos-real.ts (tela 7), e só eles.
  assert.deepEqual(importadores.sort(), ['src/equipe/paginas/chamados.astro', 'src/equipe/paginas/entrar.astro', 'src/equipe/paginas/index.astro', 'src/layouts/Equipe.astro', 'src/scripts/equipe/auditoria-real.ts', 'src/scripts/equipe/clientes-real.ts', 'src/scripts/equipe/reauth-real.ts', 'src/scripts/equipe/reembolsos-real.ts', 'src/scripts/equipe/troca-area.ts']); // auditoria-real.ts: PLAN-014 C5 (D-16); troca-area.ts: PLAN-014 C9 (D-12)
});

// EXCEÇÃO nomeada (decisão do dono, 05/12/2026, "Limpar e manter o link"): seguranca.astro tem um link para claude.ai
// (artefato do painel). Nenhum outro arquivo tem URL externa.
test('nenhum arquivo tem URL externa, salvo o link de seguranca.astro para claude.ai (lista exata)', () => {
  const achadas = NOVOS.flatMap((f) => (ler(f).match(/https?:\/\/[^\s"'<>)]+/g) ?? []).map((u) => `${f} ${u}`));
  assert.deepEqual(achadas, ['src/equipe/paginas/admin/seguranca.astro https://claude.ai/artifact/HPpHTMdkdzKGD2T5Xr41d6']);
});

// QA-096 (PLAN-012, C0): URL sem esquema (//host), javascript: e data: em atributos que carregam recurso ou navegação.
// Mesma lista de exceções do teste exato acima: nenhuma (o link do claude.ai tem https://, não entra nesta regra).
const RE_URL_ATRIBUTO = /(href|src|action|formaction|srcset)\s*=\s*["']?\s*(\/\/|javascript:|data:)/i;
// srcset lista candidatos separados por vírgula: uma URL ruim em qualquer posição conta.
const RE_SRCSET_RUIM = /srcset\s*=\s*["'][^"']*?(?:^|,)\s*(\/\/|javascript:|data:)/i;

test('QA-096: nenhum arquivo tem href/src/action/formaction/srcset com //, javascript: ou data: (sem distinguir maiúsculas)', () => {
  for (const f of NOVOS) {
    const t = semComentarios(ler(f));
    assert.doesNotMatch(t, RE_URL_ATRIBUTO, `${f}: URL sem esquema, javascript: ou data: em atributo`);
    assert.doesNotMatch(t, RE_SRCSET_RUIM, `${f}: srcset com URL ruim`);
  }
});

test('QA-096, controles negativos: cada forma é pega pela varredura', () => {
  const amostras = [
    '<a href="//evil.example/x">', "<a href='//evil.example'>", '<a href=//evil.example>', '<a HREF = " //evil.example">',
    '<a href="javascript:alert(1)">', '<a href="JavaScript:alert(1)">', '<a href=" javascript:alert(1)">',
    '<img src="data:image/svg+xml;base64,AAA">', '<IMG SRC="DATA:text/html,x">',
    '<form action="//evil.example">', '<form action="javascript:void(0)">',
    '<button formaction="//evil.example">', '<button formaction="data:text/html,x">',
    '<img srcset="//evil.example/a.png 1x">', '<img srcset="/ok.png 1x, //evil.example/b.png 2x">', '<img srcset="/ok.png 1x, data:image/png;base64,AA 2x">',
  ];
  for (const a of amostras) assert.ok(RE_URL_ATRIBUTO.test(a) || RE_SRCSET_RUIM.test(a), `não pegou: ${a}`);
  // Formas legítimas continuam livres (o teste não pode reprovar tudo).
  for (const ok of ['<a href="/equipe/clientes">', '<a href="#conteudo">', '<img src="/equipe/joao.svg">', '<form action="/equipe/clientes">', '<img srcset="/a.png 1x, /b.png 2x">'])
    assert.ok(!RE_URL_ATRIBUTO.test(ok) && !RE_SRCSET_RUIM.test(ok), `falso positivo: ${ok}`);
});

test('QA-096: o controle da regra <script sem distinguir maiúsculas pega <SCRIPT> (QA-092/PLAN-012 item e)', () => {
  const regra = /<script\b[^>]*>/gi;
  assert.deepEqual('<SCRIPT src="x">'.match(regra), ['<SCRIPT src="x">']);
  assert.notDeepEqual(('<SCRIPT>'.match(regra) ?? []).filter((s) => s !== '<script>'), [], 'um <SCRIPT> escrito à mão precisa reprovar a regra do bundle');
});

const RE_HEX = /(?<![\w&])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b/g;

test('arquivos novos não têm cor hexadecimal (cores vêm de var(--...); hex só em equipe.css)', () => {
  for (const f of NOVOS) assert.deepEqual(ler(f).match(RE_HEX) ?? [], [], `${f}: hex de cor`);
});

test('cada página tem exatamente um <h1', () => {
  // Página que usa a moldura recebe o <h1> do layout (um só); as demais desenham o próprio.
  assert.equal(conta(ler('src/layouts/Equipe.astro'), /<h1[\s>]/g) >= 1, true, 'layout sem <h1');
  for (const f of PAGINAS) {
    const t = ler(f);
    const doLayout = /layouts\/Equipe\.astro/.test(t) ? 1 : 0;
    // EXCEÇÃO nomeada: entrar.astro tem dois ramos que nunca aparecem juntos ({real && …} e a maquete), cada um com o seu <h1>.
    // O teste do astro dev (equipe-dev.test.ts, "cada estado de ?passo=") confere exatamente um <h1> renderizado por estado.
    const proprios = conta(t, /<h1[\s>]/g) - (f.endsWith('/entrar.astro') ? 1 : 0);
    assert.equal(proprios + doLayout, 1, `${f}: precisa de um <h1`);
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

const FONTES_HTML = [...PAGINAS, ...listar('src/components/equipe', /\.astro$/), 'src/layouts/Equipe.astro'];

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

// EXCEÇÃO nomeada: admin/equipe.astro cita "Chave física para o Admin: fora da v1" como DECISÃO (D-07), não como exigência.
test('"chave física" não aparece como exigência (D-07): só a frase de decisão "fora da v1" em admin/equipe.astro', () => {
  for (const f of ARQUIVOS) {
    const t = ler(f);
    for (const m of t.matchAll(/chave f[ií]sica[^\n]*/gi)) {
      assert.equal(f, 'src/equipe/paginas/admin/equipe.astro', `${f}: "chave física" fora da exceção`);
      assert.match(m[0], /fora da v1/, `${f}: "chave física" sem a ressalva "fora da v1"`);
    }
  }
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
    const scripts = t.match(/<script\b[^>]*>/gi) ?? [];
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
