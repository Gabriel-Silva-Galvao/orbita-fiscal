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
    res = await buscar(`${base}/equipe/v1${caminho}`, { ...init, credentials: 'include' });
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
