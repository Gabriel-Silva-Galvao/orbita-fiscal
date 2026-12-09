// Tela 7 (Reembolsos) em modo real (PLAN-012, C7): modelo de tela puro, decisão com chave por diálogo, regra MD-10 (aprovar e recusar só no
// computador) e varredura estática dos arquivos novos. Rodar: npm run test:site
// Sem DOM, sem rede, sem relógio escondido.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, listar, semComentarios } from './equipe-util.ts';
import {
  LARGURA_MINIMA_DECISAO,
  MEDIA_DECISAO,
  TEXTO_SO_NO_COMPUTADOR,
  classificarDecisao,
  decisaoNoComputador,
  executarDecisao,
  montarDetalhe,
  montarFila,
  montarItem,
  mostrarConferir,
  novaDecisao,
  podeDecidir,
  validarDecisao,
} from '../../src/scripts/equipe/reembolsos-real.ts';
import { MSG_NAO_CONFIRMADO, MSG_NAO_ENVIADO, type DetalheDto, type ItemFilaDto } from '../../src/scripts/equipe-api.ts';

const BASE = 'http://127.0.0.1:8001';
const UUID_CLIENTE = '3f2b8c1e-5a7d-4e90-9b3c-1d2e3f4a5b6c';
const json = (corpo: unknown, status = 200) => new Response(JSON.stringify(corpo), { status, headers: { 'content-type': 'application/json' } });
const ONLINE = () => false;
const OFFLINE = () => true;

const item = (extra: Partial<ItemFilaDto> = {}): ItemFilaDto => ({
  id: 7, situacao: 'em_analise', aba: 'para_decidir',
  cliente: { id: UUID_CLIENTE, nome: 'Ana Souza', emailMascarado: 'an***@exemplo.com.br' },
  plano: { id: 'ouro', nome: 'Ouro' }, pedidoEm: '2026-12-05T15:00:00Z', prazo: '2026-12-08', vencido: false, diaN: 3, pagoEm: '2026-12-03',
  revisaoManual: false, origem: 'cliente', decisaoEstado: null, ...extra,
});
const MOTIVOS = [
  { id: 'fora_do_prazo', rotulo: 'Fora do prazo de 7 dias', textoCliente: 'Depois dos 7 dias.', disponivel: false },
  { id: 'pagamento_nao_identificado', rotulo: 'Pagamento não identificado', textoCliente: 'Sem pagamento.', disponivel: true },
  { id: 'pedido_repetido', rotulo: 'Pedido repetido', textoCliente: 'Já existe outro.', disponivel: true },
  { id: 'indicio_de_fraude', rotulo: 'Indício de fraude', textoCliente: 'Indício.', disponivel: true },
];
const detalhe = (extra: Partial<DetalheDto> = {}): DetalheDto => ({
  ...item(), revisao: null, questionario: { motivo: 'Não usei', melhorar: 'Mais fontes' },
  fotoUso: { baixou: true, downloads: 1, primeiraConexao: '2026-12-03T10:00:00Z', ultimaConexao: '2026-12-04T10:00:00Z', diasEntrePrimeiraEUltima: 1, perguntas: 4, ias: [{ ia: 'Claude', perguntas: 4 }] },
  pagamentos: [{ data: '2026-12-03', valorCentavos: 11990, forma: 'cartao', situacao: 'paga' }], pagamentosErro: null, valorEstornavelCentavos: 11990, motivosRecusa: MOTIVOS, ...extra,
});

// ---- Fila -------------------------------------------------------------------------------------------------------------------

test('montarFila: contagens das abas, cursor e itens; contagem ou cursor inválidos viram ausência (nunca erro)', () => {
  const v = montarFila({ itens: [item()], contagens: { paraDecidir: 3, emAnalise: 1, decididos: 9, vencidos: 2 }, proximoCursor: 'a.b' });
  assert.deepEqual(v.contagens, { paraDecidir: 3, emAnalise: 1, decididos: 9, vencidos: 2 });
  assert.equal(v.proximoCursor, 'a.b');
  assert.equal(v.itens.length, 1);
  const ruim = montarFila({ itens: [item(), 'x' as never, null as never], contagens: { paraDecidir: -1, emAnalise: 'a' as never }, proximoCursor: 'com espaço' });
  assert.equal(ruim.itens.length, 1);
  assert.deepEqual(ruim.contagens, { paraDecidir: null, emAnalise: null, decididos: null, vencidos: null });
  assert.equal(ruim.proximoCursor, null);
  assert.deepEqual(montarFila({}).itens, []);
});

