/**
 * Tela de Reembolsos em modo real (PLAN-012, C7, tela 7): modelo de tela puro (resposta da API -> visão), a decisão com uma
 * `Idempotency-Key` por diálogo e a aplicação no DOM. O modo de exemplo (sem `PUBLIC_EQUIPE_API_URL`) não passa por este arquivo.
 *
 * - Quem fala com a API é o navegador, por `equipe-api.ts` (`credentials: 'include'`). Cada leitura (fila, detalhe) é um clique da
 *   pessoa e fica na auditoria da API: nada de polling, de leitura antecipada nem de repetição automática.
 * - Tudo o que vem da API entra no DOM só por `textContent` (ou nó de texto); nenhum HTML é escrito. O questionário do cliente é TEXTO.
 *   O que o papel não vê não vem na resposta e, portanto, não aparece (bloco ausente continua ausente). Nada vai para armazenamento
 *   do navegador, URL ou log.
 * - Decisão: a chave (`crypto.randomUUID()`) nasce ao ABRIR o diálogo e morre ao fechá-lo. O mesmo diálogo reenvia sempre a mesma
 *   chave (depois de rede caída, em "Conferir de novo"); um diálogo novo tem chave nova. Nenhum POST é repetido sozinho.
 * - D-15 (PLAN-014): cada tentativa de decisão pede a senha e um código novo do app num diálogo próprio e leva `confirmacao` no corpo do
 *   MESMO pedido (a confirmação fica fora do hash da chave). "Conferir de novo" também pede de novo. Não há janela de reautenticação.
 * - MD-10 (decisão do dono, 07/12/2026, desvio do plano, que dizia "recusar só no computador"): APROVAR e RECUSAR só no computador,
 *   a partir de 768 px (o ponto de corte da tela 11). Abaixo disso a fila e o detalhe continuam visíveis, os dois botões nem são
 *   criados e a tela diz "Decida no computador.". É só interface: o servidor não sabe do aparelho e nada aqui olha User-Agent.
 */
import {
  MSG_NAO_CONFIRMADO,
  MSG_NAO_ENVIADO,
  baseDoAmbiente,
  decidirReembolso,
  detalheReembolso,
  eu,
  filaReembolsos,
  idClienteValido,
  idPedidoValido,
  novaChaveDeDecisao,
  type AbaFila,
  type AcaoDecisao,
  type CorpoDecisao,
  type DecisaoDto,
  type DetalheDto,
  type ErroApi,
  type Eu,
  type FilaDto,
  type ItemFilaDto,
  type MotivoRecusaId,
  type Resultado,
} from '../equipe-api.ts';
import { proximaAba } from './abas.ts';
import { formatarCentavos, formatarData, formatarInstante, validarMotivo } from './clientes-real.ts';
import { abrirDialogo, iniciarDialogos } from './dialogo.ts';
import { pedirReauth, textoDaConfirmacao } from './reauth-real.ts';
import { MSG_ESCOLHA_MOTIVO, textoDia } from './reembolsos.ts';

// ---- MD-10: aprovar e recusar só no computador --------------------------------------------------------------------------------

export const LARGURA_MINIMA_DECISAO = 768;
export const MEDIA_DECISAO = `(min-width: ${LARGURA_MINIMA_DECISAO}px)`;
export const TEXTO_SO_NO_COMPUTADOR = 'Decida no computador.';

/** A largura (em px) comporta decidir? Só número finito a partir de 768; qualquer outra coisa não. */
export function decisaoNoComputador(largura: unknown): boolean {
  return typeof largura === 'number' && Number.isFinite(largura) && largura >= LARGURA_MINIMA_DECISAO;
}

/**
 * A largura ATUAL do navegador comporta decidir? Usa a mesma consulta de mídia do CSS. Sem `matchMedia` num navegador, falha fechada
 * (não decide). Fora de um navegador (testes em Node) não há largura a conferir.
 */
export function larguraAtualServe(): boolean {
  if (typeof window === 'undefined') return true;
  return typeof window.matchMedia === 'function' && window.matchMedia(MEDIA_DECISAO).matches;
}

// ---- Textos fixos --------------------------------------------------------------------------------------------------------------

export const TEXTO_FRASE_USO = 'O uso do plugin é só contexto: não é motivo para recusar dentro dos 7 dias.';
export const TEXTO_SEM_APROVACAO_AUTOMATICA = 'Sem aprovação automática: este pedido só sai da fila quando uma pessoa decide.';
export const MSG_CONFERIR_ANTES = 'Confira a situação antes de repetir.';
export const MSG_REAUTH_CANCELADA = 'Confirmação cancelada. Nada foi decidido.';
export const MSG_REAUTH_NAO_ACEITA = 'A confirmação não foi aceita. Tente de novo.';

const SEM_REGISTRO = 'Sem registro';
const TEXTO_MAX = 1000;

// ---- Funções puras -------------------------------------------------------------------------------------------------------------

const txt = (v: unknown): string => (typeof v === 'string' ? v : '');
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null);
const lista = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const corta = (v: unknown): string => (typeof v === 'string' ? v.slice(0, TEXTO_MAX) : '');
const contagem = (v: unknown): number | null => (typeof v === 'number' && Number.isInteger(v) && v >= 0 ? v : null);
const pega = <V>(mapa: Record<string, V>, chave: string): V | undefined => (Object.hasOwn(mapa, chave) ? mapa[chave] : undefined);

export interface Pil {
  rotulo: string;
  tom: string;
  forma: string;
}
const PIL_PARA_DECIDIR: Pil = { rotulo: 'Para decidir', tom: 'warn', forma: 'triangulo' };
const PIL_EM_ANALISE: Pil = { rotulo: 'Em análise', tom: 'info', forma: 'vazado' };
const PIL_APROVADO: Pil = { rotulo: 'Aprovado', tom: 'brand', forma: 'circulo' };
const PIL_RECUSADO: Pil = { rotulo: 'Recusado', tom: 'danger', forma: 'losango' };
const PIL_DESCONHECIDA: Pil = { rotulo: 'Situação desconhecida', tom: 'neutro', forma: 'vazado' };
const SITUACAO_PAGAMENTO: Record<string, Pil> = {
  paga: { rotulo: 'Paga', tom: 'brand', forma: 'circulo' },
  pendente: { rotulo: 'Pendente', tom: 'warn', forma: 'triangulo' },
  atrasada: { rotulo: 'Atrasada', tom: 'danger', forma: 'losango' },
  estornada: { rotulo: 'Estornada', tom: 'neutro', forma: 'vazado' },
};
const FORMA_PAGAMENTO: Record<string, string> = { cartao: 'Cartão', pix: 'Pix', boleto: 'Boleto', outra: 'Outra forma' };
const ROTULO_RECUSA: Record<MotivoRecusaId, string> = {
  fora_do_prazo: 'Fora do prazo de 7 dias',
  pagamento_nao_identificado: 'Pagamento não identificado',
  pedido_repetido: 'Pedido repetido',
  indicio_de_fraude: 'Indício de fraude',
};
const IDS_RECUSA = Object.keys(ROTULO_RECUSA) as MotivoRecusaId[];
const ORIGEM_DECISAO: Record<string, string> = { equipe: 'Pela equipe', prazo: 'Aprovado pelo prazo', externo: 'Feito direto no Asaas' };

