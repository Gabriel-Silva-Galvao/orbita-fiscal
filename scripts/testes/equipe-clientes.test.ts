// Tela 6, Clientes (PLAN-011): varredura estática, dados por visão e funções puras. Rodar: npm run test:site
// O HTML renderizado (busca sem resultado, recortes por visão nas duas rotas) é conferido em scripts/testes-equipe/equipe-dev.test.ts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, listar, caminhosDeChaves, textosDe, VISOES, AUSENTES_POR_VISAO, CHAVES_PROIBIDAS, semComentarios, cpfDigitosValidos, cnpjDigitosValidos } from './equipe-util.ts';
import {
  normalizarBusca, tipoDeBusca, localizarCliente, confirmaId, avisoDocumento, DOCUMENTO_SEGUNDOS, BUSCA_MAX,
} from '../../src/scripts/equipe/clientes.ts';

const PAGINAS = ['src/equipe/paginas/clientes.astro', 'src/equipe/paginas/admin/clientes.astro'];
const COMPONENTES = ['CartaoCliente', 'ClientesTela', 'DialogoApagar'].map((n) => `src/components/equipe/${n}.astro`);
const SCRIPTS = ['clientes', 'cliente-acoes'].map((n) => `src/scripts/equipe/${n}.ts`);
const suporteJson = (v: string) => JSON.parse(ler(`src/equipe/dados/area-suporte/${v}/clientes.json`));
const adminJson = () => JSON.parse(ler('src/equipe/dados/area-admin/admin/clientes.json'));
const TODOS = [...VISOES.map((v) => ({ nome: `area-suporte/${v}`, d: suporteJson(v), v })), { nome: 'area-admin/admin', d: adminJson(), v: 'admin' as const }];

// ---- Dados -----------------------------------------------------------------------------------------------------------

test('tela 6: área Admin tem um único JSON e a lista é fechada (adicionar item exige editar este teste)', () => {
  assert.deepEqual(listar('src/equipe/dados/area-admin'), ['src/equipe/dados/area-admin/admin/auditoria.json', 'src/equipe/dados/area-admin/admin/clientes.json', 'src/equipe/dados/area-admin/admin/equipe.json', 'src/equipe/dados/area-admin/admin/painel.json', 'src/equipe/dados/area-admin/admin/seguranca.json']);
});

test('tela 6: área Suporte tem um clientes.json por visão', () => {
  assert.deepEqual(listar('src/equipe/dados/area-suporte', /clientes\.json$/), VISOES.map((v) => `src/equipe/dados/area-suporte/${v}/clientes.json`).sort());
});

test('tela 6: nenhum JSON de clientes tem chave proibida; as chaves ausentes por visão valem nas três da área Suporte', () => {
  for (const { nome, d } of TODOS) {
    for (const c of caminhosDeChaves(d)) assert.ok(!CHAVES_PROIBIDAS.test(c.split('.').pop()!.replace(/\[\]/g, '')), `${nome}: ${c}`);
  }
  for (const v of VISOES) {
    for (const re of AUSENTES_POR_VISAO[v]) assert.deepEqual(caminhosDeChaves(suporteJson(v)).filter((c) => re.test(c)), [], `${v}: ${re}`);
  }
});

test('tela 6: o JSON do Suporte não tem perguntas, dias de uso, assinatura, faturas, forma de pagamento nem documento inteiro (nem texto)', () => {
  const bruto = ler('src/equipe/dados/area-suporte/suporte/clientes.json');
  for (const re of [/pergunta/i, /dias ?de ?uso/i, /assinatura/i, /fatura/i, /reembols/i, /forma de pagamento/i, /documentoInteiro/, /pagamento/i]) assert.doesNotMatch(bruto, re, String(re));
  for (const c of suporteJson('suporte').clientes) {
    assert.equal(c.assinatura, undefined);
    assert.equal(c.plugin.uso, undefined);
    assert.equal(c.conta.documento.documentoInteiro, undefined);
  }
});

