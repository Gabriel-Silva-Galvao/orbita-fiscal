/**
 * Tela de Clientes em modo real (PLAN-012, C4, tela 6): modelo de tela puro (resposta da API -> visão) e a aplicação no DOM.
 *
 * - O servidor das páginas (`astro dev`) não tem o cookie da API da equipe: quem fala com a API é o navegador, por
 *   `equipe-api.ts` (`credentials: 'include'`). Por isso a ficha é desenhada AQUI, no cliente, a partir do JSON. O modo de exemplo
 *   (sem `PUBLIC_EQUIPE_API_URL`) não passa por este arquivo.
 * - Cada abertura de ficha é uma ação da pessoa e fica na auditoria (`ver_ficha`, 120 por 10 min): nada de polling, de leitura
 *   antecipada ou de repetição automática. A busca é POST (o e-mail nunca vai para a URL); achando, a página recarrega em
 *   `?cliente=<id>`.
 * - Tudo o que vem da API entra no DOM só por `textContent` (ou nó de texto); nenhum HTML é escrito. O que o papel não vê não vem
 *   na resposta e, portanto, não aparece. Campos que o banco não tem ficam de fora ou dizem "Ainda não ligado".
 * - O documento inteiro só existe na resposta do POST (a confirmação de senha e código vai no mesmo corpo, D-15), fica numa variável e num nó de texto, e some em
 *   `validoAte` (no máximo 60 s). Nunca em atributo, URL ou armazenamento.
 * - Suspender, reativar e apagar existem na matriz (`suspender_reativar_apagar`) mas ainda não têm rota: aparecem desligados.
 */
import {
  baseDoAmbiente,
  buscarCliente,
  documentoCliente,
  encerrarSessoes,
  eu,
  fichaCliente,
  idClienteValido,
  lerErro,
  MSG_PADRAO,
  type DocumentoDto,
  type EncerradasDto,
  type ErroApi,
  type Eu,
  type FichaDto,
  type Resultado,
} from '../equipe-api.ts';
import { abrirDialogo, iniciarDialogos } from './dialogo.ts';
import { iniciarAbas } from './abas.ts';
import { iniciarFichasCliente } from './ficha-cliente.ts';
import { desfechoDoResultado, pedirReauth, textoDaConfirmacao } from './reauth-real.ts';

export const BUSCA_MAX = 254;
export const DOCUMENTO_SEGUNDOS = 60;
const MOTIVO_MIN = 3;
const MOTIVO_MAX = 300;
const AINDA_NAO_LIGADO = 'Ainda não ligado';

export const MSG_DOCUMENTO_NAO_MOSTRADO =
  'O documento não pôde ser mostrado: o relógio deste computador está adiantado ou a conta não tem documento. A consulta ficou registrada na auditoria.';
export const TEXTO_FICHA_NAO_ABERTA = {
  titulo: 'Ficha não aberta',
  texto: 'Para não gerar leitura sem querer, a ficha só abre quando você pedir. Abrir a ficha fica na auditoria.',
};

/**
 * A ficha abre sozinha só quando a pessoa chegou aqui pela busca desta tela ou da barra de cima: navegação normal (não recarregar,
 * não voltar/avançar) vinda de uma página /equipe da mesma origem. Qualquer outro caso mostra o botão "Abrir a ficha".
 */
export function abrirSozinho(tipoNavegacao: unknown, referrer: unknown, origem: string): boolean {
  if (tipoNavegacao !== 'navigate' || typeof referrer !== 'string' || referrer === '') return false;
  try {
    const u = new URL(referrer);
    return u.origin === origem && (u.pathname === '/equipe' || u.pathname.startsWith('/equipe/'));
  } catch {
    return false;
  }
}

export const TEXTO_NADA = {
  titulo: 'Nada encontrado para esse e-mail',
  texto: 'Confira se digitou o e-mail completo ou o id do cliente. A busca não aceita parte do nome.',
};

// ---- Funções puras -----------------------------------------------------------------------------------------------------

const txt = (v: unknown): string => (typeof v === 'string' ? v : '');
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null);
const lista = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

/** Espaços repetidos e quebras viram um espaço só; a API conta o motivo depois de normalizar assim. */
export function normalizarMotivo(bruto: unknown): string {
  return typeof bruto === 'string' ? bruto.split(/\s+/).filter(Boolean).join(' ') : '';
}

export function validarMotivo(bruto: unknown): { ok: boolean; texto: string; mensagem: string } {
  const texto = normalizarMotivo(bruto);
  if (texto.length < MOTIVO_MIN) return { ok: false, texto, mensagem: `Escreva o motivo, de ${MOTIVO_MIN} a ${MOTIVO_MAX} caracteres.` };
  if (texto.length > MOTIVO_MAX) return { ok: false, texto, mensagem: `O motivo passa de ${MOTIVO_MAX} caracteres.` };
  return { ok: true, texto, mensagem: '' };
}

/** Termo da busca: aparado, de 1 a 254 caracteres; vazio ou grande demais = sem busca. Quem decide o que existe é a API. */
export function termoDeBusca(bruto: unknown): string | null {
  if (typeof bruto !== 'string') return null;
  const t = bruto.trim();
  return t.length === 0 || t.length > BUSCA_MAX ? null : t;
}

/** Id da URL (`?cliente=`): só uuid4; qualquer outra coisa (e-mail, texto, caminho) é ignorada. */
export function idDaUrl(busca: string): string | null {
  return idClienteValido(new URLSearchParams(busca).get('cliente'));
}

/** Endereço da ficha: só o id vai para a URL (nunca o e-mail), e só em caminho da própria equipe. */
export function hrefDoCliente(caminho: string, id: string): string | null {
  const uid = idClienteValido(id);
  return uid && /^\/equipe(\/[a-z-]+)*$/.test(caminho) ? `${caminho}?cliente=${uid}` : null;
}

export function areaConfere(sessao: { area: unknown }, area: string): boolean {
  return sessao.area === area;
}

const ISO_INSTANTE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$/;
const ISO_DATA = /^\d{4}-\d{2}-\d{2}$/;

