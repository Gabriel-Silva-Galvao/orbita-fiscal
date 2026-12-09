// Tela 10 (Auditoria) em modo real (PLAN-014, C5, D-16): modelo de tela puro, cliente da API e varredura estática dos arquivos novos.
// Rodar: npm run test:site. Sem DOM, sem rede, sem relógio escondido.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, listar, semComentarios } from './equipe-util.ts';
import {
  conferirCadeia,
  consultaDaAuditoria,
  listarAuditoria,
  opcoesAuditoria,
  MSG_CONSULTA_INVALIDA,
} from '../../src/scripts/equipe-api.ts';
import {
  descreverCadeia,
  montarLinha,
  montarOpcoes,
  montarPagina,
  validarFiltros,
  TEXTO_SISTEMA,
} from '../../src/scripts/equipe/auditoria-real.ts';

const BASE = 'http://127.0.0.1:8001';
const UUID = '3f2b8c1e-5a7d-4e90-9b3c-1d2e3f4a5b6c';
const ONLINE = () => false;
const json = (corpo: unknown, status = 200) => new Response(JSON.stringify(corpo), { status, headers: { 'content-type': 'application/json' } });

const NOVOS = ['src/components/equipe/AuditoriaReal.astro', 'src/scripts/equipe/auditoria-real.ts'];

test('os arquivos novos da Auditoria real existem', () => {
  for (const f of NOVOS) assert.equal(listar(f).length, 1, f);
});

// ---- Consulta (URLSearchParams, listas fechadas, keyset) -------------------------------------------------------------------------

test('consultaDaAuditoria: só chaves da lista fechada, por URLSearchParams, sem valor vazio', () => {
  assert.equal(consultaDaAuditoria({}), '');
  const q = consultaDaAuditoria({ pessoa: 'p_1', acao: 'ver_ficha', cliente: UUID, pedido: '7', de: '2026-12-01', ate: '2026-12-09', limite: 50 }, 123);
  assert.ok(q !== null);
  const p = new URLSearchParams(q!.slice(1));
  assert.deepEqual([...p.keys()].sort(), ['acao', 'antes', 'ate', 'cliente', 'de', 'limite', 'pedido', 'pessoa']);
  assert.equal(p.get('antes'), '123');
  assert.equal(p.get('cliente'), UUID);
});

test('consultaDaAuditoria: formato inválido vira null (nada é enviado)', () => {
  for (const ruim of [
    { pessoa: 'a b' }, { pessoa: 'x'.repeat(65) }, { acao: "ver'ficha" }, { cliente: 'nao-uuid' }, { pedido: '0' }, { pedido: '1e3' },
    { de: '2026-13-01' }, { de: '01/12/2026' }, { ate: '2026-02-30' }, { de: '2026-12-09', ate: '2026-12-01' }, { de: '2025-01-01', ate: '2026-12-09' }, { limite: 0 }, { limite: 101 },
  ]) assert.equal(consultaDaAuditoria(ruim as never), null, JSON.stringify(ruim));
  assert.equal(consultaDaAuditoria({}, 0), null);
  assert.equal(consultaDaAuditoria({}, 1.5), null);
});

test('listarAuditoria / opcoesAuditoria / conferirCadeia: caminho, método, corpo `{}` e consulta inválida não sai', async () => {
  const chamadas: { url: string; init: RequestInit }[] = [];
  const f = (async (url: string, init: RequestInit) => {
    chamadas.push({ url, init });
    if (url.includes('/auditoria/cadeia')) return json({ situacao: 'integra', linhasConferidas: 3, primeiraLinha: { id: 1, quando: '2026-12-01T10:00:00Z' }, ultimaLinha: { id: 3, quando: '2026-12-02T10:00:00Z' }, carimbo: '3-0123456789abcdef' });
    if (url.includes('/auditoria/opcoes')) return json({ pessoas: [], acoes: [] });
    return json({ itens: [], proximo: null });
  }) as unknown as typeof fetch;
  const l = await listarAuditoria(BASE, { acao: 'ver_ficha' }, 9, f, ONLINE);
  assert.ok(l.ok);
  assert.equal(chamadas[0].url, `${BASE}/equipe/v1/auditoria?acao=ver_ficha&antes=9`);
  assert.equal(chamadas[0].init.method, 'GET');
  assert.ok((await opcoesAuditoria(BASE, f, ONLINE)).ok);
  assert.equal(chamadas[1].url, `${BASE}/equipe/v1/auditoria/opcoes`);
  const c = await conferirCadeia(BASE, f, ONLINE);
  assert.ok(c.ok);
  assert.equal(chamadas[2].init.method, 'POST');
  assert.equal(chamadas[2].init.body, '{}');
  const n = chamadas.length;
  const ruim = await listarAuditoria(BASE, { pessoa: 'a b' }, undefined, f, ONLINE);
  assert.ok(!ruim.ok && ruim.erro.mensagem === MSG_CONSULTA_INVALIDA);
  assert.equal(chamadas.length, n, 'consulta inválida saiu pela rede');
});

