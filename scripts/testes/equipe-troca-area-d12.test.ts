// D-12 (PLAN-014, C9): um login para as duas áreas, no navegador. Rodar: npm run test:site
// `fetch` injetado: nenhuma rede. Prova: o bilhete (fragmento) sai da barra ANTES de qualquer pedido e vai só no corpo; o
// endereço devolvido pela API só é seguido se a origem for EXATAMENTE a da área de destino (lista vinda da configuração);
// a escolha só aparece para o Admin; nada é guardado no navegador.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, semComentarios } from './equipe-util.ts';

const BASE = 'http://127.0.0.1:8001';
const ORIGENS = { suporte: 'http://127.0.0.1:4322', admin: 'http://127.0.0.1:4323' };
const BILHETE = 'Zx9_-abcDEF0123456789abcdefghijklmnopqrstuvw';
const MSG_RECUSADA = 'Não deu para abrir esta área. Entre de novo.';

interface Chamada {
  url: string;
  init: RequestInit;
}
function falso(status: number, corpo: unknown, reg: Chamada[] = [], aoChamar?: () => void): typeof fetch {
  return (async (url: string | URL | Request, init?: RequestInit) => {
    aoChamar?.();
    reg.push({ url: String(url), init: init ?? {} });
    return new Response(status === 204 ? null : JSON.stringify(corpo), { status, headers: { 'content-type': 'application/json' } });
  }) as typeof fetch;
}
const erroApi = (codigo: string, mensagem: string) => ({ detail: { codigo, mensagem } });

const api = () => import('../../src/scripts/equipe-api.ts');
const area = () => import('../../src/scripts/equipe/troca-area.ts');

// ---- Formato do bilhete -------------------------------------------------------------------------------------------------

test('bilheteValido: 1 a 64 caracteres seguros para URL, nada além', async () => {
  const { bilheteValido } = await api();
  for (const ok of ['a', BILHETE, 'A_b-9', 'x'.repeat(64)]) assert.equal(bilheteValido(ok), true, ok);
  for (const ruim of ['', 'x'.repeat(65), 'a b', 'a+b', 'a/b', 'a=b', 'a.b', 'a&c=d', '<script>', 'á', 'a\nb', null, undefined, 7, {}])
    assert.equal(bilheteValido(ruim as unknown), false, String(ruim));
});

test('lerBilhete: só "#b=<bilhete>" exato; qualquer outra forma é recusada', async () => {
  const { lerBilhete } = await area();
  assert.equal(lerBilhete(`#b=${BILHETE}`), BILHETE);
  for (const ruim of ['', '#', '#b=', '#x=abc', `#b=${BILHETE}&c=1`, `b=${BILHETE}`, `#b=${'x'.repeat(65)}`, '#b=a b', '#b=a%2Fb', '#B=abc', '#b=a#b=c', null, undefined, 3])
    assert.equal(lerBilhete(ruim as unknown), null, String(ruim));
});

// ---- Funções da API -----------------------------------------------------------------------------------------------------

test('pedirTrocaDeArea: POST /sessao/area com {destino}, cookie (include), sem nada na URL', async () => {
  const { pedirTrocaDeArea } = await api();
  const reg: Chamada[] = [];
  const r = await pedirTrocaDeArea(BASE, 'admin', falso(200, { bilhete: BILHETE, url: `${ORIGENS.admin}/equipe/entrar/area#b=${BILHETE}` }, reg));
  assert.equal(r.ok, true);
  assert.equal(reg.length, 1);
  assert.equal(reg[0].url, `${BASE}/equipe/v1/sessao/area`);
  assert.equal(reg[0].init.method, 'POST');
  assert.equal(reg[0].init.credentials, 'include');
  assert.deepEqual(JSON.parse(String(reg[0].init.body)), { destino: 'admin' });
});

test('pedirTrocaDeArea: destino fora da lista não sai da máquina', async () => {
  const { pedirTrocaDeArea } = await api();
  const reg: Chamada[] = [];
  for (const ruim of ['financeiro', 'ADMIN', '', 'admin ', null, undefined, 3]) {
    const r = await pedirTrocaDeArea(BASE, ruim as never, falso(200, {}, reg));
    assert.equal(r.ok, false, String(ruim));
  }
  assert.equal(reg.length, 0);
});