export interface Contagens {
  paraDecidir: number | null;
  emAnalise: number | null;
  decididos: number | null;
  vencidos: number | null;
}
export interface EstadoDecisaoView {
  rotulo: string;
  texto: string;
  pil: Pil;
}
export interface DecisaoView {
  resultado: Pil;
  origem: string;
  motivo: string;
  quando: string;
  por: string;
}
export interface ItemView {
  id: string;
  cliente: string;
  email: string;
  plano: string;
  aba: AbaFila;
  situacao: Pil;
  dia: string;
  prazo: string;
  pedidoEm: string;
  pagoEm: string;
  vencido: boolean;
  revisaoManual: boolean;
  origemExterna: boolean;
  idCliente: string | null;
  estadoDecisao: EstadoDecisaoView | null;
  decisao: DecisaoView | null;
}
export interface FilaView {
  itens: ItemView[];
  contagens: Contagens;
  proximoCursor: string | null;
}
export interface MotivoView {
  id: MotivoRecusaId;
  rotulo: string;
  textoCliente: string;
}
export interface FotoUsoView {
  baixou: string;
  primeira: string;
  ultima: string;
  dias: string;
  perguntas: string;
  ias: string;
}
export interface PagamentoView {
  data: string;
  valor: string;
  forma: string;
  situacao: Pil;
}
export interface DetalheView {
  item: ItemView;
  valorEstornavel: string;
  revisao: { texto: string; outraConta: string | null } | null;
  escalonamento: string | null;
  /** `undefined` = a chave não veio (o papel não vê); `null` = veio sem questionário. */
  questionario?: { motivo: string; melhorar: string } | null;
  semQuestionario?: string;
  fotoUso?: FotoUsoView | null;
  semFoto?: string;
  pagamentos?: PagamentoView[] | null;
  pagamentosAviso?: string;
  motivos: MotivoView[];
}

const ABAS: readonly AbaFila[] = ['para_decidir', 'em_analise', 'decididos'];

/** A aba do item: a da API se for da lista fechada; senão, pela situação. */
function aba(dto: ItemFilaDto): AbaFila {
  const dada = txt(dto.aba);
  if ((ABAS as readonly string[]).includes(dada)) return dada as AbaFila;
  // Falha fechada: o que não se reconhece não vira "Para decidir" (e portanto nunca ganha botão de decidir).
  if (dto.situacao === 'aprovado' || dto.situacao === 'recusado') return 'decididos';
  return 'em_analise';
}

function estadoDaDecisao(codigo: unknown): EstadoDecisaoView | null {
  if (codigo === 'em_curso') {
    return { rotulo: 'Decisão em andamento', texto: 'Há uma decisão em andamento neste pedido. Aguarde e confira de novo mais tarde.', pil: PIL_EM_ANALISE };
  }
  if (codigo === 'nao_confirmado') {
    return {
      rotulo: 'Decisão não confirmada',
      texto: 'A última decisão não foi confirmada pelo Asaas. Confira a situação antes de decidir de novo; a rotina também confere sozinha.',
      pil: PIL_EM_ANALISE,
    };
  }
  return null;
}

function decisaoDe(dto: ItemFilaDto): DecisaoView | null {
  const d = obj(dto.decisao);
  if (!d) return null;
  const por = obj(d.decididoPor);
  const resultado = txt(d.resultado) || txt(dto.situacao);
  const recusa = txt(d.motivoRecusa);
  return {
    resultado: resultado === 'aprovado' ? PIL_APROVADO : resultado === 'recusado' ? PIL_RECUSADO : PIL_DESCONHECIDA,
    origem: pega(ORIGEM_DECISAO, txt(d.origem)) ?? '',
    motivo: (IDS_RECUSA as string[]).includes(recusa) ? ROTULO_RECUSA[recusa as MotivoRecusaId] : '',
    quando: formatarInstante(d.decididoEm),
    por: por?.tipo === 'equipe' ? corta(por.nome).slice(0, 120) || 'Pessoa da equipe' : por?.tipo === 'sistema' ? 'Sistema' : '',
  };
}

function construirItem(dto: ItemFilaDto, id: string): ItemView {
  const c = obj(dto.cliente);
  const plano = obj(dto.plano);
  const dia = typeof dto.diaN === 'number' && Number.isInteger(dto.diaN) && dto.diaN >= 1 ? textoDia(dto.diaN) : 'Dia não conhecido';
  const a = aba(dto);
  return {
    id,
    cliente: corta(c?.nome).slice(0, 200) || 'Cliente sem nome',
    email: corta(c?.emailMascarado).slice(0, 254),
    plano: plano && txt(plano.nome) ? `Plano ${corta(plano.nome).slice(0, 80)}` : 'Sem plano',
    aba: a,
    situacao: a === 'para_decidir' ? PIL_PARA_DECIDIR : a === 'em_analise' ? PIL_EM_ANALISE : dto.situacao === 'aprovado' ? PIL_APROVADO : dto.situacao === 'recusado' ? PIL_RECUSADO : PIL_DESCONHECIDA,
    dia,
    prazo: formatarData(dto.prazo),
    pedidoEm: formatarInstante(dto.pedidoEm),
    pagoEm: formatarData(dto.pagoEm),
    vencido: dto.vencido === true,
    revisaoManual: dto.revisaoManual === true,
    origemExterna: dto.origem === 'externo',
    idCliente: idClienteValido(c?.id),
    estadoDecisao: estadoDaDecisao(dto.decisaoEstado),
    decisao: a === 'decididos' ? decisaoDe(dto) : null,
  };
}

/** Um item da fila. Sem id numérico válido não há como abrir o pedido: devolve `null` (o item não entra na lista). */
function itemDe(bruto: unknown): ItemView | null {
  const dto = obj(bruto) as ItemFilaDto | null;
  const id = dto ? idPedidoValido(dto.id) : null;
  return dto && id ? construirItem(dto, id) : null;
}

/** Item de um pedido já aberto; com id inválido o `id` fica vazio (e nenhuma ação é oferecida). */
export function montarItem(dto: ItemFilaDto): ItemView {
  const d = (obj(dto) ?? {}) as ItemFilaDto;
  return construirItem(d, idPedidoValido(d.id) ?? '');
}

const CURSOR_FORMA = /^[A-Za-z0-9_-]{1,255}\.[A-Za-z0-9_-]{1,255}$/;

export function montarFila(dto: FilaDto): FilaView {
  const c = obj(dto?.contagens);
  const cursor = typeof dto?.proximoCursor === 'string' && dto.proximoCursor.length <= 512 && CURSOR_FORMA.test(dto.proximoCursor) ? dto.proximoCursor : null;
  return {
    itens: lista(dto?.itens).map(itemDe).filter((i): i is ItemView => i !== null),
    contagens: { paraDecidir: contagem(c?.paraDecidir), emAnalise: contagem(c?.emAnalise), decididos: contagem(c?.decididos), vencidos: contagem(c?.vencidos) },
    proximoCursor: cursor,
  };
}

function revisaoDe(dto: DetalheDto, item: ItemView): DetalheView['revisao'] {
  const r = obj(dto.revisao);
  if (!r) return item.revisaoManual ? { texto: 'Este pedido está em revisão manual.', outraConta: null } : null;
  const tipo = txt(r.tipo);
  const texto = tipo === 'mesma_conta'
    ? 'Esta conta já teve um reembolso aprovado antes.'
    : tipo === 'mesmo_documento'
      ? 'Outra conta com o mesmo CPF/CNPJ já teve um reembolso aprovado.'
      : 'Este pedido está em revisão manual.';
  return { texto, outraConta: idClienteValido(r.outraContaId) };
}