test('montarItem: e-mail só mascarado como veio, dia N de 7, prazo, pílulas por aba e estado de decisão', () => {
  const v = montarItem(item());
  assert.equal(v.id, '7');
  assert.equal(v.cliente, 'Ana Souza');
  assert.equal(v.email, 'an***@exemplo.com.br');
  assert.equal(v.plano, 'Plano Ouro');
  assert.equal(v.dia, 'dia 3 de 7');
  assert.equal(v.prazo, '08/12/2026');
  assert.equal(v.situacao.rotulo, 'Para decidir');
  assert.equal(montarItem(item({ diaN: 9 })).dia, 'dia 9, passou dos 7');
  assert.equal(montarItem(item({ diaN: null })).dia, 'Dia não conhecido');
  assert.equal(montarItem(item({ plano: null })).plano, 'Sem plano');
  assert.equal(montarItem(item({ cliente: { id: UUID_CLIENTE, nome: null, emailMascarado: '***' } })).cliente, 'Cliente sem nome');
  assert.match(montarItem(item({ aba: 'em_analise', decisaoEstado: 'nao_confirmado' })).estadoDecisao?.texto ?? '', /não foi confirmada/i);
  assert.match(montarItem(item({ aba: 'em_analise', decisaoEstado: 'em_curso' })).estadoDecisao?.texto ?? '', /em andamento/i);
  assert.equal(montarItem(item()).estadoDecisao, null);
});

test('montarItem: decididos mostram resultado, origem, motivo da recusa em rótulo da lista fechada, quando e quem', () => {
  const v = montarItem(item({ situacao: 'recusado', aba: 'decididos', decisao: { resultado: 'recusado', origem: 'equipe', motivoRecusa: 'pedido_repetido', decididoEm: '2026-12-06T13:00:00Z', decididoPor: { tipo: 'equipe', nome: 'Carla' } } }));
  assert.equal(v.decisao?.resultado.rotulo, 'Recusado');
  assert.equal(v.decisao?.origem, 'Pela equipe');
  assert.equal(v.decisao?.motivo, 'Pedido repetido');
  assert.equal(v.decisao?.quando, '06/12/2026 10:00');
  assert.equal(v.decisao?.por, 'Carla');
  const ext = montarItem(item({ situacao: 'aprovado', aba: 'decididos', origem: 'externo', decisao: { resultado: 'aprovado', origem: 'externo', motivoRecusa: 'uso', decididoPor: { tipo: 'sistema', nome: null } } }));
  assert.equal(ext.decisao?.motivo, '', 'motivo fora da lista não vira texto');
  assert.equal(ext.decisao?.origem, 'Feito direto no Asaas');
  assert.equal(ext.decisao?.por, 'Sistema');
  assert.equal(montarItem(item({ situacao: 'aprovado', aba: 'decididos', decisao: { resultado: 'aprovado', origem: 'prazo' } })).decisao?.origem, 'Aprovado pelo prazo');
});

// ---- Detalhe -----------------------------------------------------------------------------------------------------------------

test('montarDetalhe: texto hostil do questionário continua texto (nada é interpretado nem cortado em tags)', () => {
  const hostil = '<img src=x onerror=alert(1)> <script>alert(2)</script> javascript:alert(3) {{7*7}} ${1+1}';
  const v = montarDetalhe(detalhe({ questionario: { motivo: hostil, melhorar: '"><svg onload=x>' }, cliente: { id: UUID_CLIENTE, nome: '<b>Ana</b>', emailMascarado: '<i>a</i>@x' } }));
  assert.equal(v.questionario?.motivo, hostil);
  assert.equal(v.questionario?.melhorar, '"><svg onload=x>');
  assert.equal(v.item.cliente, '<b>Ana</b>');
  assert.equal(typeof v.questionario?.motivo, 'string');
  // O modelo nunca produz marcação: tudo é string simples ou número, nunca nó nem função.
  const visto = JSON.stringify(v);
  assert.ok(!/"(html|innerHTML|outerHTML)"/.test(visto));
});

test('montarDetalhe: questionário com tipo errado ou enorme é cortado em texto de 1000 caracteres; ausente = "Não respondeu"', () => {
  const v = montarDetalhe(detalhe({ questionario: { motivo: 'a'.repeat(5000), melhorar: 5 as never } }));
  assert.equal(v.questionario?.motivo.length, 1000);
  assert.equal(v.questionario?.melhorar, '');
  const n = montarDetalhe(detalhe({ questionario: null }));
  assert.equal(n.questionario, null);
  assert.equal(n.semQuestionario, 'Sem questionário: o pedido foi feito direto no Asaas ou o cliente não respondeu.');
});