/** `05/12/2026 09:14` em America/Sao_Paulo; vazio se não for um instante ISO com Z. */
export function formatarInstante(iso: unknown): string {
  if (typeof iso !== 'string' || !ISO_INSTANTE.test(iso)) return '';
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return '';
  const partes = new Intl.DateTimeFormat('pt-BR', {
    timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).formatToParts(new Date(t));
  const p = (tipo: string) => partes.find((x) => x.type === tipo)?.value ?? '';
  return `${p('day')}/${p('month')}/${p('year')} ${p('hour')}:${p('minute')}`;
}

/** `AAAA-MM-DD` -> `dd/mm/aaaa`; vazio se não for data. */
export function formatarData(iso: unknown): string {
  if (typeof iso !== 'string' || !ISO_DATA.test(iso)) return '';
  const [a, m, d] = iso.split('-');
  return `${d}/${m}/${a}`;
}

/** Centavos inteiros -> `R$ 1.234,56`; vazio para qualquer outra coisa. */
export function formatarCentavos(c: unknown): string {
  if (typeof c !== 'number' || !Number.isInteger(c) || c < 0) return '';
  const reais = String(Math.trunc(c / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  return `R$ ${reais},${String(c % 100).padStart(2, '0')}`;
}

/** Segundos que o documento ainda pode ficar na tela: de 0 a 60, contados de `validoAte`. Inválido ou vencido = 0 (nunca mostra). */
export function segundosDoDocumento(validoAte: unknown, agoraMs: number): number {
  if (typeof validoAte !== 'string' || !ISO_INSTANTE.test(validoAte)) return 0;
  const resta = Date.parse(validoAte) - agoraMs;
  if (!Number.isFinite(resta) || resta <= 0) return 0;
  return Math.min(DOCUMENTO_SEGUNDOS, Math.ceil(resta / 1000));
}

export interface Pil {
  rotulo: string;
  tom: string;
  forma: string;
}
export interface Campo {
  rotulo: string;
  valor: string;
}
export interface FaturaView {
  vencimento: string;
  valor: string;
  forma: string;
  situacao: Pil;
}
/** MD-2: linha da lista de faturas do Suporte. Só datas e situação; valor e forma não existem aqui. */
export interface QuitacaoFaturaView {
  vencimento: string;
  pagoEm: string;
  situacao: Pil;
}
export interface QuitacaoView {
  campos: Campo[];
  faturas: QuitacaoFaturaView[] | null;
  faturasAviso: string | null;
}
export type IdAcao ='reenviar' | 'sessoes' | 'forma' | 'documento' | 'suspender' | 'reativar' | 'apagar';
export interface AcaoView {
  id: IdAcao;
  rotulo: string;
  ajuda: string;
  estado: 'ativa' | 'desligada';
  reauth: boolean;
  perigo: boolean;
}
export interface FichaView {
  id: string;
  nome: string;
  email: string;
  plano: string;
  situacao: Pil;
  abas: { id: string; rotulo: string }[];
  conta: { campos: Campo[]; documento: { tipo: string; mascarado: string } | null; semDocumento: string | undefined };
  assinatura?: { semAssinatura: boolean; campos: Campo[]; nota: Campo[]; faturas: FaturaView[] | null; faturasAviso: string | null };
  quitacao?: QuitacaoView;
  plugin?: { campos: Campo[]; camposUso?: Campo[] };
  aparelhos: { nome: string; ultimo: string }[];
  historico: { quando: string; texto: string; forma: string }[];
  chamados: { aviso: string };
  acoes: AcaoView[];
}

const SITUACAO_CONTA: Record<string, Pil> = {
  ativa: { rotulo: 'Ativa', tom: 'brand', forma: 'circulo' },
  suspensa: { rotulo: 'Suspensa', tom: 'danger', forma: 'losango' },
};
const SITUACAO_FATURA: Record<string, Pil> = {
  paga: { rotulo: 'Paga', tom: 'brand', forma: 'circulo' },
  pendente: { rotulo: 'Pendente', tom: 'warn', forma: 'triangulo' },
  atrasada: { rotulo: 'Atrasada', tom: 'danger', forma: 'losango' },
  estornada: { rotulo: 'Estornada', tom: 'neutro', forma: 'vazado' },
};
const DESCONHECIDA: Pil = { rotulo: 'Situação desconhecida', tom: 'neutro', forma: 'vazado' };
const FORMA_PAGAMENTO: Record<string, string> = { cartao: 'Cartão', pix: 'Pix', boleto: 'Boleto', outra: 'Outra forma' };
const STATUS_ACESSO: Record<string, string> = {
  ativo: 'Em dia', pendente: 'Primeiro pagamento pendente', cancelado: 'Cancelada', reembolsado: 'Reembolsada', reembolso_em_analise: 'Reembolso em análise',
};
const SITUACAO_QUITACAO: Record<string, string> = {
  em_dia: 'Em dia', pendente: 'Pendente', suspensa: 'Suspensa', cancelada: 'Cancelada', em_analise: 'Reembolso em análise',
  reembolsada: 'Reembolsada', sem_assinatura: 'Sem assinatura',
};
const SEM_PAGAMENTO = 'Sem pagamento';
const FORMA_HISTORICO: Record<string, string> = { normal: 'vazado', atencao: 'triangulo', alerta: 'losango', mudanca: 'circulo' };
const pega = <V>(mapa: Record<string, V>, chave: string): V | undefined => (Object.hasOwn(mapa, chave) ? mapa[chave] : undefined);

const SEM_REGISTRO = 'Sem registro';
const sim = (v: unknown): string => (v === true ? 'Sim' : 'Não');
const so = (campos: Campo[]): Campo[] => campos.filter((c) => c.valor !== '');

function docView(v: unknown): { tipo: string; mascarado: string } | null {
  const o = obj(v);
  if (!o) return null;
  const mascarado = txt(o.mascarado);
  return mascarado ? { tipo: txt(o.tipo) || 'Documento', mascarado } : null;
}

function montarAcoes(dto: FichaDto, suspensa: boolean, temDocumento: boolean): AcaoView[] {
  const liberadas = new Set(lista(dto.acoes).map((a) => txt(obj(a)?.id)).filter(Boolean));
  const reauthDe = (id: string, padrao: boolean): boolean => {
    const a = lista(dto.acoes).map(obj).find((x) => x && x.id === id);
    return typeof a?.reauth === 'boolean' ? a.reauth : padrao;
  };
  const desligada = (id: IdAcao, rotulo: string, perigo = false): AcaoView => ({ id, rotulo, ajuda: AINDA_NAO_LIGADO, estado: 'desligada', reauth: false, perigo });
  const saida: AcaoView[] = [desligada('reenviar', 'Reenviar verificação do e-mail')];
  if (liberadas.has('encerrar_sessoes_cliente')) {
    saida.push({
      id: 'sessoes', rotulo: 'Encerrar sessões', estado: 'ativa', reauth: reauthDe('encerrar_sessoes_cliente', true), perigo: false,
      ajuda: 'Sai de todos os aparelhos. O cliente recebe um e-mail avisando que a equipe encerrou as sessões.',
    });
  }
  if (Object.hasOwn(dto, 'assinatura')) saida.push(desligada('forma', 'Trocar forma de pagamento a pedido'));
  if (liberadas.has('ver_documento_inteiro') && !temDocumento) {
    saida.push({ ...desligada('documento', 'Mostrar documento inteiro'), ajuda: 'Sem documento cadastrado' });
  } else if (liberadas.has('ver_documento_inteiro')) {
    saida.push({
      id: 'documento', rotulo: 'Mostrar documento inteiro', estado: 'ativa', reauth: reauthDe('ver_documento_inteiro', true), perigo: false,
      ajuda: 'Pede motivo, senha e código do app. O documento fica visível por 60 segundos e a leitura entra na auditoria.',
    });
  }
  if (liberadas.has('suspender_reativar_apagar')) {
    // Está na matriz, mas ainda não existe rota: nunca fica ativa.
    saida.push(suspensa ? desligada('reativar', 'Reativar conta') : desligada('suspender', 'Suspender conta', true));
    saida.push(desligada('apagar', 'Apagar conta', true));
  }
  return saida;
}

function montarAssinatura(dto: FichaDto): FichaView['assinatura'] {
  if (!Object.hasOwn(dto, 'assinatura')) return undefined;
  const a = obj(dto.assinatura);
  const nf = obj(dto.notaFiscal);
  const nota: Campo[] = nf ? [
    { rotulo: 'Nome na nota', valor: txt(nf.nome) },
    { rotulo: 'Documento na nota', valor: docView(nf.documento)?.mascarado ?? 'Sem documento cadastrado' },
  ] : [];
  let faturas: FaturaView[] | null = [];
  let faturasAviso: string | null = null;
  if (dto.faturas === null || dto.faturasErro) {
    faturas = null;
    faturasAviso = 'Faturas indisponíveis agora: o Asaas não respondeu. O resto da ficha segue valendo. Abra a ficha de novo daqui a pouco.';
  } else {
    faturas = lista(dto.faturas).map(obj).filter((f): f is Record<string, unknown> => f !== null).map((f) => ({
      vencimento: formatarData(f.vencimento),
      valor: formatarCentavos(f.valorCentavos),
      forma: pega(FORMA_PAGAMENTO, txt(f.forma)) ?? FORMA_PAGAMENTO.outra,
      situacao: pega(SITUACAO_FATURA, txt(f.situacao)) ?? DESCONHECIDA,
    }));
  }
  if (!a) return { semAssinatura: true, campos: [], nota, faturas, faturasAviso };
  const plano = obj(a.plano);
  const valor = formatarCentavos(a.valorCentavos);
  const cartao = a.forma === 'cartao' && txt(a.finalCartao) ? ` final ${txt(a.finalCartao)}` : '';
  const campos: Campo[] = so([
    { rotulo: 'Plano', valor: txt(plano?.nome) },
    { rotulo: 'Valor', valor: valor ? `${valor} por mês` : '' },
    { rotulo: 'Forma', valor: txt(a.forma) ? `${pega(FORMA_PAGAMENTO, txt(a.forma)) ?? FORMA_PAGAMENTO.outra}${cartao}` : '' },
    { rotulo: 'Situação do acesso', valor: pega(STATUS_ACESSO, txt(a.statusAcesso)) ?? (txt(a.statusAcesso) ? DESCONHECIDA.rotulo : '') },
    { rotulo: 'Primeira cobrança paga', valor: formatarData(a.primeiraPagaEm) },
    { rotulo: 'Próxima cobrança', valor: formatarData(a.proximaCobranca) },
    { rotulo: 'Cancelada em', valor: formatarData(a.canceladaEm) },
    { rotulo: 'Acesso até', valor: formatarData(a.acessoAte) },
    { rotulo: 'Reembolsada em', valor: formatarData(a.reembolsoEm) },
  ]);
  campos.push({ rotulo: 'Histórico de planos', valor: AINDA_NAO_LIGADO });
  return { semAssinatura: false, campos, nota, faturas, faturasAviso };
}

/** MD-2: situação de pagamento do Suporte. Sem a chave `quitacao` (Financeiro e Admin) não há seção. Valor e forma não existem aqui. */
function montarQuitacao(dto: FichaDto): QuitacaoView | undefined {
  const q = Object.hasOwn(dto, 'quitacao') ? obj(dto.quitacao) : null;
  if (!q) return undefined;
  const situacao = txt(q.situacao);
  const campos: Campo[] = so([
    { rotulo: 'Situação do pagamento', valor: situacao ? (pega(SITUACAO_QUITACAO, situacao) ?? DESCONHECIDA.rotulo) : '' },
    { rotulo: 'Próxima cobrança', valor: formatarData(q.proximaCobranca) },
    { rotulo: 'Último pagamento', valor: formatarData(q.ultimoPagamentoEm) },
  ]);
  if (q.faturas === null || q.faturasErro) {
    return { campos, faturas: null, faturasAviso: 'Faturas indisponíveis agora: o Asaas não respondeu. O resto da ficha segue valendo. Abra a ficha de novo daqui a pouco.' };
  }
  const faturas = lista(q.faturas).map(obj).filter((f): f is Record<string, unknown> => f !== null).map((f) => ({
    vencimento: formatarData(f.vencimento),
    pagoEm: formatarData(f.pagoEm) || SEM_PAGAMENTO,
    situacao: pega(SITUACAO_FATURA, txt(f.situacao)) ?? DESCONHECIDA,
  }));
  return { campos, faturas, faturasAviso: null };
}

/** Resposta da API -> o que a tela mostra. Cada campo é tratado como não confiável: tipo errado vira vazio, nunca erro. */
export function montarFicha(dto: FichaDto): FichaView {
  const c = obj(dto?.conta) ?? {};
  const situacaoCod = txt(c.situacao) === 'suspensa' ? 'suspensa' : 'ativa';
  const plano = obj(dto?.plano);
  const desde = formatarInstante(c.criadoEm).slice(0, 10);
  const suspensaEm = formatarInstante(c.suspensaEm).slice(0, 10);
  const documento = docView(c.documento);
  // MD-2: o Suporte recebe `conta` SEM a chave `documento` (a chave nula é conta sem documento, que continua dizendo isso).
  const veDocumento = Object.hasOwn(c, 'documento');
  const quitacao = montarQuitacao(dto ?? {});
  const plugin = obj(dto?.plugin);
  const uso = obj(dto?.pluginUso);
  const dias = typeof uso?.diasEntrePrimeiraEUltima === 'number' && Number.isFinite(uso.diasEntrePrimeiraEUltima) ? uso.diasEntrePrimeiraEUltima : null;
  const assinatura = montarAssinatura(dto ?? {});
  const view: FichaView = {
    id: txt(c.id),
    nome: txt(c.nome),
    email: txt(c.email),
    plano: plano && txt(plano.nome) ? `Plano ${txt(plano.nome)}` : 'Sem plano',
    situacao: SITUACAO_CONTA[situacaoCod],
    abas: [],
    conta: {
      campos: [
        { rotulo: 'Cliente desde', valor: desde || SEM_REGISTRO },
        { rotulo: 'Último acesso', valor: formatarInstante(c.ultimoAcesso) || SEM_REGISTRO },
        { rotulo: 'Situação da conta', valor: situacaoCod === 'suspensa' ? (suspensaEm ? `Suspensa desde ${suspensaEm}` : 'Suspensa') : 'Ativa' },
      ],
      documento,
      semDocumento: documento || !veDocumento ? undefined : 'Sem documento cadastrado',
    },
    aparelhos: lista(dto?.aparelhos).map(obj).filter((a): a is Record<string, unknown> => a !== null).map((a) => ({
      nome: txt(a.nome) || 'Aparelho', ultimo: formatarInstante(a.ultimoUso) || SEM_REGISTRO,
    })),
    historico: lista(dto?.historico).map(obj).filter((h): h is Record<string, unknown> => h !== null).map((h) => ({
      quando: formatarInstante(h.quando), texto: txt(h.texto) || 'Evento da conta', forma: pega(FORMA_HISTORICO, txt(h.categoria)) ?? 'vazado',
    })),
    chamados: { aviso: AINDA_NAO_LIGADO },
    acoes: montarAcoes(dto ?? {}, situacaoCod === 'suspensa', documento !== null),
  };
  if (assinatura) view.assinatura = assinatura;
  if (quitacao) view.quitacao = quitacao;
  if (plugin || uso) {
    const ias = lista(plugin?.ias).filter((i): i is string => typeof i === 'string' && i !== '');
    view.plugin = {
      campos: plugin ? [
        { rotulo: 'Plugin', valor: plugin.ativo === true ? 'Ativo' : 'Inativo' },
        { rotulo: 'Baixou', valor: sim(plugin.baixou) },
        { rotulo: 'Conectou', valor: sim(plugin.conectou) },
        { rotulo: 'Última conexão', valor: formatarInstante(plugin.ultimaConexao) || SEM_REGISTRO },
        { rotulo: 'IAs usadas', valor: ias.length ? ias.join(', ') : 'Nenhuma' },
      ] : [],
    };
    if (uso) {
      view.plugin.camposUso = [
        { rotulo: 'Perguntas feitas', valor: typeof uso.perguntas === 'number' ? String(uso.perguntas) : SEM_REGISTRO },
        { rotulo: 'Dias entre a primeira e a última conexão', valor: dias === null ? SEM_REGISTRO : (Math.round(dias * 10) / 10).toString().replace('.', ',') },
      ];
    }
  }
  view.abas = [
    { id: 'conta', rotulo: 'Conta' },
    ...(view.assinatura ? [{ id: 'assinatura', rotulo: 'Assinatura' }] : []),
    ...(view.quitacao ? [{ id: 'pagamento', rotulo: 'Pagamento' }] : []),
    ...(view.plugin ? [{ id: 'plugin', rotulo: 'Plugin' }] : []),
    { id: 'aparelhos', rotulo: 'Aparelhos' },
    { id: 'chamados', rotulo: 'Chamados' },
    { id: 'historico', rotulo: 'Histórico' },
  ];
  return view;
}

export type ResultadoBusca = { tipo: 'achou'; id: string } | { tipo: 'nada' } | { tipo: 'erro'; erro: ErroApi };

/** Busca por POST (o termo vai no corpo). Usada pela tela e pela barra de cima. */
export async function buscarPorTermo(base: string, termo: string, buscar: typeof fetch = fetch): Promise<ResultadoBusca> {
  const r = await buscarCliente(base, termo, buscar);
  if (!r.ok) return { tipo: 'erro', erro: r.erro };
  const c = obj(r.dados.cliente);
  if (!c) return { tipo: 'nada' };
  const id = idClienteValido(c.id);
  return id ? { tipo: 'achou', id } : { tipo: 'erro', erro: lerErro(200, null) };
}

// ---- DOM ---------------------------------------------------------------------------------------------------------------------

type Atributos = Record<string, string>;

function no<K extends keyof HTMLElementTagNameMap>(tag: K, classe?: string, texto?: string, attrs?: Atributos): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (classe) e.className = classe;
  if (texto !== undefined) e.textContent = texto;
  if (attrs) for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
}

function pilula(p: Pil): HTMLElement {
  const e = no('span', 'eq-pil', undefined, { 'data-tom': p.tom });
  e.append(no('span', 'eq-pil-m', undefined, { 'data-forma': p.forma, 'aria-hidden': 'true' }), document.createTextNode(p.rotulo));
  return e;
}

function listaDeCampos(campos: Campo[]): HTMLElement {
  const dl = no('dl', 'eq-ficha');
  for (const c of campos) {
    const dd = no('dd');
    dd.append(no('span', 'eq-livre', c.valor));
    dl.append(no('dt', undefined, c.rotulo), dd);
  }
  return dl;
}

function painel(grupo: string, id: string, ativo: boolean): HTMLElement {
  return no('div', 'eq-fc-painel', undefined, { role: 'tabpanel', id: `${grupo}-p-${id}`, 'aria-labelledby': `${grupo}-a-${id}`, tabindex: '0', ...(ativo ? {} : { hidden: '' }) });
}

function tabelaDeFaturas(nome: string, faturas: FaturaView[]): HTMLElement {
  const wrap = no('div', 'eq-tab-wrap', undefined, { role: 'region', 'aria-label': `Rolagem: Faturas de ${nome}`, tabindex: '0' });
  const tab = no('table', 'eq-tab');
  tab.append(no('caption', undefined, `Faturas de ${nome}`));
  const cab = no('tr');
  for (const r of ['Vencimento', 'Valor', 'Forma', 'Situação']) cab.append(no('th', undefined, r, { scope: 'col' }));
  const cabeca = no('thead');
  cabeca.append(cab);
  tab.append(cabeca);
  const corpo = no('tbody');
  for (const f of faturas) {
    const tr = no('tr');
    const celulas: [string, string | HTMLElement][] = [['Vencimento', f.vencimento], ['Valor', f.valor], ['Forma', f.forma], ['Situação', pilula(f.situacao)]];
    for (const [rotulo, v] of celulas) {
      const td = no('td', undefined, undefined, { 'data-rotulo': rotulo });
      if (typeof v === 'string') td.textContent = v;
      else td.append(v);
      tr.append(td);
    }
    corpo.append(tr);
  }
  tab.append(corpo);
  wrap.append(tab);
  return wrap;
}

/** MD-2: faturas do Suporte, só vencimento, pago em e situação. Tudo por `textContent`. */
function tabelaDeQuitacao(nome: string, faturas: QuitacaoFaturaView[]): HTMLElement {
  const wrap = no('div', 'eq-tab-wrap', undefined, { role: 'region', 'aria-label': `Rolagem: Faturas de ${nome}`, tabindex: '0' });
  const tab = no('table', 'eq-tab');
  tab.append(no('caption', undefined, `Faturas de ${nome}`));
  const cab = no('tr');
  for (const r of ['Vencimento', 'Pago em', 'Situação']) cab.append(no('th', undefined, r, { scope: 'col' }));
  const cabeca = no('thead');
  cabeca.append(cab);
  tab.append(cabeca);
  const corpo = no('tbody');
  for (const f of faturas) {
    const tr = no('tr');
    const celulas: [string, string | HTMLElement][] = [['Vencimento', f.vencimento], ['Pago em', f.pagoEm], ['Situação', pilula(f.situacao)]];
    for (const [rotulo, v] of celulas) {
      const td = no('td', undefined, undefined, { 'data-rotulo': rotulo });
      if (typeof v === 'string') td.textContent = v;
      else td.append(v);
      tr.append(td);
    }
    corpo.append(tr);
  }
  tab.append(corpo);
  wrap.append(tab);
  return wrap;
}

interface Retorno {
  fechar: boolean;
  mensagem?: string;
}

export function iniciarClientesReal(): void {
  const raiz = document.querySelector<HTMLElement>('[data-eq-clientes-real]');
  const base = baseDoAmbiente();
  if (!raiz || !base) return;
  const area = raiz.getAttribute('data-area') === 'admin' ? 'admin' : 'suporte';
  const caminho = raiz.getAttribute('data-caminho') ?? '';
  const q = <T extends HTMLElement>(sel: string): T => raiz.querySelector<T>(sel) as T;
  const form = q<HTMLFormElement>('form[data-cr="busca"]');
  const campo = q<HTMLInputElement>('input[data-cr="termo"]');
  const botaoBusca = q<HTMLButtonElement>('button[data-cr="buscar"]');
  const msg = q<HTMLElement>('[data-cr="msg"]');
  const caixaEstado = q<HTMLElement>('[data-cr="estado"]');
  const caixaFicha = q<HTMLElement>('[data-cr="ficha"]');
  const modeloEstado = q<HTMLTemplateElement>('template[data-eq-real-estado]');
  const modeloFicha = q<HTMLTemplateElement>('template[data-eq-real-ficha]');
  const dlgMotivo = q<HTMLDialogElement>('#cr-dlg-motivo');
  const dlgReauth = q<HTMLDialogElement>('#cr-dlg-reauth');
  let sessao: Eu | null = null;
  let clienteId: string | null = null;
  let nomeCliente = '';
  let mascara = '';
  let temporizador: number | undefined;
  let confirmarMotivo: ((motivo: string) => Promise<Retorno>) | null = null;
  let ocupado = false;

  const irParaEntrar = (e: ErroApi): boolean => {
    if (e.status !== 401) return false;
    location.replace('/equipe/entrar');
    return true;
  };

  const mostrarEstado = (tipo: 'vazio' | 'carregando' | 'erro' | 'sem-permissao', titulo: string, texto: string): void => {
    const molde = modeloEstado.content.firstElementChild?.cloneNode(true) as HTMLElement | undefined;
    if (!molde) return;
    molde.setAttribute('data-tipo', tipo);
    molde.setAttribute('role', tipo === 'erro' ? 'alert' : 'status');
    if (tipo === 'carregando') molde.setAttribute('aria-busy', 'true');
    molde.querySelector<HTMLElement>('[data-cr="estado-titulo"]')!.textContent = titulo;
    molde.querySelector<HTMLElement>('[data-cr="estado-texto"]')!.textContent = texto;
    const esq = molde.querySelector<HTMLElement>('[data-cr="esqueleto"]');
    if (esq) esq.hidden = tipo !== 'carregando';
    caixaEstado.replaceChildren(molde);
  };

  const anunciar = (tom: 'ok' | 'erro', texto: string): void => {
    const regiao = q<HTMLElement>('[data-eq-resultados]');
    const molde = raiz.querySelector<HTMLTemplateElement>('template[data-eq-modelo-resultado]')?.content.firstElementChild?.cloneNode(true) as HTMLElement | undefined;
    if (!molde) return;
    molde.dataset.tom = tom;
    molde.querySelector<HTMLElement>('[data-eq-resultado-texto]')!.textContent = texto;
    regiao.append(molde);
  };

  // ---- documento inteiro: só na resposta do POST; some em validoAte ---------------------------------------------------------
  function ocultarDocumento(): void {
    if (temporizador !== undefined) window.clearTimeout(temporizador);
    temporizador = undefined;
    const alvo = raiz.querySelector<HTMLElement>('[data-cr="doc-texto"]');
    if (alvo) alvo.textContent = mascara;
    const bt = raiz.querySelector<HTMLButtonElement>('[data-cr="doc-ocultar"]');
    if (bt) bt.hidden = true;
    const aviso = raiz.querySelector<HTMLElement>('[data-cr="doc-aviso"]');
    if (aviso && aviso.textContent) aviso.textContent = 'Documento oculto de novo.';
  }

  function exibirDocumento(documento: string, validoAte: string): boolean {
    const alvo = raiz.querySelector<HTMLElement>('[data-cr="doc-texto"]');
    const segundos = segundosDoDocumento(validoAte, Date.now());
    if (!alvo || segundos === 0 || !documento) return false;
    alvo.textContent = documento;
    const bt = raiz.querySelector<HTMLButtonElement>('[data-cr="doc-ocultar"]');
    if (bt) bt.hidden = false;
    const aviso = raiz.querySelector<HTMLElement>('[data-cr="doc-aviso"]');
    if (aviso) aviso.textContent = `Documento visível por ${segundos} segundos. Depois some sozinho.`;
    if (temporizador !== undefined) window.clearTimeout(temporizador);
    temporizador = window.setTimeout(ocultarDocumento, segundos * 1000);
    return true;
  }

  // ---- ações ------------------------------------------------------------------------------------------------------------------
  // D-15 (PLAN-014): toda ação que muda algo pede a senha e um código do app. A ação sai UMA vez, de dentro do diálogo de confirmação, com
  // `confirmacao` no mesmo corpo; erro da confirmação deixa o diálogo aberto para o próximo código, e o resto volta para o diálogo do motivo.
  async function encerrar(motivo: string): Promise<Retorno> {
    const id = clienteId;
    if (!id) return { fechar: false, mensagem: 'Abra uma ficha primeiro.' };
    const saida: { r?: Resultado<EncerradasDto> } = {};
    const confirmou = await pedirReauth(dlgReauth, q<HTMLElement>('[data-cr="m-enviar"]'), textoDaConfirmacao(`encerrar as sessões de ${nomeCliente}`), async (confirmacao) => {
      saida.r = await encerrarSessoes(base!, id, motivo, confirmacao);
      return desfechoDoResultado(saida.r);
    });
    if (!confirmou) return { fechar: false, mensagem: 'Confirmação cancelada. Nenhuma sessão foi encerrada.' };
    const r = saida.r;
    if (!r) return { fechar: false, mensagem: MSG_PADRAO };
    if (!r.ok) {
      if (irParaEntrar(r.erro)) return { fechar: true };
      return { fechar: false, mensagem: r.erro.mensagem };
    }
    const n = Number.isInteger(r.dados.encerradas) ? r.dados.encerradas : 0;
    anunciar('ok', n === 0
      ? 'Nenhuma sessão estava aberta. Nada foi enviado ao cliente. Fica na auditoria.'
      : `${n === 1 ? '1 sessão encerrada' : `${n} sessões encerradas`} e o cliente foi avisado por e-mail. Fica na auditoria.`);
    return { fechar: true };
  }

  async function mostrarDocumento(motivo: string): Promise<Retorno> {
    const id = clienteId;
    if (!id) return { fechar: false, mensagem: 'Abra uma ficha primeiro.' };
    // D-15: o POST sai de dentro do diálogo de confirmação, com a senha e o código no mesmo corpo (não há mais janela de reautenticação).
    const saida: { r?: Resultado<DocumentoDto> } = {};
    const confirmou = await pedirReauth(dlgReauth, q<HTMLElement>('[data-cr="m-enviar"]'), textoDaConfirmacao(`mostrar o documento de ${nomeCliente}`), async (confirmacao) => {
      saida.r = await documentoCliente(base!, id, motivo, confirmacao);
      return desfechoDoResultado(saida.r);
    });
    if (!confirmou) return { fechar: false, mensagem: 'Confirmação cancelada. Nada foi mostrado.' };
    const r = saida.r;
    if (!r) return { fechar: false, mensagem: MSG_PADRAO };
    if (!r.ok) {
      if (irParaEntrar(r.erro)) return { fechar: true };
      return { fechar: false, mensagem: r.erro.mensagem };
    }
    if (exibirDocumento(txt(r.dados.documento), txt(r.dados.validoAte))) anunciar('ok', 'Documento mostrado por até 60 segundos. A leitura fica na auditoria.');
    else anunciar('erro', MSG_DOCUMENTO_NAO_MOSTRADO);
    return { fechar: true };
  }

  function abrirMotivo(titulo: string, verbo: string, gatilho: HTMLElement, aoEnviar: (motivo: string) => Promise<Retorno>): void {
    if (ocupado || dlgMotivo.open) return;
    confirmarMotivo = aoEnviar;
    // QA-112: uma mensagem de uma ação anterior nunca aparece no diálogo da ação seguinte.
    const antiga = dlgMotivo.querySelector<HTMLElement>('[data-eq-msg]');
    if (antiga) antiga.textContent = '';
    q<HTMLElement>('[data-cr="m-titulo"]').textContent = titulo;
    q<HTMLElement>('[data-cr="m-enviar"]').textContent = verbo;
    abrirDialogo(dlgMotivo, gatilho);
  }

  // Durante o envio o diálogo não fecha (QA-110): o fundo (dialogo.ts) respeita aria-busy, × e Cancelar ficam desligados e o
  // Esc é recusado no "cancel" abaixo.
  function definirOcupadoMotivo(sim: boolean): void {
    ocupado = sim;
    if (sim) dlgMotivo.setAttribute('aria-busy', 'true');
    else dlgMotivo.removeAttribute('aria-busy');
    q<HTMLButtonElement>('[data-cr="m-enviar"]').disabled = sim;
    dlgMotivo.querySelectorAll<HTMLButtonElement>('[data-eq-fechar]').forEach((b) => (b.disabled = sim));
  }

  function limparMotivo(): void {
    const t = dlgMotivo.querySelector<HTMLTextAreaElement>('textarea[name="motivo"]');
    if (t) t.value = '';
    const c = dlgMotivo.querySelector<HTMLElement>('[data-eq-contador]');
    if (c) c.textContent = `0/${MOTIVO_MAX} · mínimo ${MOTIVO_MIN}`;
  }

  const formMotivo = q<HTMLFormElement>('form[data-cr="m-form"]');
  formMotivo.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    if (ocupado || !confirmarMotivo) return;
    const msgM = formMotivo.querySelector<HTMLElement>('[data-eq-msg]')!;
    const v = validarMotivo(formMotivo.querySelector<HTMLTextAreaElement>('textarea[name="motivo"]')?.value);
    if (!v.ok) {
      msgM.textContent = v.mensagem;
      return;
    }
    msgM.textContent = '';
    const acao = confirmarMotivo;
    definirOcupadoMotivo(true);
    let fechar = false;
    try {
      const r = await acao(v.texto);
      // QA-112: só escreve se o diálogo continua aberto e ainda é o desta mesma ação.
      if (r.mensagem && dlgMotivo.open && confirmarMotivo === acao) msgM.textContent = r.mensagem;
      fechar = r.fechar;
    } finally {
      definirOcupadoMotivo(false);
    }
    if (fechar && dlgMotivo.open && confirmarMotivo === acao) dlgMotivo.close();
  });

  dlgMotivo.addEventListener('cancel', (ev) => {
    if (ocupado) ev.preventDefault();
  });
  // Fechar por qualquer caminho (Enviar, ×, Cancelar, Esc, fundo) zera o motivo e esquece a ação: nada passa para a próxima.
  dlgMotivo.addEventListener('close', () => {
    limparMotivo();
    const m = dlgMotivo.querySelector<HTMLElement>('[data-eq-msg]');
    if (m) m.textContent = '';
    confirmarMotivo = null;
  });

  // ---- ficha ----------------------------------------------------------------------------------------------------------------------
  function desenharFicha(v: FichaView): void {
    const molde = modeloFicha.content.firstElementChild?.cloneNode(true) as HTMLElement | undefined;
    if (!molde) return;
    nomeCliente = v.nome;
    mascara = v.conta.documento?.mascarado ?? '';
    const campoDe = (nome: string) => molde.querySelector<HTMLElement>(`[data-cr="${nome}"]`)!;
    campoDe('nome').textContent = v.nome;
    campoDe('plano').textContent = v.plano;
    campoDe('situacao').append(pilula(v.situacao));
    campoDe('email').textContent = v.email;
    campoDe('id').textContent = v.id;
    molde.setAttribute('data-eq-cliente-id', v.id);
    const lista_ = campoDe('lista');
    const paineis = campoDe('paineis');
    const g = 'cr';
    v.abas.forEach((a, i) => {
      lista_.append(no('button', 'eq-aba', a.rotulo, {
        type: 'button', role: 'tab', id: `${g}-a-${a.id}`, 'aria-controls': `${g}-p-${a.id}`, 'aria-selected': i === 0 ? 'true' : 'false', tabindex: i === 0 ? '0' : '-1',
      }));
    });
    // Conta
    const pConta = painel(g, 'conta', true);
    const dl = listaDeCampos([]);
    // MD-2: papel que não vê o documento (a API não manda a chave) não ganha nem a linha "Sem documento cadastrado".
    if (v.conta.documento || v.conta.semDocumento !== undefined) {
      const docTipo = v.conta.documento?.tipo ?? 'Documento';
      dl.append(no('dt', undefined, docTipo));
      const dd = no('dd');
      if (v.conta.documento) {
        const caixa = no('span', 'eq-documento');
        caixa.append(no('span', 'eq-mono', v.conta.documento.mascarado, { 'data-cr': 'doc-texto' }));
        const oc = no('button', 'eq-bt', 'Ocultar agora', { type: 'button', 'data-cr': 'doc-ocultar' });
        oc.hidden = true;
        oc.addEventListener('click', ocultarDocumento);
        caixa.append(oc, no('span', 'eq-nota', '', { role: 'status', 'aria-live': 'polite', 'data-cr': 'doc-aviso' }));
        dd.append(caixa);
      } else {
        dd.append(no('span', 'eq-livre', v.conta.semDocumento ?? ''));
      }
      dl.append(dd);
    }
    for (const c of v.conta.campos) {
      const d = no('dd');
      d.append(no('span', 'eq-livre', c.valor));
      dl.append(no('dt', undefined, c.rotulo), d);
    }
    pConta.append(dl);
    paineis.append(pConta);
    // Assinatura
    if (v.assinatura) {
      const p = painel(g, 'assinatura', false);
      p.append(no('h4', 'eq-fc-sub', 'Assinatura e faturas'));
      if (v.assinatura.semAssinatura) p.append(no('p', 'eq-nota', 'Este cliente não tem assinatura.'));
      else p.append(listaDeCampos(v.assinatura.campos));
      if (v.assinatura.nota.length) {
        p.append(no('h4', 'eq-fc-sub', 'Dados da nota fiscal'), listaDeCampos(v.assinatura.nota));
      }
      if (v.assinatura.faturas === null) p.append(no('p', 'eq-msg', v.assinatura.faturasAviso ?? '', { role: 'status' }));
      else if (v.assinatura.faturas.length === 0) p.append(no('p', 'eq-nota', 'Nenhuma fatura deste cliente.'));
      else p.append(tabelaDeFaturas(v.nome, v.assinatura.faturas));
      paineis.append(p);
    }
    // Situação de pagamento (MD-2, só o Suporte)
    if (v.quitacao) {
      const p = painel(g, 'pagamento', false);
      p.append(no('h4', 'eq-fc-sub', 'Situação de pagamento'));
      if (v.quitacao.campos.length) p.append(listaDeCampos(v.quitacao.campos));
      if (v.quitacao.faturas === null) p.append(no('p', 'eq-msg', v.quitacao.faturasAviso ?? '', { role: 'status' }));
      else if (v.quitacao.faturas.length === 0) p.append(no('p', 'eq-nota', 'Nenhuma fatura deste cliente.'));
      else p.append(tabelaDeQuitacao(v.nome, v.quitacao.faturas));
      paineis.append(p);
    }
    // Plugin
    if (v.plugin) {
      const p = painel(g, 'plugin', false);
      p.append(listaDeCampos([...v.plugin.campos, ...(v.plugin.camposUso ?? [])]));
      paineis.append(p);
    }
    // Aparelhos
    const pAp = painel(g, 'aparelhos', false);
    if (v.aparelhos.length === 0) pAp.append(no('p', 'eq-nota', 'Nenhum aparelho conectado.'));
    else {
      const ul = no('ul', 'eq-fc-lista');
      for (const a of v.aparelhos) {
        const li = no('li');
        li.append(no('span', 'eq-livre', a.nome), document.createTextNode(' '), no('span', 'eq-nota', `· último acesso ${a.ultimo}`));
        ul.append(li);
      }
      pAp.append(ul);
    }
    paineis.append(pAp);
    // Chamados (PLAN-016)
    const pCh = painel(g, 'chamados', false);
    pCh.append(no('p', 'eq-nota', `${v.chamados.aviso}: os chamados do cliente chegam com a tela de Chamados real.`));
    paineis.append(pCh);
    // Histórico
    const pHi = painel(g, 'historico', false);
    if (v.historico.length === 0) pHi.append(no('p', 'eq-nota', 'Nenhum evento registrado.'));
    else {
      const ol = no('ol', 'eq-linha-tempo');
      for (const h of v.historico) {
        const li = no('li');
        li.append(no('span', 'eq-pil-m', undefined, { 'data-forma': h.forma, 'aria-hidden': 'true' }), no('time', 'eq-mono', h.quando), no('span', 'eq-livre', h.texto));
        ol.append(li);
      }
      pHi.append(ol);
    }
    paineis.append(pHi);
    // Ações
    const ul = campoDe('acoes');
    for (const a of v.acoes) {
      const li = no('li');
      const bt = no('button', a.perigo ? 'eq-bt perigo' : 'eq-bt', a.rotulo, { type: 'button', 'aria-describedby': `cr-aj-${a.id}`, 'data-cr-acao': a.id });
      if (a.estado === 'desligada') {
        bt.disabled = true;
        bt.setAttribute('aria-disabled', 'true');
      } else if (a.id === 'sessoes') {
        bt.addEventListener('click', () => abrirMotivo(`Encerrar as sessões de ${nomeCliente}`, 'Encerrar sessões', bt, encerrar));
      } else if (a.id === 'documento') {
        bt.addEventListener('click', () => abrirMotivo(`Mostrar o documento de ${nomeCliente}`, 'Continuar', bt, mostrarDocumento));
      }
      li.append(bt, document.createTextNode(' '), no('span', 'eq-nota', a.ajuda, { id: `cr-aj-${a.id}` }));
      ul.append(li);
    }
    caixaEstado.replaceChildren();
    caixaFicha.replaceChildren(molde);
    iniciarAbas();
    iniciarFichasCliente();
    if (area === 'suporte' && sessao?.papel === 'admin' && !v.acoes.some((a) => a.id === 'documento')) {
      anunciar('ok', 'Mostrar o documento inteiro e suspender a conta ficam na área Admin. Entre nela para usar.');
    }
  }

  async function abrirFicha(id: string): Promise<void> {
    clienteId = id;
    caixaFicha.replaceChildren();
    mostrarEstado('carregando', 'Carregando a ficha', 'Abrir a ficha fica na auditoria.');
    const r = await fichaCliente(base!, id);
    if (!r.ok) {
      if (irParaEntrar(r.erro)) return;
      if (r.erro.status === 404) return mostrarEstado('vazio', 'Cliente não encontrado', r.erro.mensagem);
      if (r.erro.status === 403) return mostrarEstado('sem-permissao', 'Sem permissão', r.erro.mensagem);
      return mostrarEstado('erro', 'Não foi possível abrir a ficha', r.erro.mensagem);
    }
    desenharFicha(montarFicha(r.dados));
  }

  async function aoBuscar(ev: Event): Promise<void> {
    ev.preventDefault();
    if (ocupado) return;
    const termo = termoDeBusca(campo.value);
    if (!termo) {
      msg.textContent = 'Digite o e-mail inteiro ou o id do cliente.';
      return;
    }
    msg.textContent = '';
    ocupado = true;
    botaoBusca.disabled = true;
    try {
      const r = await buscarPorTermo(base!, termo);
      campo.value = '';
      if (r.tipo === 'achou') {
        const destino = hrefDoCliente(caminho, r.id);
        if (destino) location.assign(destino);
        else mostrarEstado('erro', 'Não foi possível abrir a ficha', 'Endereço da tela inválido.');
      } else if (r.tipo === 'nada') {
        caixaFicha.replaceChildren();
        mostrarEstado('vazio', TEXTO_NADA.titulo, TEXTO_NADA.texto);
      } else if (!irParaEntrar(r.erro)) {
        mostrarEstado('erro', 'Não foi possível buscar', r.erro.mensagem);
      }
    } finally {
      ocupado = false;
      botaoBusca.disabled = false;
    }
  }

  // O documento e a senha digitada não sobrevivem a sair da página nem à volta pelo cache de navegação (o timer só pausa lá).
  const esconderTudo = (): void => {
    ocultarDocumento();
    if (dlgReauth.open) dlgReauth.close();
  };
  window.addEventListener('pagehide', esconderTudo);
  window.addEventListener('pageshow', (ev) => {
    if (ev.persisted) esconderTudo();
  });

  form.hidden = true;
  mostrarEstado('carregando', 'Confirmando a sessão', 'Um instante.');
  void eu(base).then((r) => {
    if (!r.ok) {
      if (irParaEntrar(r.erro)) return;
      return mostrarEstado('erro', 'Sessão não confirmada', r.erro.mensagem);
    }
    sessao = r.dados;
    if (!areaConfere(sessao, area)) {
      return mostrarEstado('sem-permissao', 'Esta tela é de outra área', `Esta tela é da área ${area === 'admin' ? 'Admin' : 'Suporte'}. Entre nessa área para usá-la.`);
    }
    if (!sessao.acoes.includes('buscar_cliente')) {
      return mostrarEstado('sem-permissao', 'Seu papel não abre esta tela', 'A busca de clientes não está liberada para o seu papel.');
    }
    iniciarDialogos();
    form.hidden = false;
    caixaEstado.replaceChildren();
    form.addEventListener('submit', (ev) => void aoBuscar(ev));
    const id = idDaUrl(location.search);
    if (!id) return;
    const nav = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined;
    if (abrirSozinho(nav?.type, document.referrer, location.origin)) return void abrirFicha(id);
    // Recarregar, voltar, link de fora ou sem origem: nenhuma leitura auditada sem um clique.
    mostrarEstado('vazio', TEXTO_FICHA_NAO_ABERTA.titulo, TEXTO_FICHA_NAO_ABERTA.texto);
    const abrir = no('button', 'eq-bt principal', 'Abrir a ficha', { type: 'button' });
    abrir.addEventListener('click', () => {
      abrir.disabled = true;
      void abrirFicha(id);
    });
    caixaEstado.append(abrir);
  });
}
