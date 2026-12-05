// Tela 12, Revisão final (PLAN-011), primeiro lote: varredura estática. Rodar: npm run test:site
// O HTML renderizado (um só seletor "Estado", os 5 estados nas telas 6 a 10) é conferido em scripts/testes-equipe/equipe-dev.test.ts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, listar, semComentarios } from './equipe-util.ts';

const moldura = ler('src/layouts/Equipe.astro');
const css = ler('src/styles/equipe.css');
const PAGINAS_DA_MOLDURA = listar('src/equipe/paginas', /\.astro$/).filter((p) => !/(entrar|componentes)\.astro$/.test(p));
// Reembolsos fica de fora: o teste "reembolsos (tela 7): ?estado= é ignorado" (equipe-dev.test.ts) fixa que a página ignora ?estado=.
const TELAS_6_A_10 = [
  'src/equipe/paginas/clientes.astro',
  'src/equipe/paginas/admin/clientes.astro',
  'src/equipe/paginas/admin/painel.astro',
  'src/equipe/paginas/admin/equipe.astro',
  'src/equipe/paginas/admin/auditoria.astro',
  'src/equipe/paginas/admin/seguranca.astro',
];

test('revisão: nenhum "decidir=" nas páginas, nenhum "eq-decidir" no código e a moldura não tem a propriedade', () => {
  for (const p of listar('src/equipe/paginas', /\.astro$/)) assert.doesNotMatch(ler(p), /\bdecidir=/, p);
  for (const f of [...listar('src', /\.(astro|css|ts|mjs)$/)]) assert.doesNotMatch(ler(f), /eq-decidir/, f);
  assert.doesNotMatch(moldura, /decidir/);
  assert.ok(!moldura.includes('Para decidir nesta tela'));
});

test('revisão: as classes de protótipo sem uso e as regras globais de tabela saíram da moldura', () => {
  const estilo = moldura.slice(moldura.indexOf('<style>'));
  for (const c of ['cx', 'grade', 'numeros', 'num', 'tabela', 'pilula', 'kv', 'acoes', 'bt', 'busca', 'campo', 'nota']) {
    assert.ok(!new RegExp(`:global\\(\\.${c}\\b`).test(estilo), `.${c} continua na moldura`);
  }
  assert.doesNotMatch(estilo, /:global\((table|th|td)\)/);
  assert.doesNotMatch(estilo, /white-space:\s*nowrap|text-transform:\s*uppercase/);
});

test('revisão: o título (h1) fica dentro de <main id="conteudo"> e a recusa não repete o h1 como h2', () => {
  const m = moldura.indexOf('<main id="conteudo"');
  const fim = moldura.indexOf('</main>');
  const h1 = moldura.indexOf('<h1>');
  assert.ok(m > 0 && h1 > m && h1 < fim, 'h1 fora do main');
  assert.equal(moldura.match(/<h1\b/g)?.length, 1);
  assert.ok(moldura.indexOf('<header class="eq-topo">') > m);
  assert.doesNotMatch(moldura.slice(m, fim), /<h2>Seu papel não abre esta tela<\/h2>/);
  assert.match(ler('src/equipe/paginas/entrar.astro'), /<main id="conteudo"/);
});

test('revisão: uma faixa de exemplo só; as páginas da moldura não usam mais o BannerAmbiente e as telas 6 a 10 passam a lista fechada', () => {
  for (const p of PAGINAS_DA_MOLDURA) assert.doesNotMatch(ler(p), /BannerAmbiente/, p);
  assert.match(moldura, /SeletorEstado/);
  for (const p of TELAS_6_A_10) {
    const s = ler(p);
    assert.match(s, /estados=\{ESTADOS_(FAIXA|AUDITORIA)\}/, p);
    assert.match(s, /<TelaComEstado /, p);
  }
  assert.match(ler('src/equipe/paginas/admin/auditoria.astro'), /ESTADOS_AUDITORIA/);
});

test('revisão: o estado carregando é um esqueleto sem animação nem transição (CSS e componente)', () => {
  const regras = css.match(/[^{}]*eq-esqueleto[^{}]*\{[^}]*\}/g) ?? [];
  assert.ok(regras.length > 0);
  for (const r of regras) assert.doesNotMatch(r, /animation|transition|@keyframes/, r);
  assert.match(ler('src/components/equipe/Estado.astro'), /aria-busy=\{tipo === 'carregando' \? 'true' : undefined\}/);
});

test('revisão: o componente de estados não usa HTML cru nem repete texto da URL', () => {
  for (const f of ['TelaComEstado', 'SeletorEstado']) {
    const s = semComentarios(ler(`src/components/equipe/${f}.astro`));
    assert.doesNotMatch(s, /set:html|innerHTML|outerHTML|insertAdjacentHTML|document\.write|is:inline/, f);
    assert.doesNotMatch(s, /searchParams/, f);
  }
});

test('revisão: vazio de Reembolsos e de Equipe usa o componente Estado (não um parágrafo solto)', () => {
  const rb = ler('src/components/equipe/ReembolsosTela.astro');
  const eq = ler('src/components/equipe/EquipeTela.astro');
  assert.match(rb, /<Estado id="rb-vazio-analise" tipo="vazio"/);
  assert.match(rb, /Nenhum pedido em análise agora/);
  assert.doesNotMatch(rb, /<p class="eq-nota">Nenhum pedido em análise agora/);
  assert.match(eq, /<Estado id="eqp-vazio-filtro" tipo="vazio"/);
  assert.doesNotMatch(eq, /<p class="eq-nota" data-eq-filtro-vazio/);
});

