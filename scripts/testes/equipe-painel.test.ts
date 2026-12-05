// Tela 8, Painel (PLAN-011): varredura estática dos dados e da marcação. Rodar: npm run test:site
// O HTML renderizado por visão é conferido em scripts/testes-equipe/equipe-dev.test.ts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, caminhosDeChaves, textosDe, CHAVES_PROIBIDAS, semComentarios } from './equipe-util.ts';

const dados = JSON.parse(ler('src/equipe/dados/area-admin/admin/painel.json'));
const tela = ler('src/components/equipe/PainelTela.astro');
const pagina = ler('src/equipe/paginas/admin/painel.astro');
const IDS_COM_VALOR = ['online', 'reembolsosValor'];

test('tela 8: nenhuma chave de nome, e-mail, IP, página ou endereço, e nenhuma chave proibida', () => {
  for (const c of caminhosDeChaves(dados)) {
    const ultima = c.split('.').pop()!.replace(/\[\]/g, '');
    assert.ok(!CHAVES_PROIBIDAS.test(ultima), c);
    assert.ok(!/^(nome|name|email|e-?mail|ip|ipCliente|pagina|page|paginas|url|href|cliente|pessoa|pessoas|lista)$/i.test(ultima), c);
  }
});

test('tela 8: nenhum valor parece e-mail, endereço de rede ou link', () => {
  for (const t of textosDe(dados)) {
    assert.doesNotMatch(t, /\S+@\S+\.\S+/, t);
    assert.doesNotMatch(t, /(?<!\d)\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?!\d)/, t);
    assert.doesNotMatch(t, /https?:\/\//i, t);
  }
});

test('tela 8: todo número tem definição e período; só online e reembolsos com valor têm valor; os outros não têm a chave', () => {
  assert.ok(dados.numeros.length >= 5);
  for (const n of dados.numeros) {
    assert.ok(typeof n.definicao === 'string' && n.definicao.length > 20, `${n.id}: definição`);
    assert.ok(typeof n.periodo === 'string' && n.periodo.length > 3, `${n.id}: período`);
    if (IDS_COM_VALOR.includes(n.id)) assert.ok(n.valor, `${n.id}: deveria ter valor`);
    else assert.ok(!('valor' in n), `${n.id}: pendente não pode ter valor`);
  }
  assert.deepEqual(dados.numeros.filter((n: { valor?: string }) => n.valor).map((n: { id: string }) => n.id).sort(), [...IDS_COM_VALOR].sort());
  assert.ok(dados.numeros.some((n: { id: string }) => n.id === 'receitaMes'), 'receita do mês continua na tela (a definir)');
});

test('tela 8: o fuso America/Sao_Paulo está escrito nos dados e na tela; 9h às 18h e plugin ativo em 7 dias estão escritos', () => {
  assert.equal(dados.fuso, 'America/Sao_Paulo');
  assert.match(dados.textos.fuso, /America\/Sao_Paulo/);
  assert.match(dados.textos.expediente, /9h às 18h/);
  assert.match(dados.textos.pluginAtivo, /7 dias/);
  assert.ok(tela.includes('data-eq-pn-fuso') && tela.includes('dados.fuso'));
});

test('tela 8: gráfico de online com role="img", resumo em texto e tabela equivalente; séries do mesmo tamanho', () => {
  assert.ok(/resumo=\{resumo24\}/.test(tela) && /resumo=\{resumo7\}/.test(tela));
  assert.match(ler('src/components/equipe/GraficoBarras.astro'), /role=\{resumo \? 'img'/);
  assert.match(ler('src/components/equipe/GraficoBarras.astro'), /Ver como tabela/);
  assert.match(tela, /Pico de .* às /);
  assert.match(tela, /Agora, /);
  for (const s of [dados.online.horas, dados.online.dias]) assert.equal(s.rotulos.length, s.valores.length);
  assert.equal(dados.online.horas.valores.length, 24);
  assert.equal(dados.online.dias.valores.length, 7);
  assert.equal(dados.online.horas.valores.at(-1), dados.online.agora, 'a última barra é o valor atual');
});

test('tela 8: botão "Quem está online" abre motivo; a reautenticação é fixa na marcação, não vem de dado', () => {
  assert.match(tela, /data-eq-abrir="pn-dlg-online"[^>]*>Quem está online</);
  assert.match(tela, /seguinte="pn-reauth"/);
  assert.match(tela, /<DialogoReauth id="pn-reauth"/);
  assert.ok(!/seguinte=\{/.test(tela), 'seguinte não pode vir de variável');
  assert.ok(!/reauth/i.test(JSON.stringify(dados)), 'nenhum sinalizador de reautenticação nos dados');
});

test('tela 8: sem rede, sem innerHTML, sem set:html, sem script inline, dados só para a visão admin', () => {
  for (const [nome, t] of [['PainelTela', tela], ['página', pagina]] as const) {
    const c = semComentarios(t);
    assert.ok(!/\bfetch\s*\(|XMLHttpRequest|innerHTML|set:html|is:inline|eval\(|new Function/.test(c), nome);
  }
  assert.match(tela, /visao === 'admin' \? arquivos\[/);
  assert.match(tela, /import\.meta\.glob\('..\/..\/equipe\/dados\/area-admin\/admin\/painel\.json'/);
  assert.ok(!/dados\/area-suporte/.test(tela));
});

test('tela 8: o CSS novo usa só tokens (sem cor literal)', () => {
  const css = ler('src/styles/equipe.css');
  const bloco = css.slice(css.indexOf('/* Painel da área Admin (tela 8)'));
  assert.ok(bloco.length > 50);
  assert.doesNotMatch(bloco, /#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/);
});

test('P8-SEC-C8: ids dos números são únicos, de forma fixa, e o cartão usa o prefixo pn-num- (não colide com os diálogos)', () => {
  const d = JSON.parse(ler('src/equipe/dados/area-admin/admin/painel.json'));
  const ids = (d.numeros as { id: string }[]).map((n) => n.id);
  assert.ok(ids.length > 0);
  assert.equal(new Set(ids).size, ids.length, 'ids repetidos');
  for (const id of ids) assert.match(id, /^[a-z][a-zA-Z0-9]{1,30}$/, id);
  assert.match(ler('src/components/equipe/PainelTela.astro'), /id=\{`pn-num-\$\{n\.id\}`\}/);
});
