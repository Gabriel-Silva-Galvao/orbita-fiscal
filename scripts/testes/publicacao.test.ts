// Trava de publicação da página "Nossa história" (PLAN-009, A1/A2). Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { publicavel, alegacoesSemFonte, coletarCampos } from '../../src/scripts/publicacao.ts';
import { dados } from '../../src/data/equipe-historia.ts';
import type { Campo } from '../../src/data/equipe-historia.ts';

const lerFonte = (caminho: string) => readFileSync(new URL(`../../${caminho}`, import.meta.url), 'utf8');

const revisado = (texto: string): Campo => ({ texto, situacao: 'revisado', revisadoEm: '2026-12-10' });
/** Dados mínimos, todos revisados: serve de base para provar cada regra da trava. */
const tudoRevisado = () => ({
  a: revisado('Texto A'),
  lista: [revisado('Texto B'), revisado('Texto C')],
  foto: { src: '/x.jpg', alt: 'x', autorizada: true },
});

test('os dados atuais NÃO são publicáveis (nada foi revisado pelo dono)', () => {
  assert.equal(publicavel(dados), false);
});

test('há campos pendentes (a-preencher) e rascunhos, e nenhum campo marcado como revisado', () => {
  const campos = coletarCampos(dados);
  assert.ok(campos.length > 20, 'os dados têm campos suficientes');
  assert.ok(campos.some((c) => c.situacao === 'a-preencher'), 'o que o dono não deu fica a-preencher');
  assert.ok(campos.some((c) => c.situacao === 'rascunho'), 'o que o dono deu entra como rascunho');
  assert.equal(campos.filter((c) => c.situacao === 'revisado').length, 0);
  assert.equal(campos.filter((c) => c.revisadoEm !== undefined).length, 0);
});

test('todo campo a-preencher traz uma dica do que entra', () => {
  for (const c of coletarCampos(dados).filter((x) => x.situacao === 'a-preencher')) {
    assert.ok(c.dica && c.dica.length > 5, `sem dica: ${JSON.stringify(c)}`);
  }
});