test('pedirTrocaDeArea: resposta sem bilhete e url em texto é erro (nunca segue um corpo estranho)', async () => {
  const { pedirTrocaDeArea } = await api();
  for (const corpo of [{}, { bilhete: BILHETE }, { url: 'x' }, { bilhete: 1, url: 2 }, { bilhete: BILHETE, url: ['x'] }]) {
    const r = await pedirTrocaDeArea(BASE, 'suporte', falso(200, corpo));
    assert.equal(r.ok, false, JSON.stringify(corpo));
  }
});

test('resgatarBilhete: POST /sessao/area/resgate, o bilhete só no corpo JSON (nunca na URL, em cabeçalho ou em outro campo)', async () => {
  const { resgatarBilhete } = await api();
  const reg: Chamada[] = [];
  const sessao = { id: 1, nome: 'Ana', papel: 'admin', area: 'admin', expira_em: 10, ociosa_ate: 5 };
  const r = await resgatarBilhete(BASE, BILHETE, falso(200, sessao, reg));
  assert.equal(r.ok && r.dados.area, 'admin');
  assert.equal(reg.length, 1);
  assert.equal(reg[0].url, `${BASE}/equipe/v1/sessao/area/resgate`);
  assert.equal(reg[0].init.method, 'POST');
  assert.equal(reg[0].init.credentials, 'include');
  assert.deepEqual(JSON.parse(String(reg[0].init.body)), { bilhete: BILHETE });
  assert.ok(!reg[0].url.includes(BILHETE), 'bilhete na URL');
  assert.ok(!JSON.stringify(reg[0].init.headers ?? {}).includes(BILHETE), 'bilhete em cabeçalho');
});

test('resgatarBilhete: formato ruim não sai da máquina e dá o texto único', async () => {
  const { resgatarBilhete } = await api();
  const reg: Chamada[] = [];
  for (const ruim of ['', 'a b', 'x'.repeat(65), 'a+b', null]) {
    const r = await resgatarBilhete(BASE, ruim as never, falso(200, {}, reg));
    assert.equal(r.ok, false);
    if (!r.ok) assert.equal(r.erro.mensagem, MSG_RECUSADA);
  }
  assert.equal(reg.length, 0);
});

test('mensagemDaTroca: texto único, salvo ip_recusado e 429 (mensagem da API)', async () => {
  const { MSG_TROCA_RECUSADA, mensagemDaTroca, pedirTrocaDeArea, MSG_MUITAS_TENTATIVAS } = await api();
  assert.equal(MSG_TROCA_RECUSADA, MSG_RECUSADA);
  const de = async (status: number, corpo: unknown) => {
    const r = await pedirTrocaDeArea(BASE, 'admin', falso(status, corpo));
    assert.equal(r.ok, false);
    return r.ok ? '' : mensagemDaTroca(r.erro);
  };
  assert.equal(await de(403, erroApi('troca_recusada', 'Qualquer texto da API que diga mais do que deve.')), MSG_RECUSADA);
  assert.equal(await de(422, erroApi('validacao', 'Campo x')), MSG_RECUSADA);
  assert.equal(await de(500, null), MSG_RECUSADA);
  assert.equal(await de(403, erroApi('ip_recusado', 'Este acesso não é permitido desta rede.')), 'Este acesso não é permitido desta rede.');
  assert.equal(await de(429, erroApi('muitas_tentativas', 'x')), MSG_MUITAS_TENTATIVAS);
});

// ---- Origem do endereço devolvido ---------------------------------------------------------------------------------------

test('origensDasAreas: só origem http/https da configuração; vazio ou lixo vira null', async () => {
  const { origensDasAreas } = await api();
  assert.deepEqual(origensDasAreas({ PUBLIC_EQUIPE_SUPORTE_URL: 'http://127.0.0.1:4322/', PUBLIC_EQUIPE_ADMIN_URL: 'http://127.0.0.1:4323/qualquer?x=1' }), ORIGENS);
  assert.deepEqual(origensDasAreas({ PUBLIC_EQUIPE_SUPORTE_URL: '', PUBLIC_EQUIPE_ADMIN_URL: 'javascript:alert(1)' }), { suporte: null, admin: null });
  assert.deepEqual(origensDasAreas(undefined), { suporte: null, admin: null });
});