function fotoDe(bruto: unknown): FotoUsoView | null {
  const f = obj(bruto);
  if (!f) return null;
  const dias = typeof f.diasEntrePrimeiraEUltima === 'number' && Number.isFinite(f.diasEntrePrimeiraEUltima) ? f.diasEntrePrimeiraEUltima : null;
  const perguntas = contagem(f.perguntas);
  const ias = lista(f.ias).map(obj).filter((i): i is Record<string, unknown> => i !== null && txt(i.ia) !== '')
    .map((i) => `${txt(i.ia).slice(0, 40)} (${contagem(i.perguntas) ?? 0})`);
  return {
    baixou: f.baixou === true ? 'Sim' : 'Não',
    primeira: formatarInstante(f.primeiraConexao) || SEM_REGISTRO,
    ultima: formatarInstante(f.ultimaConexao) || SEM_REGISTRO,
    dias: dias === null ? SEM_REGISTRO : (Math.round(dias * 10) / 10).toString().replace('.', ','),
    perguntas: perguntas === null ? SEM_REGISTRO : perguntas === 1 ? '1 pergunta' : `${perguntas} perguntas`,
    ias: ias.length ? ias.join(', ') : 'Nenhuma',
  };
}

/** Só os motivos da lista fechada (4 ids) que a API marcou como disponíveis, sem repetir id. Nunca existe um motivo "uso". */
function motivosDe(bruto: unknown): MotivoView[] {
  const vistos = new Set<string>();
  const saida: MotivoView[] = [];
  for (const m of lista(bruto).map(obj)) {
    if (!m || m.disponivel !== true) continue;
    const id = txt(m.id);
    if (!(IDS_RECUSA as string[]).includes(id) || vistos.has(id)) continue;
    vistos.add(id);
    saida.push({ id: id as MotivoRecusaId, rotulo: corta(m.rotulo).slice(0, 120) || ROTULO_RECUSA[id as MotivoRecusaId], textoCliente: corta(m.textoCliente) });
  }
  return saida;
}

/** Resposta do detalhe -> o que a tela mostra. Cada campo é tratado como não confiável: tipo errado vira vazio, nunca erro. */
export function montarDetalhe(dto: DetalheDto): DetalheView {
  const item = montarItem(dto);
  const v: DetalheView = {
    item,
    valorEstornavel: formatarCentavos(dto?.valorEstornavelCentavos),
    revisao: revisaoDe(dto ?? {}, item),
    escalonamento: item.vencido
      ? `Prazo de análise vencido. Avise o Admin agora; ${item.revisaoManual ? 'o pedido não será aprovado sozinho.' : 'a rotina do prazo pode aprovar este pedido sozinha.'}`
      : null,
    motivos: motivosDe(dto?.motivosRecusa),
  };
  if (dto && Object.hasOwn(dto, 'questionario')) {
    const q = obj(dto.questionario);
    v.questionario = q ? { motivo: corta(q.motivo), melhorar: corta(q.melhorar) } : null;
    if (!q) v.semQuestionario = 'Sem questionário: o pedido foi feito direto no Asaas ou o cliente não respondeu.';
  }
  // A foto de uso só vem para quem pode ver; a chave ausente continua ausente (nem "Sem foto" se inventa).
  if (dto && Object.hasOwn(dto, 'fotoUso')) {
    v.fotoUso = fotoDe(dto.fotoUso);
    if (!v.fotoUso) v.semFoto = 'Sem foto de uso (reembolso feito direto no Asaas ou sem registro do plugin).';
  }
  if (dto && Object.hasOwn(dto, 'pagamentos')) {
    if (Array.isArray(dto.pagamentos)) {
      v.pagamentos = dto.pagamentos.map(obj).filter((p): p is Record<string, unknown> => p !== null).map((p) => ({
        data: formatarData(p.data),
        valor: formatarCentavos(p.valorCentavos),
        forma: pega(FORMA_PAGAMENTO, txt(p.forma)) ?? FORMA_PAGAMENTO.outra,
        situacao: pega(SITUACAO_PAGAMENTO, txt(p.situacao)) ?? PIL_DESCONHECIDA,
      }));
    } else {
      v.pagamentos = null;
      if (txt(dto.pagamentosErro)) {
        v.pagamentosAviso = 'Pagamentos indisponíveis agora: o Asaas não respondeu. O resto do pedido segue valendo. Abra o pedido de novo daqui a pouco.';
      }
    }
  }
  return v;
}

/** O pedido aceita decisão aqui? Só "Para decidir", sem decisão em curso, para quem tem a ação `decidir_reembolso` no `/eu`. */
export function podeDecidir(item: Pick<ItemView, 'aba' | 'estadoDecisao'>, acoes: readonly string[] | undefined): boolean {
  return item.aba === 'para_decidir' && item.estadoDecisao === null && Array.isArray(acoes) && acoes.includes('decidir_reembolso');
}

export interface EntradaDecisao {
  acao: AcaoDecisao;
  motivo: unknown;
  /** Motivo de recusa escolhido na lista (só vale na recusa). */
  escolha: unknown;
  motivos: readonly MotivoView[];
}

/** Confere a decisão antes de enviar: motivo de 3 a 300 (espaços normalizados) e, na recusa, um motivo da lista que esteja disponível. */
export function validarDecisao(e: EntradaDecisao): { ok: boolean; mensagem: string; campo: 'motivo' | 'recusa' | null; corpo?: CorpoDecisao } {
  if (e.acao !== 'aprovar' && e.acao !== 'recusar') return { ok: false, mensagem: 'Decisão desconhecida.', campo: null };
  let escolhido: MotivoRecusaId | undefined;
  if (e.acao === 'recusar') {
    const m = e.motivos.find((x) => x.id === e.escolha);
    if (!m) return { ok: false, mensagem: MSG_ESCOLHA_MOTIVO, campo: 'recusa' };
    escolhido = m.id;
  }
  const v = validarMotivo(e.motivo);
  if (!v.ok) return { ok: false, mensagem: v.mensagem, campo: 'motivo' };
  return { ok: true, mensagem: '', campo: null, corpo: escolhido ? { acao: 'recusar', motivo: v.texto, motivoRecusa: escolhido } : { acao: 'aprovar', motivo: v.texto } };
}

// ---- Decisão: uma chave por diálogo -----------------------------------------------------------------------------------------------

export interface SessaoDecisao {
  /** `Idempotency-Key` do diálogo: nasce ao abrir, igual em TODO reenvio dele, morre ao fechar. */
  readonly chave: string;
  readonly pedidoId: string;
  readonly acao: AcaoDecisao;
  /** Alguma tentativa deste diálogo pode ter chegado ao servidor (não confirmada). */
  talvezEnviada: boolean;
}

/** Abre uma decisão nova (diálogo novo) com a chave nova. `gerar` só existe para os testes. */
export function novaDecisao(pedidoId: string, acao: AcaoDecisao, gerar?: () => string): SessaoDecisao {
  return { chave: novaChaveDeDecisao(gerar), pedidoId, acao, talvezEnviada: false };
}

export type TipoDecisao =
  | 'ok' | 'reauth' | 'reauth_cancelada' | 'confirmacao_recusada' | 'codigo_repetido' | 'nao_enviado' | 'nao_confirmado' | 'ja_decidido'
  | 'em_andamento' | 'asaas_recusou' | 'sem_permissao' | 'sessao' | 'limite' | 'invalido' | 'erro' | 'so_computador';

