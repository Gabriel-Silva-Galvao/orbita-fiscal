// Tela 9, Equipe e papéis (PLAN-011): varredura estática dos dados e da marcação. Rodar: npm run test:site
// O HTML renderizado por visão é conferido em scripts/testes-equipe/equipe-dev.test.ts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, caminhosDeChaves, textosDe, CHAVES_PROIBIDAS, semComentarios } from './equipe-util.ts';

const dados = JSON.parse(ler('src/equipe/dados/area-admin/admin/equipe.json'));
const tela = ler('src/components/equipe/EquipeTela.astro');
const pagina = ler('src/equipe/paginas/admin/equipe.astro');
const FONTES = [tela, pagina];

test('tela 9: nenhuma chave proibida (senha, código, token, segredo, TOTP, IP)', () => {
  for (const c of caminhosDeChaves(dados)) {
    const ultima = c.split('.').pop()!.replace(/\[\]/g, '');
    assert.ok(!CHAVES_PROIBIDAS.test(ultima), c);
    assert.ok(!/^(codigo|code|senha|password|token|segredo|secret|totp|ip|recuperacao)$/i.test(ultima), c);
  }
});

test('tela 9: segundo fator só "app"; convites só pendente, vencido ou usado; papéis só da lista', () => {
  assert.ok(dados.pessoas.length >= 3);
  for (const p of dados.pessoas) {
    assert.equal(p.fator, 'app', p.id);
    assert.ok(['suporte', 'financeiro', 'admin'].includes(p.papel), p.id);
  }
  assert.deepEqual([...new Set(dados.convites.map((c: { estado: string }) => c.estado))].sort(), ['pendente', 'usado', 'vencido']);
  assert.deepEqual(dados.papeis.map((p: { id: string }) => p.id), ['suporte', 'financeiro', 'admin']);
});

test('tela 9: pessoas fictícias; e-mails internos de exemplo sem endereço real; um único Admin (Cecília) e uma pessoa "voce"', () => {
  assert.equal(dados.dominioEquipe, 'orbita.exemplo');
  for (const p of dados.pessoas) assert.match(p.usuario, /^[a-z]+$/, p.usuario);
  assert.ok(!/@/.test(ler('src/equipe/dados/area-admin/admin/equipe.json')), 'o JSON não tem "@": usuário e domínio ficam separados');
  assert.ok(dados.pessoas.some((p: { nome: string }) => p.nome === 'Rafael Dias'));
  assert.ok(dados.pessoas.some((p: { email: string }) => p.usuario === 'ana'));
  assert.equal(dados.pessoas.filter((p: { papel: string }) => p.papel === 'admin').length, 1);
  const voce = dados.pessoas.filter((p: { voce?: boolean }) => p.voce);
  assert.equal(voce.length, 1);
  assert.equal(voce[0].nome, 'Cecília Prado');
  for (const t of textosDe(dados)) assert.doesNotMatch(t, /(?<!\d)\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?!\d)|https?:\/\//i, t);
});

test('tela 9: a matriz tem "sim" ou "não" escrito em toda célula', () => {
  assert.ok(dados.matriz.length >= 6);
  for (const l of dados.matriz) for (const k of ['suporte', 'financeiro', 'admin']) assert.match(l[k], /^(sim|não)(,|$)/, `${l.acao}: ${k}`);
  assert.match(tela, /<caption>Matriz de papéis/);
  assert.match(tela, /<th scope="row">\{l\.acao\}<\/th>/);
});

test('tela 9: toda ação encadeia motivo e reautenticação no modelo (não por dado) e o papel do convite vem fixo', () => {
  const t = semComentarios(tela);
  const abre = (t.match(/<DialogoMotivo/g) ?? []).length;
  const seguintes = (t.match(/seguinte="eqp-reauth"/g) ?? []).length;
  assert.equal(abre, 5, 'convite, papel, fator, sessões e remover');
  assert.equal(seguintes, abre);
  assert.match(t, /<DialogoReauth id="eqp-reauth"/);
  assert.match(t, /perigo\s+focoCancelar/);
  assert.match(t, /<select id=\{`eqp-sel-\$\{p\.id\}`\}/);
  assert.ok(!/name="papel"|id="[^"]*papel-livre/.test(t), 'sem campo de papel em texto livre');
});

test('tela 9: só o Admin carrega o JSON; sem fetch, innerHTML, set:html nem is:inline; sem "chave física" nos arquivos novos', () => {
  const t = semComentarios(tela);
  assert.match(t, /import\.meta\.glob\('..\/..\/equipe\/dados\/area-admin\/admin\/equipe\.json'/);
  assert.match(t, /visao === 'admin' \? arquivos/);
  assert.doesNotMatch(semComentarios(pagina), /equipe-exemplo/);
  for (const f of FONTES) {
    assert.doesNotMatch(semComentarios(f), /fetch\(|XMLHttpRequest|innerHTML|outerHTML|set:html|insertAdjacentHTML|document\.write/);
    assert.doesNotMatch(f, /is:inline/);
  }
  assert.doesNotMatch(tela, /chave f[ií]sica/i);
  assert.match(pagina, /Chave física para o Admin: fora da v1/);
});

test('tela 9: o CSS novo usa só tokens (sem hex)', () => {
  const css = ler('src/styles/equipe.css');
  const bloco = css.slice(css.indexOf('/* Equipe e papéis da área Admin (tela 9)'));
  assert.ok(bloco.length > 100);
  assert.doesNotMatch(bloco, /#[0-9a-fA-F]{3,8}\b/);
});

test('P9-SEC-C13: reset do 2º fator pela web promete link de uso único (24 h) e a própria pessoa não se reseta por aqui', () => {
  const t = ler('src/components/equipe/EquipeTela.astro');
  assert.match(t, /link de uso único, válido por 24 h/);
  assert.doesNotMatch(t, /no próximo acesso a pessoa registra o app/);
  assert.match(t, /data-eq-abrir=\{p\.voce \? undefined : `eqp-dlg-fator-\$\{p\.id\}`\} disabled=\{Boolean\(p\.voce\)\}/);
  assert.match(t, /\{!p\.voce && \(\s*<DialogoMotivo\s+id=\{`eqp-dlg-fator-/);
});

test('P9-SEC-C5/C6: o diálogo lê só textarea[name="motivo"]; o e-mail do convite não usa o sufixo -e do erro', () => {
  const d = semComentarios(ler('src/scripts/equipe/dialogo.ts'));
  assert.match(d, /const MOTIVO = 'textarea\[name="motivo"\]'/);
  assert.doesNotMatch(d, /querySelector<HTMLTextAreaElement>\('textarea'\)/);
  const t = ler('src/components/equipe/EquipeTela.astro');
  assert.match(t, /eqp-dlg-convite-\$\{o\.id\}-email/);
  assert.doesNotMatch(t, /eqp-dlg-convite-\$\{o\.id\}-e`/);
});