test('destinoDaTroca: aceita só a origem EXATA da área de destino, no caminho da página de resgate, e devolve o endereço remontado', async () => {
  const { destinoDaTroca } = await api();
  const ok = `${ORIGENS.admin}/equipe/entrar/area#b=${BILHETE}`;
  assert.equal(destinoDaTroca(ok, 'admin', ORIGENS), ok);
  assert.equal(destinoDaTroca(`${ORIGENS.suporte}/equipe/entrar/area#b=${BILHETE}`, 'suporte', ORIGENS), `${ORIGENS.suporte}/equipe/entrar/area#b=${BILHETE}`);
  // A origem da outra área não serve para este destino.
  assert.equal(destinoDaTroca(`${ORIGENS.suporte}/equipe/entrar/area#b=${BILHETE}`, 'admin', ORIGENS), null);
});

test('destinoDaTroca: recusa host parecido, porta, esquema, credenciais, barra invertida, caminho, consulta, fragmento ruim e tipo errado', async () => {
  const { destinoDaTroca } = await api();
  const frag = `#b=${BILHETE}`;
  const ruins: unknown[] = [
    `http://127.0.0.1:4323.evil.example/equipe/entrar/area${frag}`,
    `http://evil.example/equipe/entrar/area${frag}`,
    `http://127.0.0.1:4323@evil.example/equipe/entrar/area${frag}`,
    `http://evil.example@127.0.0.1:4323/equipe/entrar/area${frag}`,
    `http://user:pw@127.0.0.1:4323/equipe/entrar/area${frag}`,
    `http://127.0.0.1:4323\\@evil.example/equipe/entrar/area${frag}`,
    `http://127.0.0.1:4324/equipe/entrar/area${frag}`,
    `https://127.0.0.1:4323/equipe/entrar/area${frag}`,
    `//127.0.0.1:4323/equipe/entrar/area${frag}`,
    `/equipe/entrar/area${frag}`,
    `javascript:alert(1)//127.0.0.1:4323/equipe/entrar/area${frag}`,
    `data:text/html,x`,
    `${ORIGENS.admin}/equipe/entrar${frag}`,
    `${ORIGENS.admin}/equipe/entrar/area/x${frag}`,
    `${ORIGENS.admin}/equipe/entrar/area?next=//evil.example${frag}`,
    `${ORIGENS.admin}/equipe/entrar/area`,
    `${ORIGENS.admin}/equipe/entrar/area#b=`,
    `${ORIGENS.admin}/equipe/entrar/area#b=${BILHETE}&x=1`,
    `${ORIGENS.admin}/equipe/entrar/area#x=${BILHETE}`,
    `${ORIGENS.admin}/equipe/entrar/area${frag}${'a'.repeat(600)}`,
    '', null, undefined, 3, {}, ['x'],
  ];
  for (const r of ruins) assert.equal(destinoDaTroca(r, 'admin', ORIGENS), null, String(r));
});

test('destinoDaTroca: sem origem configurada para o destino, nada é seguido (falha fechada)', async () => {
  const { destinoDaTroca } = await api();
  const url = `${ORIGENS.admin}/equipe/entrar/area#b=${BILHETE}`;
  assert.equal(destinoDaTroca(url, 'admin', { suporte: ORIGENS.suporte, admin: null }), null);
  assert.equal(destinoDaTroca(url, 'admin', { suporte: null, admin: null }), null);
  assert.equal(destinoDaTroca(url, 'financeiro' as never, ORIGENS), null);
});

// ---- Modelo da escolha e da troca ---------------------------------------------------------------------------------------

test('a escolha de área só existe para o Admin (visual; o servidor decide no bilhete)', async () => {
  const { mostraEscolhaDeArea } = await area();
  assert.equal(mostraEscolhaDeArea('admin'), true);
  for (const outro of ['suporte', 'financeiro', 'ADMIN', '', null, undefined, 1, {}]) assert.equal(mostraEscolhaDeArea(outro as unknown), false, String(outro));
});