export interface Classificacao {
  tipo: TipoDecisao;
  mensagem: string;
  /** Nada mais a fazer neste diálogo (só fechar). */
  final: boolean;
  /** Mostra "Conferir de novo" (reenvia o MESMO POST com a MESMA chave). */
  conferir: boolean;
  /** A lista e o detalhe precisam ser relidos. */
  atualizar: boolean;
}

const cls = (tipo: TipoDecisao, mensagem: string, p: Partial<Pick<Classificacao, 'final' | 'conferir' | 'atualizar'>> = {}): Classificacao => ({
  tipo, mensagem, final: false, conferir: false, atualizar: false, ...p,
});

/** Resposta da API -> estado da tela. A mensagem da API prevalece; o 429 é genérico (já vem assim do `equipe-api`). */
export function classificarDecisao(r: Resultado<DecisaoDto>): Classificacao {
  if (r.ok) return cls('ok', 'Decisão registrada. Fica na auditoria.', { final: true, atualizar: true });
  const e: ErroApi = r.erro;
  // Não confirmado relê a lista e o detalhe ao fechar: os botões velhos não podem oferecer uma chave nova (C7-2).
  if (e.codigo === 'nao_confirmado') return cls('nao_confirmado', e.mensagem, { conferir: true, atualizar: true });
  if (e.codigo === 'nao_enviado') return cls('nao_enviado', e.mensagem || MSG_NAO_ENVIADO);
  if (e.status === 401) return cls('sessao', e.mensagem, { final: true });
  if (e.status === 403) {
    if (e.codigo === 'reautenticar') return cls('reauth', e.mensagem);
    // D-15: senha ou código errados. A decisão não chegou a rodar: nada final, nada a reler; a pessoa digita de novo.
    if (e.codigo === 'confirmacao_recusada') return cls('confirmacao_recusada', e.mensagem);
    return cls('sem_permissao', e.mensagem, { final: true });
  }
  // D-15 (Q-04): senha certa, mas o código é o que acabou de ser usado. Não é conflito de decisão: é esperar o próximo código.
  if (e.status === 409 && e.codigo === 'codigo_repetido') return cls('codigo_repetido', e.mensagem);
  if (e.status === 409) return e.codigo === 'ja_decidido' ? cls('ja_decidido', e.mensagem, { final: true, atualizar: true }) : cls('em_andamento', e.mensagem, { final: true, atualizar: true });
  if (e.status === 502 && e.codigo === 'asaas_recusou') return cls('asaas_recusou', e.mensagem, { final: true, atualizar: true });
  // Qualquer outro 5xx pode chegar depois de a decisão ser reservada no servidor: nunca "tente de novo" (C7-3).
  if (e.status >= 500) return cls('nao_confirmado', MSG_NAO_CONFIRMADO, { conferir: true, atualizar: true });
  if (e.muitasTentativas) return cls('limite', e.mensagem);
  if (e.status === 404) return cls('invalido', e.mensagem, { final: true, atualizar: true });
  if (e.status === 422) return cls('invalido', e.mensagem);
  return cls('erro', e.mensagem);
}

/** Erros da PRÓPRIA confirmação (ou limite): o diálogo de senha e código fica aberto para a pessoa tentar de novo; o resto fecha. */
export function repetirNaConfirmacao(c: Classificacao): boolean {
  return c.tipo === 'confirmacao_recusada' || c.tipo === 'codigo_repetido' || c.tipo === 'limite' || c.tipo === 'reauth';
}

/** A caixa "Conferir de novo" fica na tela? */
export function mostrarConferir(d: SessaoDecisao, c: Classificacao): boolean {
  // Se alguma tentativa deste diálogo pode ter chegado ao servidor, só um resultado final tira a caixa (C7-2).
  return c.conferir || (d.talvezEnviada && !c.final);
}

export interface DepsDecisao {
  buscar?: typeof fetch;
  semRede?: () => boolean;
  /**
   * Gancho antigo (PLAN-012): reenvia depois de um 403 `reautenticar`. Desde o D-15 a tela NÃO o passa: a confirmação vai no corpo
   * (`corpo.confirmacao`) e um 403 `reautenticar` termina em `reauth`, sem laço.
   */
  reautenticar?: () => Promise<boolean>;
  /** A largura comporta decidir? Padrão: a consulta de mídia do navegador (`larguraAtualServe`). */
  noComputador?: () => boolean;
}

/**
 * Uma tentativa de decisão, com a chave do diálogo e, em `corpo.confirmacao`, a senha e o código desta tentativa (D-15). Chamar de novo com
 * a mesma sessão é o "Conferir de novo" (com uma confirmação nova). Se `deps.reautenticar` existir e a API pedir reautenticação (403
 * `reautenticar`), pede, e só então reenvia o MESMO POST com a MESMA chave (uma vez). Nada repete sozinho.
 */
export async function executarDecisao(base: string, decisao: SessaoDecisao, corpo: CorpoDecisao, deps: DepsDecisao): Promise<Classificacao> {
  if (!(deps.noComputador ?? larguraAtualServe)()) return cls('so_computador', TEXTO_SO_NO_COMPUTADOR);
  const tentar = async (): Promise<Classificacao> => {
    const c = classificarDecisao(await decidirReembolso(base, decisao.pedidoId, corpo, decisao.chave, deps.buscar, deps.semRede));
    if (c.tipo === 'nao_confirmado') decisao.talvezEnviada = true;
    // 409 `em_andamento` num reenvio de uma tentativa que pode ter chegado: a pessoa ainda pode conferir de novo.
    if (c.tipo === 'em_andamento' && decisao.talvezEnviada) return { ...c, final: false, conferir: true };
    return c;
  };
  let c = await tentar();
  if (c.tipo === 'reauth' && deps.reautenticar) {
    if (!(await deps.reautenticar())) return cls('reauth_cancelada', MSG_REAUTH_CANCELADA);
    c = await tentar();
    if (c.tipo === 'reauth') return cls('reauth', MSG_REAUTH_NAO_ACEITA);
  }
  return c;
}

// ---- DOM ------------------------------------------------------------------------------------------------------------------------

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

function faixa(tom: 'warn' | 'danger' | 'info', ...partes: (string | HTMLElement)[]): HTMLElement {
  const p = no('p', 'eq-rb-faixa', undefined, { 'data-tom': tom });
  for (const x of partes) p.append(typeof x === 'string' ? document.createTextNode(x) : x);
  return p;
}

function linhas(dl: HTMLElement, pares: [string, string | HTMLElement][]): void {
  for (const [rotulo, valor] of pares) {
    const dd = no('dd');
    if (typeof valor === 'string') dd.append(no('span', 'eq-livre', valor || SEM_REGISTRO));
    else dd.append(valor);
    dl.append(no('dt', undefined, rotulo), dd);
  }
}

const TITULO_ABA: Record<AbaFila, string> = { para_decidir: 'Para decidir', em_analise: 'Em análise', decididos: 'Decididos' };
const CHAVE_CONTAGEM: Record<AbaFila, keyof Contagens> = { para_decidir: 'paraDecidir', em_analise: 'emAnalise', decididos: 'decididos' };

