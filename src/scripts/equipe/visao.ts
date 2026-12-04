/**
 * Valores que vêm da URL nas telas da equipe (PLAN-011): sempre por lista fechada.
 * Nada aqui toca em DOM, rede ou armazenamento: são funções puras, testáveis em Node.
 * Valor fora da lista cai no padrão (para a visão, o padrão é o menor privilégio).
 */

export const VISOES = ['suporte', 'financeiro', 'admin'] as const;
export type Visao = (typeof VISOES)[number];

export const ESTADOS = ['normal', 'vazio', 'carregando', 'erro', 'sem-permissao', 'conflito'] as const;
export type Estado = (typeof ESTADOS)[number];

/** Devolve `bruto` se estiver na lista; senão o padrão. Não aceita nada que não seja texto. */
export function daLista<T extends string>(bruto: unknown, permitidos: readonly T[], padrao: T): T {
  if (typeof bruto !== 'string') return padrao;
  return (permitidos as readonly string[]).includes(bruto) ? (bruto as T) : padrao;
}

/** `?como=`: suporte, financeiro ou admin; qualquer outro valor vira suporte (menor privilégio). */
export function visaoDe(bruto: unknown): Visao {
  return daLista(bruto, VISOES, 'suporte');
}

/** `?estado=`: estado de exemplo da tela; qualquer outro valor vira `normal`. */
export function estadoDe(bruto: unknown): Estado {
  return daLista(bruto, ESTADOS, 'normal');
}