test('tela 6: Financeiro e Admin (área Suporte) trazem assinatura e faturas, mas não perguntas, dias de uso nem documento inteiro', () => {
  for (const v of ['financeiro', 'admin']) {
    const bruto = ler(`src/equipe/dados/area-suporte/${v}/clientes.json`);
    assert.doesNotMatch(bruto, /pergunta|diasDeUso|documentoInteiro/i, v);
    for (const c of suporteJson(v).clientes) {
      assert.ok(c.assinatura?.faturas?.length >= 1, `${v}: ${c.id} sem faturas`);
      assert.equal(c.plugin.uso, undefined);
    }
  }
});

test('tela 6: só a área Admin traz perguntas, dias de uso e o documento inteiro, e ele é INVÁLIDO', () => {
  for (const c of adminJson().clientes) {
    assert.ok(c.plugin.uso.perguntas && c.plugin.uso.diasDeUso);
    const inteiro: string = c.conta.documento.documentoInteiro;
    const so = inteiro.replace(/\D/g, '');
    assert.ok(so.length === 11 || so.length === 14, inteiro);
    assert.equal(so.length === 11 ? cpfDigitosValidos(so) : cnpjDigitosValidos(so), false, `${inteiro} tem dígitos válidos`);
    assert.match(c.conta.documento.mascarado, /\*/);
  }
  assert.ok(Object.hasOwn(adminJson().clientes[0].conta.documento, 'documentoInteiro'));
});

test('tela 6: nenhum documento inteiro fora do JSON da área Admin; e-mails e ids de exemplo; sem QR nem linha digitável', () => {
  for (const { nome, d } of TODOS) {
    const bruto = JSON.stringify(d);
    assert.doesNotMatch(bruto, /qr ?code|linha digit|copia e cola|brcode|00020126/i, `${nome}: QR ou linha digitável`);
    for (const c of d.clientes) {
      assert.match(c.email, /@exemplo\.com\.br$/);
      assert.match(c.id, /^cli_[a-z0-9]{6,12}$/);
    }
    if (nome !== 'area-admin/admin') for (const t of textosDe(d)) assert.doesNotMatch(t, /\d{3}\.\d{3}\.\d{3}-\d{2}|\d{2}\.\d{3}\.\d{3}\/\d{4}-\d{2}/, `${nome}: documento inteiro`);
  }
});

test('tela 6: ações por papel (sem trocar plano nem entrar como o cliente; Suporte só reenviar e encerrar sessões)', () => {
  const ids = (d: { clientes: { acoes: { id: string }[] }[] }, i = 0) => d.clientes[i].acoes.map((a) => a.id);
  assert.deepEqual(ids(suporteJson('suporte')), ['reenviar', 'sessoes']);
  assert.deepEqual(ids(suporteJson('financeiro')), ['reenviar', 'sessoes', 'forma']);
  assert.deepEqual(ids(suporteJson('admin')), ['reenviar', 'sessoes', 'forma']);
  assert.deepEqual(ids(adminJson(), 0), ['reenviar', 'sessoes', 'forma', 'documento', 'suspender', 'apagar']);
  assert.ok(ids(adminJson(), 1).includes('reativar') && !ids(adminJson(), 1).includes('suspender'), 'conta suspensa oferece reativar');
  for (const { nome, d } of TODOS) {
    const tudo = textosDe(d).join('\n');
    assert.doesNotMatch(tudo, /trocar (de )?plano|mudar (de )?plano|entrar como/i, nome);
  }
});

test('tela 6: suspender não cancela a cobrança e encerrar sessões avisa o cliente (padrões do plano)', () => {
  const a = adminJson().clientes[0].acoes;
  assert.match(a.find((x: { id: string }) => x.id === 'suspender').ajuda, /cobrança continua/);
  assert.match(a.find((x: { id: string }) => x.id === 'suspender').resultado, /cobrança continua/);
  for (const { d } of TODOS) assert.match(d.clientes[0].acoes.find((x: { id: string }) => x.id === 'sessoes').ajuda, /recebe um e-mail avisando/);
});

