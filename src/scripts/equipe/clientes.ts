/**
 * Tela de Clientes (PLAN-011, tela 6): funções puras da busca e da confirmação. Nada aqui toca em DOM, rede, timer ou
 * armazenamento; o que mexe na página fica em `cliente-acoes.ts`.
 *
 * A busca só vale com o e-mail COMPLETO ou o id (`cli_` + 6 a 12 letras minúsculas ou dígitos). Texto parcial, nome ou qualquer
 * outra coisa dá o mesmo resultado de um e-mail que não existe: "Nada encontrado", sem dizer se a conta existe.
 */

export const BUSCA_MAX = 254;
/** Quanto tempo o documento inteiro fica visível depois do motivo e da reautenticação (exemplo, sem ir para URL). */
export const DOCUMENTO_SEGUNDOS = 60;

const RE_EMAIL = /^[^\s@<>"',;:\\]+@[^\s@<>"',;:\\]+\.[^\s@<>"',;:\\]+$/;
const RE_ID = /^cli_[a-z0-9]{6,12}$/;

export type TipoBusca = 'email' | 'id' | 'invalida';

/** Texto da busca pronto para comparar: só string, sem espaços nas pontas, minúsculo, até 254 caracteres. Vazio = sem busca. */
export function normalizarBusca(bruto: unknown): string {
  if (typeof bruto !== 'string') return '';
  const t = bruto.trim();
  return t.length > BUSCA_MAX ? '' : t.toLowerCase();
}

export function tipoDeBusca(normalizado: string): TipoBusca {
  if (RE_ID.test(normalizado)) return 'id';
  if (RE_EMAIL.test(normalizado)) return 'email';
  return 'invalida';
}

export interface ClienteBuscavel {
  id: string;
  email: string;
}

/** O cliente cujo e-mail (inteiro) ou id é igual ao buscado; `null` para tudo o mais (parcial, nome, inválido, inexistente). */
export function localizarCliente<T extends ClienteBuscavel>(bruto: unknown, clientes: readonly T[]): T | null {
  const q = normalizarBusca(bruto);
  const tipo = tipoDeBusca(q);
  if (tipo === 'invalida') return null;
  return clientes.find((c) => (tipo === 'id' ? c.id.toLowerCase() === q : c.email.toLowerCase() === q)) ?? null;
}

/** Confirmação de apagar: a pessoa digita o id inteiro, igual (só as pontas são aparadas). */
export function confirmaId(digitado: unknown, id: string): boolean {
  return typeof digitado === 'string' && id.length > 0 && digitado.trim() === id;
}

/** Aviso lido pelo leitor de tela enquanto o documento está visível. */
export function avisoDocumento(segundos: number = DOCUMENTO_SEGUNDOS): string {
  return `Documento visível por ${segundos} segundos. Depois some sozinho.`;
}

export const AVISO_DOCUMENTO_OCULTO = 'Documento oculto de novo.';

// ---- Formato do JSON da tela (contrato interno de exemplo) ---------------------------------------------------------------

export interface CampoFicha {
  rotulo: string;
  valor: string;
}
export interface BlocoFicha {
  principais: CampoFicha[];
  secoes: { titulo: string; campos: CampoFicha[] }[];
}
export interface PilulaFicha {
  rotulo: string;
  tom: string;
  forma: string;
}
export interface AcaoFicha {
  id: string;
  rotulo: string;
  ajuda: string;
  tipo: 'toast' | 'motivo' | 'apagar';
  resultado: string;
  perigo?: boolean;
  titulo?: string;
  verbo?: string;
  reauth?: boolean;
}
export interface ClienteFicha {
  id: string;
  nome: string;
  email: string;
  plano: string;
  caso: string;
  situacao: PilulaFicha;
  conta: BlocoFicha & { documento: { tipo: string; mascarado: string; documentoInteiro?: string } };
  /** Só nos JSON de Financeiro e Admin. */
  assinatura?: BlocoFicha & { faturas: { data: string; valor: string; forma: string; situacao: string }[] };
  /** `uso` (perguntas e dias de uso) só no JSON da área Admin. */
  plugin: BlocoFicha & { uso?: { perguntas: string; diasDeUso: string } };
  aparelhos: { nome: string; ultimo: string }[];
  historico: { quando: string; texto: string; forma: string }[];
  chamados: { id: string; assunto: string; situacao: string; quando: string }[];
  acoes: AcaoFicha[];
}