export function iniciarReembolsosReal(): void {
  const raiz = document.querySelector<HTMLElement>('[data-eq-reembolsos-real]');
  const base = baseDoAmbiente();
  if (!raiz || !base) return;
  const q = <T extends HTMLElement>(sel: string): T => raiz.querySelector<T>(sel) as T;
  const conteudo = q<HTMLElement>('[data-rbr="conteudo"]');
  const caixaEstado = q<HTMLElement>('[data-rbr="estado"]');
  const lista_ = q<HTMLElement>('[data-rbr="lista"]');
  const resumo = q<HTMLElement>('[data-rbr="resumo"]');
  const contagemEl = q<HTMLElement>('[data-rbr="contagem"]');
  const maisBt = q<HTMLButtonElement>('[data-rbr="mais"]');
  const atualizarBt = q<HTMLButtonElement>('[data-rbr="atualizar"]');
  const caixaDetalhe = q<HTMLElement>('[data-rbr="detalhe"]');
  const modeloEstado = q<HTMLTemplateElement>('template[data-eq-real-estado]');
  const modeloPedido = q<HTMLTemplateElement>('template[data-eq-real-pedido]');
  const modeloDetalhe = q<HTMLTemplateElement>('template[data-eq-real-detalhe]');
  const dlgDecisao = q<HTMLDialogElement>('#rbr-dlg-decisao');
  const dlgReauth = q<HTMLDialogElement>('#rbr-dlg-reauth');
  const formD = q<HTMLFormElement>('form[data-rbr="d-form"]');
  const abasBt = Array.from(raiz.querySelectorAll<HTMLButtonElement>('button[data-rbr-aba]'));
  const filtrosBt = Array.from(raiz.querySelectorAll<HTMLButtonElement>('button[data-rbr-filtro]'));
  // O título e os botões de fechar ficam FORA do formulário, por isso a busca é no diálogo inteiro.
  const dq = <T extends HTMLElement>(sel: string): T => dlgDecisao.querySelector<T>(sel) as T;

  let sessao: Eu | null = null;
  let abaAtual: AbaFila = 'para_decidir';
  const filtros = { revisao: false, vencido: false };
  let cursor: string | null = null;
  let geracaoFila = 0;
  let geracaoDetalhe = 0;
  let detalheAtual: { id: string; view: DetalheView } | null = null;
  let decisaoAtual: SessaoDecisao | null = null;
  let corpoDaDecisao: CorpoDecisao | null = null;
  let precisaAtualizar = false;
  let ocupado = false;

  const irParaEntrar = (e: ErroApi): boolean => {
    if (e.status !== 401) return false;
    location.replace('/equipe/entrar');
    return true;
  };

  const mostrarEstado = (tipo: 'vazio' | 'carregando' | 'erro' | 'sem-permissao', titulo: string, texto: string, acaoRotulo?: string, aoClicar?: () => void): void => {
    const molde = modeloEstado.content.firstElementChild?.cloneNode(true) as HTMLElement | undefined;
    if (!molde) return;
    molde.setAttribute('data-tipo', tipo);
    molde.setAttribute('role', tipo === 'erro' ? 'alert' : 'status');
    if (tipo === 'carregando') molde.setAttribute('aria-busy', 'true');
    molde.querySelector<HTMLElement>('[data-cr="estado-titulo"]')!.textContent = titulo;
    molde.querySelector<HTMLElement>('[data-cr="estado-texto"]')!.textContent = texto;
    const esq = molde.querySelector<HTMLElement>('[data-cr="esqueleto"]');
    if (esq) esq.hidden = tipo !== 'carregando';
    if (acaoRotulo && aoClicar) {
      const bt = no('button', 'eq-bt', acaoRotulo, { type: 'button' });
      bt.addEventListener('click', aoClicar);
      molde.append(bt);
    }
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

  // ---- fila --------------------------------------------------------------------------------------------------------------------
  function rotularAbas(c: Contagens): void {
    for (const bt of abasBt) {
      const a = bt.getAttribute('data-rbr-aba') as AbaFila;
      const n = c[CHAVE_CONTAGEM[a]];
      bt.textContent = n === null ? TITULO_ABA[a] : `${TITULO_ABA[a]} (${n})`;
    }
    resumo.textContent = c.vencidos === null ? '' : c.vencidos === 0 ? 'Nenhum pedido aberto com o prazo vencido.' : `Prazo vencido: ${c.vencidos} ${c.vencidos === 1 ? 'pedido aberto' : 'pedidos abertos'}.`;
  }

  function cartao(v: ItemView): HTMLElement {
    const molde = modeloPedido.content.firstElementChild?.cloneNode(true) as HTMLElement;
    const campo = (nome: string): HTMLElement => molde.querySelector<HTMLElement>(`[data-rbr="${nome}"]`)!;
    campo('cliente').textContent = v.cliente;
    campo('numero').textContent = `· pedido ${v.id}`;
    campo('plano').textContent = v.plano;
    campo('situacao').append(pilula(v.situacao));
    campo('dia').textContent = v.dia;
    campo('prazo').textContent = v.prazo ? `Decidir até ${v.prazo}` : '';
    campo('email').textContent = v.email;
    const avisos = campo('avisos');
    if (v.vencido) avisos.append(faixa('danger', 'Prazo vencido.'));
    if (v.revisaoManual) avisos.append(faixa('warn', 'Revisão manual. Abra o pedido para ver o motivo.'));
    if (v.estadoDecisao) avisos.append(faixa('info', v.estadoDecisao.texto));
    if (v.decisao) {
      const d = v.decisao;
      const partes = [d.origem, d.motivo, d.quando && `em ${d.quando}`, d.por && `por ${d.por}`].filter(Boolean).join(' · ');
      const linha = no('p', 'eq-nota');
      linha.append(pilula(d.resultado), document.createTextNode(` ${partes}`));
      avisos.append(linha);
    }
    const abrir = campo('abrir');
    abrir.setAttribute('aria-label', `Ver o pedido ${v.id} de ${v.cliente}`);
    abrir.addEventListener('click', () => void abrirPedido(v.id, abrir));
    return molde;
  }

  function tratarErroDeLeitura(e: ErroApi, aoTentar: () => void): void {
    if (irParaEntrar(e)) return;
    if (e.status === 403) return mostrarEstado('sem-permissao', 'Seu papel não abre esta tela', e.mensagem);
    mostrarEstado('erro', 'Não foi possível carregar', e.mensagem, 'Tentar de novo', aoTentar);
  }

  async function carregarFila(anexar: boolean): Promise<void> {
    const minha = ++geracaoFila;
    if (!anexar) {
      lista_.replaceChildren();
      cursor = null;
      maisBt.hidden = true;
      contagemEl.textContent = '';
      mostrarEstado('carregando', 'Carregando os pedidos', 'Abrir a fila fica na auditoria.');
    }
    maisBt.disabled = true;
    atualizarBt.disabled = true;
    const r = await filaReembolsos(base!, { aba: abaAtual, revisao: filtros.revisao, vencido: filtros.vencido, cursor: anexar ? cursor : null });
    if (minha !== geracaoFila) return;
    atualizarBt.disabled = false;
    maisBt.disabled = false;
    if (!r.ok) {
      if (anexar) {
        if (irParaEntrar(r.erro)) return;
        mostrarEstado('erro', 'Não foi possível carregar mais', r.erro.mensagem, 'Recarregar a lista', () => void carregarFila(false));
        return;
      }
      return tratarErroDeLeitura(r.erro, () => void carregarFila(false));
    }
    const v = montarFila(r.dados);
    rotularAbas(v.contagens);
    caixaEstado.replaceChildren();
    for (const i of v.itens) lista_.append(cartao(i));
    cursor = v.proximoCursor;
    maisBt.hidden = cursor === null;
    const total = lista_.children.length;
    if (total === 0) mostrarEstado('vazio', 'Nenhum pedido aqui', 'Não há pedidos nesta aba com os filtros escolhidos.');
    contagemEl.textContent = `${total} ${total === 1 ? 'pedido na lista' : 'pedidos na lista'}${cursor ? ' (há mais)' : ''}`;
  }

  function escolherAba(a: AbaFila, foco: boolean): void {
    abaAtual = a;
    abasBt.forEach((bt) => {
      const on = bt.getAttribute('data-rbr-aba') === a;
      bt.setAttribute('aria-selected', String(on));
      bt.tabIndex = on ? 0 : -1;
      if (on && foco) bt.focus();
    });
    limparDetalhe();
    void carregarFila(false);
  }

  abasBt.forEach((bt, i) => {
    bt.addEventListener('click', () => escolherAba(bt.getAttribute('data-rbr-aba') as AbaFila, false));
    bt.addEventListener('keydown', (ev) => {
      const j = proximaAba(i, ev.key, abasBt.length);
      if (j === null) return;
      ev.preventDefault();
      escolherAba(abasBt[j].getAttribute('data-rbr-aba') as AbaFila, true);
    });
  });
  for (const bt of filtrosBt) {
    bt.addEventListener('click', () => {
      const chave = bt.getAttribute('data-rbr-filtro') === 'revisao' ? 'revisao' : 'vencido';
      filtros[chave] = !filtros[chave];
      bt.setAttribute('aria-pressed', String(filtros[chave]));
      limparDetalhe();
      void carregarFila(false);
    });
  }
  maisBt.addEventListener('click', () => void carregarFila(true));
  atualizarBt.addEventListener('click', () => {
    limparDetalhe();
    void carregarFila(false);
  });

  // ---- detalhe -----------------------------------------------------------------------------------------------------------------
  function limparDetalhe(): void {
    geracaoDetalhe++;
    detalheAtual = null;
    caixaDetalhe.replaceChildren();
  }

  function tabelaPagamentos(nome: string, itens: PagamentoView[]): HTMLElement {
    const wrap = no('div', 'eq-tab-wrap', undefined, { role: 'region', 'aria-label': `Rolagem: Pagamentos de ${nome}`, tabindex: '0' });
    const tab = no('table', 'eq-tab');
    tab.append(no('caption', undefined, `Pagamentos de ${nome}`));
    const cab = no('tr');
    for (const r of ['Data', 'Valor', 'Forma', 'Situação']) cab.append(no('th', undefined, r, { scope: 'col' }));
    const cabeca = no('thead');
    cabeca.append(cab);
    tab.append(cabeca);
    const corpo = no('tbody');
    for (const p of itens) {
      const tr = no('tr');
      const celulas: [string, string | HTMLElement][] = [['Data', p.data], ['Valor', p.valor], ['Forma', p.forma], ['Situação', pilula(p.situacao)]];
      for (const [rotulo, val] of celulas) {
        const td = no('td', undefined, undefined, { 'data-rotulo': rotulo });
        if (typeof val === 'string') td.textContent = val;
        else td.append(val);
        tr.append(td);
      }
      corpo.append(tr);
    }
    tab.append(corpo);
    wrap.append(tab);
    return wrap;
  }

  /** Aprovar e recusar: só com a largura de computador (MD-10). Abaixo disso os botões nem são criados. */
  function desenharAcoes(destino: HTMLElement, v: DetalheView): void {
    destino.replaceChildren();
    if (v.item.estadoDecisao) {
      destino.append(no('p', 'eq-nota', 'Decidir fica desligado enquanto houver uma decisão em andamento ou não confirmada neste pedido.'));
      return;
    }
    if (!podeDecidir(v.item, sessao?.acoes)) return;
    if (!larguraAtualServe()) {
      destino.append(no('p', 'eq-nota', TEXTO_SO_NO_COMPUTADOR, { 'data-rbr': 'so-pc' }));
      return;
    }
    const grupo = no('div', 'eq-rbr-decidir', undefined, { 'data-rbr': 'decidir' });
    const aprovar = no('button', 'eq-bt principal', 'Aprovar e estornar', { type: 'button', 'data-rbr-botao': 'aprovar', 'aria-label': `Aprovar e estornar o pedido ${v.item.id}` });
    const recusar = no('button', 'eq-bt perigo', 'Recusar', { type: 'button', 'data-rbr-botao': 'recusar', 'aria-label': `Recusar o pedido ${v.item.id}` });
    aprovar.addEventListener('click', () => abrirDecisao('aprovar', aprovar));
    recusar.addEventListener('click', () => abrirDecisao('recusar', recusar));
    grupo.append(aprovar, recusar);
    destino.append(grupo);
  }

  function desenharDetalhe(v: DetalheView): void {
    const molde = modeloDetalhe.content.firstElementChild?.cloneNode(true) as HTMLElement | undefined;
    if (!molde) return;
    const campo = (nome: string): HTMLElement => molde.querySelector<HTMLElement>(`[data-rbr="${nome}"]`)!;
    const i = v.item;
    campo('titulo').textContent = i.cliente;
    campo('numero').textContent = `· pedido ${i.id}`;
    campo('plano').textContent = i.plano;
    campo('valor').textContent = v.valorEstornavel ? `Estorna ${v.valorEstornavel}` : '';
    campo('situacao').append(pilula(i.situacao));
    campo('dia').textContent = i.dia;
    campo('prazo').textContent = i.prazo ? `Decidir até ${i.prazo}` : '';
    linhas(campo('ids'), [
      ['E-mail (mascarado)', i.email],
      ['Id do cliente', i.idCliente ?? ''],
      ['Pago em', i.pagoEm],
      ['Pedido em', i.pedidoEm],
      ...(i.origemExterna ? ([['Origem', 'Reembolso feito direto no Asaas']] as [string, string][]) : []),
    ]);
    const faixas = campo('faixas');
    if (v.revisao) {
      const outra = v.revisao.outraConta;
      faixas.append(faixa('warn',
        no('strong', undefined, 'Revisão manual.'), ` ${v.revisao.texto}`,
        ...(outra ? [' Outra conta: ', no('span', 'eq-mono', outra), ' (só o id; abra pela busca de Clientes).'] : []),
        ` ${TEXTO_SEM_APROVACAO_AUTOMATICA}`));
    }
    if (v.escalonamento) faixas.append(faixa('danger', no('strong', undefined, 'Escalonar.'), ` ${v.escalonamento}`));
    if (i.estadoDecisao) faixas.append(faixa('info', no('strong', undefined, `${i.estadoDecisao.rotulo}.`), ` ${i.estadoDecisao.texto}`));
    const blocos = campo('blocos');
    if (v.questionario !== undefined) {
      const s = no('section', undefined, undefined, { 'aria-label': 'Questionário do cliente' });
      s.append(no('h4', 'eq-fc-sub', 'Questionário do cliente'));
      if (v.questionario) {
        const dl = no('dl', 'eq-ficha');
        linhas(dl, [['Motivo', v.questionario.motivo || 'Não respondeu'], ['O que melhorar', v.questionario.melhorar || '—']]);
        s.append(dl);
      } else s.append(no('p', 'eq-nota', v.semQuestionario ?? ''));
      blocos.append(s);
    }
    if (v.fotoUso !== undefined) {
      const s = no('section', undefined, undefined, { 'aria-label': 'Uso do plugin' });
      s.append(no('h4', 'eq-fc-sub', 'Uso do plugin (foto no pedido)'));
      if (v.fotoUso) {
        const dl = no('dl', 'eq-ficha');
        linhas(dl, [
          ['Baixou', v.fotoUso.baixou],
          ['Primeira conexão', v.fotoUso.primeira],
          ['Última conexão', v.fotoUso.ultima],
          ['Dias entre a primeira e a última', v.fotoUso.dias],
          ['Perguntas feitas', `${v.fotoUso.perguntas} · ${v.fotoUso.ias}`],
        ]);
        s.append(dl);
      } else s.append(no('p', 'eq-nota', v.semFoto ?? ''));
      s.append(no('p', 'eq-nota', TEXTO_FRASE_USO));
      blocos.append(s);
    }
    const pagamentos = campo('pagamentos');
    if (v.pagamentos !== undefined) {
      pagamentos.append(no('h4', 'eq-fc-sub', 'Pagamentos'));
      if (v.pagamentos === null) pagamentos.append(no('p', 'eq-msg', v.pagamentosAviso ?? 'Pagamentos indisponíveis agora.', { role: 'status' }));
      else if (v.pagamentos.length === 0) pagamentos.append(no('p', 'eq-nota', 'Nenhum pagamento encontrado.'));
      else pagamentos.append(tabelaPagamentos(i.cliente, v.pagamentos));
    }
    if (i.decisao) {
      const d = i.decisao;
      const dl = no('dl', 'eq-ficha');
      linhas(dl, [['Decisão', pilula(d.resultado)], ['Origem', d.origem], ['Motivo da recusa', d.motivo || '—'], ['Decidido em', d.quando], ['Por', d.por]]);
      campo('decisao').append(no('h4', 'eq-fc-sub', 'Decisão'), dl);
    }
    campo('titulo').setAttribute('tabindex', '-1');
    caixaDetalhe.replaceChildren(molde);
    desenharAcoes(campo('acoes'), v);
    detalheAtual = { id: i.id, view: v };
    campo('titulo').focus();
  }

  async function abrirPedido(id: string, gatilho?: HTMLElement): Promise<void> {
    const minha = ++geracaoDetalhe;
    gatilho?.setAttribute('aria-busy', 'true');
    detalheAtual = null;
    const r = await detalheReembolso(base!, id);
    gatilho?.removeAttribute('aria-busy');
    if (minha !== geracaoDetalhe) return;
    if (!r.ok) {
      if (irParaEntrar(r.erro)) return;
      const p = no('p', 'eq-msg', r.erro.status === 404 ? 'Pedido não encontrado.' : r.erro.mensagem, { role: 'alert' });
      caixaDetalhe.replaceChildren(p);
      return;
    }
    desenharDetalhe(montarDetalhe(r.dados));
  }

  // MD-10: ao mudar a largura, os botões somem ou aparecem (e um diálogo ocioso de decisão fecha ao ficar estreito).
  const consultaLargura = typeof window.matchMedia === 'function' ? window.matchMedia(MEDIA_DECISAO) : null;
  consultaLargura?.addEventListener('change', () => {
    if (detalheAtual) desenharAcoes(caixaDetalhe.querySelector<HTMLElement>('[data-rbr="acoes"]')!, detalheAtual.view);
    if (!larguraAtualServe() && dlgDecisao.open && !ocupado) dlgDecisao.close();
  });

  // ---- decisão -----------------------------------------------------------------------------------------------------------------
  const statusD = (): HTMLElement => dq<HTMLElement>('[data-rbr="d-status"]');
  const enviarD = (): HTMLButtonElement => dq<HTMLButtonElement>('[data-rbr="d-enviar"]');
  const campoMotivo = (): HTMLTextAreaElement => dq<HTMLTextAreaElement>('textarea[name="motivo"]');

  function definirOcupado(sim: boolean): void {
    ocupado = sim;
    // O clique no fundo (dialogo.ts) não fecha um diálogo ocupado (C7-1).
    if (sim) dlgDecisao.setAttribute('aria-busy', 'true');
    else dlgDecisao.removeAttribute('aria-busy');
    enviarD().disabled = sim;
    dq<HTMLButtonElement>('[data-rbr="d-conferir"]').disabled = sim;
    dlgDecisao.querySelectorAll<HTMLButtonElement>('[data-eq-fechar]').forEach((b) => (b.disabled = sim));
  }

  function travarCampos(sim: boolean): void {
    campoMotivo().readOnly = sim;
    formD.querySelectorAll<HTMLInputElement>('input[name="motivoCliente"]').forEach((r) => (r.disabled = sim));
  }

  function abrirDecisao(acao: AcaoDecisao, gatilho: HTMLElement): void {
    if (ocupado || dlgDecisao.open) return;
    if (!detalheAtual || !larguraAtualServe() || !podeDecidir(detalheAtual.view.item, sessao?.acoes)) return;
    const v = detalheAtual.view;
    // UMA chave por diálogo: nasce aqui e só morre quando o diálogo fecha.
    decisaoAtual = novaDecisao(v.item.id, acao);
    corpoDaDecisao = null;
    precisaAtualizar = false;
    dq<HTMLElement>('[data-rbr="d-titulo"]').textContent = acao === 'aprovar' ? `Aprovar e estornar o pedido ${v.item.id}` : `Recusar o pedido ${v.item.id}`;
    const resumoD = dq<HTMLElement>('[data-rbr="d-resumo"]');
    const alvo = v.valorEstornavel ? `Vai estornar ${v.valorEstornavel} para ${v.item.cliente} (${v.item.email}).` : `Vai estornar o valor pago por ${v.item.cliente} (${v.item.email}).`;
    resumoD.textContent = acao === 'aprovar' ? `${alvo} Não dá para desfazer.` : `Recusa o pedido de ${v.item.cliente}. O cliente lê o texto do motivo escolhido e o acesso volta.`;
    const recusa = dq<HTMLElement>('[data-rbr="d-recusa"]');
    const opcoes = dq<HTMLElement>('[data-rbr="d-opcoes"]');
    opcoes.replaceChildren();
    recusa.hidden = acao !== 'recusar';
    if (acao === 'recusar') {
      for (const m of v.motivos) {
        const rotulo = no('label', 'eq-rb-motivo');
        const radio = no('input', undefined, undefined, { type: 'radio', name: 'motivoCliente', value: m.id });
        const texto = no('span');
        texto.append(no('strong', undefined, m.rotulo), no('span', 'eq-nota eq-livre', `O cliente vai ler: ${m.textoCliente}`));
        rotulo.append(radio, texto);
        opcoes.append(rotulo);
      }
      if (v.motivos.length === 0) opcoes.append(no('p', 'eq-nota', 'Nenhum motivo da lista está disponível para este pedido.'));
    }
    dq<HTMLElement>('[data-rbr="d-msg-recusa"]').textContent = '';
    campoMotivo().value = '';
    dq<HTMLElement>('[data-eq-contador]').textContent = '0/300 · mínimo 3';
    dq<HTMLElement>('[data-eq-msg]').textContent = '';
    statusD().textContent = '';
    dq<HTMLElement>('[data-rbr="d-nao-confirmado"]').hidden = true;
    enviarD().textContent = acao === 'aprovar' ? 'Continuar e estornar' : 'Continuar e recusar';
    enviarD().className = acao === 'aprovar' ? 'eq-bt principal' : 'eq-bt perigo';
    enviarD().hidden = false;
    travarCampos(false);
    definirOcupado(false);
    abrirDialogo(dlgDecisao, gatilho);
  }

  function aplicarResultado(d: SessaoDecisao, c: Classificacao): void {
    if (c.tipo === 'sessao') {
      location.replace('/equipe/entrar');
      return;
    }
    if (c.atualizar) precisaAtualizar = true;
    if (!dlgDecisao.open || decisaoAtual !== d) {
      // O diálogo já foi fechado (por exemplo ao estreitar a tela): o resultado vai para o aviso da página.
      if (c.tipo === 'ok') anunciar('ok', `Pedido ${d.pedidoId}: decisão registrada. Fica na auditoria.`);
      else anunciar('erro', c.tipo === 'nao_confirmado' ? `Pedido ${d.pedidoId}: ${c.mensagem} Abra o pedido de novo e confira a situação.` : `Pedido ${d.pedidoId}: ${c.mensagem}`);
      if (precisaAtualizar) void recarregarTudo();
      return;
    }
    if (c.tipo === 'ok') {
      anunciar('ok', d.acao === 'aprovar' ? `Pedido ${d.pedidoId} aprovado e estornado. Fica na auditoria.` : `Pedido ${d.pedidoId} recusado; o cliente recebe o texto do motivo e o acesso volta. Fica na auditoria.`);
      dlgDecisao.close();
      return;
    }
    const status = statusD();
    status.textContent = c.mensagem;
    status.setAttribute('data-tom', c.tipo === 'nao_enviado' || c.tipo === 'so_computador' || c.tipo === 'reauth_cancelada' ? 'warn' : 'danger');
    const caixaNc = dq<HTMLElement>('[data-rbr="d-nao-confirmado"]');
    const conferir = mostrarConferir(d, c);
    caixaNc.hidden = !conferir;
    if (conferir) {
      dq<HTMLElement>('[data-rbr="d-nc-texto"]').textContent = c.tipo === 'nao_confirmado' ? MSG_CONFERIR_ANTES : `${MSG_CONFERIR_ANTES} A decisão ainda pode estar em andamento.`;
      // O mesmo POST será reenviado: o corpo e a escolha não mudam mais neste diálogo.
      travarCampos(true);
      enviarD().hidden = true;
    }
    if (c.final) enviarD().hidden = true;
  }

  // D-15: cada envio (o primeiro e cada "Conferir de novo") abre o diálogo de senha e código e a decisão sai UMA vez, de dentro dele, com
  // `confirmacao` no mesmo corpo. O diálogo da decisão fica ocupado do começo ao fim. Erro da própria confirmação deixa o diálogo de senha
  // aberto (próximo código); qualquer outro resultado fecha esse diálogo e é mostrado no da decisão, como antes.
  async function enviar(corpo: CorpoDecisao, gatilho: HTMLElement): Promise<void> {
    const d = decisaoAtual;
    if (!d || ocupado) return;
    definirOcupado(true);
    statusD().textContent = '';
    statusD().removeAttribute('data-tom');
    const saida: { c?: Classificacao } = {};
    try {
      const acao = d.acao === 'aprovar' ? `aprovar e estornar o pedido ${d.pedidoId}` : `recusar o pedido ${d.pedidoId}`;
      const confirmou = await pedirReauth(dlgReauth, gatilho, textoDaConfirmacao(acao), async (confirmacao) => {
        statusD().textContent = 'Enviando…';
        const c = await executarDecisao(base!, d, { ...corpo, confirmacao }, {});
        saida.c = c;
        return repetirNaConfirmacao(c) ? { fechar: false, mensagem: c.mensagem } : { fechar: true };
      });
      // Cancelou (ou nada saiu): "Nada foi decidido". Senão o último resultado, também se o navegador fechou o diálogo no meio do envio.
      aplicarResultado(d, confirmou && saida.c ? saida.c : cls('reauth_cancelada', MSG_REAUTH_CANCELADA));
    } finally {
      definirOcupado(false);
      if (decisaoAtual === d && !dq<HTMLElement>('[data-rbr="d-nao-confirmado"]').hidden) enviarD().hidden = true;
    }
  }

  async function recarregarTudo(): Promise<void> {
    const id = detalheAtual?.id ?? null;
    await carregarFila(false);
    if (id) await abrirPedido(id);
  }

  formD.addEventListener('submit', (ev) => {
    ev.preventDefault();
    if (ocupado || !decisaoAtual || !detalheAtual) return;
    const msgMotivo = dq<HTMLElement>('[data-eq-msg]');
    const msgRecusa = dq<HTMLElement>('[data-rbr="d-msg-recusa"]');
    const marcado = formD.querySelector<HTMLInputElement>('input[name="motivoCliente"]:checked');
    const v = validarDecisao({ acao: decisaoAtual.acao, motivo: campoMotivo().value, escolha: marcado?.value ?? null, motivos: detalheAtual.view.motivos });
    msgMotivo.textContent = v.campo === 'motivo' ? v.mensagem : '';
    msgRecusa.textContent = v.campo === 'recusa' ? v.mensagem : '';
    if (!v.ok || !v.corpo) return;
    corpoDaDecisao = v.corpo;
    void enviar(v.corpo, enviarD());
  });

  dq<HTMLButtonElement>('[data-rbr="d-conferir"]').addEventListener('click', () => {
    // Conferir de novo = o MESMO POST com a MESMA chave do diálogo. Nunca um POST novo.
    if (corpoDaDecisao) void enviar(corpoDaDecisao, dq<HTMLButtonElement>('[data-rbr="d-conferir"]'));
  });

  // Fechar o diálogo (por qualquer caminho) encerra a decisão: a chave morre e a próxima abertura gera outra.
  dlgDecisao.addEventListener('cancel', (ev) => {
    if (ocupado) ev.preventDefault();
  });
  dlgDecisao.addEventListener('close', () => {
    decisaoAtual = null;
    corpoDaDecisao = null;
    campoMotivo().value = '';
    if (precisaAtualizar) {
      precisaAtualizar = false;
      void recarregarTudo();
    }
  });

  // A senha digitada não sobrevive a sair da página nem à volta pelo cache de navegação.
  const esconderTudo = (): void => {
    if (dlgReauth.open) dlgReauth.close();
  };
  window.addEventListener('pagehide', esconderTudo);
  window.addEventListener('pageshow', (ev) => {
    if (ev.persisted) esconderTudo();
  });

  // ---- começo ------------------------------------------------------------------------------------------------------------------
  mostrarEstado('carregando', 'Confirmando a sessão', 'Um instante.');
  void eu(base).then((r) => {
    if (!r.ok) {
      if (irParaEntrar(r.erro)) return;
      return mostrarEstado('erro', 'Sessão não confirmada', r.erro.mensagem);
    }
    sessao = r.dados;
    if (sessao.area !== 'suporte') {
      return mostrarEstado('sem-permissao', 'Esta tela é de outra área', 'Os pedidos de reembolso ficam na área Suporte. Entre nessa área para usá-los.');
    }
    if (!sessao.acoes.includes('ver_reembolsos')) {
      return mostrarEstado('sem-permissao', 'Seu papel não abre esta tela', 'Os pedidos de reembolso não estão liberados para o seu papel.');
    }
    iniciarDialogos();
    conteudo.hidden = false;
    void carregarFila(false);
  });
}
