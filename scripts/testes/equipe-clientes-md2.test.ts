// MD-2 (PLAN-014, C3): a ficha real do Suporte mostra "Situação de pagamento" e não mostra mais o CPF/CNPJ. Rodar: npm run test:site
// Modelo de tela puro (montarFicha) mais varreduras estáticas do código da tela. Sem DOM, sem rede.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { montarFicha } from '../../src/scripts/equipe/clientes-real.ts';
import { ler, semComentarios } from './equipe-util.ts';

const ID = '3f2b8c1e-5a7d-4e90-9b3c-1d2e3f4a5b6c';
const TELA = 'src/scripts/equipe/clientes-real.ts';

// Ficha do Suporte como a API passa a devolver: `conta` SEM `documento`, e `quitacao` no lugar de assinatura e faturas.
const suporte = () => ({
  conta: { id: ID, nome: 'Ana Souza', email: 'ana@exemplo.com.br', criadoEm: '2026-03-12T15:00:00Z', ultimoAcesso: '2026-12-05T12:14:00Z', situacao: 'ativa', suspensaEm: null },
  plano: { id: 'ouro', nome: 'Ouro' },
  plugin: { ativo: true, baixou: true, conectou: true, ultimaConexao: '2026-12-04T10:00:00Z', ias: ['Claude'] },
  quitacao: {
    situacao: 'em_dia',
    proximaCobranca: '2027-01-12',
    ultimoPagamentoEm: '2026-12-12',
    faturas: [
      { vencimento: '2026-12-12', pagoEm: '2026-12-12', situacao: 'paga' },
      { vencimento: '2026-11-12', pagoEm: null, situacao: 'atrasada' },
    ],
    faturasErro: null,
  },
  aparelhos: [],
  historico: [],
  acoes: [{ id: 'encerrar_sessoes_cliente', reauth: false, motivo: true }],
});

function corpoDe(fonte: string, nome: string): string {
  const i = fonte.indexOf(`function ${nome}(`);
  assert.ok(i >= 0, `falta a função ${nome}`);
  const fim = fonte.slice(i).search(/\n\}\r?\n/);
  assert.ok(fim >= 0, `não achei o fim da função ${nome}`);
  return fonte.slice(i, i + fim + 2);
}

test('MD-2: o Suporte ganha a seção "Situação de pagamento" com situação, próxima cobrança e último pagamento', () => {
  const v = montarFicha(suporte() as never);
  assert.ok(v.quitacao, 'montarFicha precisa devolver `quitacao`');
  const por = Object.fromEntries(v.quitacao.campos.map((c) => [c.rotulo, c.valor]));
  assert.equal(por['Situação do pagamento'], 'Em dia');
  assert.equal(por['Próxima cobrança'], '12/01/2027');
  assert.equal(por['Último pagamento'], '12/12/2026');
  assert.ok(v.abas.some((a) => a.id === 'pagamento'), 'a aba de pagamento aparece');
  assert.ok(!v.abas.some((a) => a.id === 'assinatura'), 'o Suporte não ganha a aba Assinatura');
  assert.equal(v.assinatura, undefined);
});

test('MD-2: cada situação da API tem texto em português; código desconhecido nunca vira texto cru', () => {
  const esperado: Record<string, string> = {
    em_dia: 'Em dia', pendente: 'Pendente', suspensa: 'Suspensa', cancelada: 'Cancelada', em_analise: 'Reembolso em análise',
    reembolsada: 'Reembolsada', sem_assinatura: 'Sem assinatura',
  };
  for (const [cod, texto] of Object.entries(esperado)) {
    const d = suporte();
    d.quitacao.situacao = cod;
    const v = montarFicha(d as never);
    assert.equal(v.quitacao?.campos.find((c) => c.rotulo === 'Situação do pagamento')?.valor, texto, cod);
  }
  const d = suporte();
  d.quitacao.situacao = '<img src=x onerror=alert(1)>';
  const v = montarFicha(d as never);
  assert.equal(v.quitacao?.campos.find((c) => c.rotulo === 'Situação do pagamento')?.valor, 'Situação desconhecida');
});

test('MD-2: próxima cobrança e último pagamento vazios não viram linha', () => {
  const d = suporte();
  (d.quitacao as { proximaCobranca: unknown }).proximaCobranca = null;
  (d.quitacao as { ultimoPagamentoEm: unknown }).ultimoPagamentoEm = null;
  const v = montarFicha(d as never);
  assert.deepEqual(v.quitacao?.campos.map((c) => c.rotulo), ['Situação do pagamento']);
});

