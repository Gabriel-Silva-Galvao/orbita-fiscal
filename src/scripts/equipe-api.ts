/**
 * Cliente da API da equipe (PLAN-010 F1-T9, RF-20, DN-11): `/equipe/v1` (api/app/equipe/rotas.py).
 *
 * - Só fala com a API quando `PUBLIC_EQUIPE_API_URL` existe (`modoReal`). Sem ela, as telas seguem como maquete.
 * - O token vive em cookie `__Host-orbita_<area>` HttpOnly: o JavaScript nunca o vê. Por isso toda chamada leva
 *   `credentials: 'include'` e nada aqui lê ou grava cookie nem armazenamento do navegador.
 * - Erros chegam como `{ detail: { codigo, mensagem } }`. A mensagem da API prevalece (design-orbita.md, seção 6),
 *   exceto no 429, que é sempre genérica e sem tempo.
 * - Funções puras e `fetch` injetável, para testar sem rede.
 */

export interface Sessao {
  id: string | number;
  nome: string;
  papel: 'suporte' | 'financeiro' | 'admin';
  area: 'suporte' | 'admin';
  expira_em: number;
  ociosa_ate: number;
  /** Só no login com código de recuperação. */
  codigos_restantes?: number;
}

export interface Eu extends Omit<Sessao, 'codigos_restantes'> {
  reauth_ate: number | null;
  acoes: string[];
}

export interface ErroApi {
  /** 0 = não houve resposta (rede). */
  status: number;
  codigo: string;
  mensagem: string;
  muitasTentativas: boolean;
}

export type Resultado<T> = { ok: true; dados: T } | { ok: false; erro: ErroApi };

export interface DadosLogin {
  email: string;
  senha: string;
  /** Código de 6 dígitos do app autenticador. */
  codigo?: string;
  /** Código de recuperação (alternativa ao do app). */
  recuperacao?: string;
}

export const MSG_PADRAO = 'Não conseguimos concluir agora. Tente de novo em instantes.';
export const MSG_SEM_REDE = 'Não conseguimos falar com o servidor. Confira sua conexão e tente de novo.';
export const MSG_MUITAS_TENTATIVAS = 'Muitas tentativas. Aguarde um pouco e tente de novo.';

const CODIGO_6 = /^[0-9]{6}$/;
type Buscar = typeof fetch;

/** URL base normalizada (só origem http/https) ou `null` quando não há API configurada. */
export function urlBase(bruto: string | null | undefined): string | null {
  const t = (bruto ?? '').trim();
  if (!t) return null;
  try {
    const u = new URL(t);
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return null;
    return u.origin;
  } catch {
    return null;
  }
}

/** Lê `PUBLIC_EQUIPE_API_URL` (substituída no build pelo Vite; em Node puro `import.meta.env` não existe). */
export function baseDoAmbiente(): string | null {
  const env = (import.meta as unknown as { env?: Record<string, string | undefined> }).env;
  return urlBase(env?.PUBLIC_EQUIPE_API_URL);
}

export function modoReal(bruto: string | null | undefined = (import.meta as unknown as { env?: Record<string, string | undefined> }).env?.PUBLIC_EQUIPE_API_URL): boolean {
  return urlBase(bruto) !== null;
}

export function codigoValido(c: string): boolean {
  return CODIGO_6.test(c);
}

/** Converte a resposta de erro em `ErroApi`. Nunca devolve o corpo bruto. */
export function lerErro(status: number, corpo: unknown): ErroApi {
  if (status === 429) return { status, codigo: 'muitas_tentativas', mensagem: MSG_MUITAS_TENTATIVAS, muitasTentativas: true };
  let codigo = 'erro';
  let mensagem = MSG_PADRAO;
  const detail = corpo && typeof corpo === 'object' ? (corpo as { detail?: unknown }).detail : undefined;
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    const d = detail as { codigo?: unknown; mensagem?: unknown };
    if (typeof d.codigo === 'string') codigo = d.codigo;
    if (typeof d.mensagem === 'string' && d.mensagem.trim()) mensagem = d.mensagem;
  }
  return { status, codigo, mensagem, muitasTentativas: false };
}

/** Corpo do login: o código do app OU o de recuperação, nunca os dois. */
export function montarLogin(d: DadosLogin): Record<string, string> {
  const temCodigo = d.codigo !== undefined && d.codigo !== '';
  const temRecup = d.recuperacao !== undefined && d.recuperacao.trim() !== '';
  if (temCodigo === temRecup) throw new Error('Informe o código do app OU um código de recuperação.');
  const base = { email: d.email.trim(), senha: d.senha };
  return temCodigo ? { ...base, codigo: d.codigo as string } : { ...base, recuperacao: (d.recuperacao as string).trim() };
}

