// Modelo de tela puro da tela 6 em modo real (PLAN-012, C4): resposta da API -> visão. Rodar: npm run test:site
// Sem DOM, sem rede, sem relógio escondido: `agora` entra por parâmetro.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  areaConfere,
  formatarCentavos,
  formatarData,
  formatarInstante,
  hrefDoCliente,
  idDaUrl,
  montarFicha,
  normalizarMotivo,
  segundosDoDocumento,
  termoDeBusca,
  validarMotivo,
} from '../../src/scripts/equipe/clientes-real.ts';
import { ACAO_DO_MENU, menuVisivel } from '../../src/scripts/equipe/menu-real.ts';
import { confirmaId } from '../../src/scripts/equipe/clientes.ts';

const ID = '3f2b8c1e-5a7d-4e90-9b3c-1d2e3f4a5b6c';
const A = (id: string, reauth = false, motivo = false) => ({ id, reauth, motivo });

const suporte = () => ({
  conta: { id: ID, nome: 'Ana Souza', email: 'ana@exemplo.com.br', criadoEm: '2026-03-12T15:00:00Z', ultimoAcesso: '2026-12-05T12:14:00Z', situacao: 'ativa', suspensaEm: null, documento: { tipo: 'CPF', mascarado: '***.456.***-**' } },
  plano: { id: 'ouro', nome: 'Ouro' },
  plugin: { ativo: true, baixou: true, conectou: true, ultimaConexao: '2026-12-04T10:00:00Z', ias: ['Claude', 'ChatGPT'] },
  aparelhos: [{ nome: 'Chrome no Windows', ultimoUso: '2026-12-05T12:00:00Z' }],
  historico: [{ quando: '2026-12-01T13:00:00Z', texto: 'Trocou de plano.', categoria: 'mudanca' }],
  acoes: [A('encerrar_sessoes_cliente', false, true)],
});
const financeiro = () => ({
  ...suporte(),
  assinatura: { plano: { id: 'ouro', nome: 'Ouro' }, valorCentavos: 11990, periodicidade: 'mensal', forma: 'cartao', finalCartao: '4242', statusAcesso: 'ativo', temAcesso: true, criadaEm: '2026-03-12', primeiraPagaEm: '2026-03-12', proximaCobranca: '2027-01-12', canceladaEm: null, acessoAte: null, reembolsoEm: null },
  notaFiscal: { nome: 'Ana Souza', documento: { tipo: 'CPF', mascarado: '***.456.***-**' } },
  faturas: [{ vencimento: '2026-12-12', pagoEm: null, valorCentavos: 11990, forma: 'cartao', situacao: 'estornada' }],
  faturasErro: null,
});
const admin = () => ({
  ...financeiro(),
  pluginUso: { perguntas: 184, diasEntrePrimeiraEUltima: 17.25 },
  acoes: [A('encerrar_sessoes_cliente', false, true), A('ver_documento_inteiro', true, true), A('suspender_reativar_apagar', true, true)],
});

const ids = (v: { abas: { id: string }[] }) => v.abas.map((a) => a.id);
const rotulosAcoes = (v: ReturnType<typeof montarFicha>) => v.acoes.map((a) => `${a.id}:${a.estado}`);

test('Suporte: sem blocos de assinatura, faturas, nota fiscal nem uso do plugin; abas só as que chegaram', () => {
  const v = montarFicha(suporte());
  assert.deepEqual(ids(v), ['conta', 'plugin', 'aparelhos', 'chamados', 'historico']);
  assert.equal(v.assinatura, undefined);
  assert.equal(v.plugin?.camposUso, undefined);
  assert.equal(v.plano, 'Plano Ouro');
  assert.deepEqual(rotulosAcoes(v), ['reenviar:desligada', 'sessoes:ativa']);
});