test('MD-2: as faturas do Suporte são só vencimento, pago em e situação (sem valor nem forma)', () => {
  const v = montarFicha(suporte() as never);
  const f = v.quitacao?.faturas;
  assert.ok(f && f.length === 2);
  assert.deepEqual(Object.keys(f[0]).sort(), ['pagoEm', 'situacao', 'vencimento']);
  assert.equal(f[0].vencimento, '12/12/2026');
  assert.equal(f[0].pagoEm, '12/12/2026');
  assert.equal(f[0].situacao.rotulo, 'Paga');
  assert.equal(f[1].pagoEm, 'Sem pagamento');
  assert.equal(f[1].situacao.rotulo, 'Atrasada');
  // mesmo que a API mandasse valor e forma por engano, a tela do Suporte não os carrega
  const d = suporte();
  (d.quitacao.faturas[0] as Record<string, unknown>).valorCentavos = 11990;
  (d.quitacao.faturas[0] as Record<string, unknown>).forma = 'cartao';
  const texto = JSON.stringify(montarFicha(d as never).quitacao);
  assert.ok(!/119,90|11990|Cartão|cartao|Pix|Boleto/.test(texto));
});

test('MD-2: Asaas fora (faturas nulas) mostra mensagem neutra e o resto da seção segue', () => {
  const d = suporte();
  (d.quitacao as { faturas: unknown }).faturas = null;
  (d.quitacao as { faturasErro: unknown }).faturasErro = 'asaas_indisponivel';
  const v = montarFicha(d as never);
  assert.equal(v.quitacao?.faturas, null);
  assert.match(v.quitacao?.faturasAviso ?? '', /^[A-ZÀ-Ú]/, 'a frase começa com maiúscula');
  assert.match(v.quitacao?.faturasAviso ?? '', /indisponíveis agora/);
  assert.equal(v.quitacao?.campos.find((c) => c.rotulo === 'Situação do pagamento')?.valor, 'Em dia');
  assert.equal(v.nome, 'Ana Souza');
});

test('MD-2: texto torto da API não vira dado na tela (data inválida some, situação desconhecida vira aviso)', () => {
  const d = suporte();
  d.quitacao.faturas = [{ vencimento: '<b>x</b>', pagoEm: 'ontem', situacao: '<script>' }] as never;
  const f = montarFicha(d as never).quitacao?.faturas;
  assert.ok(f);
  assert.equal(f[0].vencimento, '');
  assert.equal(f[0].pagoEm, 'Sem pagamento');
  assert.equal(f[0].situacao.rotulo, 'Situação desconhecida');
});

test('MD-2: sem a chave `documento` em `conta` não há linha de documento; com a chave nula continua "Sem documento cadastrado"', () => {
  const v = montarFicha(suporte() as never);
  assert.equal(v.conta.documento, null);
  assert.equal(v.conta.semDocumento, undefined, 'campo ausente = papel que não vê: nenhuma linha, nem "Sem documento cadastrado"');
  const fin = suporte();
  (fin.conta as Record<string, unknown>).documento = null;
  assert.equal(montarFicha(fin as never).conta.semDocumento, 'Sem documento cadastrado');
  const com = suporte();
  (com.conta as Record<string, unknown>).documento = { tipo: 'CPF', mascarado: '***.456.***-**' };
  assert.equal(montarFicha(com as never).conta.documento?.mascarado, '***.456.***-**');
});

test('MD-2: Financeiro e Admin (sem `quitacao`) não ganham a seção', () => {
  const d = suporte() as Record<string, unknown>;
  delete d.quitacao;
  const v = montarFicha(d as never);
  assert.equal(v.quitacao, undefined);
  assert.ok(!v.abas.some((a) => a.id === 'pagamento'));
});

test('MD-2 (estático): a seção é desenhada só por textContent/nós de texto, sem HTML escrito, e sem valor nem forma', () => {
  const t = semComentarios(ler(TELA));
  assert.match(t, /Situação de pagamento/, 'o título da seção está na tela');
  assert.doesNotMatch(t, /\.(innerHTML|outerHTML)\s*=|insertAdjacentHTML|document\.write|set:html/, 'nenhum HTML escrito com dado');
  for (const nome of ['montarQuitacao', 'tabelaDeQuitacao']) {
    const f = corpoDe(t, nome);
    assert.doesNotMatch(f, /valorCentavos|formatarCentavos|finalCartao|FORMA_PAGAMENTO|\.forma\b|notaFiscal/, `${nome} não toca em valor, forma, cartão nem nota`);
  }
  assert.match(corpoDe(t, 'tabelaDeQuitacao'), /scope:\s*'col'/, 'a tabela tem cabeçalhos de coluna');
  assert.match(t, /Object\.hasOwn\(c, 'documento'\)|Object\.hasOwn\(dto\?\.conta/, 'a ausência da chave `documento` é distinguida do nulo');
});

test('MD-2 (estático): os tipos da ficha têm `quitacao` e ela não tem valor nem forma', () => {
  const api = semComentarios(ler('src/scripts/equipe-api.ts'));
  const i = api.indexOf('quitacao?:');
  assert.ok(i >= 0, 'FichaDto precisa de `quitacao?`');
  const bloco = api.slice(i, api.indexOf('\n  aparelhos?', i));
  assert.match(bloco, /vencimento/);
  assert.match(bloco, /pagoEm/);
  assert.doesNotMatch(bloco, /valorCentavos|forma|finalCartao/);
});
