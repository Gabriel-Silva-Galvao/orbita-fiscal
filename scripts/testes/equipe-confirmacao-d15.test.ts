// D-15 nas telas da equipe (PLAN-014, C7, ARES-QA-112). Rodar: npm run test:site
// A senha e o código do app vão no CORPO da própria ação (`confirmacao`), uma vez, sem a janela de 5 minutos. `fetch` injetado: nenhuma rede.
// Os módulos entram por `import * as` para que cada teste falhe sozinho (e não o arquivo inteiro) enquanto a função ainda não existe.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as api from '../../src/scripts/equipe-api.ts';
import * as reauth from '../../src/scripts/equipe/reauth-real.ts';
import * as rb from '../../src/scripts/equipe/reembolsos-real.ts';
import { ler, semComentarios } from './equipe-util.ts';

const BASE = 'http://127.0.0.1:8001';
const ID = '3f2b8c1e-5a7d-4e90-9b3c-1d2e3f4a5b6c';
const CHAVE = '3f2b8c1e-5a7d-4e90-9b3c-1d2e3f4a5b6c';
const CONF = { senha: 'senha-secreta-do-teste', codigo: '123456' };
const ONLINE = () => false;

interface Chamada {
  url: string;
  init: RequestInit;
}
function falso(respostas: Array<Response | Error>): { buscar: typeof fetch; chamadas: Chamada[] } {
  const chamadas: Chamada[] = [];
  const buscar = (async (url: string | URL | Request, init?: RequestInit) => {
    chamadas.push({ url: String(url), init: init ?? {} });
    const r = respostas[Math.min(chamadas.length - 1, respostas.length - 1)];
    if (r instanceof Error) throw r;
    return r.clone();
  }) as typeof fetch;
  return { buscar, chamadas };
}
const json = (corpo: unknown, status = 200) => new Response(JSON.stringify(corpo), { status, headers: { 'content-type': 'application/json' } });
const erroApi = (status: number, codigo: string, mensagem = `m ${codigo}`) => ({ ok: false as const, erro: { status, codigo, mensagem, muitasTentativas: status === 429 } });
const corpoDe = (c: Chamada) => JSON.parse(String(c.init.body));

// ---- equipe-api: a confirmação vai no corpo da ação ---------------------------------------------------------------------------------

test('D-15: documentoCliente e encerrarSessoes mandam `confirmacao` {senha, codigo} no MESMO corpo da ação; nada na URL nem nos cabeçalhos', async () => {
  const d = falso([json({ tipo: 'CPF', documento: '123.456.789-00', validoAte: '2026-12-06T12:01:00Z' })]);
  const rd = await api.documentoCliente(BASE, ID, 'Pedido do cliente', CONF as never, d.buscar, ONLINE);
  assert.ok(rd.ok);
  assert.deepEqual(corpoDe(d.chamadas[0]), { motivo: 'Pedido do cliente', confirmacao: { senha: CONF.senha, codigo: CONF.codigo } });
  const e = falso([json({ encerradas: 1 })]);
  const re = await api.encerrarSessoes(BASE, ID, 'Conta em risco', CONF as never, e.buscar, ONLINE);
  assert.ok(re.ok);
  assert.deepEqual(corpoDe(e.chamadas[0]), { motivo: 'Conta em risco', confirmacao: { senha: CONF.senha, codigo: CONF.codigo } });
  for (const c of [...d.chamadas, ...e.chamadas]) {
    assert.ok(!c.url.includes(CONF.senha) && !c.url.includes(CONF.codigo), 'senha ou código na URL');
    assert.ok(!JSON.stringify(c.init.headers).includes(CONF.senha), 'senha em cabeçalho');
    assert.equal(c.init.credentials, 'include');
    assert.equal(c.init.redirect, 'error');
  }
});