test('montarDetalhe: motivos de recusa indisponíveis NUNCA viram opção; só os 4 ids da lista fechada; nenhum "uso"', () => {
  const v = montarDetalhe(detalhe());
  assert.deepEqual(v.motivos.map((m) => m.id), ['pagamento_nao_identificado', 'pedido_repetido', 'indicio_de_fraude']);
  const fora = montarDetalhe(detalhe({ diaN: 9, motivosRecusa: MOTIVOS.map((m) => ({ ...m, disponivel: true })) }));
  assert.equal(fora.motivos.length, 4);
  const hostis = montarDetalhe(detalhe({
    motivosRecusa: [...MOTIVOS, { id: 'uso', rotulo: 'Uso do plugin', textoCliente: 'x', disponivel: true }, { id: 'prazo', rotulo: 'y', textoCliente: 'x', disponivel: true },
      { id: 'pedido_repetido', rotulo: 'Duplicado', textoCliente: 'z', disponivel: 'true' as never }],
  }));
  assert.ok(hostis.motivos.every((m) => ['pagamento_nao_identificado', 'pedido_repetido', 'indicio_de_fraude'].includes(m.id)));
  assert.ok(!hostis.motivos.some((m) => /uso/i.test(m.id) || /uso do plugin/i.test(m.rotulo)));
  assert.equal(new Set(hostis.motivos.map((m) => m.id)).size, hostis.motivos.length, 'id repetido virou duas opções');
  assert.deepEqual(montarDetalhe(detalhe({ motivosRecusa: undefined })).motivos, []);
});

test('montarDetalhe: bloco que não veio continua ausente (nunca vira "Sem foto" nem lista vazia)', () => {
  const d = detalhe();
  delete d.fotoUso;
  delete d.pagamentos;
  delete d.pagamentosErro;
  delete d.valorEstornavelCentavos;
  const v = montarDetalhe(d);
  assert.equal(v.fotoUso, undefined, 'foto de uso inventada');
  assert.equal(v.semFoto, undefined, 'aviso de "sem foto" inventado');
  assert.equal(v.pagamentos, undefined, 'pagamentos inventados');
  assert.equal(v.valorEstornavel, '');
  const nulo = montarDetalhe(detalhe({ fotoUso: null }));
  assert.equal(nulo.fotoUso, null);
  assert.equal(nulo.semFoto, 'Sem foto de uso (reembolso feito direto no Asaas ou sem registro do plugin).');
  const sem = montarDetalhe(detalhe({ revisao: null }));
  assert.equal(sem.revisao, null);
});

test('montarDetalhe: foto de uso, pagamentos, valor estornável e revisão manual só com o que veio', () => {
  const v = montarDetalhe(detalhe({ revisaoManual: true, revisao: { tipo: 'mesmo_documento', outraContaId: UUID_CLIENTE } }));
  assert.equal(v.fotoUso?.baixou, 'Sim');
  assert.equal(v.fotoUso?.primeira, '03/12/2026 07:00');
  assert.equal(v.fotoUso?.perguntas, '4 perguntas');
  assert.equal(v.fotoUso?.ias, 'Claude (4)');
  assert.deepEqual(v.pagamentos?.map((p) => [p.data, p.valor, p.forma, p.situacao.rotulo]), [['03/12/2026', 'R$ 119,90', 'Cartão', 'Paga']]);
  assert.equal(v.valorEstornavel, 'R$ 119,90');
  assert.match(v.revisao?.texto ?? '', /mesmo CPF\/CNPJ/);
  assert.equal(v.revisao?.outraConta, UUID_CLIENTE);
  assert.equal(montarDetalhe(detalhe({ revisaoManual: true, revisao: { tipo: 'mesmo_documento', outraContaId: '<b>x</b>' } })).revisao?.outraConta, null, 'id que não é uuid não vira texto');
  const erro = montarDetalhe(detalhe({ pagamentos: null, pagamentosErro: 'asaas_indisponivel', valorEstornavelCentavos: null }));
  assert.equal(erro.pagamentos, null);
  assert.match(erro.pagamentosAviso ?? '', /Asaas não respondeu/);
});

test('montarDetalhe: vencido avisa o Admin; com revisão manual diz que não será aprovado sozinho', () => {
  assert.match(montarDetalhe(detalhe({ vencido: true })).escalonamento ?? '', /Avise o Admin/);
  assert.match(montarDetalhe(detalhe({ vencido: true, revisaoManual: true, revisao: { tipo: 'mesma_conta', outraContaId: null } })).escalonamento ?? '', /não será aprovado sozinho/);
  assert.equal(montarDetalhe(detalhe()).escalonamento, null);
});

// ---- Quem pode decidir ---------------------------------------------------------------------------------------------------------

