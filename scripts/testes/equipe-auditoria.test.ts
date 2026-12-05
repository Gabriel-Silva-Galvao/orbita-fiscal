// Tela 10, Auditoria e Segurança (PLAN-011): varredura estática dos dados e da marcação. Rodar: npm run test:site
// O HTML renderizado por visão é conferido em scripts/testes-equipe/equipe-dev.test.ts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, caminhosDeChaves, textosDe, CHAVES_PROIBIDAS, semComentarios } from './equipe-util.ts';

const brutoAud = ler('src/equipe/dados/area-admin/admin/auditoria.json');
const brutoSeg = ler('src/equipe/dados/area-admin/admin/seguranca.json');
const aud = JSON.parse(brutoAud);
const seg = JSON.parse(brutoSeg);
const telaAud = ler('src/components/equipe/AuditoriaTela.astro');
const telaSeg = ler('src/components/equipe/SegurancaTela.astro');
const paginaAud = ler('src/equipe/paginas/admin/auditoria.astro');
const paginaSeg = ler('src/equipe/paginas/admin/seguranca.astro');
const FONTES = [telaAud, telaSeg, paginaAud, paginaSeg];
const RE_IP = /(?<!\d)\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?!\d)|\b(?:[0-9a-f]{1,4}:){3,}[0-9a-f]{1,4}\b/i;