test('Financeiro: assinatura e faturas aparecem; "trocar forma" desligada; nada de documento nem de uso', () => {
  const v = montarFicha(financeiro());
  assert.deepEqual(ids(v), ['conta', 'assinatura', 'plugin', 'aparelhos', 'chamados', 'historico']);
  assert.deepEqual(rotulosAcoes(v), ['reenviar:desligada', 'sessoes:ativa', 'forma:desligada']);
  assert.equal(v.assinatura?.faturas?.[0].situacao.rotulo, 'Estornada');
  assert.equal(v.assinatura?.faturas?.[0].valor, 'R$ 119,90');
  assert.equal(v.plugin?.camposUso, undefined);
});

test('Admin na área Admin: uso do plugin e documento ativos; suspender, reativar e apagar NUNCA ficam ativos', () => {
  const v = montarFicha(admin());
  assert.ok(v.plugin?.camposUso?.some((c) => c.rotulo === 'Perguntas feitas' && c.valor === '184'));
  assert.ok(v.plugin?.camposUso?.some((c) => /primeira e a última conexão/.test(c.rotulo) && c.valor === '17,3'));
  const por = Object.fromEntries(v.acoes.map((a) => [a.id, a]));
  assert.equal(por.documento.estado, 'ativa');
  assert.equal(por.documento.reauth, true);
  for (const id of ['suspender', 'apagar']) {
    assert.equal(por[id].estado, 'desligada', id);
    assert.equal(por[id].ajuda, 'Ainda não ligado');
  }
  assert.equal(por.reativar, undefined);
  const susp = admin();
  susp.conta.situacao = 'suspensa';
  const v2 = montarFicha(susp);
  assert.ok(v2.acoes.every((a) => a.id !== 'suspender'));
  assert.equal(v2.acoes.find((a) => a.id === 'reativar')?.estado, 'desligada');
});

test('ação que a API não liberou nunca vira ativa (documento sem ver_documento_inteiro; id desconhecido é ignorado)', () => {
  const d = admin();
  d.acoes = [A('encerrar_sessoes_cliente'), A('coisa_nova'), A('suspender_reativar_apagar')];
  const v = montarFicha(d);
  assert.equal(v.acoes.find((a) => a.id === 'documento'), undefined);
  assert.ok(v.acoes.every((a) => a.estado === 'desligada' || a.id === 'sessoes'));
  const sem = montarFicha({ ...suporte(), acoes: undefined });
  assert.ok(sem.acoes.every((a) => a.estado === 'desligada'));
});

test('campos que o banco não tem não aparecem (e-mail verificado, como entrou, idioma, dias de uso)', () => {
  const v = montarFicha(admin());
  const todos = JSON.stringify(v);
  for (const s of ['verificado', 'Como entrou', 'Idioma', 'Dias de uso']) assert.ok(!todos.includes(s), s);
  assert.equal(v.chamados.aviso, 'Ainda não ligado');
  assert.ok(v.assinatura?.campos.some((c) => c.rotulo === 'Histórico de planos' && c.valor === 'Ainda não ligado'));
});

test('campos nulos: plano, documento, último acesso e suspensa em viram texto claro, sem quebrar', () => {
  const d = suporte();
  (d as { plano: unknown }).plano = null;
  d.conta.documento = null as never;
  d.conta.ultimoAcesso = null as never;
  const v = montarFicha(d);
  assert.equal(v.plano, 'Sem plano');
  assert.equal(v.conta.documento, null);
  assert.equal(v.conta.semDocumento, 'Sem documento cadastrado');
  assert.ok(v.conta.campos.some((c) => c.rotulo === 'Último acesso' && c.valor === 'Sem registro'));
  const f = financeiro();
  (f as { assinatura: unknown }).assinatura = null;
  (f as { notaFiscal: unknown }).notaFiscal = null;
  f.faturas = [];
  const vf = montarFicha(f);
  assert.equal(vf.assinatura?.semAssinatura, true);
  assert.deepEqual(vf.assinatura?.faturas, []);
});

test('faturasErro: o bloco de faturas vira aviso e o resto da ficha segue', () => {
  const f = financeiro();
  (f as { faturas: unknown }).faturas = null;
  f.faturasErro = 'asaas_indisponivel';
  const v = montarFicha(f);
  assert.equal(v.assinatura?.faturas, null);
  assert.match(v.assinatura?.faturasAviso ?? '', /indisponíveis agora/);
  assert.equal(v.nome, 'Ana Souza');
});