test('D-15: confirmação ausente ou fora do formato (senha vazia ou com mais de 128, código que não tem 6 dígitos) nem sai pela rede', async () => {
  const g = falso([json({})]);
  const ruins = [undefined, null, {}, { senha: '', codigo: '123456' }, { senha: 'x'.repeat(129), codigo: '123456' }, { senha: 'x', codigo: '12345' }, { senha: 'x', codigo: '12345a' }, { senha: 'x', codigo: 123456 }, { senha: 7, codigo: '123456' }];
  for (const ruim of ruins) {
    const a = await api.documentoCliente(BASE, ID, 'motivo', ruim as never, g.buscar, ONLINE);
    const b = await api.encerrarSessoes(BASE, ID, 'motivo', ruim as never, g.buscar, ONLINE);
    for (const r of [a, b]) assert.ok(!r.ok && r.erro.codigo === 'dados_invalidos', JSON.stringify(ruim));
    // Na decisão, `confirmacao` ausente (undefined) sai como antes e a API responde 403 `reautenticar`; presente e ruim, nem sai.
    if (ruim === undefined) continue;
    const c = await api.decidirReembolso(BASE, 7, { acao: 'aprovar', motivo: 'Dentro do prazo', confirmacao: ruim as never }, CHAVE, g.buscar, ONLINE);
    assert.ok(!c.ok && c.erro.codigo === 'dados_invalidos', JSON.stringify(ruim));
  }
  assert.equal(g.chamadas.length, 0, 'saiu pedido com confirmação inválida');
});

test('D-15: a decisão leva `confirmacao` no corpo e a Idempotency-Key fica de fora dela (mesma chave, código novo)', async () => {
  const f = falso([json({ codigo: 'nao_confirmado' }, 202), json({ pedido: { id: 7, situacao: 'aprovado' } })]);
  const base = { acao: 'aprovar' as const, motivo: 'Dentro do prazo' };
  await api.decidirReembolso(BASE, 7, { ...base, confirmacao: CONF }, CHAVE, f.buscar, ONLINE);
  await api.decidirReembolso(BASE, 7, { ...base, confirmacao: { senha: CONF.senha, codigo: '654321' } }, CHAVE, f.buscar, ONLINE);
  assert.deepEqual(corpoDe(f.chamadas[0]), { ...base, confirmacao: CONF });
  assert.equal(corpoDe(f.chamadas[1]).confirmacao.codigo, '654321');
  const chaves = f.chamadas.map((c) => (c.init.headers as Record<string, string>)['idempotency-key']);
  assert.deepEqual(chaves, [CHAVE, CHAVE]);
  const { confirmacao: _a, ...semA } = corpoDe(f.chamadas[0]);
  const { confirmacao: _b, ...semB } = corpoDe(f.chamadas[1]);
  assert.deepEqual(semA, semB, 'o corpo da ação mudou entre os reenvios; só a confirmação pode mudar');
  for (const c of f.chamadas) assert.ok(!c.url.includes(CONF.senha), 'senha na URL');
});

test('D-15: a recusa leva motivoRecusa e confirmacao juntos; chave extra dentro da confirmação não sai', async () => {
  const f = falso([json({ pedido: { id: 7, situacao: 'recusado' } })]);
  await api.decidirReembolso(BASE, 7, { acao: 'recusar', motivo: 'Pagamento não achado', motivoRecusa: 'pagamento_nao_identificado', confirmacao: { ...CONF, extra: 'x' } as never }, CHAVE, f.buscar, ONLINE);
  assert.deepEqual(corpoDe(f.chamadas[0]), { acao: 'recusar', motivo: 'Pagamento não achado', motivoRecusa: 'pagamento_nao_identificado', confirmacao: CONF });
});

// ---- equipe-api / reembolsos-real: os erros novos da confirmação ---------------------------------------------------------------------

