// Tela 7, Reembolsos (PLAN-011): varredura estática, dados por visão e funções puras. Rodar: npm run test:site
// O HTML renderizado (suporte não abre, financeiro e admin abrem, diálogos, conflitos) é conferido em scripts/testes-equipe/equipe-dev.test.ts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, listar, caminhosDeChaves, textosDe, CHAVES_PROIBIDAS, semComentarios } from './equipe-util.ts';
import {
  contarPorAba, contarVencidos, ordenarPorUrgencia, textoDia, categoriasDe, filtroDe, passaNoFiltro, motivosDisponiveis, motivoValido,
} from '../../src/scripts/equipe/reembolsos.ts';

const PAGINA = 'src/equipe/paginas/reembolsos.astro';
const COMPONENTES = ['ReembolsosTela', 'CartaoReembolso', 'DialogoReembolso'].map((n) => `src/components/equipe/${n}.astro`);
const SCRIPTS = ['reembolsos', 'reembolso-acoes'].map((n) => `src/scripts/equipe/${n}.ts`);
const FONTES = [PAGINA, ...COMPONENTES, ...SCRIPTS];
const COM_VISAO = ['financeiro', 'admin'];
const arq = (v: string) => `src/equipe/dados/area-suporte/${v}/reembolsos.json`;
const dados = (v: string) => JSON.parse(ler(arq(v)));

// ---- Dados -----------------------------------------------------------------------------------------------------------

test('tela 7: só Financeiro e Admin têm reembolsos.json; o Suporte não tem arquivo (a chave nem existe)', () => {
  assert.deepEqual(listar('src/equipe/dados', /reembolsos\.json$/), COM_VISAO.map(arq).sort());
  assert.deepEqual(listar('src/equipe/dados/area-suporte/suporte', /reembolsos/), []);
  assert.deepEqual(listar('src/equipe/dados/area-admin', /reembolsos/), []);
});

test('tela 7: nenhuma chave proibida; o texto da pergunta e o IP do cliente não existem; perguntas e dias de uso só aqui', () => {
  for (const v of COM_VISAO) {
    for (const c of caminhosDeChaves(dados(v))) assert.ok(!CHAVES_PROIBIDAS.test(c.split('.').pop()!.replace(/\[\]/g, '')), `${v}: ${c}`);
    const chaves = caminhosDeChaves(dados(v));
    assert.ok(chaves.some((c) => /fotoUso\.perguntas$/.test(c)) && chaves.some((c) => /fotoUso\.diasDeUso$/.test(c)), `${v}: faltam perguntas e dias de uso`);
    assert.deepEqual(chaves.filter((c) => /textoDaPergunta|ipCliente|documentoInteiro/i.test(c)), []);
  }
});

test('tela 7: nenhum outro JSON da área Suporte nem da Admin ganhou chaves de reembolso por este arquivo', () => {
  for (const v of ['suporte', ...COM_VISAO]) {
    const bruto = ler(`src/equipe/dados/area-suporte/${v}/clientes.json`);
    assert.doesNotMatch(bruto, /fotoUso|motivosRecusa/);
  }
});