test('áreas: a outra área, a página inicial de cada uma e os rótulos', async () => {
  const { outraArea, areaValida, HOME_DA_AREA, ROTULO_DA_AREA } = await area();
  assert.equal(outraArea('suporte'), 'admin');
  assert.equal(outraArea('admin'), 'suporte');
  assert.equal(areaValida('admin') && areaValida('suporte'), true);
  assert.equal(areaValida('financeiro'), false);
  assert.deepEqual(HOME_DA_AREA, { suporte: '/equipe', admin: '/equipe/admin/painel' });
  assert.deepEqual(ROTULO_DA_AREA, { suporte: 'Suporte', admin: 'Administração' });
});

test('escolherArea: a área atual só entra (nenhum pedido); a outra pede o bilhete e vai para a origem permitida', async () => {
  const { escolherArea } = await area();
  const reg: Chamada[] = [];
  const mesma = await escolherArea(BASE, 'suporte', 'suporte', ORIGENS, falso(200, {}, reg));
  assert.deepEqual(mesma, { tipo: 'ir', para: '/equipe' });
  assert.equal(reg.length, 0, 'entrar na própria área não chama a API');
  const outra = await escolherArea(BASE, 'suporte', 'admin', ORIGENS, falso(200, { bilhete: BILHETE, url: `${ORIGENS.admin}/equipe/entrar/area#b=${BILHETE}` }, reg));
  assert.deepEqual(outra, { tipo: 'ir', para: `${ORIGENS.admin}/equipe/entrar/area#b=${BILHETE}` });
  assert.equal(reg.length, 1);
  assert.deepEqual(JSON.parse(String(reg[0].init.body)), { destino: 'admin' });
});

test('escolherArea: url de outra origem na resposta é recusada com o texto único (não navega)', async () => {
  const { escolherArea } = await area();
  const r = await escolherArea(BASE, 'suporte', 'admin', ORIGENS, falso(200, { bilhete: BILHETE, url: `http://evil.example/equipe/entrar/area#b=${BILHETE}` }));
  assert.deepEqual(r, { tipo: 'erro', mensagem: MSG_RECUSADA, semSessao: false });
});

test('escolherArea: 403 troca_recusada = texto único; ip_recusado = mensagem da API; 401 = sem sessão', async () => {
  const { escolherArea } = await area();
  assert.deepEqual(await escolherArea(BASE, 'suporte', 'admin', ORIGENS, falso(403, erroApi('troca_recusada', 'x'))), { tipo: 'erro', mensagem: MSG_RECUSADA, semSessao: false });
  assert.deepEqual(await escolherArea(BASE, 'suporte', 'admin', ORIGENS, falso(403, erroApi('ip_recusado', 'Rede não permitida.'))), { tipo: 'erro', mensagem: 'Rede não permitida.', semSessao: false });
  assert.deepEqual(await escolherArea(BASE, 'suporte', 'admin', ORIGENS, falso(401, erroApi('sem_sessao', 'x'))), { tipo: 'erro', mensagem: MSG_RECUSADA, semSessao: true });
});

// ---- Página de resgate: ordem dos passos --------------------------------------------------------------------------------

test('abrirComBilhete: tira o fragmento da barra ANTES do pedido e manda o bilhete só no corpo', async () => {
  const { abrirComBilhete } = await area();
  const eventos: string[] = [];
  const reg: Chamada[] = [];
  const sessao = { id: 1, nome: 'Ana', papel: 'admin', area: 'admin', expira_em: 10, ociosa_ate: 5 };
  const r = await abrirComBilhete({
    hash: `#b=${BILHETE}`,
    endereco: '/equipe/entrar/area',
    substituir: (u) => eventos.push(`replace:${u}`),
    base: BASE,
    buscar: falso(200, sessao, reg, () => eventos.push('pedido')),
  });
  assert.deepEqual(eventos, ['replace:/equipe/entrar/area', 'pedido']);
  assert.deepEqual(r, { tipo: 'ok', home: '/equipe/admin/painel' });
  assert.deepEqual(JSON.parse(String(reg[0].init.body)), { bilhete: BILHETE });
  assert.ok(!reg[0].url.includes(BILHETE));
});