async function chamar<T>(base: string, caminho: string, init: RequestInit, buscar: Buscar, lerCorpo: boolean): Promise<Resultado<T>> {
  let res: Response;
  try {
    res = await buscar(`${base}/equipe/v1${caminho}`, { ...init, credentials: 'include', redirect: 'error' });
  } catch {
    return { ok: false, erro: { status: 0, codigo: 'rede', mensagem: MSG_SEM_REDE, muitasTentativas: false } };
  }
  let corpo: unknown = null;
  if (res.status !== 204) {
    try {
      corpo = await res.json();
    } catch {
      corpo = null;
    }
  }
  if (!res.ok) return { ok: false, erro: lerErro(res.status, corpo) };
  if (lerCorpo && (!corpo || typeof corpo !== 'object')) return { ok: false, erro: lerErro(res.status, null) };
  return { ok: true, dados: corpo as T };
}

/** Login em UMA requisição (DN-04). Lança se faltar ou sobrar código (a tela valida antes). */
export function entrar(base: string, dados: DadosLogin, buscar: Buscar = fetch): Promise<Resultado<Sessao>> {
  return chamar<Sessao>(
    base,
    '/sessao',
    { method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json' }, body: JSON.stringify(montarLogin(dados)) },
    buscar,
    true,
  );
}

export function sair(base: string, buscar: Buscar = fetch): Promise<Resultado<null>> {
  return chamar<null>(base, '/sessao', { method: 'DELETE', headers: { accept: 'application/json' } }, buscar, false);
}

export function eu(base: string, buscar: Buscar = fetch): Promise<Resultado<Eu>> {
  return chamar<Eu>(base, '/eu', { method: 'GET', headers: { accept: 'application/json' } }, buscar, true);
}

// ---- Um login, duas áreas (PLAN-014, C9, D-12) -----------------------------------------------------------------------------
// A área de origem pede um bilhete de uso único (`POST /sessao/area`); a página da área de destino o resgata (`POST /sessao/area/resgate`).
// O bilhete viaja no fragmento da URL (`#b=`), é tirado da barra antes de qualquer pedido e vai à API só no corpo. Aqui ele nunca é
// guardado, registrado nem posto em URL de pedido. Quem decide é o servidor; a tela só conduz.

export type Destino = 'suporte' | 'admin';
export interface OrigensDasAreas {
  suporte: string | null;
  admin: string | null;
}
export interface TrocaDto {
  bilhete: string;
  url: string;
}

export const MSG_TROCA_RECUSADA = 'Não deu para abrir esta área. Entre de novo.';
/** Página de resgate, a mesma nas duas áreas. */
export const CAMINHO_RESGATE = '/equipe/entrar/area';

const BILHETE_FORMATO = /^[A-Za-z0-9_-]{1,64}$/;
const MAX_URL_TROCA = 512;

/** 1 a 64 caracteres seguros para URL. */
export function bilheteValido(b: unknown): b is string {
  return typeof b === 'string' && BILHETE_FORMATO.test(b);
}

function erroTroca(): ErroApi {
  return { status: 0, codigo: 'troca_recusada', mensagem: MSG_TROCA_RECUSADA, muitasTentativas: false };
}

/** Texto da tela para um erro de troca: o texto único, salvo `ip_recusado` e 429, que mostram a mensagem da API. */
export function mensagemDaTroca(e: ErroApi): string {
  return e.codigo === 'ip_recusado' || e.muitasTentativas ? e.mensagem : MSG_TROCA_RECUSADA;
}

/**
 * Origem de cada área, vinda da configuração do site (`PUBLIC_EQUIPE_SUPORTE_URL` e `PUBLIC_EQUIPE_ADMIN_URL`). É a lista de
 * confiança do navegador: o endereço que a API devolve só é seguido se a origem for exatamente uma destas.
 */
export function origensDasAreas(
  env: Record<string, string | undefined> | undefined = (import.meta as unknown as { env?: Record<string, string | undefined> }).env,
): OrigensDasAreas {
  return { suporte: urlBase(env?.PUBLIC_EQUIPE_SUPORTE_URL), admin: urlBase(env?.PUBLIC_EQUIPE_ADMIN_URL) };
}

/**
 * Endereço seguro para abrir a outra área, ou `null`. Aceita só: texto absoluto http/https, sem credenciais, origem IGUAL à da área de
 * destino, caminho exato da página de resgate, sem consulta e fragmento `#b=<bilhete>`. O resultado é REMONTADO a partir da origem
 * da lista, nunca devolvido como veio.
 */
export function destinoDaTroca(url: unknown, destino: Destino, origens: OrigensDasAreas): string | null {
  if (destino !== 'suporte' && destino !== 'admin') return null;
  const permitida = origens[destino];
  if (!permitida || typeof url !== 'string' || url.length === 0 || url.length > MAX_URL_TROCA) return null;
  let u: URL;
  try {
    u = new URL(url);
  } catch {
    return null;
  }
  if (u.protocol !== 'http:' && u.protocol !== 'https:') return null;
  if (u.username !== '' || u.password !== '' || u.origin !== permitida) return null;
  if (u.pathname !== CAMINHO_RESGATE || u.search !== '' || !u.hash.startsWith('#b=')) return null;
  const bilhete = u.hash.slice(3);
  if (!bilheteValido(bilhete)) return null;
  return `${permitida}${CAMINHO_RESGATE}#b=${bilhete}`;
}

/** Pede o bilhete para a outra área. A API decide (papel, rede, bloqueios); a resposta só vale com `bilhete` e `url` em texto. */
export async function pedirTrocaDeArea(base: string, destino: Destino, buscar: Buscar = fetch): Promise<Resultado<TrocaDto>> {
  if (destino !== 'suporte' && destino !== 'admin') return { ok: false, erro: erroTroca() };
  const r = await chamar<TrocaDto>(
    base,
    '/sessao/area',
    { method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json' }, body: JSON.stringify({ destino }) },
    buscar,
    true,
  );
  if (!r.ok) return r;
  const d = r.dados as Partial<TrocaDto>;
  if (typeof d.bilhete !== 'string' || typeof d.url !== 'string') return { ok: false, erro: erroTroca() };
  return { ok: true, dados: { bilhete: d.bilhete, url: d.url } };
}

/** Resgata o bilhete (público; a origem do pedido decide a área). O bilhete vai só no corpo; formato ruim nem sai da máquina. */
export function resgatarBilhete(base: string, bilhete: string, buscar: Buscar = fetch): Promise<Resultado<Sessao>> {
  if (!bilheteValido(bilhete)) return Promise.resolve({ ok: false, erro: erroTroca() });
  return chamar<Sessao>(
    base,
    '/sessao/area/resgate',
    { method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json' }, body: JSON.stringify({ bilhete }) },
    buscar,
    true,
  );
}

// ---- Telas 6 e 7 em modo real (PLAN-012, C4) -------------------------------------------------------------------------------
// Regras desta parte: nenhuma repetição automática (quem repete é a pessoa, de propósito); sem rede ANTES de enviar vira
// "Não enviado" (nada saiu); pedido que não é leitura e foi rejeitado depois de sair, ou respondido 202/504, vira
// "Não confirmado" (pode ter sido feito). Leitura (GET) mantém o texto de rede. Nada é guardado no navegador.

export const MSG_NAO_ENVIADO = 'Não enviado: sem conexão. Nada fica guardado para enviar depois; tente de novo quando a conexão voltar.';
export const MSG_NAO_CONFIRMADO = 'Não confirmado: pode ter sido feito. Confira a situação antes de repetir.';
export const MSG_ID_INVALIDO = 'O id do cliente não é válido.';
export const MSG_REAUTH_INVALIDA = 'Confira a senha e o código de 6 dígitos.';

/** uuid4 em minúsculas: o formato real de `usuarios.id` (a API valida igual). */
const ID_CLIENTE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

/** Id normalizado (aparado, minúsculo) se tem o formato de uuid4; senão `null`. */
export function idClienteValido(bruto: unknown): string | null {
  if (typeof bruto !== 'string') return null;
  const t = bruto.trim().toLowerCase();
  return ID_CLIENTE.test(t) ? t : null;
}

/** Só `false` conta como sem rede (`undefined` ou `true` = com rede). */
function semRedeAgora(): boolean {
  return typeof navigator !== 'undefined' && (navigator as { onLine?: boolean }).onLine === false;
}

type SemRede = () => boolean;

const erroLocal = (codigo: string, mensagem: string): Resultado<never> => ({ ok: false, erro: { status: 0, codigo, mensagem, muitasTentativas: false } });
const erroNaoConfirmado = (status: number): Resultado<never> => ({ ok: false, erro: { status, codigo: 'nao_confirmado', mensagem: MSG_NAO_CONFIRMADO, muitasTentativas: false } });

async function chamarReal<T>(base: string, caminho: string, init: RequestInit, buscar: Buscar, semRede: SemRede): Promise<Resultado<T>> {
  const leitura = (init.method ?? 'GET') === 'GET';
  if (semRede()) return leitura ? erroLocal('rede', MSG_SEM_REDE) : erroLocal('nao_enviado', MSG_NAO_ENVIADO);
  let res: Response;
  try {
    res = await buscar(`${base}/equipe/v1${caminho}`, { ...init, credentials: 'include', redirect: 'error' });
  } catch {
    // Uma tentativa só, sem repetir. Escrita rejeitada depois de sair: pode ter chegado ao servidor.
    return leitura ? erroLocal('rede', MSG_SEM_REDE) : erroNaoConfirmado(0);
  }
  if (!leitura && (res.status === 202 || res.status === 504)) return erroNaoConfirmado(res.status);
  let corpo: unknown = null;
  if (res.status !== 204) {
    try {
      corpo = await res.json();
    } catch {
      corpo = null;
    }
  }
  if (!res.ok) return { ok: false, erro: lerErro(res.status, corpo) };
  if (!corpo || typeof corpo !== 'object') return leitura ? { ok: false, erro: lerErro(res.status, null) } : erroNaoConfirmado(res.status);
  return { ok: true, dados: corpo as T };
}

const CAB_JSON = { 'content-type': 'application/json', accept: 'application/json' };
const CAB_LEITURA = { accept: 'application/json' };

export interface BuscaDto {
  cliente: { id: string; nome: string } | null;
}
export interface DocumentoDto {
  tipo: string;
  documento: string;
  /** ISO 8601 com Z. */
  validoAte: string;
}
export interface EncerradasDto {
  encerradas: number;
}
export interface AcaoDaFicha {
  id: string;
  reauth: boolean;
  motivo: boolean;
}
/**
 * Ficha do cliente como a API devolve (C3). Os blocos que o papel não vê NÃO vêm (chave ausente, nunca nula); por isso quase tudo é
 * opcional aqui. O modelo de tela (`clientes-real.ts`) trata cada campo como não confiável.
 */
export interface FichaDto {
  conta?: {
    id?: string;
    nome?: string;
    email?: string;
    criadoEm?: string | null;
    ultimoAcesso?: string | null;
    situacao?: string;
    suspensaEm?: string | null;
    documento?: { tipo?: string; mascarado?: string } | null;
  };
  plano?: { id?: string; nome?: string } | null;
  plugin?: { ativo?: boolean; baixou?: boolean; conectou?: boolean; ultimaConexao?: string | null; ias?: string[] };
  pluginUso?: { perguntas?: number; diasEntrePrimeiraEUltima?: number };
  assinatura?: Record<string, unknown> | null;
  notaFiscal?: { nome?: string; documento?: { tipo?: string; mascarado?: string } | null } | null;
  faturas?: { vencimento?: string; pagoEm?: string | null; valorCentavos?: number; forma?: string; situacao?: string }[] | null;
  faturasErro?: string | null;
  /** MD-2 (PLAN-014): só na ficha do Suporte. Faturas só com datas e situação; nunca valor, forma nem documento. */
  quitacao?: {
    situacao?: string;
    proximaCobranca?: string | null;
    ultimoPagamentoEm?: string | null;
    faturas?: { vencimento?: string; pagoEm?: string | null; situacao?: string }[] | null;
    faturasErro?: string | null;
  };
  aparelhos?: { nome?: string; ultimoUso?: string | null }[];
  historico?: { quando?: string | null; texto?: string; categoria?: string }[];
  acoes?: AcaoDaFicha[];
}

/** Busca por e-mail completo ou id. O termo vai no CORPO (nunca na URL). Resposta igual para "não existe" e "formato inválido". */
export function buscarCliente(base: string, termo: string, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<BuscaDto>> {
  return chamarReal<BuscaDto>(base, '/clientes/busca', { method: 'POST', headers: CAB_JSON, body: JSON.stringify({ termo }) }, buscar, semRede);
}

/** Abre a ficha (a API grava `ver_ficha`; por isso nunca é chamada sozinha, só por uma ação da pessoa). */
export function fichaCliente(base: string, id: string, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<FichaDto>> {
  const uid = idClienteValido(id);
  if (!uid) return Promise.resolve(erroLocal('id_invalido', MSG_ID_INVALIDO));
  return chamarReal<FichaDto>(base, `/clientes/${uid}`, { method: 'GET', headers: CAB_LEITURA }, buscar, semRede);
}

/** Senha e código do app, no corpo da própria ação (D-15, PLAN-014). Vale para esta ação só; nada é guardado. */
export interface Confirmacao {
  senha: string;
  codigo: string;
}

/**
 * Confirmação como a API a aceita (senha de 1 a 128 caracteres, código de 6 dígitos), copiada só com as duas chaves; `null` se algo
 * fugir disso (a chamada nem sai). O objeto devolvido vai direto para o corpo do pedido e não é guardado aqui.
 */
export function confirmacaoValida(bruto: unknown): Confirmacao | null {
  if (!bruto || typeof bruto !== 'object') return null;
  const { senha, codigo } = bruto as { senha?: unknown; codigo?: unknown };
  if (typeof senha !== 'string' || senha.length === 0 || senha.length > 128 || typeof codigo !== 'string' || !codigoValido(codigo)) return null;
  return { senha, codigo };
}

/**
 * Documento inteiro: a senha e o código do app vão no MESMO corpo (D-15; não existe mais janela de 5 minutos). O valor vem só desta
 * resposta e vale até `validoAte`.
 */
export function documentoCliente(base: string, id: string, motivo: string, confirmacao: Confirmacao, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<DocumentoDto>> {
  const uid = idClienteValido(id);
  if (!uid) return Promise.resolve(erroLocal('id_invalido', MSG_ID_INVALIDO));
  const c = confirmacaoValida(confirmacao);
  if (!c) return Promise.resolve(erroLocal('dados_invalidos', MSG_REAUTH_INVALIDA));
  return chamarReal<DocumentoDto>(base, `/clientes/${uid}/documento`, { method: 'POST', headers: CAB_JSON, body: JSON.stringify({ motivo, confirmacao: c }) }, buscar, semRede);
}

/** Encerrar as sessões do cliente: também pede a confirmação no corpo (D-15). */
export function encerrarSessoes(base: string, id: string, motivo: string, confirmacao: Confirmacao, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<EncerradasDto>> {
  const uid = idClienteValido(id);
  if (!uid) return Promise.resolve(erroLocal('id_invalido', MSG_ID_INVALIDO));
  const c = confirmacaoValida(confirmacao);
  if (!c) return Promise.resolve(erroLocal('dados_invalidos', MSG_REAUTH_INVALIDA));
  return chamarReal<EncerradasDto>(base, `/clientes/${uid}/sessoes/encerrar`, { method: 'POST', headers: CAB_JSON, body: JSON.stringify({ motivo, confirmacao: c }) }, buscar, semRede);
}

/**
 * Reautenticação separada (senha + código do app). Desde o D-15 (PLAN-014) ela não libera nenhuma ação e as telas NÃO a usam: cada
 * ação leva a confirmação no próprio corpo. Fica só como cliente da rota, que continua existindo.
 */
export function reautenticar(base: string, dados: { senha: string; codigo: string }, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<{ reauth_ate: number }>> {
  if (typeof dados.senha !== 'string' || dados.senha.length === 0 || dados.senha.length > 128 || !codigoValido(dados.codigo)) {
    return Promise.resolve(erroLocal('dados_invalidos', MSG_REAUTH_INVALIDA));
  }
  return chamarReal<{ reauth_ate: number }>(base, '/sessao/reautenticar', { method: 'POST', headers: CAB_JSON, body: JSON.stringify({ senha: dados.senha, codigo: dados.codigo }) }, buscar, semRede);
}

// ---- Tela 7, Reembolsos, em modo real (PLAN-012, C7) -----------------------------------------------------------------------
// Leitura: `GET /reembolsos` (fila por aba, cursor) e `GET /reembolsos/{id}` (detalhe). Decisão: `POST /reembolsos/{id}/decisao` com o
// cabeçalho `Idempotency-Key` (UUID v4). A chave é UMA por diálogo de decisão (quem chama a gera e a repete em cada reenvio); aqui ela só
// é conferida e enviada. Nada é repetido sozinho: 202, 504 e rede caída depois de enviar viram "Não confirmado" (`chamarReal`).
// Nenhum texto digitado vai para a URL: o caminho leva só o id numérico e a consulta só os valores de listas fechadas e o cursor assinado.

export const MSG_ID_PEDIDO_INVALIDO = 'O id do pedido não é válido.';
export const MSG_CONSULTA_INVALIDA = 'A consulta da lista não é válida.';
export const MSG_DECISAO_INVALIDA = 'Confira a decisão antes de enviar.';
export const MSG_CHAVE_INVALIDA = 'Não foi possível preparar a decisão. Feche o pop-up e abra de novo.';

export const ABAS_FILA = ['para_decidir', 'em_analise', 'decididos'] as const;
export type AbaFila = (typeof ABAS_FILA)[number];
export const ACOES_DECISAO = ['aprovar', 'recusar'] as const;
export type AcaoDecisao = (typeof ACOES_DECISAO)[number];
/** Os 4 motivos de recusa que a API conhece (nunca existe um motivo "uso"). */
export const MOTIVOS_RECUSA_IDS = ['fora_do_prazo', 'pagamento_nao_identificado', 'pedido_repetido', 'indicio_de_fraude'] as const;
export type MotivoRecusaId = (typeof MOTIVOS_RECUSA_IDS)[number];

const ID_PEDIDO = /^[0-9]{1,12}$/;
const CURSOR_FORMA = /^[A-Za-z0-9_-]{1,255}\.[A-Za-z0-9_-]{1,255}$/;
const CHAVE_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

/** Id de pedido: só 1 a 12 dígitos (número inteiro positivo ou texto de dígitos); senão `null`. */
export function idPedidoValido(bruto: unknown): string | null {
  const t = typeof bruto === 'number' && Number.isSafeInteger(bruto) ? String(bruto) : typeof bruto === 'string' ? bruto.trim() : '';
  return ID_PEDIDO.test(t) && Number(t) >= 1 ? t : null;
}

export function chaveDeDecisaoValida(bruto: unknown): bruto is string {
  return typeof bruto === 'string' && CHAVE_V4.test(bruto);
}

/** Chave nova de uma decisão: UUID v4 por `crypto.randomUUID()`. `gerar` só existe para os testes. Se não vier um v4, lança (nunca envia sem chave). */
export function novaChaveDeDecisao(gerar: () => string = () => globalThis.crypto.randomUUID()): string {
  const c = gerar();
  if (!chaveDeDecisaoValida(c)) throw new Error('chave de decisão inválida');
  return c;
}

export interface ConsultaFila {
  aba: AbaFila;
  /** `true` pede só os de revisão manual; ausente/`false` não filtra. */
  revisao?: boolean;
  /** `true` pede só os de prazo vencido; ausente/`false` não filtra. */
  vencido?: boolean;
  limite?: number;
  /** Cursor assinado que a API devolveu na página anterior. */
  cursor?: string | null;
}

/** Texto da consulta (`?aba=…`) só com valores de lista fechada, número limitado e o cursor da API; `null` se algo fugir disso. */
export function consultaDaFila(c: ConsultaFila): string | null {
  if (!(ABAS_FILA as readonly string[]).includes(c.aba)) return null;
  const p = new URLSearchParams();
  p.set('aba', c.aba);
  if (c.revisao === true) p.set('revisao', '1');
  if (c.vencido === true) p.set('vencido', '1');
  if (c.limite !== undefined) {
    if (!Number.isInteger(c.limite) || c.limite < 1 || c.limite > 50) return null;
    p.set('limite', String(c.limite));
  }
  if (c.cursor !== undefined && c.cursor !== null) {
    if (c.cursor.length > 512 || !CURSOR_FORMA.test(c.cursor)) return null;
    p.set('cursor', c.cursor);
  }
  return `?${p.toString()}`;
}

export interface ContagensDto {
  paraDecidir?: number;
  emAnalise?: number;
  decididos?: number;
  vencidos?: number;
}
export interface DecisaoDoItemDto {
  resultado?: string;
  origem?: string;
  motivoRecusa?: string | null;
  decididoEm?: string | null;
  decididoPor?: { tipo?: string; nome?: string | null } | null;
}
export interface ItemFilaDto {
  id?: number;
  situacao?: string;
  aba?: string;
  cliente?: { id?: string; nome?: string | null; emailMascarado?: string };
  plano?: { id?: string; nome?: string } | null;
  pedidoEm?: string | null;
  prazo?: string | null;
  vencido?: boolean;
  diaN?: number | null;
  pagoEm?: string | null;
  revisaoManual?: boolean;
  origem?: string;
  decisaoEstado?: string | null;
  decisao?: DecisaoDoItemDto;
}
export interface FilaDto {
  itens?: ItemFilaDto[];
  contagens?: ContagensDto;
  proximoCursor?: string | null;
}
/** Detalhe como a API devolve (C5). Chave ausente = bloco que o papel não vê (nunca nula): por isso quase tudo é opcional. */
export interface DetalheDto extends ItemFilaDto {
  revisao?: { tipo?: string; outraContaId?: string | null } | null;
  questionario?: { motivo?: string; melhorar?: string } | null;
  fotoUso?: {
    baixou?: boolean;
    downloads?: number;
    primeiraConexao?: string | null;
    ultimaConexao?: string | null;
    diasEntrePrimeiraEUltima?: number;
    perguntas?: number;
    ias?: { ia?: string; perguntas?: number }[];
  } | null;
  pagamentos?: { data?: string; valorCentavos?: number; forma?: string; situacao?: string }[] | null;
  pagamentosErro?: string | null;
  valorEstornavelCentavos?: number | null;
  motivosRecusa?: { id?: string; rotulo?: string; textoCliente?: string; disponivel?: boolean }[];
}
export interface CorpoDecisao {
  acao: AcaoDecisao;
  motivo: string;
  /** Só na recusa, e de lista fechada. */
  motivoRecusa?: MotivoRecusaId;
  /** D-15: senha e código do app no corpo da decisão. Cada tentativa leva uma confirmação nova; fica FORA do hash da `Idempotency-Key`. */
  confirmacao?: Confirmacao;
}
export interface DecisaoDto {
  pedido?: { id?: number; situacao?: string };
}

/** Uma página da fila. Cada chamada é um clique da pessoa (e a API grava `ver_fila_reembolsos`): nunca em laço. */
export function filaReembolsos(base: string, consulta: ConsultaFila, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<FilaDto>> {
  const q = consultaDaFila(consulta);
  if (q === null) return Promise.resolve(erroLocal('consulta_invalida', MSG_CONSULTA_INVALIDA));
  return chamarReal<FilaDto>(base, `/reembolsos${q}`, { method: 'GET', headers: CAB_LEITURA }, buscar, semRede);
}

/** Detalhe de um pedido (a API grava `ver_reembolso`): só por clique da pessoa. */
export function detalheReembolso(base: string, id: unknown, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<DetalheDto>> {
  const n = idPedidoValido(id);
  if (!n) return Promise.resolve(erroLocal('id_invalido', MSG_ID_PEDIDO_INVALIDO));
  return chamarReal<DetalheDto>(base, `/reembolsos/${n}`, { method: 'GET', headers: CAB_LEITURA }, buscar, semRede);
}

/**
 * Decisão. `chave` é a do diálogo e VAI IGUAL em todo reenvio dele (depois de rede caída, em "Conferir de novo"); a confirmação (D-15) é nova a cada tentativa.
 * Sem rede antes de enviar: "Não enviado" (nada saiu). Rede caída depois de enviar, 202 ou 504: "Não confirmado" (pode ter sido feito).
 * Uma tentativa por chamada; nunca repete sozinha.
 */
export function decidirReembolso(base: string, id: unknown, corpo: CorpoDecisao, chave: unknown, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<DecisaoDto>> {
  const n = idPedidoValido(id);
  if (!n) return Promise.resolve(erroLocal('id_invalido', MSG_ID_PEDIDO_INVALIDO));
  if (!chaveDeDecisaoValida(chave)) return Promise.resolve(erroLocal('chave_invalida', MSG_CHAVE_INVALIDA));
  const recusa = corpo.acao === 'recusar';
  if (
    !(ACOES_DECISAO as readonly string[]).includes(corpo.acao) || typeof corpo.motivo !== 'string' ||
    (recusa ? !(MOTIVOS_RECUSA_IDS as readonly string[]).includes(corpo.motivoRecusa ?? '') : corpo.motivoRecusa !== undefined)
  ) {
    return Promise.resolve(erroLocal('decisao_invalida', MSG_DECISAO_INVALIDA));
  }
  // Sem confirmação o corpo sai como antes (a API responde 403 `reautenticar`); com ela, só as duas chaves e no formato certo.
  const conf = corpo.confirmacao === undefined ? undefined : confirmacaoValida(corpo.confirmacao);
  if (conf === null) return Promise.resolve(erroLocal('dados_invalidos', MSG_REAUTH_INVALIDA));
  const parte = recusa ? { acao: corpo.acao, motivo: corpo.motivo, motivoRecusa: corpo.motivoRecusa } : { acao: corpo.acao, motivo: corpo.motivo };
  const enviado = conf ? { ...parte, confirmacao: conf } : parte;
  return chamarReal<DecisaoDto>(
    base,
    `/reembolsos/${n}/decisao`,
    { method: 'POST', headers: { ...CAB_JSON, 'idempotency-key': chave }, body: JSON.stringify(enviado) },
    buscar,
    semRede,
  );
}

// ---- Tela 10, Auditoria, em modo real (PLAN-014, C5, D-16) -----------------------------------------------------------------------
// Leitura: `GET /auditoria` (filtros e paginação por `antes`, keyset), `GET /auditoria/opcoes` (pessoas e ações das listas) e
// `POST /auditoria/cadeia` (conferência, corpo `{}`). Só Admin no `admin.`. Cada leitura é um clique da pessoa e fica na auditoria da API:
// nunca em laço. A consulta usa `URLSearchParams` e só leva valores já conferidos no formato; nada digitado vai sem conferência.

export const ACAO_DA_AUDITORIA = 'ver_auditoria';
export const ACAO_DA_CADEIA = 'conferir_cadeia_auditoria';
const LIMITE_MAXIMO_AUDITORIA = 100;
const DIAS_MAXIMOS_AUDITORIA = 400;
const ID_PESSOA = /^[A-Za-z0-9_-]{1,64}$/;
const DATA_ISO = /^(\d{4})-(\d{2})-(\d{2})$/;

export interface FiltrosAuditoria {
  pessoa?: string;
  acao?: string;
  /** uuid4 do cliente. */
  cliente?: string;
  /** Número do pedido de reembolso. */
  pedido?: string;
  /** `AAAA-MM-DD` (dia em Brasília). */
  de?: string;
  ate?: string;
  limite?: number;
}
export interface ItemAuditoriaDto {
  id?: number;
  /** ISO 8601 com Z. */
  quando?: string;
  pessoa?: { id?: string; nome?: string; papel?: string } | null;
  acao?: string;
  acaoRotulo?: string;
  alvo?: { tipo?: string; id?: string } | null;
  motivo?: string | null;
}
export interface AuditoriaDto {
  itens?: ItemAuditoriaDto[];
  proximo?: number | null;
}
export interface OpcoesAuditoriaDto {
  pessoas?: { id?: string; nome?: string; papel?: string; removida?: boolean }[];
  acoes?: { id?: string; rotulo?: string }[];
}
export interface CadeiaDto {
  situacao?: string;
  linhasConferidas?: number;
  primeiraLinha?: { id?: number; quando?: string } | null;
  ultimaLinha?: { id?: number; quando?: string } | null;
  quebradaNaLinha?: number;
  carimbo?: string;
}

/** `AAAA-MM-DD` que existe no calendário, como número de dias (UTC) para comparar; senão `null`. */
function diaDoCalendario(bruto: string): number | null {
  const m = DATA_ISO.exec(bruto);
  if (!m) return null;
  const [a, mes, d] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const t = Date.UTC(a, mes - 1, d);
  const x = new Date(t);
  if (x.getUTCFullYear() !== a || x.getUTCMonth() !== mes - 1 || x.getUTCDate() !== d) return null;
  return Math.round(t / 86_400_000);
}

/**
 * Texto da consulta (`?pessoa=…`) só com chaves da lista fechada e valores no formato certo; `''` sem filtro; `null` se algo fugir disso
 * (a chamada nem sai). `antes` é o `proximo` da página anterior (keyset).
 */
export function consultaDaAuditoria(f: FiltrosAuditoria, antes?: number | null): string | null {
  const p = new URLSearchParams();
  if (f.pessoa !== undefined) {
    if (!ID_PESSOA.test(f.pessoa)) return null;
    p.set('pessoa', f.pessoa);
  }
  if (f.acao !== undefined) {
    if (!ID_PESSOA.test(f.acao)) return null;
    p.set('acao', f.acao);
  }
  if (f.cliente !== undefined) {
    const uid = idClienteValido(f.cliente);
    if (!uid) return null;
    p.set('cliente', uid);
  }
  if (f.pedido !== undefined) {
    const n = idPedidoValido(f.pedido);
    if (!n) return null;
    p.set('pedido', n);
  }
  const de = f.de !== undefined ? diaDoCalendario(f.de) : undefined;
  const ate = f.ate !== undefined ? diaDoCalendario(f.ate) : undefined;
  if (de === null || ate === null) return null;
  if (de !== undefined && ate !== undefined && (de > ate || ate - de > DIAS_MAXIMOS_AUDITORIA)) return null;
  if (de !== undefined) p.set('de', f.de as string);
  if (ate !== undefined) p.set('ate', f.ate as string);
  if (f.limite !== undefined) {
    if (!Number.isInteger(f.limite) || f.limite < 1 || f.limite > LIMITE_MAXIMO_AUDITORIA) return null;
    p.set('limite', String(f.limite));
  }
  if (antes !== undefined && antes !== null) {
    if (!Number.isSafeInteger(antes) || antes < 1) return null;
    p.set('antes', String(antes));
  }
  const texto = p.toString();
  return texto === '' ? '' : `?${texto}`;
}

/** Uma página da auditoria. Cada chamada é um clique da pessoa (a API grava `ver_auditoria`). */
export function listarAuditoria(base: string, filtros: FiltrosAuditoria, antes?: number | null, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<AuditoriaDto>> {
  const q = consultaDaAuditoria(filtros, antes);
  if (q === null) return Promise.resolve(erroLocal('consulta_invalida', MSG_CONSULTA_INVALIDA));
  return chamarReal<AuditoriaDto>(base, `/auditoria${q}`, { method: 'GET', headers: CAB_LEITURA }, buscar, semRede);
}

/** Pessoas e ações para os filtros (a API não grava linha aqui). */
export function opcoesAuditoria(base: string, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<OpcoesAuditoriaDto>> {
  return chamarReal<OpcoesAuditoriaDto>(base, '/auditoria/opcoes', { method: 'GET', headers: CAB_LEITURA }, buscar, semRede);
}

/** Conferir a cadeia: POST sem corpo útil (`{}`). Só por clique da pessoa; nunca repetido sozinho. */
export function conferirCadeia(base: string, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<CadeiaDto>> {
  return chamarReal<CadeiaDto>(base, '/auditoria/cadeia', { method: 'POST', headers: CAB_JSON, body: '{}' }, buscar, semRede);
}