test('podeDecidir: só pedido "Para decidir" sem decisão em curso e só com a ação decidir_reembolso no /eu', () => {
  assert.equal(podeDecidir(montarItem(item()), ['ver_reembolsos', 'decidir_reembolso']), true);
  assert.equal(podeDecidir(montarItem(item()), ['ver_reembolsos']), false);
  assert.equal(podeDecidir(montarItem(item()), undefined as never), false);
  assert.equal(podeDecidir(montarItem(item({ aba: 'em_analise', decisaoEstado: 'em_curso' })), ['decidir_reembolso']), false);
  assert.equal(podeDecidir(montarItem(item({ aba: 'em_analise', decisaoEstado: 'nao_confirmado' })), ['decidir_reembolso']), false);
  assert.equal(podeDecidir(montarItem(item({ situacao: 'aprovado', aba: 'decididos' })), ['decidir_reembolso']), false);
});

// ---- Validação da decisão ---------------------------------------------------------------------------------------------------------

test('validarDecisao: motivo de 3 a 300 (espaços normalizados); recusar exige um motivo da lista que esteja disponível', () => {
  const m = montarDetalhe(detalhe()).motivos;
  assert.equal(validarDecisao({ acao: 'aprovar', motivo: 'ok', escolha: null, motivos: m }).ok, false);
  assert.equal(validarDecisao({ acao: 'aprovar', motivo: '  ab  ', escolha: null, motivos: m }).ok, false);
  assert.equal(validarDecisao({ acao: 'aprovar', motivo: 'x'.repeat(301), escolha: null, motivos: m }).ok, false);
  const ok = validarDecisao({ acao: 'aprovar', motivo: '  Dentro \n do   prazo ', escolha: 'pedido_repetido', motivos: m });
  assert.ok(ok.ok);
  assert.deepEqual(ok.corpo, { acao: 'aprovar', motivo: 'Dentro do prazo' }, 'aprovar nunca leva motivoRecusa');
  assert.equal(validarDecisao({ acao: 'recusar', motivo: 'Repetido', escolha: null, motivos: m }).ok, false);
  assert.equal(validarDecisao({ acao: 'recusar', motivo: 'Repetido', escolha: 'fora_do_prazo', motivos: m }).ok, false, 'motivo indisponível');
  assert.equal(validarDecisao({ acao: 'recusar', motivo: 'Repetido', escolha: 'uso', motivos: m }).ok, false);
  assert.deepEqual(validarDecisao({ acao: 'recusar', motivo: 'Repetido', escolha: 'pedido_repetido', motivos: m }).corpo, { acao: 'recusar', motivo: 'Repetido', motivoRecusa: 'pedido_repetido' });
});

// ---- Chave por diálogo e reenvio --------------------------------------------------------------------------------------------------