test('conferirCadeia: 409 e 429 chegam como erro com a mensagem da API ou a genérica', async () => {
  const f409 = (async () => json({ detail: { codigo: 'conferencia_em_andamento', mensagem: 'Já há uma conferência em andamento.' } }, 409)) as unknown as typeof fetch;
  const r = await conferirCadeia(BASE, f409, ONLINE);
  assert.ok(!r.ok && r.erro.status === 409 && r.erro.codigo === 'conferencia_em_andamento');
  const f429 = (async () => json({}, 429)) as unknown as typeof fetch;
  const r2 = await conferirCadeia(BASE, f429, ONLINE);
  assert.ok(!r2.ok && r2.erro.muitasTentativas);
});

// ---- Modelo da tela ---------------------------------------------------------------------------------------------------------------

test('montarOpcoes: lista de pessoas e de ações só com itens bem formados; removida ganha marca', () => {
  const o = montarOpcoes({
    pessoas: [{ id: 'p_1', nome: 'Ana', papel: 'admin', removida: false }, { id: 'p_2', nome: 'Beto', papel: 'suporte', removida: true }, { id: 'a b', nome: 'X', papel: 'admin' } as never, null as never],
    acoes: [{ id: 'ver_ficha', rotulo: 'Abriu a ficha' }, { id: 'não vale', rotulo: 'x' }, 'x' as never],
  });
  assert.deepEqual(o.pessoas.map((p) => p.id), ['p_1', 'p_2']);
  assert.match(o.pessoas[1].rotulo, /removida/);
  assert.deepEqual(o.acoes.map((a) => a.id), ['ver_ficha']);
  assert.deepEqual(montarOpcoes({}), { pessoas: [], acoes: [] });
});

test('validarFiltros: pessoa e ação só da lista fechada; cliente, pedido e datas só no formato certo', () => {
  const o = montarOpcoes({ pessoas: [{ id: 'p_1', nome: 'Ana', papel: 'admin', removida: false }], acoes: [{ id: 'ver_ficha', rotulo: 'Abriu a ficha' }] });
  const ok = validarFiltros({ pessoa: 'p_1', acao: 'ver_ficha', cliente: ` ${UUID.toUpperCase()} `, pedido: '12', de: '2026-12-01', ate: '2026-12-09' }, o);
  assert.ok(ok.ok);
  if (ok.ok) assert.deepEqual(ok.filtros, { pessoa: 'p_1', acao: 'ver_ficha', cliente: UUID, pedido: '12', de: '2026-12-01', ate: '2026-12-09' });
  const vazio = validarFiltros({ pessoa: '', acao: '', cliente: '', pedido: '', de: '', ate: '' }, o);
  assert.ok(vazio.ok && Object.keys(vazio.filtros).length === 0);
  for (const ruim of [{ pessoa: 'p_9' }, { acao: 'apagar_tudo' }, { cliente: 'abc' }, { pedido: 'x' }, { de: '2026-02-30' }, { de: '2026-12-09', ate: '2026-12-01' }]) {
    const r = validarFiltros({ pessoa: '', acao: '', cliente: '', pedido: '', de: '', ate: '', ...ruim }, o);
    assert.ok(!r.ok && r.mensagem.length > 0, JSON.stringify(ruim));
  }
});