test('classificarDecisao: confirmacao_recusada (403), codigo_repetido (409) e 429 deixam a pessoa tentar de novo; nada é final nem lê a lista', () => {
  const recusada = rb.classificarDecisao(erroApi(403, 'confirmacao_recusada', 'Senha ou código incorretos.'));
  assert.equal(recusada.tipo, 'confirmacao_recusada');
  assert.equal(recusada.mensagem, 'Senha ou código incorretos.');
  const repetido = rb.classificarDecisao(erroApi(409, 'codigo_repetido', 'Este código já foi usado. Espere o próximo código do app.'));
  assert.equal(repetido.tipo, 'codigo_repetido');
  assert.equal(repetido.mensagem, 'Este código já foi usado. Espere o próximo código do app.');
  for (const c of [recusada, repetido]) {
    assert.equal(c.final, false, c.tipo);
    assert.equal(c.atualizar, false, c.tipo);
    assert.equal(c.conferir, false, c.tipo);
  }
  assert.equal(rb.classificarDecisao(erroApi(403, 'papel')).tipo, 'sem_permissao', 'outro 403 continua final');
  assert.equal(rb.classificarDecisao(erroApi(409, 'em_andamento')).tipo, 'em_andamento');
});

test('repetirNaConfirmacao (Reembolsos): só os erros da própria confirmação mantêm o diálogo aberto', () => {
  const repete = (e: ReturnType<typeof erroApi>) => (rb as Record<string, unknown> as { repetirNaConfirmacao: (c: unknown) => boolean }).repetirNaConfirmacao(rb.classificarDecisao(e));
  for (const e of [erroApi(403, 'confirmacao_recusada'), erroApi(409, 'codigo_repetido'), erroApi(429, 'x'), erroApi(403, 'reautenticar')]) assert.equal(repete(e), true, `${e.erro.status} ${e.erro.codigo}`);
  for (const e of [erroApi(409, 'ja_decidido'), erroApi(502, 'asaas_recusou'), erroApi(422, 'motivo_indisponivel'), erroApi(401, 'sessao'), erroApi(500, 'erro'), erroApi(0, 'nao_confirmado'), erroApi(0, 'nao_enviado'), erroApi(403, 'papel')]) {
    assert.equal(repete(e), false, `${e.erro.status} ${e.erro.codigo}`);
  }
});

test('caminhoDoErro (Clientes): 401 vai para o login; erro da confirmação e 429 repetem no mesmo diálogo; o resto fecha e mostra no motivo', () => {
  const c = (reauth as Record<string, unknown> as { caminhoDoErro: (e: unknown) => string }).caminhoDoErro;
  const e = (status: number, codigo: string) => ({ status, codigo, mensagem: 'm', muitasTentativas: status === 429 });
  assert.equal(c(e(401, 'sem_sessao')), 'sessao');
  for (const x of [e(403, 'confirmacao_recusada'), e(409, 'codigo_repetido'), e(429, 'muitas_tentativas'), e(403, 'reautenticar')]) assert.equal(c(x), 'repetir', `${x.status} ${x.codigo}`);
  for (const x of [e(403, 'papel'), e(404, 'cliente_inexistente'), e(409, 'outro'), e(422, 'motivo_curto'), e(500, 'erro'), e(0, 'nao_confirmado'), e(0, 'nao_enviado')]) assert.equal(c(x), 'fechar', `${x.status} ${x.codigo}`);
});

test('executarDecisao com confirmação: um único POST leva a confirmação; 403 reautenticar sem pedir de novo não entra em laço', async () => {
  const OK = json({ pedido: { id: 7, situacao: 'aprovado' } });
  const f = falso([OK]);
  const d = rb.novaDecisao('7', 'aprovar');
  const c = await rb.executarDecisao(BASE, d, { acao: 'aprovar', motivo: 'Dentro do prazo', confirmacao: CONF }, { buscar: f.buscar, semRede: ONLINE });
  assert.equal(c.tipo, 'ok');
  assert.equal(f.chamadas.length, 1);
  assert.deepEqual(corpoDe(f.chamadas[0]).confirmacao, CONF);
  const g = falso([json({ detail: { codigo: 'reautenticar', mensagem: 'Confirme sua senha e o código do app para continuar.' } }, 403)]);
  const e = await rb.executarDecisao(BASE, rb.novaDecisao('7', 'aprovar'), { acao: 'aprovar', motivo: 'Dentro do prazo', confirmacao: CONF }, { buscar: g.buscar, semRede: ONLINE });
  assert.equal(e.tipo, 'reauth');
  assert.equal(g.chamadas.length, 1, 'reenviou sozinho');
});