test('novaDecisao: uma chave UUID v4 por diálogo; dois diálogos, duas chaves', () => {
  const a = novaDecisao('7', 'aprovar');
  const b = novaDecisao('7', 'aprovar');
  assert.match(a.chave, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  assert.notEqual(a.chave, b.chave);
  assert.equal(a.pedidoId, '7');
  assert.equal(a.talvezEnviada, false);
});

function sequencia(respostas: Array<Response | Error>) {
  const chamadas: { url: string; chave: string; corpo: string }[] = [];
  const buscar = (async (url: string | URL | Request, init?: RequestInit) => {
    chamadas.push({ url: String(url), chave: (init?.headers as Record<string, string>)['idempotency-key'], corpo: String(init?.body) });
    const r = respostas[Math.min(chamadas.length - 1, respostas.length - 1)];
    if (r instanceof Error) throw r;
    return r.clone();
  }) as typeof fetch;
  return { buscar, chamadas };
}
const CORPO = { acao: 'aprovar' as const, motivo: 'Dentro do prazo' };
const REAUTH = json({ detail: { codigo: 'reautenticar', mensagem: 'Confirme sua senha e o código do app para continuar.' } }, 403);
const OK = json({ pedido: { id: 7, situacao: 'aprovado' } });
const naoReautenticar = async (): Promise<boolean> => {
  throw new Error('não era para pedir reautenticação');
};

test('executarDecisao: 403 reautenticar -> pede a reautenticação -> reenvia com a MESMA chave e o mesmo corpo', async () => {
  const f = sequencia([REAUTH, OK]);
  let pedidos = 0;
  const d = novaDecisao('7', 'aprovar');
  const c = await executarDecisao(BASE, d, CORPO, { buscar: f.buscar, semRede: ONLINE, reautenticar: async () => (pedidos++, true) });
  assert.equal(c.tipo, 'ok');
  assert.equal(pedidos, 1);
  assert.equal(f.chamadas.length, 2);
  assert.equal(f.chamadas[0].chave, d.chave);
  assert.equal(f.chamadas[1].chave, d.chave);
  assert.equal(f.chamadas[0].corpo, f.chamadas[1].corpo);
  assert.ok(f.chamadas.every((x) => x.url === `${BASE}/equipe/v1/reembolsos/7/decisao`));
});

test('executarDecisao: reautenticação cancelada não reenvia; reautenticada e ainda 403 reautenticar não entra em laço', async () => {
  const f = sequencia([REAUTH]);
  const d = novaDecisao('7', 'aprovar');
  const c = await executarDecisao(BASE, d, CORPO, { buscar: f.buscar, semRede: ONLINE, reautenticar: async () => false });
  assert.equal(c.tipo, 'reauth_cancelada');
  assert.equal(f.chamadas.length, 1);
  const g = sequencia([REAUTH, REAUTH, REAUTH]);
  const e = await executarDecisao(BASE, novaDecisao('7', 'aprovar'), CORPO, { buscar: g.buscar, semRede: ONLINE, reautenticar: async () => true });
  assert.equal(e.tipo, 'reauth');
  assert.equal(g.chamadas.length, 2, 'repetiu mais de uma vez');
});

test('executarDecisao: rede caída depois de enviar = "Não confirmado" com a chave guardada; "Conferir de novo" reenvia igual, sem repetir sozinha', async () => {
  const f = sequencia([new TypeError('falhou'), json({ pedido: { id: 7, situacao: 'aprovado' } })]);
  const d = novaDecisao('7', 'aprovar');
  const a = await executarDecisao(BASE, d, CORPO, { buscar: f.buscar, semRede: ONLINE, reautenticar: naoReautenticar });
  assert.equal(a.tipo, 'nao_confirmado');
  assert.equal(a.mensagem, MSG_NAO_CONFIRMADO);
  assert.equal(d.talvezEnviada, true);
  assert.equal(f.chamadas.length, 1, 'repetiu sozinha');
  const b = await executarDecisao(BASE, d, CORPO, { buscar: f.buscar, semRede: ONLINE, reautenticar: naoReautenticar });
  assert.equal(b.tipo, 'ok');
  assert.equal(f.chamadas.length, 2);
  assert.equal(f.chamadas[0].chave, f.chamadas[1].chave);
  assert.equal(f.chamadas[0].corpo, f.chamadas[1].corpo);
});

test('executarDecisao: 202 e 504 = "Não confirmado"; um diálogo novo usa outra chave', async () => {
  for (const resp of [json({ codigo: 'nao_confirmado' }, 202), new Response('', { status: 504 })]) {
    const f = sequencia([resp]);
    const d = novaDecisao('7', 'aprovar');
    const c = await executarDecisao(BASE, d, CORPO, { buscar: f.buscar, semRede: ONLINE, reautenticar: naoReautenticar });
    assert.equal(c.tipo, 'nao_confirmado');
    assert.equal(c.conferir, true);
    assert.equal(f.chamadas.length, 1);
  }
  const f = sequencia([OK]);
  const d1 = novaDecisao('7', 'aprovar');
  const d2 = novaDecisao('7', 'aprovar');
  await executarDecisao(BASE, d1, CORPO, { buscar: f.buscar, semRede: ONLINE, reautenticar: naoReautenticar });
  await executarDecisao(BASE, d2, CORPO, { buscar: f.buscar, semRede: ONLINE, reautenticar: naoReautenticar });
  assert.notEqual(f.chamadas[0].chave, f.chamadas[1].chave);
});

test('executarDecisao: navigator.onLine === false antes de enviar = "Não enviado", nada sai, e a mesma chave serve quando a rede volta', async () => {
  const f = sequencia([OK]);
  const d = novaDecisao('7', 'aprovar');
  const c = await executarDecisao(BASE, d, CORPO, { buscar: f.buscar, semRede: OFFLINE, reautenticar: naoReautenticar });
  assert.equal(c.tipo, 'nao_enviado');
  assert.equal(c.mensagem, MSG_NAO_ENVIADO);
  assert.equal(c.conferir, false);
  assert.equal(f.chamadas.length, 0);
  assert.equal(d.talvezEnviada, false);
  const depois = await executarDecisao(BASE, d, CORPO, { buscar: f.buscar, semRede: ONLINE, reautenticar: naoReautenticar });
  assert.equal(depois.tipo, 'ok');
  assert.equal(f.chamadas[0].chave, d.chave);
});

test('executarDecisao: abaixo de 768 px (MD-10) a decisão não sai, mesmo que o botão seja forçado', async () => {
  const f = sequencia([OK]);
  const c = await executarDecisao(BASE, novaDecisao('7', 'aprovar'), CORPO, { buscar: f.buscar, semRede: ONLINE, reautenticar: naoReautenticar, noComputador: () => false });
  assert.equal(c.tipo, 'so_computador');
  assert.equal(c.mensagem, TEXTO_SO_NO_COMPUTADOR);
  assert.equal(f.chamadas.length, 0);
});

test('classificarDecisao: cada resposta da API vira um estado de tela (conflito, falha certa, sem permissão, limite, sessão)', () => {
  const erro = (status: number, codigo: string, mensagem = `m ${codigo}`) => ({ ok: false as const, erro: { status, codigo, mensagem, muitasTentativas: status === 429 } });
  assert.equal(classificarDecisao({ ok: true, dados: { pedido: { id: 7, situacao: 'aprovado' } } }).tipo, 'ok');
  assert.equal(classificarDecisao(erro(409, 'ja_decidido')).tipo, 'ja_decidido');
  assert.equal(classificarDecisao(erro(409, 'em_andamento')).tipo, 'em_andamento');
  const falha = classificarDecisao(erro(502, 'asaas_recusou', 'Nada foi estornado.'));
  assert.equal(falha.tipo, 'asaas_recusou');
  assert.equal(falha.mensagem, 'Nada foi estornado.');
  assert.equal(falha.atualizar, true, 'o pedido volta para "Para decidir": a lista precisa ser relida');
  assert.equal(falha.conferir, false);
  assert.equal(classificarDecisao(erro(403, 'papel')).tipo, 'sem_permissao');
  assert.equal(classificarDecisao(erro(403, 'reautenticar')).tipo, 'reauth');
  assert.equal(classificarDecisao(erro(401, 'sessao_invalida')).tipo, 'sessao');
  assert.equal(classificarDecisao(erro(429, 'x')).tipo, 'limite');
  assert.equal(classificarDecisao(erro(422, 'motivo_indisponivel')).tipo, 'invalido');
  assert.equal(classificarDecisao(erro(404, 'pedido_inexistente')).tipo, 'invalido');
  // C7-3 (revisão do C7): 5xx da decisão, fora o 502 asaas_recusou, pode vir depois de a decisão ter sido reservada: é "Não confirmado".
  for (const [st, cod] of [[500, 'erro'], [502, 'gateway'], [503, 'indisponivel']] as const) {
    const c = classificarDecisao(erro(st, cod, 'Tente de novo em instantes.'));
    assert.equal(c.tipo, 'nao_confirmado', `${st} ${cod}`);
    assert.equal(c.mensagem, MSG_NAO_CONFIRMADO, `${st} ${cod}`);
    assert.equal(c.conferir, true, `${st} ${cod}`);
    assert.equal(c.final, false, `${st} ${cod}`);
  }
  assert.equal(classificarDecisao(erro(0, 'nao_confirmado', MSG_NAO_CONFIRMADO)).conferir, true);
});

test('C7-3: 500 na decisão vira "Não confirmado", marca a tentativa como talvez enviada e "Conferir de novo" reenvia a MESMA chave', async () => {
  const f = sequencia([json({ detail: { codigo: 'erro', mensagem: 'Tente de novo em instantes.' } }, 500), OK]);
  const d = novaDecisao('7', 'aprovar');
  const a = await executarDecisao(BASE, d, CORPO, { buscar: f.buscar, semRede: ONLINE, reautenticar: naoReautenticar });
  assert.equal(a.tipo, 'nao_confirmado');
  assert.equal(d.talvezEnviada, true);
  const b = await executarDecisao(BASE, d, CORPO, { buscar: f.buscar, semRede: ONLINE, reautenticar: naoReautenticar });
  assert.equal(b.tipo, 'ok');
  assert.equal(f.chamadas[0].chave, f.chamadas[1].chave);
});

test('C7-2: "Não confirmado" relê a lista e o detalhe ao fechar (nunca deixa Aprovar e Recusar velhos na tela)', () => {
  assert.equal(classificarDecisao({ ok: false, erro: { status: 0, codigo: 'nao_confirmado', mensagem: MSG_NAO_CONFIRMADO, muitasTentativas: false } }).atualizar, true);
});

test('C7-2: depois de uma tentativa talvez enviada, "Conferir de novo" continua na tela até um resultado final', () => {
  const d = novaDecisao('7', 'aprovar');
  const erro = (status: number, codigo: string) => classificarDecisao({ ok: false, erro: { status, codigo, mensagem: 'm', muitasTentativas: status === 429 } });
  const nunca = novaDecisao('7', 'aprovar');
  assert.equal(mostrarConferir(nunca, erro(429, 'x')), false, 'nada saiu ainda: não há o que conferir');
  d.talvezEnviada = true;
  for (const c of [erro(429, 'x'), erro(0, 'nao_enviado'), erro(422, 'motivo_curto'), { tipo: 'reauth_cancelada' as const, mensagem: 'm', final: false, conferir: false, atualizar: false }]) {
    assert.equal(mostrarConferir(d, c), true, `${c.tipo}: a caixa "Conferir de novo" sumiria e o diálogo ficaria sem saída`);
  }
  for (const c of [erro(409, 'ja_decidido'), erro(502, 'asaas_recusou'), erro(403, 'papel')]) assert.equal(mostrarConferir(d, c), false, c.tipo);
});

test('C7-1: o diálogo de decisão não fecha pelo fundo nem reabre enquanto um envio está em andamento', () => {
  const r = semComentarios(ler('src/scripts/equipe/reembolsos-real.ts'));
  const abrir = r.slice(r.indexOf('function abrirDecisao('));
  assert.match(abrir.slice(0, abrir.indexOf('\n', abrir.indexOf('{')) + 200), /\{\s*if \(ocupado \|\| dlgDecisao\.open\) return;/, 'abrirDecisao precisa recusar enquanto ocupado ou já aberto');
  const ocup = r.slice(r.indexOf('function definirOcupado('), r.indexOf('function travarCampos('));
  assert.match(ocup, /aria-busy/, 'definirOcupado marca o diálogo como ocupado');
  assert.match(r, /mostrarConferir\(d, c\)/, 'aplicarResultado usa mostrarConferir');
  const dlg = semComentarios(ler('src/scripts/equipe/dialogo.ts'));
  assert.match(dlg, /alvo instanceof HTMLDialogElement && alvo\.hasAttribute\('data-eq-dialogo'\) && alvo\.getAttribute\('aria-busy'\) !== 'true'\) fechar\(alvo\)/, 'clique no fundo não fecha diálogo ocupado');
});

// ---- MD-10: aprovar e recusar só no computador (decisão do dono, 07/12/2026) ------------------------------------------------------

test('MD-10: a decisão só vale a partir de 768 px (o mesmo ponto de corte da tela 11)', () => {
  assert.equal(LARGURA_MINIMA_DECISAO, 768);
  assert.equal(MEDIA_DECISAO, '(min-width: 768px)');
  for (const w of [0, 320, 360, 414, 600, 767, 767.9]) assert.equal(decisaoNoComputador(w), false, String(w));
  for (const w of [768, 800, 1024, 1440]) assert.equal(decisaoNoComputador(w), true, String(w));
  for (const w of [Number.NaN, -1, undefined, null, '900']) assert.equal(decisaoNoComputador(w as never), false, String(w));
  assert.equal(TEXTO_SO_NO_COMPUTADOR, 'Decida no computador.');
});

test('MD-10: o botão só é criado com a largura certa, o aviso existe na tela e a regra não olha User-Agent nem client hints', () => {
  const src = semComentarios(ler('src/scripts/equipe/reembolsos-real.ts'));
  assert.match(src, /matchMedia\(MEDIA_DECISAO\)/);
  assert.match(src, /addEventListener\('change'/, 'a tela precisa reagir à mudança de largura');
  const i = src.indexOf('function desenharAcoes');
  assert.ok(i >= 0, 'desenharAcoes não existe');
  const corpo = src.slice(i, src.indexOf('\n  }\n', i));
  assert.ok(corpo.indexOf('larguraAtualServe()') >= 0 && corpo.indexOf('larguraAtualServe()') < corpo.indexOf("no('button'"), 'o botão é criado antes de conferir a largura');
  assert.match(corpo, /TEXTO_SO_NO_COMPUTADOR/);
  assert.doesNotMatch(src, /userAgent|userAgentData|navigator\.platform|sec-ch-ua|maxTouchPoints|ontouchstart|pointer: coarse/i);
  for (const f of ['src/scripts/equipe-api.ts', 'src/components/equipe/ReembolsosReal.astro', 'src/components/equipe/ReembolsosTela.astro']) {
    assert.doesNotMatch(semComentarios(ler(f)), /userAgent|userAgentData|sec-ch-ua|user-agent/i, f);
  }
});

test('MD-10: o CSS esconde as ações de decidir e mostra o aviso abaixo de 768 px, e só mostra o aviso ali', () => {
  const css = semComentarios(ler('src/styles/equipe.css'));
  const m = css.match(/@media \(max-width: 767\.98px\) \{\s*\.eq \.eq-rbr-decidir \{\s*display: none !important;\s*\}\s*\.eq \.eq-rbr-so-pc \{\s*display: block;\s*\}\s*\}/);
  assert.ok(m, 'faltam as regras de 768 px da tela real de Reembolsos');
  assert.match(css, /\.eq \.eq-rbr-so-pc \{\s*display: none;/, 'o aviso some em qualquer largura maior');
});

// ---- Varredura estática dos arquivos novos -------------------------------------------------------------------------------------------

const NOVOS = ['src/scripts/equipe/reembolsos-real.ts', 'src/components/equipe/ReembolsosReal.astro'];

test('os arquivos novos de Reembolsos existem', () => {
  for (const f of NOVOS) assert.equal(listar(f).length, 1, f);
});

test('Reembolsos real: sem HTML escrito, sem armazenamento, sem rede própria, sem eval, sem timer, sem estilo inline, sem texto na URL', () => {
  for (const f of NOVOS) {
    const t = semComentarios(ler(f));
    assert.doesNotMatch(t, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|set:html|is:inline/, `${f}: API de HTML`);
    assert.doesNotMatch(t, /localStorage|sessionStorage|indexedDB|caches\.|serviceWorker|ServiceWorker|SyncManager|document\.cookie/, `${f}: armazenamento`);
    assert.doesNotMatch(t, /\bfetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon/, `${f}: rede fora do equipe-api`);
    assert.doesNotMatch(t, /\beval\(|new Function/, `${f}: eval`);
    assert.doesNotMatch(t, /setInterval|setTimeout|requestAnimationFrame/, `${f}: timer`);
    assert.doesNotMatch(t, /\sstyle=|href="javascript:|console\./i, `${f}: estilo inline, javascript: ou console`);
    assert.doesNotMatch(t, /history\.|pushState|replaceState|location\.(search|hash)\s*=|location\.assign|location\.href/, `${f}: texto na URL`);
  }
  const s = semComentarios(ler('src/scripts/equipe/reembolsos-real.ts'));
  assert.match(s, /\.textContent =/);
  assert.doesNotMatch(s, /\.innerText|\.html\b/);
  assert.match(s, /from '\.\.\/equipe-api(\.ts)?'/, 'só o equipe-api fala com a API');
  assert.doesNotMatch(semComentarios(ler('src/components/equipe/ReembolsosReal.astro')), /equipe-api/);
});

test('Reembolsos real: a decisão tem a chave por diálogo (criada ao abrir, apagada ao fechar) e nunca é reenviada por laço', () => {
  const s = semComentarios(ler('src/scripts/equipe/reembolsos-real.ts'));
  assert.equal((s.match(/\bnovaDecisao\(/g) ?? []).length, 2, 'novaDecisao: a definição e UMA chamada (ao abrir o diálogo)');
  assert.match(s, /decisaoAtual = novaDecisao\(/);
  assert.match(s, /decisaoAtual = null/);
  assert.doesNotMatch(s, /while \(|for \(;;\)|visibilitychange|'online', /, 'laço de repetição');
  assert.doesNotMatch(s, /Math\.random|Date\.now\(\)\.toString/, 'chave fraca');
});

test('Reembolsos real: o componente só traz esqueleto (nenhum dado de exemplo, nenhum JSON), os modelos e o campo de senha só em JavaScript', () => {
  const r = ler('src/components/equipe/ReembolsosReal.astro');
  assert.doesNotMatch(r, /import\.meta\.glob|\.json/);
  assert.doesNotMatch(r, /type\s*=\s*["']?password|name="senha"|data-eq-codigo|data-eq-reauth(?!-real)|data-eq-demo/i);
  for (const marca of ['data-eq-reembolsos-real', 'data-eq-modelo-resultado', 'rbr-dlg-decisao', 'rbr-dlg-reauth', 'data-cr="reauth-corpo"', 'Conferir de novo', 'Decida no computador']) assert.ok(r.includes(marca), marca);
  assert.equal((r.match(/<template\b/g) ?? []).length, 4);
  const t = ler('src/components/equipe/ReembolsosTela.astro');
  assert.match(t, /eqReal !== false/);
  assert.match(t, /<ReembolsosReal /);
  assert.match(t, /^<DialogoReauth id="rb-reauth"/m, 'a regra do exemplo (reautenticação incondicional) continua');
});

test('Reembolsos real: a moldura abre a tela real (menu pelo /eu) e as demais telas não mudam', () => {
  const l = semComentarios(ler('src/layouts/Equipe.astro'));
  // PLAN-014 C5 (D-16): a Auditoria do admin. passa a ser tela real; a lista continua exata.
  assert.match(l, /TELAS_REAIS = new Set\(\['clientes', 'admin-clientes', 'reembolsos', 'auditoria'\]\)/);
});