test('tela 7: e-mails só @exemplo.com.br e mascarados; sem documento; sem QR nem linha digitável', () => {
  for (const v of COM_VISAO) {
    const bruto = ler(arq(v));
    for (const e of bruto.match(/[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/g) ?? []) assert.match(e, /@exemplo\.com\.br$/, e);
    for (const p of dados(v).pedidos) assert.match(p.cliente.emailMascarado, /\*{3}@exemplo\.com\.br$/, p.id);
    assert.doesNotMatch(bruto, /\bQR\b|linha digit|código de barras|copia e cola|\d{3}\.\d{3}\.\d{3}-\d{2}|\d{2}\.\d{3}\.\d{3}\/\d{4}/i, v);
  }
});

test('tela 7: Financeiro e Admin têm o mesmo conteúdo de exemplo e todas as situações, conflitos e o prazo vencido', () => {
  assert.deepEqual(dados('financeiro'), dados('admin'));
  const ps = dados('financeiro').pedidos;
  assert.ok(ps.some((p: { id: string; cliente: { nome: string } }) => p.id === 'R-117' && p.cliente.nome === 'Marina Costa'));
  for (const s of ['para_decidir', 'em_analise', 'decidido']) assert.ok(ps.some((p: { situacao: string }) => p.situacao === s), s);
  for (const c of ['ja_decidido', 'em_andamento', 'mesmo_documento']) assert.ok(ps.some((p: { conflito: string | null }) => p.conflito === c), c);
  assert.ok(ps.some((p: { vencido: boolean; situacao: string }) => p.vencido && p.situacao === 'para_decidir'), 'sem pedido vencido');
  assert.ok(ps.some((p: { fotoUso: unknown }) => p.fotoUso === null), 'sem pedido sem foto');
  assert.ok(ps.every((p: { revisao: { outraConta: string | null } | null }) => !p.revisao || p.revisao.outraConta === null || /^cli_[0-9a-f]{6}$/.test(p.revisao.outraConta)), 'a outra conta só por id');
});

test('tela 7: a frase fixa do uso do plugin e os 4 motivos fechados (sem "recusar por uso") estão nos dados', () => {
  for (const v of COM_VISAO) {
    const d = dados(v);
    assert.match(d.textos.fraseUso, /^O uso do plugin é só contexto/);
    assert.deepEqual(d.motivosRecusa.map((m: { id: string }) => m.id), ['prazo', 'pagamento', 'repetido', 'fraude']);
    for (const m of d.motivosRecusa) assert.ok(m.rotulo && m.textoCliente.includes('a validar'), m.id);
    assert.doesNotMatch(JSON.stringify(d.motivosRecusa), /uso/i);
    assert.doesNotMatch(ler(arq(v)), /fazer oferta/i);
  }
});

// ---- Funções puras ---------------------------------------------------------------------------------------------------

test('tela 7: contagem por aba, vencidos e ordem por urgência', () => {
  const ps = dados('admin').pedidos;
  const c = contarPorAba(ps);
  assert.equal(c.decidir + c.analise + c.decididos, ps.length);
  assert.ok(c.decidir > 0 && c.analise > 0 && c.decididos > 0);
  assert.equal(contarVencidos(ps), 1);
  const ordem = ordenarPorUrgencia(ps.filter((p: { situacao: string }) => p.situacao === 'para_decidir'));
  assert.equal(ordem[0].vencido, true);
  for (let i = 1; i < ordem.length; i++) assert.ok(ordem[i - 1].vencido || !ordem[i].vencido);
});

test('tela 7: "dia N de 7" e filtro rápido por lista fechada', () => {
  assert.equal(textoDia(3), 'dia 3 de 7');
  assert.equal(textoDia(7), 'dia 7 de 7');
  assert.match(textoDia(9), /passou dos 7/);
  assert.equal(categoriasDe({ vencido: true, revisaoManual: true, conflito: 'ja_decidido' }), 'vencido revisao conflito');
  assert.equal(categoriasDe({ vencido: false, revisaoManual: false, conflito: null }), '');
  for (const lixo of ['xyz', '__proto__', '', null, undefined, 3, '<b>']) assert.equal(filtroDe(lixo), 'todos');
  assert.equal(filtroDe('vencido'), 'vencido');
  assert.equal(passaNoFiltro('todos', ''), true);
  assert.equal(passaNoFiltro('vencido', 'revisao'), false);
  assert.equal(passaNoFiltro('revisao', 'vencido revisao'), true);
});

test('tela 7: dentro dos 7 dias "fora do prazo" não está disponível e não existe motivo de uso; depois do dia 7 está', () => {
  const motivos = dados('admin').motivosRecusa;
  for (const dia of [1, 3, 7]) {
    const l = motivosDisponiveis(motivos, dia);
    assert.equal(l.length, 4);
    assert.deepEqual(l.filter((m) => !m.disponivel).map((m) => m.id), ['prazo'], `dia ${dia}`);
    assert.equal(motivoValido(motivos, dia, 'prazo'), false);
    assert.equal(motivoValido(motivos, dia, 'uso'), false);
    assert.equal(motivoValido(motivos, dia, 'fraude'), true);
  }
  assert.equal(motivoValido(motivos, 8, 'prazo'), true);
  for (const lixo of [undefined, null, 5, {}, 'usou_demais', '__proto__']) assert.equal(motivoValido(motivos, 3, lixo), false);
});

// ---- Fontes ----------------------------------------------------------------------------------------------------------

test('tela 7: sem "Fazer oferta", sem "recusar por uso", sem QR nem linha digitável nas fontes (fora de comentários)', () => {
  for (const f of FONTES) {
    const t = semComentarios(ler(f));
    assert.doesNotMatch(t, /fazer oferta/i, f);
    assert.doesNotMatch(t, /recusar por uso/i, f);
    assert.doesNotMatch(t, /\bQR\b|linha digit|código de barras/i, f);
  }
});

test('tela 7: aprovar e recusar SEMPRE encadeiam a reautenticação (escrita no template, sem depender de dado)', () => {
  const dlg = ler('src/components/equipe/DialogoReembolso.astro');
  assert.match(dlg, /data-eq-seguinte="rb-reauth"/);
  assert.doesNotMatch(semComentarios(dlg), /data-eq-seguinte=\{/, 'o próximo diálogo não pode vir de variável');
  assert.doesNotMatch(semComentarios(dlg), /\breauth\b\s*[?:&]/i);
  const tela = ler('src/components/equipe/ReembolsosTela.astro');
  assert.match(tela, /^<DialogoReauth id="rb-reauth"/m, 'o diálogo de reautenticação é incondicional');
  assert.equal((tela.match(/<DialogoReembolso\b/g) ?? []).length, 2);
  assert.match(tela, /tipo="aprovar"/);
  assert.match(tela, /tipo="recusar"/);
  assert.doesNotMatch(tela, /reauth\s*[?:]|a\.reauth|\.reauth\b/, 'reauth não é flag de JSON');
});

test('tela 7: links vindos de dado passam por hrefSeguro (e as peças que ligam links já o usam)', () => {
  for (const f of [PAGINA, ...COMPONENTES]) {
    const t = semComentarios(ler(f));
    const dinamicos = t.match(/\bhref=\{[^}]+\}/g) ?? [];
    if (dinamicos.length) assert.match(t, /hrefSeguro/, `${f}: href dinâmico sem hrefSeguro`);
  }
  assert.doesNotMatch(semComentarios(ler(PAGINA)), /equipe-api/, 'a página não importa a API');
});

test('tela 7: o JSON é carregado por visão, só na tela; a página não lê ?estado=; sem rede nem HTML escrito', () => {
  const tela = semComentarios(ler('src/components/equipe/ReembolsosTela.astro'));
  assert.match(tela, /import\.meta\.glob\('\.\.\/\.\.\/equipe\/dados\/area-suporte\/\*\/reembolsos\.json'/);
  assert.match(tela, /area-suporte\/\$\{visao\}\/reembolsos\.json/);
  assert.doesNotMatch(semComentarios(ler(PAGINA)), /import .*\.json|searchParams/);
  for (const f of FONTES) assert.doesNotMatch(semComentarios(ler(f)), /fetch\(|XMLHttpRequest|innerHTML|insertAdjacentHTML|set:html|is:inline|https?:\/\//, f);
});

test('tela 7: os textos fixos pedidos pelo plano existem nos dados e o cartão os mostra', () => {
  const d = dados('financeiro');
  const t = textosDe(d).join('\n');
  for (const re of [/sem aprovação automática/i, /Sem foto de uso \(reembolso feito no Asaas\)/, /Prazo de análise vencido/, /Não dá para desfazer/]) assert.match(t, re, String(re));
  const cartao = ler('src/components/equipe/CartaoReembolso.astro');
  for (const m of ['semAprovacaoAutomatica', 'semFoto', 'escalonamento', 'fraseUso']) assert.match(cartao, new RegExp(`textos\\.${m}`));
  assert.match(ler('src/components/equipe/DialogoReembolso.astro'), /Vai estornar[\s\S]*Não dá para desfazer/);
});

test('P7-SEC-C5: com passo seguinte pedido e ausente, o diálogo de motivo para (nunca conclui sem a reautenticação)', () => {
  const t = semComentarios(ler('src/scripts/equipe/dialogo.ts'));
  const corpo = t.match(/function enviarMotivo[\s\S]*?\n\}/)?.[0] ?? '';
  const iSeguinte = corpo.indexOf('if (form.dataset.eqSeguinte) {');
  const iConclui = corpo.indexOf('avisarAutorizado(');
  assert.ok(iSeguinte > 0, 'falta a parada quando o passo seguinte não existe');
  assert.ok(iConclui > iSeguinte, 'a conclusão tem que vir depois da parada');
  assert.match(corpo.slice(iSeguinte, iConclui), /return;/);
});