test('trava desta rodada: o arquivo de dados não tem situacao revisado nem revisadoEm preenchido', () => {
  const src = lerFonte('src/data/equipe-historia.ts');
  assert.doesNotMatch(src, /situacao:\s*['"]revisado['"]\s*[,}\n]/);
  assert.doesNotMatch(src, /revisadoEm\s*:\s*['"`]/);
});

test('publicavel: tudo revisado, com data e foto autorizada, publica', () => {
  assert.equal(publicavel(tudoRevisado()), true);
});

test('publicavel: um único campo a-preencher basta para não publicar', () => {
  const d = tudoRevisado();
  d.lista.push({ texto: 'a preencher', situacao: 'a-preencher', dica: 'a preencher: algo' });
  assert.equal(publicavel(d), false);
});

test('publicavel: rascunho não publica', () => {
  const d = tudoRevisado();
  d.lista[0] = { texto: 'Texto B', situacao: 'rascunho' };
  assert.equal(publicavel(d), false);
});

test('publicavel: revisado sem revisadoEm não publica', () => {
  const d = tudoRevisado();
  d.a = { texto: 'Texto A', situacao: 'revisado' };
  assert.equal(publicavel(d), false);
});

test('publicavel: texto com "a preencher" não publica, mesmo marcado revisado', () => {
  const d = tudoRevisado();
  d.a = revisado('Atuou desde a preencher');
  assert.equal(publicavel(d), false);
});

test('publicavel: foto sem autorização não publica', () => {
  const d = tudoRevisado();
  d.foto = { src: '/x.jpg', alt: 'x', autorizada: false };
  assert.equal(publicavel(d), false);
});

test('alegacoesSemFonte acha "até 10x", "10 vezes", "dez vezes mais", "80%" e aceita com fonte', () => {
  const ruins = ['Pesquise até 10x mais rápido', 'Ganhe 10 vezes mais produtividade', 'Fica dez vezes mais ágil', 'Acerta 80% das vezes'];
  for (const t of ruins) {
    assert.equal(alegacoesSemFonte([{ texto: t, situacao: 'rascunho' }]).length, 1, t);
    assert.equal(alegacoesSemFonte([{ texto: t, situacao: 'rascunho', fonte: 'medição X, 01/01/2027, 5 pesquisas' }]).length, 0, t);
  }
  assert.equal(alegacoesSemFonte([{ texto: 'Uma frase sem número de ganho.', situacao: 'rascunho' }]).length, 0);
});

test('o "até 10x" é a única alegação numérica, declara a fonte como estimativa interna e a página continua sem publicar (rascunho)', () => {
  assert.deepEqual(alegacoesSemFonte(coletarCampos(dados)), []);
  assert.match(dados.solucao.eficiencia.texto, /até 10x/);
  assert.match(dados.solucao.eficiencia.fonte ?? '', /estimativa interna/i);
  assert.equal(dados.solucao.eficiencia.situacao, 'rascunho');
  assert.equal(publicavel(dados), false);
});

test('sob o gráfico, a base diz ao leitor que é estimativa interna e não medição formal', () => {
  assert.equal(dados.solucao.baseEficiencia.situacao, 'rascunho');
  assert.match(dados.solucao.baseEficiencia.texto, /estimativa interna/i);
  assert.match(dados.solucao.baseEficiencia.texto, /não é uma medição formal/i);
  assert.match(lerFonte('src/pages/nossa-historia.astro'), /\(estimativa interna\)/);
});

test('o gráfico usa 1x contra 10x e não usa mais as fontes do comparativo como parâmetro', () => {
  assert.deepEqual(dados.solucao.grafico, { sem: 1, com: 10 });
  assert.doesNotMatch(coletarCampos(dados).map((c) => c.texto).join('\n'), /25 fontes|\bhoras?\b/i);
  assert.doesNotMatch(lerFonte('src/pages/nossa-historia.astro'), /data\/comparacao/);
});

test('tom: sem "melhor", sem símbolo da OAB, sem nome de cliente e sem promessa de resultado', () => {
  const todo = coletarCampos(dados).map((c) => c.texto).join('\n');
  assert.doesNotMatch(todo, /\bmelhor(es)?\b/i);
  assert.doesNotMatch(todo, /\bOAB\b|⚖|garant(e|imos|ia)\b/i);
});

test('as iniciais da equipe são AF, JG e MG (sem foto autorizada; só o retrato substituto, autorizada:false)', () => {
  assert.deepEqual(dados.equipe.map((p) => p.iniciais).sort(), ['AF', 'JG', 'MG']);
  for (const p of dados.equipe) assert.notEqual(p.foto?.autorizada, true);
});

test('arquivos novos não usam set:html (conteúdo só por interpolação escapada)', () => {
  for (const f of [
    'src/pages/nossa-historia.astro',
    'src/components/EquipeResumo.astro',
    'src/data/equipe-historia.ts',
    'src/scripts/publicacao.ts',
  ]) {
    assert.doesNotMatch(lerFonte(f), /set:html|innerHTML/, f);
  }
});

test('a barra de seções da landing tem o item Equipe, só quando a seção é renderizada (mesma trava do resumo)', () => {
  const idx = lerFonte('src/pages/index.astro');
  assert.match(idx, /publicavel as equipePublicavel/);
  assert.match(idx, /mostrarEquipe\s*=\s*equipePublicavel\(dadosEquipe\)\s*\|\|\s*import\.meta\.env\.DEV/);
  assert.match(idx, /mostrarEquipe\s*\?\s*\[\{\s*href:\s*'#quem-faz',\s*label:\s*'Equipe'\s*\}\]\s*:\s*\[\]/);
  assert.match(lerFonte('src/components/EquipeResumo.astro'), /id="quem-faz"/);
});

test('a página e o resumo usam a trava: 404 em produção, noindex, marcador e link do rodapé condicionados', () => {
  const pagina = lerFonte('src/pages/nossa-historia.astro');
  assert.match(pagina, /export const prerender = false/);
  assert.match(pagina, /import\.meta\.env\.PROD\s*&&\s*!publicavel\(dados\)/);
  assert.match(pagina, /status:\s*404/);
  assert.match(pagina, /noindex=\{!pronto\}|noindex=\{!publicavel\(dados\)\}/);
  const resumo = lerFonte('src/components/EquipeResumo.astro');
  assert.match(resumo, /data-equipe-resumo/);
  assert.match(resumo, /publicavel\(dados\)\s*\|\|\s*import\.meta\.env\.DEV/);
  assert.match(resumo, /\/nossa-historia/);
  const rodape = lerFonte('src/components/Footer.astro');
  assert.match(rodape, /publicavel\(equipeDados\)/);
  assert.match(rodape, /\/nossa-historia/);
});