test('montarLinha: horário de Brasília, "Sistema" sem pessoa, texto cortado, alvo conhecido ou "—"; sem IP, aparelho nem hash', () => {
  const l = montarLinha({ id: 5, quando: '2026-12-09T15:30:00Z', pessoa: { id: 'p_1', nome: 'Ana', papel: 'admin' }, acao: 'ver_ficha', acaoRotulo: 'Abriu a ficha', alvo: { tipo: 'conta', id: UUID }, motivo: '<script>x</script>' } as never);
  assert.equal(l!.quando, '09/12/2026 12:30');
  assert.equal(l!.pessoa, 'Ana (admin)');
  assert.equal(l!.acao, 'Abriu a ficha');
  assert.ok(l!.alvo.includes(UUID));
  assert.equal(l!.motivo, '<script>x</script>', 'o texto passa cru: quem protege é o textContent');
  const s = montarLinha({ id: 6, quando: '2026-12-09T15:30:00Z', pessoa: null, acao: 'rotina', acaoRotulo: 'Rotina', alvo: null, motivo: null } as never);
  assert.equal(s!.pessoa, TEXTO_SISTEMA);
  assert.equal(TEXTO_SISTEMA, 'Sistema');
  assert.equal(s!.alvo, '—');
  assert.equal(s!.motivo, '—');
  assert.equal(montarLinha(null as never), null);
  assert.equal(montarLinha({ id: 'x' } as never), null);
  assert.equal(montarLinha({ id: 7, quando: '2026-12-09T15:30:00Z', acaoRotulo: 'x'.repeat(5000), acao: 'a', motivo: 'm'.repeat(5000) } as never)!.motivo.length <= 1000, true);
  assert.deepEqual(Object.keys(l!).sort(), ['acao', 'alvo', 'id', 'motivo', 'pessoa', 'quando']);
});

test('montarPagina: itens inválidos somem e o `proximo` só vale se for inteiro positivo (keyset)', () => {
  const it = { id: 5, quando: '2026-12-09T15:30:00Z', pessoa: null, acao: 'a', acaoRotulo: 'A', alvo: null, motivo: 'm' };
  const p = montarPagina({ itens: [it, null as never, { id: 'x' } as never], proximo: 5 });
  assert.equal(p.linhas.length, 1);
  assert.equal(p.proximo, 5);
  for (const ruim of [0, -1, 1.5, 'a', null, undefined]) assert.equal(montarPagina({ itens: [], proximo: ruim as never }).proximo, null);
  assert.deepEqual(montarPagina({} as never).linhas, []);
});

// ---- Faixa da cadeia ---------------------------------------------------------------------------------------------------------------

const lin = (id: number) => ({ id, quando: '2026-12-02T10:00:00Z' });

test('descreverCadeia: íntegra traz o carimbo e a frase de anotar fora do sistema (Q-08)', () => {
  const v = descreverCadeia({ situacao: 'integra', linhasConferidas: 1200, primeiraLinha: lin(1), ultimaLinha: lin(1200), carimbo: '1200-0123456789abcdef' });
  assert.equal(v.tom, 'brand');
  assert.match(v.titulo, /íntegra/i);
  assert.equal(v.carimbo, 'Carimbo: 1200-0123456789abcdef');
  assert.match(v.texto, /fora do sistema/);
  assert.match(v.texto, /1\.200/);
});

test('descreverCadeia: carimbo só na íntegra e só se tiver o formato "<id>-<16 hex>"', () => {
  const v = descreverCadeia({ situacao: 'integra', linhasConferidas: 3, primeiraLinha: lin(1), ultimaLinha: lin(3), carimbo: '<img onerror=x>' });
  assert.equal(v.carimbo, null);
  const q = descreverCadeia({ situacao: 'quebrada', linhasConferidas: 3, primeiraLinha: lin(1), ultimaLinha: lin(3), quebradaNaLinha: 2, carimbo: '3-0123456789abcdef' } as never);
  assert.equal(q.carimbo, null, 'quebrada nunca mostra carimbo');
  assert.equal(q.tom, 'danger');
  assert.match(q.titulo, /linha 2/);
  const i = descreverCadeia({ situacao: 'incompleta', linhasConferidas: 5000, primeiraLinha: lin(1), ultimaLinha: lin(5000), carimbo: '5000-0123456789abcdef' } as never);
  assert.equal(i.carimbo, null, 'incompleta nunca mostra carimbo');
  assert.equal(i.tom, 'warn');
  assert.match(i.texto, /5\.000/);
  assert.match(i.texto, /tente de novo/i);
  const x = descreverCadeia({ situacao: 'qualquer' } as never);
  assert.equal(x.carimbo, null);
  assert.equal(x.tom, 'warn');
});