test('tela 6: cada cliente tem os 3 casos de exemplo (ativa, suspensa, e-mail por verificar) e texto hostil só como dado', () => {
  for (const { d } of TODOS) {
    assert.deepEqual(d.clientes.map((c: { situacao: { rotulo: string } }) => c.situacao.rotulo), ['Ativa', 'Suspensa', 'E-mail por verificar']);
    for (const c of d.clientes) assert.ok(c.situacao.forma && c.situacao.rotulo, 'situação com forma e texto');
  }
  const tudo = textosDe(suporteJson('suporte')).join('\n');
  assert.ok(tudo.includes('<script>alert(1)</script>') && tudo.includes('<b>x</b>'));
});

// ---- Funções puras -----------------------------------------------------------------------------------------------------

test('busca: normaliza, tipa e só acha por e-mail completo ou id', () => {
  const lista = suporteJson('suporte').clientes;
  assert.equal(normalizarBusca('  Helena.Barros@Exemplo.com.br '), 'helena.barros@exemplo.com.br');
  for (const x of [null, undefined, 3, {}, ['a']]) assert.equal(normalizarBusca(x), '');
  assert.equal(normalizarBusca('a'.repeat(BUSCA_MAX + 1)), '');
  assert.equal(tipoDeBusca('cli_4d81a2'), 'id');
  assert.equal(tipoDeBusca('a@b.co'), 'email');
  for (const x of ['', 'helena', 'helena@', '@exemplo.com.br', 'cli_', 'cli_ABC', 'a b@c.d', '<b>@x.y', 'x@y']) assert.equal(tipoDeBusca(x), 'invalida', x);
  assert.equal(localizarCliente('helena.barros@exemplo.com.br', lista)?.id, 'cli_4d81a2');
  assert.equal(localizarCliente(' HELENA.BARROS@EXEMPLO.COM.BR', lista)?.id, 'cli_4d81a2');
  assert.equal(localizarCliente('CLI_4D81A2', lista)?.id, 'cli_4d81a2');
  for (const x of ['helena', 'helena.barros', 'barros@exemplo.com.br', 'nobody@exemplo.com.br', 'cli_000000', '%', '*', '', null, 42]) assert.equal(localizarCliente(x, lista), null, String(x));
});

test('apagar: só o id inteiro e igual confirma', () => {
  assert.equal(confirmaId('cli_4d81a2', 'cli_4d81a2'), true);
  assert.equal(confirmaId('  cli_4d81a2 ', 'cli_4d81a2'), true);
  for (const x of ['cli_4d81a', 'CLI_4D81A2', '', null, undefined, 5]) assert.equal(confirmaId(x, 'cli_4d81a2'), false, String(x));
  assert.equal(confirmaId('', ''), false);
});

test('documento: 60 segundos, aviso com o tempo', () => {
  assert.equal(DOCUMENTO_SEGUNDOS, 60);
  assert.match(avisoDocumento(), /60 segundos/);
});

// ---- Varreduras estáticas -------------------------------------------------------------------------------------------------

test('tela 6: arquivos novos existem', () => {
  for (const f of [...PAGINAS, ...COMPONENTES, ...SCRIPTS]) assert.equal(listar(f).length, 1, f);
});