test('texto hostil continua texto (nada é escapado nem interpretado) em nome, e-mail, aparelho, histórico e nota', () => {
  const x = '<img src=x onerror=alert(1)>';
  const d = admin();
  d.conta.nome = x;
  d.conta.email = '"><script>alert(1)</script>@x.co';
  d.aparelhos = [{ nome: x, ultimoUso: null as never }];
  d.historico = [{ quando: null as never, texto: x, categoria: 'alerta' }];
  d.notaFiscal = { nome: x, documento: null };
  const v = montarFicha(d);
  assert.equal(v.nome, x);
  assert.equal(v.email, '"><script>alert(1)</script>@x.co');
  assert.equal(v.aparelhos[0].nome, x);
  assert.equal(v.historico[0].texto, x);
  assert.equal(v.historico[0].forma, 'losango');
  assert.ok(v.assinatura?.campos.concat(v.assinatura.nota).some((c) => c.valor === x));
});

test('DTO torto não derruba o modelo (tipos errados viram vazio)', () => {
  const v = montarFicha({ conta: { nome: 5 as never, email: {} as never }, aparelhos: 'x' as never, historico: [null as never, 3 as never], acoes: [null as never, { id: 9 as never }] } as never);
  assert.equal(v.nome, '');
  assert.deepEqual(v.aparelhos, []);
  assert.deepEqual(v.historico, []);
  assert.deepEqual(ids(v), ['conta', 'plugin', 'aparelhos', 'chamados', 'historico'].filter((i) => i !== 'plugin'));
});

test('documento some depois de validoAte (e nunca passa de 60 s); inválido ou vencido = 0', () => {
  const agora = Date.parse('2026-12-06T12:00:00Z');
  assert.equal(segundosDoDocumento('2026-12-06T12:01:00Z', agora), 60);
  assert.equal(segundosDoDocumento('2026-12-06T12:00:30Z', agora), 30);
  assert.equal(segundosDoDocumento('2026-12-06T12:00:00Z', agora), 0);
  assert.equal(segundosDoDocumento('2026-12-06T11:59:59Z', agora), 0);
  assert.equal(segundosDoDocumento('2026-12-06T13:00:00Z', agora), 60, 'relógio atrasado não alonga os 60 s');
  for (const x of ['', 'amanhã', null, undefined, 7, {}]) assert.equal(segundosDoDocumento(x, agora), 0, String(x));
});

test('busca: termo aparado, até 254, vazio é nulo; o id da URL é só uuid4', () => {
  assert.equal(termoDeBusca('  ana@exemplo.com.br '), 'ana@exemplo.com.br');
  for (const x of ['', '   ', 'a'.repeat(255), null, 3]) assert.equal(termoDeBusca(x), null, String(x));
  assert.equal(idDaUrl(`?cliente=${ID.toUpperCase()}`), ID);
  for (const x of ['', '?cliente=cli_4d81a2', '?q=a@b.co', `?cliente=${ID}x`, '?cliente=', '?cliente=../x']) assert.equal(idDaUrl(x), null, x);
  assert.equal(hrefDoCliente('/equipe/clientes', ID), `/equipe/clientes?cliente=${ID}`);
  assert.equal(hrefDoCliente('/equipe/clientes', 'ana@exemplo.com.br'), null, 'e-mail nunca vai para a URL');
});

test('o id de apagar é o uuid real (D-04): a digitação confere o id inteiro de 36 caracteres', () => {
  assert.equal(ID.length, 36);
  assert.equal(confirmaId(ID, ID), true);
  assert.equal(confirmaId(ID.slice(0, 32), ID), false);
});

test('motivo: espaços repetidos contam como um; 3 a 300 depois de normalizar', () => {
  assert.equal(normalizarMotivo('  a   b \n c '), 'a b c');
  assert.equal(validarMotivo('ab').ok, false);
  assert.equal(validarMotivo('abc').ok, true);
  assert.equal(validarMotivo('a'.repeat(300)).ok, true);
  assert.equal(validarMotivo('a'.repeat(301)).ok, false);
  assert.equal(validarMotivo('a   '.repeat(100)).texto.length, 199);
  assert.equal(validarMotivo(undefined as never).ok, false);
});