// ---- Varredura estática -----------------------------------------------------------------------------------------------------------

test('arquivos novos: sem HTML escrito, armazenamento, rede própria, eval, timer repetido, estilo inline nem href montado com dado', () => {
  for (const f of NOVOS) {
    const t = semComentarios(ler(f));
    assert.doesNotMatch(t, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|set:html|is:inline/, `${f}: API de HTML`);
    assert.doesNotMatch(t, /localStorage|sessionStorage|indexedDB|caches\.|serviceWorker|document\.cookie/, `${f}: armazenamento`);
    assert.doesNotMatch(t, /\bfetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon/, `${f}: rede fora do equipe-api`);
    assert.doesNotMatch(t, /\beval\(|new Function/, `${f}: eval`);
    assert.doesNotMatch(t, /setInterval|requestAnimationFrame|setTimeout/, `${f}: timer`);
    assert.doesNotMatch(t, /\sstyle=|href="javascript:|\.href\s*=|setAttribute\('href'|location\.assign/i, `${f}: estilo inline ou href`);
  }
});

test('script: texto só por textContent, sem coluna de IP, aparelho ou hash, sem exportação CSV', () => {
  const t = semComentarios(ler('src/scripts/equipe/auditoria-real.ts'));
  assert.match(t, /\.textContent =/);
  assert.doesNotMatch(t, /\.innerText|\.html\b/);
  const c = semComentarios(ler('src/components/equipe/AuditoriaReal.astro'));
  for (const fonte of [t, c]) {
    assert.doesNotMatch(fonte, /\bip\b|aparelho|dispositivo|user-?agent|\bhash\b|\.csv|exportar/i, 'IP, aparelho, hash ou CSV na tela');
  }
  assert.doesNotMatch(c, /type\s*=\s*["']?password/i);
});

test('script: filtros por lista fechada e URLSearchParams, paginação por `proximo`, faixa `role="status"` e botão desligado durante a conferência', () => {
  const api = semComentarios(ler('src/scripts/equipe-api.ts'));
  assert.match(api, /new URLSearchParams\(\)/);
  assert.match(api, /\/auditoria\/cadeia/);
  const t = semComentarios(ler('src/scripts/equipe/auditoria-real.ts'));
  assert.match(t, /proximo/);
  assert.match(t, /opcoesAuditoria\(/);
  assert.match(t, /listarAuditoria\(/);
  assert.match(t, /conferirCadeia\(/);
  assert.match(t, /\.disabled = true/);
  assert.match(t, /\.disabled = false/);
  assert.match(t, /Carregar mais|data-aud="mais"/);
  const c = ler('src/components/equipe/AuditoriaReal.astro');
  assert.match(c, /role="status"/);
  assert.match(c, /data-eq-auditoria-real/);
  assert.match(c, /<select[^>]*data-aud="pessoa"/);
  assert.match(c, /<select[^>]*data-aud="acao"/);
  assert.match(c, /type="date"[^>]*data-aud="de"|data-aud="de"[^>]*type="date"/);
  assert.match(c, /Conferir a cadeia/);
  assert.match(c, /<template[^>]*data-eq-real-estado/);
});

test('AuditoriaTela: o ramo real monta AuditoriaReal e a maquete (JSON de exemplo e marcação) continua inteira', () => {
  const t = ler('src/components/equipe/AuditoriaTela.astro');
  assert.match(t, /import AuditoriaReal from '\.\/AuditoriaReal\.astro'/);
  assert.match(t, /\{real \? <AuditoriaReal \/> : \(/);
  assert.match(t, /eqReal !== false/);
  for (const marca of [
    "area-admin/admin/auditoria.json", 'data-eq-aud-cadeia', 'data-eq-aud-lista', 'data-eq-aud-csv', 'id="aud-tab"', 'aud-reauth', 'aud-dlg-csv',
    'Exportar CSV', 'Tudo o que a equipe viu e fez', 'data-eq-aud-pagina', 'iniciarDialogos',
  ]) assert.ok(t.includes(marca), `maquete: "${marca}" sumiu`);
});