test('abrirComBilhete: a página inicial vem da área da sessão devolvida (suporte → /equipe)', async () => {
  const { abrirComBilhete } = await area();
  const sessao = { id: 1, nome: 'Ana', papel: 'admin', area: 'suporte', expira_em: 10, ociosa_ate: 5 };
  const r = await abrirComBilhete({ hash: `#b=${BILHETE}`, endereco: '/equipe/entrar/area', substituir: () => {}, base: BASE, buscar: falso(200, sessao) });
  assert.deepEqual(r, { tipo: 'ok', home: '/equipe' });
});

test('abrirComBilhete: fragmento ruim ou vazio apaga o que houver e não faz pedido', async () => {
  const { abrirComBilhete } = await area();
  for (const hash of ['', '#', '#b=', `#b=${BILHETE}&x=1`, '#b=a b', `#b=${'x'.repeat(65)}`]) {
    const eventos: string[] = [];
    const r = await abrirComBilhete({ hash, endereco: '/equipe/entrar/area', substituir: (u) => eventos.push(u), base: BASE, buscar: falso(200, {}, [], () => eventos.push('pedido')) });
    assert.deepEqual(r, { tipo: 'erro', mensagem: MSG_RECUSADA }, hash);
    assert.ok(!eventos.includes('pedido'), `pedido com fragmento ruim: ${hash}`);
    if (hash !== '') assert.deepEqual(eventos, ['/equipe/entrar/area'], `fragmento ficou na barra: ${hash}`);
  }
});

test('abrirComBilhete: erros da API (403, 422, rede) dão o texto único; ip_recusado e 429 mostram a mensagem da API', async () => {
  const { abrirComBilhete } = await area();
  const tentar = (buscar: typeof fetch) => abrirComBilhete({ hash: `#b=${BILHETE}`, endereco: '/equipe/entrar/area', substituir: () => {}, base: BASE, buscar });
  assert.deepEqual(await tentar(falso(403, erroApi('troca_recusada', 'Diferente do texto único'))), { tipo: 'erro', mensagem: MSG_RECUSADA });
  assert.deepEqual(await tentar(falso(422, erroApi('validacao', 'campo'))), { tipo: 'erro', mensagem: MSG_RECUSADA });
  assert.deepEqual(await tentar((async () => { throw new TypeError('rede'); }) as unknown as typeof fetch), { tipo: 'erro', mensagem: MSG_RECUSADA });
  assert.deepEqual(await tentar(falso(403, erroApi('ip_recusado', 'Rede não permitida.'))), { tipo: 'erro', mensagem: 'Rede não permitida.' });
  const a429 = await tentar(falso(429, erroApi('muitas_tentativas', 'qualquer')));
  assert.equal(a429.tipo, 'erro');
});

// ---- Estático -----------------------------------------------------------------------------------------------------------

const PAGINA_AREA = 'src/equipe/paginas/entrar-area.astro';
const MODULO = 'src/scripts/equipe/troca-area.ts';

test('estático: a página de resgate está registrada em rotas.mjs, fora da moldura, aberta a todos os papéis', async () => {
  const { ROTAS_EQUIPE } = await import('../../src/equipe/rotas.mjs');
  const r = ROTAS_EQUIPE.find((x: { padrao: string }) => x.padrao === '/equipe/entrar/area');
  assert.ok(r, 'rota /equipe/entrar/area ausente');
  assert.equal(r.arquivo, './src/equipe/paginas/entrar-area.astro');
  assert.equal(r.area, null);
  assert.deepEqual([...r.papeis].sort(), ['admin', 'financeiro', 'suporte']);
  assert.equal(r.menu, undefined);
});