test('formatos: instante em São Paulo, data pura, dinheiro em centavos; lixo vira traço', () => {
  assert.equal(formatarInstante('2026-12-05T12:14:00Z'), '05/12/2026 09:14');
  assert.equal(formatarInstante('2026-12-06T02:30:00Z'), '05/12/2026 23:30');
  assert.equal(formatarData('2026-03-12'), '12/03/2026');
  assert.equal(formatarCentavos(11990), 'R$ 119,90');
  assert.equal(formatarCentavos(100000050), 'R$ 1.000.000,50');
  for (const x of [null, undefined, 'x', 7]) assert.equal(formatarInstante(x), '');
  assert.equal(formatarCentavos(-1), '');
  assert.equal(formatarCentavos(1.5), '');
});

test('área da sessão × área da tela', () => {
  assert.equal(areaConfere({ area: 'suporte' }, 'suporte'), true);
  assert.equal(areaConfere({ area: 'admin' }, 'suporte'), false);
  assert.equal(areaConfere({ area: 'x' }, 'admin'), false);
});

test('Q-12, menu pelas ações do /eu: cada tela só aparece com a ação certa; nega por padrão', () => {
  const sup = ['ver_propria_sessao', 'buscar_cliente', 'chamados_ler_responder'];
  assert.equal(menuVisivel('clientes', sup), true);
  assert.equal(menuVisivel('reembolsos', sup), false);
  assert.equal(menuVisivel('reembolsos', [...sup, 'ver_reembolsos']), true);
  assert.equal(menuVisivel('painel', sup), false);
  assert.equal(menuVisivel('painel', ['equipe_auditoria_seguranca_painel']), true);
  assert.equal(menuVisivel('inventada', sup), false);
  assert.equal(menuVisivel('clientes', undefined as never), false);
  assert.deepEqual(Object.keys(ACAO_DO_MENU).sort(), ['admin-clientes', 'auditoria', 'chamados', 'clientes', 'equipe', 'inicio', 'painel', 'reembolsos', 'seguranca']);
});

test('C4-2: a ficha só abre sozinha vindo da busca (navegação normal, mesma origem, página /equipe)', async () => {
  const { abrirSozinho } = await import('../../src/scripts/equipe/clientes-real.ts');
  const o = 'http://localhost:4322';
  assert.equal(abrirSozinho('navigate', `${o}/equipe/clientes`, o), true);
  assert.equal(abrirSozinho('navigate', `${o}/equipe`, o), true);
  for (const [t, r] of [['reload', `${o}/equipe/clientes`], ['back_forward', `${o}/equipe/clientes`], ['navigate', ''], ['navigate', 'http://evil.example/equipe/clientes'],
    ['navigate', `${o}/outra`], ['navigate', `${o}/equipeX`], ['navigate', 'nao-e-url'], [undefined, `${o}/equipe`], ['navigate', null]] as [unknown, unknown][]) {
    assert.equal(abrirSozinho(t, r, o), false, `${String(t)} ${String(r)}`);
  }
});

test('C4-3: sem documento cadastrado a ação "Mostrar documento" fica desligada; o texto de "não mostrou" é honesto', async () => {
  const { MSG_DOCUMENTO_NAO_MOSTRADO } = await import('../../src/scripts/equipe/clientes-real.ts');
  const d = admin();
  d.conta.documento = null as never;
  const doc = montarFicha(d).acoes.find((a) => a.id === 'documento');
  assert.equal(doc?.estado, 'desligada');
  assert.equal(doc?.ajuda, 'Sem documento cadastrado');
  assert.ok(!/mostrado por até 60/.test(MSG_DOCUMENTO_NAO_MOSTRADO) && /não pôde ser mostrado/.test(MSG_DOCUMENTO_NAO_MOSTRADO));
});