test('tela 6: nenhum arquivo escreve HTML, usa rede, eval, armazenamento nem script inline', () => {
  for (const f of [...PAGINAS, ...COMPONENTES, ...SCRIPTS]) {
    const t = semComentarios(ler(f));
    assert.doesNotMatch(t, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|set:html|is:inline/, `${f}: API de HTML`);
    assert.doesNotMatch(t, /fetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon/, `${f}: rede`);
    assert.doesNotMatch(t, /\beval\(|new Function|localStorage|sessionStorage/, `${f}: eval ou armazenamento`);
    assert.doesNotMatch(t, /\sstyle=|href="javascript:/, `${f}: estilo inline ou javascript:`);
  }
  for (const f of [...PAGINAS, ...COMPONENTES.filter((c) => !c.includes('ClientesTela'))]) assert.doesNotMatch(semComentarios(ler(f)), /<script/i, `${f}: script próprio`);
});

test('tela 6: o único timer é o que esconde o documento (60 s), em cliente-acoes.ts; os demais arquivos não têm timer', () => {
  for (const f of [...PAGINAS, ...COMPONENTES, 'src/scripts/equipe/clientes.ts']) assert.doesNotMatch(semComentarios(ler(f)), /setInterval|setTimeout|requestAnimationFrame/, f);
  const t = semComentarios(ler('src/scripts/equipe/cliente-acoes.ts'));
  assert.doesNotMatch(t, /setInterval|requestAnimationFrame/);
  assert.equal((t.match(/setTimeout\(/g) ?? []).length, 1);
  assert.match(t, /setTimeout\(ocultarDocumento, DOCUMENTO_SEGUNDOS \* 1000\)/);
});

test('tela 6: o texto só entra por textContent e .value; o documento nunca vai para URL ou armazenamento', () => {
  const t = semComentarios(ler('src/scripts/equipe/cliente-acoes.ts'));
  assert.match(t, /\.textContent =/);
  assert.doesNotMatch(t, /location|history\.|URLSearchParams|document\.cookie|pushState/);
});

test('tela 6: o JSON da visão é o único carregado (glob lazy, visão da moldura), o da área Admin só para a visão admin, e links de dado passam por hrefSeguro', () => {
  const tela = ler('src/components/equipe/ClientesTela.astro');
  assert.match(tela, /import\.meta\.glob\('\.\.\/\.\.\/equipe\/dados\/area-suporte\/\*\/clientes\.json'/);
  assert.match(tela, /area-suporte\/\$\{visao\}\/clientes\.json/);
  assert.match(tela, /visao === 'admin' \? arquivosAdmin\[/);
  assert.match(tela, /Astro\.locals as Record<string, unknown>\)\.visaoEquipe/);
  for (const f of PAGINAS) {
    const p = semComentarios(ler(f));
    assert.doesNotMatch(p, /import\.meta\.glob|equipe-api|\.json/, `${f}: a página não carrega dados nem fala com a API`);
    assert.match(p, /<ClientesTela area="(suporte|admin)"/);
  }
  for (const f of [...PAGINAS, ...COMPONENTES]) assert.doesNotMatch(semComentarios(ler(f)), /equipe-exemplo|online/i, f);
  assert.match(tela, /hrefSeguro\(/);
  assert.match(ler('src/components/equipe/CartaoCliente.astro'), /hrefSeguro\(/);
});

test('tela 6: a busca é role="search" e não repete o texto digitado; a mensagem sem resultado não diz se existe', () => {
  const t = ler('src/components/equipe/ClientesTela.astro');
  assert.match(t, /<form class="eq-cl-busca" role="search"/);
  assert.doesNotMatch(semComentarios(t), /value=\{q\}|\{q\}/);
  for (const { d } of TODOS) {
    assert.equal(d.textos.busca.nada.titulo, 'Nada encontrado para esse e-mail');
    assert.doesNotMatch(JSON.stringify(d.textos.busca.nada), /não existe|não há conta|conta (não )?existe/i);
  }
});

test('tela 6: o diálogo de documento pede motivo e depois reautenticação; o evento de autorização vem de dialogo.ts', () => {
  const t = ler('src/components/equipe/ClientesTela.astro');
  // P6-SEC-C6: o documento pede reautenticação mesmo que o JSON perca `reauth: true`.
  assert.match(t, /seguinte=\{a\.reauth \|\| a\.id === 'documento' \? 'cl-reauth' : undefined\}/);
  assert.match(t, /<DialogoReauth id="cl-reauth"/);
  assert.match(ler('src/scripts/equipe/dialogo.ts'), /new CustomEvent\('eq-autorizado'/);
  assert.match(ler('src/scripts/equipe/cliente-acoes.ts'), /'cl-dlg-documento'/);
});