test('executarDecisao: código repetido (409) e confirmação recusada (403) não são "Não confirmado" e a mesma chave serve no próximo envio', async () => {
  const f = falso([
    json({ detail: { codigo: 'codigo_repetido', mensagem: 'Este código já foi usado. Espere o próximo código do app.' } }, 409),
    json({ detail: { codigo: 'confirmacao_recusada', mensagem: 'Senha ou código incorretos.' } }, 403),
    json({ pedido: { id: 7, situacao: 'aprovado' } }),
  ]);
  const d = rb.novaDecisao('7', 'aprovar');
  const corpo = (codigo: string) => ({ acao: 'aprovar' as const, motivo: 'Dentro do prazo', confirmacao: { senha: CONF.senha, codigo } });
  const a = await rb.executarDecisao(BASE, d, corpo('111111'), { buscar: f.buscar, semRede: ONLINE });
  assert.equal(a.tipo, 'codigo_repetido');
  assert.equal(d.talvezEnviada, false, 'uma recusa da confirmação não é uma decisão talvez enviada');
  const b = await rb.executarDecisao(BASE, d, corpo('222222'), { buscar: f.buscar, semRede: ONLINE });
  assert.equal(b.tipo, 'confirmacao_recusada');
  const c = await rb.executarDecisao(BASE, d, corpo('333333'), { buscar: f.buscar, semRede: ONLINE });
  assert.equal(c.tipo, 'ok');
  assert.deepEqual(f.chamadas.map((x) => (x.init.headers as Record<string, string>)['idempotency-key']), [d.chave, d.chave, d.chave]);
});

// ---- reauth-real.ts: o diálogo por ação -----------------------------------------------------------------------------------------------

const REAUTH = () => semComentarios(ler('src/scripts/equipe/reauth-real.ts'));

test('reauth-real.ts: "Confirme que é você" por ação, sem "Vale 5 min" nem janela, e nunca usa /sessao/reautenticar', () => {
  const bruto = ler('src/scripts/equipe/reauth-real.ts');
  const r = REAUTH();
  assert.doesNotMatch(bruto, /Vale 5|5 min|MSG_REAUTH_VALIDADE|reauth_ate/i, 'sobrou a janela de 5 minutos');
  // O código de erro 'reautenticar' da API (403) pode aparecer entre aspas; o que não pode é chamar ou importar a função.
  assert.doesNotMatch(r.replaceAll("'reautenticar'", ''), /\breautenticar\b/, 'o diálogo ainda chama a reautenticação separada');
  assert.doesNotMatch(r, /sessao\/reautenticar/);
  assert.match(r, /export function pedirReauth\(/);
  assert.match(r, /aoConfirmar/, 'o diálogo precisa receber a ação que será enviada com a confirmação');
});

test('reauth-real.ts: senha e código são zerados logo depois do envio montado, em todo caminho (erro, fechar, Esc) e nunca guardados', () => {
  const r = REAUTH();
  // O envio monta o corpo de forma síncrona dentro de aoConfirmar; o `finally` zera os campos antes de esperar a resposta.
  assert.match(r, /try \{\s*pendente = aoConfirmar\(\{[^}]*\}\);\s*\} finally \{\s*zerar\(\);\s*\}/, 'zerar() precisa ficar num finally logo depois de chamar aoConfirmar');
  const submit = r.slice(r.indexOf("form.addEventListener('submit'"), r.indexOf("dialogo.addEventListener('cancel'"));
  assert.ok(submit.length > 100, 'ouvinte de submit não encontrado');
  assert.ok(submit.indexOf('zerar()') < submit.indexOf('await pendente'), 'os campos precisam ser zerados ANTES de esperar a resposta');
  const fechou = r.slice(r.indexOf("'close'"));
  assert.match(fechou, /zerar\(\)/, 'fechar zera');
  assert.match(r, /\.value = ''/);
  assert.doesNotMatch(r, /localStorage|sessionStorage|console\.|document\.cookie|location\.|history\./);
  assert.doesNotMatch(r, /\b(let|var)\s+(senha|codigo|confirmacao)\b/, 'senha e código não ficam em variável que sobrevive ao envio');
});

