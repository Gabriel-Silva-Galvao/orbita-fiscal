// Nossa história no ar (PLAN-009-REMEDIATION, R5): sem trava de 404; "até 10x" como estimativa interna; Ana; sem frases.
// A função publicavel() continua como indicador da observação "revisão do dono pendente". Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { publicavel, alegacoesSemFonte, coletarCampos } from '../../src/scripts/publicacao.ts';
import { dados } from '../../src/data/equipe-historia.ts';
import type { Campo } from '../../src/data/equipe-historia.ts';

const lerFonte = (caminho: string) => readFileSync(new URL(`../../${caminho}`, import.meta.url), 'utf8');

const revisado = (texto: string): Campo => ({ texto, situacao: 'revisado', revisadoEm: '2026-12-10' });
/** Dados mínimos, todos revisados: serve de base para provar cada regra do indicador. */
const tudoRevisado = () => ({
  a: revisado('Texto A'),
  lista: [revisado('Texto B'), revisado('Texto C')],
  foto: { src: '/x.jpg', alt: 'x', autorizada: true },
});

// Substitui "os dados atuais NÃO são publicáveis" (decisão do dono, 03/12/2026): a revisão pendente é observação, não trava.
test('revisão do dono pendente é observação, não trava: nenhum campo revisado por agente e nenhuma página importa publicavel', () => {
  assert.equal(publicavel(dados), false, 'indicador da observação: a revisão completa do dono ainda não existe');
  assert.equal(coletarCampos(dados).filter((c) => c.situacao === 'revisado' || c.revisadoEm !== undefined).length, 0);
  for (const f of [
    'src/pages/nossa-historia.astro',
    'src/pages/index.astro',
    'src/components/EquipeResumo.astro',
    'src/components/Footer.astro',
  ]) {
    assert.doesNotMatch(lerFonte(f), /import[^\n]*publicavel/, `${f} não pode usar publicavel como trava`);
  }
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

test('o arquivo de dados não tem situacao revisado nem revisadoEm preenchido (só o dono marca)', () => {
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

// Substitui "o até 10x é a única alegação ... e a página continua sem publicar": agora exige a fonte, não a trava.
test('o "até 10x" tem fonte "estimativa interna", nenhuma alegação numérica fica sem fonte e um controle sem fonte é apanhado', () => {
  assert.deepEqual(alegacoesSemFonte(coletarCampos(dados)), []);
  assert.match(dados.solucao.eficiencia.texto, /até 10x/);
  assert.match(dados.solucao.eficiencia.fonte ?? '', /estimativa interna/i);
  assert.equal(dados.solucao.eficiencia.situacao, 'rascunho');
  const c = dados.solucao.comparativo;
  assert.match(c.rotuloCom.texto, /10x/);
  assert.match(c.rotuloCom.fonte ?? '', /estimativa interna/i);
  assert.equal(alegacoesSemFonte([{ texto: c.rotuloCom.texto, situacao: 'rascunho' }]).length, 1, 'controle: o mesmo texto sem fonte é apanhado');
});

// Substitui "sob o gráfico, a base diz..." e "o gráfico usa 1x contra 10x": agora é o comparativo por tarefa (D-R3).
test('comparativo: fonte visível diz estimativa interna, escala 1 a 10 bate com o texto, 4 tarefas com a mesma escala e nota sem número por tarefa', () => {
  const c = dados.solucao.comparativo;
  assert.match(c.fonte.texto, /estimativa interna/i);
  assert.match(c.fonte.texto, /sem medição formal/i);
  assert.deepEqual(c.escala, { sem: 1, com: 10 });
  assert.ok(c.rotuloCom.texto.includes(`${c.escala.com}x`), 'rotuloCom bate com escala.com');
  assert.match(dados.solucao.eficiencia.texto, new RegExp(`até ${c.escala.com}x`));
  assert.equal(c.tarefas.length, 4);
  assert.equal(new Set(c.tarefas.map((t) => t.id)).size, 4);
  assert.match(c.nota.texto, /não medida por tarefa/i);
  assert.match(c.nota.texto, /mesma em todas/i);
  for (const t of c.tarefas) {
    assert.equal(t.rotulo.situacao, 'rascunho');
    assert.doesNotMatch(t.descricao.texto, /\d/, `a descrição de "${t.id}" não pode ter número por tarefa`);
  }
  assert.equal(Object.hasOwn(dados.solucao, 'grafico'), false, 'o gráfico fixo saiu');
  assert.doesNotMatch(coletarCampos(dados).map((x) => x.texto).join('\n'), /25 fontes|\bhoras?\b/i);
});

test('a página usa o componente, sem rótulo, título ou valor de ganho escritos à mão', () => {
  const pagina = lerFonte('src/pages/nossa-historia.astro');
  assert.match(pagina, /ComparativoTarefas/);
  assert.match(pagina, /dados\.solucao\.comparativo/);
  assert.doesNotMatch(pagina, /data\/comparacao|Sem a Órbita|Com a Órbita|\b\d+\s?x\b/);
  const comp = lerFonte('src/components/ComparativoTarefas.astro');
  assert.match(comp, /comparativo\.fonte/);
  assert.match(comp, /comparativo\.nota/);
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

test('arquivos novos não usam set:html nem innerHTML (conteúdo só por interpolação escapada ou textContent)', () => {
  for (const f of [
    'src/pages/nossa-historia.astro',
    'src/components/EquipeResumo.astro',
    'src/components/ComparativoTarefas.astro',
    'src/components/CartaoEquipe.astro',
    'src/components/CampoTexto.astro',
    'src/data/equipe-historia.ts',
    'src/scripts/publicacao.ts',
    'src/scripts/comparativo-tarefas.ts',
  ]) {
    assert.doesNotMatch(lerFonte(f), /set:html|innerHTML/, f);
  }
});

// Substitui "a barra de seções ... só quando a seção é renderizada" (mesma trava do resumo).
test('a barra de seções da landing tem o item Equipe sempre, sem condição de publicação', () => {
  const idx = lerFonte('src/pages/index.astro');
  assert.match(idx, /\{\s*href:\s*'#quem-faz',\s*label:\s*'Equipe'\s*\}/);
  assert.doesNotMatch(idx, /mostrarEquipe|equipePublicavel/);
  assert.match(lerFonte('src/components/EquipeResumo.astro'), /id="quem-faz"/);
});

// Substitui "a página e o resumo usam a trava: 404 em produção...".
test('a página, o resumo e o rodapé são incondicionais; noindex e faixa só no astro dev', () => {
  const pagina = lerFonte('src/pages/nossa-historia.astro');
  assert.match(pagina, /export const prerender = false/);
  assert.doesNotMatch(pagina, /status:\s*404/);
  assert.doesNotMatch(pagina, /import\.meta\.env\.PROD/);
  assert.match(pagina, /rascunho\s*=\s*import\.meta\.env\.DEV/);
  assert.match(pagina, /noindex=\{rascunho\}/);
  const resumo = lerFonte('src/components/EquipeResumo.astro');
  assert.match(resumo, /data-equipe-resumo/);
  assert.match(resumo, /\/nossa-historia/);
  assert.match(resumo, /import\.meta\.env\.DEV/);
  assert.doesNotMatch(resumo, /mostrar\s*&&/);
  const rodape = lerFonte('src/components/Footer.astro');
  assert.match(rodape, /\{\s*href:\s*'\/nossa-historia',\s*label:\s*'Nossa história'\s*\}/);
  assert.doesNotMatch(rodape, /publicavel/);
});

test('D-R4: campo a-preencher não é renderizado em produção (só no astro dev)', () => {
  const campo = lerFonte('src/components/CampoTexto.astro');
  assert.match(campo, /a-preencher/);
  assert.match(campo, /import\.meta\.env\.DEV/);
});

test('R5c (D-R2): Ana é "Engenheira de computação", sem "Graduanda", mantendo "Governança e implementação de IA"', () => {
  const ana = dados.equipe.find((p) => p.id === 'ana')!;
  assert.doesNotMatch(coletarCampos(dados).map((c) => c.texto).join('\n'), /graduanda/i);
  assert.match(ana.curriculo.map((c) => c.texto).join('\n'), /Engenheira de Computação pelo CEFET-MG/i);
  assert.equal(ana.cargoFormal?.situacao, 'rascunho');
  assert.match(ana.cargoFormal?.texto ?? '', /^Engenheira de computação$/i);
  assert.match(ana.resumoLanding.texto, /engenheira de computação/i);
  assert.match(ana.resumoLanding.texto, /governança e implementação de IA/i);
  assert.match(ana.papel.texto, /Governança e implementação de IA/);
  const cartao = lerFonte('src/components/CartaoEquipe.astro');
  assert.match(cartao, /p\.cargoFormal/);
  assert.doesNotMatch(cartao, /cargoFormal\.situacao\s*===\s*'a-preencher'\s*&&\s*rascunho/);
});

test('R5d: sem frases pessoais nos dados, no tipo e no cartão', () => {
  for (const p of dados.equipe) assert.equal('frase' in p, false, `${p.id} tem frase`);
  const src = lerFonte('src/data/equipe-historia.ts');
  assert.doesNotMatch(src, /\bfrase\??\s*:/);
  assert.doesNotMatch(src, /Fique à vontade|Sinta-se em casa|Tudo é feito para o seu uso/);
  assert.doesNotMatch(lerFonte('src/components/CartaoEquipe.astro'), /p\.frase/);
});

test('O1: o texto montado "No escritório: <desde>" lê bem e não repete "desde" nem "no escritório"', () => {
  const cartao = lerFonte('src/components/CartaoEquipe.astro');
  assert.match(cartao, /<li>No escritório: <CampoTexto campo=\{p\.desde\}/);
  assert.doesNotMatch(cartao, /No escritório desde/);
  for (const p of dados.equipe) {
    const montado = `No escritório: ${p.desde.texto}`;
    assert.doesNotMatch(montado.slice('No escritório:'.length), /desde|no escritório|está no/i, `${p.id}: ${montado}`);
    if (p.desde.situacao === 'a-preencher') assert.doesNotMatch(p.desde.dica ?? '', /\bdata\b|desde/i, `${p.id}: dica incoerente com o rótulo`);
  }
  const ana = dados.equipe.find((p) => p.id === 'ana')!;
  assert.match(ana.desde.texto, /^Há 2 anos\.?$/, 'só o que o dono informou, sem inventar ano');
});

test('R5e (QA-035): foto real só com autorizada:true; só o .svg neutro de /equipe/ dispensa', () => {
  const neutra = (src: string) => /^\/equipe\/[a-z-]+\.svg$/.test(src);
  for (const p of dados.equipe) {
    assert.ok(p.foto, `${p.id} sem foto`);
    if (!neutra(p.foto.src)) assert.equal(p.foto.autorizada, true, `${p.id}: foto real sem autorização`);
  }
  assert.equal(neutra('/equipe/joao.jpg'), false, 'controle: jpg não é a ilustração neutra');
});