// ---- Revisão final, segundo lote ------------------------------------------------------------------------------------

const depoisDoBloco1 = (c: string) => c.slice(c.indexOf('2. Base, densidade e tipografia'));

test('revisão 2: Reenviar verificação abre o motivo e Trocar forma de pagamento pede motivo e reautenticação, em todo JSON de clientes', () => {
  const arquivos = [
    'src/equipe/dados/area-suporte/suporte/clientes.json',
    'src/equipe/dados/area-suporte/financeiro/clientes.json',
    'src/equipe/dados/area-suporte/admin/clientes.json',
    'src/equipe/dados/area-admin/admin/clientes.json',
  ];
  for (const f of arquivos) {
    const acoes: Array<Record<string, unknown>> = [];
    const varrer = (o: unknown): void => {
      if (Array.isArray(o)) o.forEach(varrer);
      else if (o && typeof o === 'object') {
        for (const [k, v] of Object.entries(o)) {
          if (k === 'acoes' && Array.isArray(v)) acoes.push(...(v as Array<Record<string, unknown>>));
          else varrer(v);
        }
      }
    };
    varrer(JSON.parse(ler(f)));
    assert.ok(acoes.length > 0, f);
    for (const a of acoes) {
      if (a.id === 'reenviar') {
        assert.equal(a.tipo, 'motivo', `${f}: reenviar`);
        assert.equal(a.reauth, false, `${f}: reenviar`);
      }
      if (a.id === 'forma') {
        assert.equal(a.tipo, 'motivo', `${f}: forma`);
        assert.equal(a.reauth, true, `${f}: forma`);
      }
      if (a.id === 'reenviar' || a.id === 'forma') assert.match(String(a.resultado), /Fica na auditoria\.$/, `${f}: ${a.id}`);
    }
  }
});

test('revisão 2: o seletor de responsável da linha só escolhe; o botão Atribuir aplica (com a checagem de rede)', () => {
  const ts = semComentarios(ler('src/scripts/equipe/chamados-lote.ts'));
  assert.doesNotMatch(ts, /addEventListener\('change',\s*\(\)\s*=>\s*\{\s*if \(semConexao\(\)\)/);
  const linha = ts.slice(ts.indexOf('data-eq-linha-atribuir'));
  assert.match(linha, /addEventListener\('click'/);
  assert.match(linha, /semConexao\(\)/);
  assert.match(ler('src/equipe/paginas/chamados.astro'), /data-eq-linha-atribuir[^>]*aria-label=\{`Atribuir o chamado \$\{c\.id\}`\}/);
});

test('revisão 2: todo resultado de ação de chamado termina com "Fica na auditoria."', () => {
  const t = JSON.parse(ler('src/equipe/dados/comum/chamados-textos.json'));
  for (const k of ['responder', 'nota', 'resolver']) assert.match(t.acoes[k], /Fica na auditoria\.$/, k);
});

test('revisão 2: o CSS da equipe não tem animação, efeito de desfoque nem tamanho que muda (fora do bloco 1)', () => {
  const c = semComentarios(depoisDoBloco1(css));
  assert.doesNotMatch(c, /transform:\s*scale|backdrop-filter|animation|transition|@keyframes/);
});

test('revisão 2: nenhum raio em px fixo fora do bloco 1 (só tokens, 0 ou 50%) no CSS e na moldura', () => {
  for (const [nome, texto] of [['equipe.css', semComentarios(depoisDoBloco1(css))], ['Equipe.astro', semComentarios(moldura)]] as const) {
    for (const m of texto.matchAll(/border(?:-[a-z]+)*-radius:\s*([^;}]+)/g)) {
      assert.doesNotMatch(m[1], /\b[1-9]\d*(\.\d+)?px/, `${nome}: ${m[0]}`);
    }
  }
});

test('revisão 2: o "a definir" do Painel usa o componente Pending', () => {
  const p = ler('src/components/equipe/PainelTela.astro');
  assert.match(p, /import Pending from '\.\.\/Pending\.astro'/);
  assert.match(p, /<Pending kind="definir" \/>/);
  assert.doesNotMatch(p, /Pilula rotulo=\{dados\.textos\.pendente\}/);
});

// Revisão de segurança da tela 12 (AUDIT-PLAN011-P12-security.json), reforços do orquestrador.
test('P12-SEC: nenhum arquivo da equipe usa armazenamento do navegador, salvo o tema (tema.ts)', () => {
  const ARQ = [
    ...listar('src/equipe', /\.(astro|ts|mjs|json)$/),
    ...listar('src/components/equipe', /\.astro$/),
    ...listar('src/scripts/equipe', /\.ts$/),
    'src/layouts/Equipe.astro',
  ];
  const usam = ARQ.filter((f) => /localStorage|sessionStorage|indexedDB|caches\.open|serviceWorker/.test(semComentarios(ler(f))));
  assert.deepEqual(usam, ['src/scripts/equipe/tema.ts']);
});