test('tela 10: auditoria.json não tem e-mail, o cliente só aparece por id e há uma linha ver_auditoria', () => {
  assert.ok(!/@/.test(brutoAud), 'nenhum "@" no JSON');
  assert.ok(aud.linhas.some((l: { acao: string }) => l.acao === 'ver_auditoria'));
  for (const l of aud.linhas) if (/^cliente /.test(l.alvo)) assert.match(l.alvo, /^cliente c_\d+$/, l.id);
  for (const l of aud.linhas) {
    assert.ok(aud.acoes.some((a: { id: string }) => a.id === l.acao), l.id);
    assert.ok(aud.pessoas.some((p: { id: string }) => p.id === l.quem), l.id);
    assert.ok(l.motivo.length >= 3, l.id);
  }
  for (const a of ['aprovar_reembolso', 'mudar_papel', 'ver_ficha', 'mostrar_documento', 'resetar_fator']) assert.ok(aud.linhas.some((l: { acao: string }) => l.acao === a), a);
  for (const t of textosDe(aud)) assert.doesNotMatch(t, /https?:\/\//i);
});

test('tela 10: seguranca.json sem IP, sem chave de senha, código ou token e sem dado de cliente', () => {
  for (const c of caminhosDeChaves(seg)) {
    const ultima = c.split('.').pop()!.replace(/\[\]/g, '');
    assert.ok(!CHAVES_PROIBIDAS.test(ultima), c);
    assert.ok(!/^(ip|ips|ipcliente|senha|password|token|codigo|code|segredo|secret|totp)$/i.test(ultima), c);
  }
  for (const c of caminhosDeChaves(aud)) assert.ok(!CHAVES_PROIBIDAS.test(c.split('.').pop()!.replace(/\[\]/g, '')), c);
  for (const t of textosDe(seg)) assert.doesNotMatch(t, RE_IP, t);
  assert.ok(!/@/.test(brutoSeg));
  assert.ok(seg.tentativas.some((t: { sinal: string }) => t.sinal === 'IP novo'));
});

test('tela 10: os filtros são listas fechadas (selects) e nenhum campo de texto livre é refletido', () => {
  for (const nome of ['acao', 'pessoa', 'periodo']) assert.match(telaAud, new RegExp(`<select id="aud-f-${nome}" name="${nome}"`));
  assert.ok(!/<input[^>]*type="(text|search)"/.test(telaAud), 'sem busca por texto livre');
  assert.ok(!/<textarea/.test(telaAud));
  for (const nome of ['acao', 'pessoa', 'periodo', 'estado', 'pagina']) assert.match(telaAud, new RegExp(`daLista\\(busca\\.get\\('${nome}'\\)`));
  assert.ok(!/set:html|Astro\.url\.search\b|searchParams\.toString/.test(semComentarios(telaAud).replace(/p\.toString\(\)/g, '')));
  assert.match(telaAud, /Página \{atual\} de \{paginas\}/);
  assert.match(telaAud, /role="status" aria-live="polite" data-eq-aud-pagina/);
  assert.match(telaAud, /role="status" data-eq-aud-cadeia/);
  assert.match(telaAud, /Cadeia quebrada na linha/);
  assert.match(telaAud, /Cadeia conferida/);
});

test('tela 10: CSV e encerrar sessões encadeiam a reautenticação no modelo, nunca por dado', () => {
  assert.match(telaAud, /id="aud-dlg-csv"[\s\S]*?seguinte="aud-reauth"/);
  assert.match(telaAud, /<DialogoReauth id="aud-reauth"/);
  assert.match(telaSeg, /id="sg-dlg-sessoes"[\s\S]*?seguinte="sg-reauth"/);
  assert.match(telaSeg, /<DialogoReauth id="sg-reauth"/);
  assert.equal((telaAud.match(/<DialogoMotivo/g) ?? []).length, (telaAud.match(/seguinte="aud-reauth"/g) ?? []).length);
  assert.equal((telaSeg.match(/<DialogoMotivo/g) ?? []).length, (telaSeg.match(/seguinte="sg-reauth"/g) ?? []).length);
  for (const chave of caminhosDeChaves(aud).concat(caminhosDeChaves(seg))) assert.ok(!/^(seguinte|reauth)$/i.test(chave.split('.').pop()!), chave);
});

test('tela 10: limite de 31 dias e aviso de fórmula existem nos dados e são mostrados na tela', () => {
  assert.match(aud.textos.csvLimite, /31 dias/);
  assert.match(aud.textos.csvFormula, /fórmula/);
  assert.ok(aud.periodosCsv.every((p: { id: string }) => ['7d', '31d'].includes(p.id)), 'nenhum período acima de 31 dias');
  assert.match(telaAud, /dados\.textos\.csvLimite/);
  assert.match(telaAud, /dados\.textos\.csvFormula/);
  assert.match(aud.textos.csvSemArquivo, /nenhum arquivo é gerado/);
});

test('tela 10: nada gera arquivo nem escreve HTML, e nenhum script novo foi criado', () => {
  for (const t of FONTES) {
    const s = semComentarios(t);
    assert.ok(!/fetch\(|XMLHttpRequest|innerHTML|outerHTML|set:html|is:inline|Blob|createObjectURL|\bdownload\b/.test(s));
    assert.ok(!/https?:\/\//.test(s.replace(/https:\/\/claude\.ai\/artifact\/HPpHTMdkdzKGD2T5Xr41d6/, '')));
  }
  for (const t of [telaAud, telaSeg]) assert.ok(!/<a[^>]*download/.test(t));
});

test('tela 10: só o Admin carrega os JSON, por import.meta.glob e visão admin', () => {
  assert.match(telaAud, /visao === 'admin' \?/);
  assert.match(telaSeg, /visao === 'admin' \?/);
  for (const t of [telaAud, telaSeg]) assert.match(t, /throw new Error\(/);
  assert.ok(!/import .*\.json'/.test(telaAud.replace(/componentes\.json/g, '')) && !/import .*\.json'/.test(telaSeg.replace(/componentes\.json/g, '')));
});

test('tela 10: tabelas com legenda, link do painel só em seguranca.astro, e a segurança tem "Tentativas de login"', () => {
  assert.match(telaAud, /legenda="Registro de auditoria da equipe"/);
  for (const l of ['Tentativas de login da equipe', 'Bloqueios de conta da equipe', 'Sessões abertas da equipe']) assert.ok(telaSeg.includes(`legenda="${l}"`), l);
  assert.ok(paginaSeg.includes('https://claude.ai/artifact/HPpHTMdkdzKGD2T5Xr41d6'));
  assert.ok(!/https?:\/\//.test(paginaAud));
  assert.match(telaSeg, /<h2 id="sg-tent-t">Tentativas de login<\/h2>/);
});

// Revisão de segurança da tela 10 (AUDIT-PLAN011-P10-security.json), reforços do orquestrador.
test('P10-SEC-C15: o aviso de fórmula cita igual, mais, menos, arroba, tabulação e retorno de linha, e aspas em toda célula', () => {
  for (const s of ['igual', 'mais', 'menos', 'arroba', 'tabulação', 'retorno de linha', 'toda célula entre aspas']) assert.ok(aud.textos.csvFormula.includes(s), s);
});

test('P10-SEC-C14: "Cadeia conferida" não promete que nenhuma linha foi apagada', () => {
  assert.doesNotMatch(aud.textos.cadeiaConferida, /nenhuma linha foi alterada ou apagada/);
  assert.match(aud.textos.cadeiaConferida, /não prova que nada sumiu do fim/);
});

test('P10-SEC-C13: o aviso do motivo pede para não escrever e-mail', () => {
  const comp = JSON.parse(ler('src/equipe/dados/componentes.json'));
  assert.match(comp.motivo.aviso, /Não escreva e-mail, CPF/);
});

test('P10-SEC-C9 e C5: área fora da lista não vira "Suporte"; o link do painel vai sem referrer', () => {
  assert.match(telaSeg, /Object\.hasOwn\(areas, a\) \? areas\[a\] : 'Área desconhecida'/);
  assert.doesNotMatch(telaSeg, /areas\[a\] \?\? 'Suporte'/);
  assert.ok(paginaSeg.includes('<a href="https://claude.ai/artifact/HPpHTMdkdzKGD2T5Xr41d6" rel="noreferrer">'));
});
