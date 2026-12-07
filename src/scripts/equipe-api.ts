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

/** Documento inteiro: só depois de reautenticar com sucesso. O valor vem só desta resposta e vale até `validoAte`. */
export function documentoCliente(base: string, id: string, motivo: string, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<DocumentoDto>> {
  const uid = idClienteValido(id);
  if (!uid) return Promise.resolve(erroLocal('id_invalido', MSG_ID_INVALIDO));
  return chamarReal<DocumentoDto>(base, `/clientes/${uid}/documento`, { method: 'POST', headers: CAB_JSON, body: JSON.stringify({ motivo }) }, buscar, semRede);
}

export function encerrarSessoes(base: string, id: string, motivo: string, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<EncerradasDto>> {
  const uid = idClienteValido(id);
  if (!uid) return Promise.resolve(erroLocal('id_invalido', MSG_ID_INVALIDO));
  return chamarReal<EncerradasDto>(base, `/clientes/${uid}/sessoes/encerrar`, { method: 'POST', headers: CAB_JSON, body: JSON.stringify({ motivo }) }, buscar, semRede);
}

/** Reautenticação real (senha + código do app). O cookie novo chega pelo navegador; o JavaScript não o vê. */
export function reautenticar(base: string, dados: { senha: string; codigo: string }, buscar: Buscar = fetch, semRede: SemRede = semRedeAgora): Promise<Resultado<{ reauth_ate: number }>> {
  if (typeof dados.senha !== 'string' || dados.senha.length === 0 || dados.senha.length > 128 || !codigoValido(dados.codigo)) {
    return Promise.resolve(erroLocal('dados_invalidos', MSG_REAUTH_INVALIDA));
  }
  return chamarReal<{ reauth_ate: number }>(base, '/sessao/reautenticar', { method: 'POST', headers: CAB_JSON, body: JSON.stringify({ senha: dados.senha, codigo: dados.codigo }) }, buscar, semRede);
}