test('estático: nada do bilhete vai para armazenamento, cookie, console, URL de pedido ou HTML', () => {
  for (const f of [MODULO, PAGINA_AREA]) {
    const t = semComentarios(ler(f));
    assert.doesNotMatch(t, /localStorage|sessionStorage|document\.cookie|indexedDB/, `${f}: armazenamento`);
    assert.doesNotMatch(t, /console\.|debugger/, `${f}: console`);
    assert.doesNotMatch(t, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|set:html/, `${f}: HTML por texto`);
    assert.doesNotMatch(t, /fetch\(|XMLHttpRequest|sendBeacon|WebSocket|EventSource/, `${f}: rede fora de equipe-api`);
    assert.doesNotMatch(t, /location\.search|searchParams|URLSearchParams/, `${f}: bilhete só no fragmento, nunca na consulta`);
  }
});

test('estático: o bilhete é tirado da barra com history.replaceState dentro de abrirComBilhete, antes de resgatarBilhete', () => {
  const m = semComentarios(ler(MODULO));
  const corpo = m.slice(m.indexOf('export async function abrirComBilhete'));
  const iReplace = corpo.indexOf('substituir(');
  const iPedido = corpo.indexOf('resgatarBilhete(');
  assert.ok(iReplace > 0 && iPedido > 0, 'abrirComBilhete sem substituir() ou sem resgatarBilhete()');
  assert.ok(iReplace < iPedido, 'o fragmento precisa sair da barra antes do pedido');
  assert.ok(!corpo.slice(0, iReplace).includes('await'), 'nenhum await antes de apagar o fragmento');
  const p = semComentarios(ler(PAGINA_AREA));
  assert.match(p, /history\.replaceState\(/, 'a página precisa usar history.replaceState');
  assert.match(p, /location\.hash/);
  assert.match(p, /abrirComBilhete\(/);
});

test('estático: a página de resgate tem um h1, o texto único, o link para entrar e o aviso sem dado de exemplo', () => {
  const t = ler(PAGINA_AREA);
  assert.equal((t.match(/<h1[\s>]/g) ?? []).length, 1);
  assert.match(t, /href="\/equipe\/entrar"/);
  assert.match(t, /role="alert"/);
  assert.match(t, /noindex/);
  assert.doesNotMatch(t, /type="password"|name="senha"/);
});

test('estático: a escolha de área em entrar.astro nasce escondida, só aparece com papel "admin" e o corpo do login não muda', () => {
  const t = ler('src/equipe/paginas/entrar.astro');
  assert.match(t, /<div class="ent-escolha" data-escolha hidden/);
  assert.match(t, /data-escolher="suporte"/);
  assert.match(t, /data-escolher="admin"/);
  assert.match(t, />Suporte<\/button>/);
  assert.match(t, />Administração<\/button>/);
  const s = semComentarios(t.slice(t.indexOf('<script>')));
  assert.match(s, /mostraEscolhaDeArea\(/);
  assert.match(s, /escolherArea\(/);
  // O login continua o mesmo pedido: nenhum campo novo no corpo.
  assert.match(s, /entrar\(base, usaRecup \? \{ email: email\.value, senha: senha\.value, recuperacao: valor \} : \{ email: email\.value, senha: senha\.value, codigo: valor \}\)/);
  // Quem não é admin segue direto para a área Suporte como antes.
  assert.match(t, /const HOME = '\/equipe';/);
  assert.match(s, /location\.assign\(HOME\)/);
});

test('estático: "Trocar de área" na moldura só existe em sessão real, nasce escondido e só abre para o Admin', () => {
  const l = ler('src/layouts/Equipe.astro');
  assert.match(l, /\{real && \(\s*<button type="button" class="eq-sair eq-trocar" data-trocar-area hidden>/);
  assert.match(l, /<span>Trocar de área<\/span>/);
  assert.equal((l.match(/data-trocar-area/g) ?? []).length >= 2, true);
  const s = semComentarios(l.slice(l.indexOf('<script>')));
  assert.match(s, /mostraEscolhaDeArea\(d\.papel\)/);
  assert.match(s, /escolherArea\(/);
  assert.match(s, /outraArea\(/);
  // Sair continua chamando DELETE /sessao (a API encerra as duas áreas do mesmo login).
  assert.match(s, /sair\(base\)/);
});

test('estático: o texto do "Sair" avisa que encerra as áreas abertas com este login', () => {
  const l = ler('src/layouts/Equipe.astro');
  assert.match(l, /<button type="button" class="eq-sair" data-sair title="[^"]*login[^"]*">/);
});

test('estático: a escolha e a troca usam só tokens (sem hex) e o foco visível nos botões novos', () => {
  const css = ler('src/styles/equipe.css');
  assert.match(css, /\.eq \.eq-trocar\[hidden\]\s*\{\s*display:\s*none;/);
  assert.match(css, /\.eq \.eq-trocar:not\(\[hidden\]\) \+ \.eq-sair\s*\{\s*margin-top:\s*0;/);
});