test('reauth-real.ts: durante o envio o diálogo não fecha (Esc, ×, Cancelar, fundo) e o botão fica desligado', () => {
  const r = REAUTH();
  assert.match(r, /dialogo\.setAttribute\('aria-busy', 'true'\)/);
  assert.match(r, /dialogo\.removeAttribute\('aria-busy'\)/);
  assert.match(r, /dialogo\.addEventListener\('cancel', \(ev\) => \{\s*if \(enviando\) ev\.preventDefault\(\);/);
  assert.match(r, /querySelectorAll<HTMLButtonElement>\('\[data-eq-fechar\]'\)\.forEach\(\(b\) => \(b\.disabled = sim\)\)/);
  assert.match(r, /enviar\.disabled = sim/);
});

test('reauth-real.ts: acessibilidade (rótulos, autocomplete, inputmode numérico, foco entra e volta) e DOM só por textContent', () => {
  const r = REAUTH();
  assert.match(r, /current-password/);
  assert.match(r, /one-time-code/);
  assert.match(r, /inputmode: 'numeric'/);
  assert.match(r, /label\.htmlFor = id/);
  assert.match(r, /s\.entrada\.focus\(\)/, 'o foco entra no campo de senha');
  assert.match(r, /abrirDialogo\(dialogo, origem\)/, 'o foco volta a quem abriu (dialogo.ts)');
  assert.doesNotMatch(r, /innerHTML|outerHTML|insertAdjacentHTML/);
  assert.match(r, /\.textContent = /);
});

// ---- as telas mandam a confirmação na própria ação e nunca chamam a reautenticação separada -----------------------------------------------

test('Clientes e Reembolsos: nenhuma tela importa nem chama `reautenticar` (a janela de 5 minutos não existe mais)', () => {
  const c = semComentarios(ler('src/scripts/equipe/clientes-real.ts'));
  assert.doesNotMatch(c, /\breautenticar\b/, 'clientes-real.ts');
  const r = semComentarios(ler('src/scripts/equipe/reembolsos-real.ts'));
  // `executarDecisao` ainda aceita o gancho antigo `deps.reautenticar` (as asserções do C7 do PLAN-012 o exercitam), mas a tela não o passa nem importa a rota.
  const importacao = r.slice(r.indexOf('import {'), r.indexOf("from '../equipe-api.ts'"));
  assert.doesNotMatch(importacao, /\breautenticar\b/, 'reembolsos-real.ts importa reautenticar');
  assert.doesNotMatch(r.slice(r.indexOf('export function iniciarReembolsosReal')), /\breautenticar\b/, 'a tela de Reembolsos passa o gancho de reautenticação');
  for (const [f, t] of [['clientes-real.ts', c], ['reembolsos-real.ts', r]]) assert.doesNotMatch(t, /Vale 5|5 min/, f);
});

test('Clientes: encerrar sessões e mostrar documento enviam a confirmação dentro da própria ação (uma chamada, dentro do diálogo de confirmação)', () => {
  const c = semComentarios(ler('src/scripts/equipe/clientes-real.ts'));
  const doc = c.slice(c.indexOf('async function mostrarDocumento'), c.indexOf('function abrirMotivo('));
  assert.match(doc, /documentoCliente\(base!, [^)]*confirmacao\)/, 'documentoCliente precisa receber a confirmação');
  assert.ok(doc.indexOf('pedirReauth(') >= 0 && doc.indexOf('pedirReauth(') < doc.indexOf('documentoCliente('), 'a ação sai de dentro do diálogo de confirmação');
  const enc = c.slice(c.indexOf('async function encerrar('), c.indexOf('async function mostrarDocumento'));
  assert.match(enc, /pedirReauth\(/, 'encerrar sessões agora pede senha e código');
  assert.match(enc, /encerrarSessoes\(base!, [^)]*confirmacao\)/);
  assert.equal((c.match(/\bdocumentoCliente\(/g) ?? []).length, 1);
  assert.equal((c.match(/\bencerrarSessoes\(/g) ?? []).length, 1);
});

test('Clientes: a ação "Encerrar sessões" pede confirmação mesmo que a ficha antiga diga reauth: false', () => {
  const c = semComentarios(ler('src/scripts/equipe/clientes-real.ts'));
  assert.match(c, /reauthDe\('encerrar_sessoes_cliente', true\)/, 'o padrão de encerrar sessões agora é pedir confirmação');
});

test('Reembolsos: a decisão sai dentro do diálogo de confirmação, com a confirmação no corpo, e "Conferir de novo" também confirma de novo', () => {
  const s = semComentarios(ler('src/scripts/equipe/reembolsos-real.ts'));
  const enviar = s.slice(s.indexOf('async function enviar('), s.indexOf('async function recarregarTudo('));
  assert.match(enviar, /pedirReauth\(/);
  assert.match(enviar, /executarDecisao\(base!, d, \{ \.\.\.corpo, confirmacao \}/);
  assert.doesNotMatch(enviar, /reautenticar/);
  const conferir = s.slice(s.indexOf('data-rbr="d-conferir"]\').addEventListener'));
  assert.match(conferir, /void enviar\(corpoDaDecisao/);
  // O corpo guardado para "Conferir de novo" nunca leva a senha nem o código.
  assert.doesNotMatch(s, /corpoDaDecisao = \{[^}]*confirmacao/);
  assert.doesNotMatch(s, /corpoDaDecisao\.confirmacao/);
});

// ---- QA-112 (Q-09): mensagem atrasada no diálogo de motivo de Clientes -----------------------------------------------------------------

test('QA-112: a mensagem da resposta só entra no diálogo de motivo se ele continua aberto na MESMA ação, e abrir um diálogo novo limpa a mensagem', () => {
  const c = semComentarios(ler('src/scripts/equipe/clientes-real.ts'));
  const envio = c.slice(c.indexOf("formMotivo.addEventListener('submit'"), c.indexOf("dlgMotivo.addEventListener('cancel'"));
  assert.match(envio, /if \(r\.mensagem && dlgMotivo\.open && confirmarMotivo === acao\) msgM\.textContent = r\.mensagem;/, 'a mensagem é escrita sem conferir se o diálogo ainda é o da ação');
  assert.doesNotMatch(envio, /if \(r\.mensagem\) msgM\.textContent/, 'sobrou a escrita sem guarda');
  assert.match(envio, /if \(fechar && dlgMotivo\.open && confirmarMotivo === acao\) dlgMotivo\.close\(\);/, 'fechar também só vale para a mesma ação');
  const abrir = c.slice(c.indexOf('function abrirMotivo('), c.indexOf('function definirOcupadoMotivo('));
  assert.match(abrir, /querySelector<HTMLElement>\('\[data-eq-msg\]'\)[\s\S]*?textContent = ''/, 'abrirMotivo precisa limpar a mensagem antiga');
});
