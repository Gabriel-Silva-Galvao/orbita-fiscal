/**
 * Endereço de link das peças compartilhadas da equipe (PLAN-011, VA-SEC-C9): `TabelaDados` e `CartaoKpi` só aceitam `#trecho`
 * ou `/caminho` do próprio site. Qualquer outra coisa (`//host`, `/\host`, `javascript:`, `https:`, caractere de controle,
 * texto longo demais, não-texto) vira `null` e a peça mostra só o texto, sem link.
 * Função pura: nada de DOM, rede ou armazenamento. O caminho passa por `caminhoSeguro` (a mesma regra do `?next=`).
 */
import { caminhoSeguro } from '../caminho-seguro.ts';

const HREF_MAX = 2048;
const PROIBIDO = /[\u0000-\u001f\u007f\\]/;
const TRECHO = /^#[\w:.-]+$/;

export function hrefSeguro(bruto: unknown): string | null {
  if (typeof bruto !== 'string' || bruto.length === 0 || bruto.length > HREF_MAX || PROIBIDO.test(bruto)) return null;
  if (bruto.startsWith('#')) return TRECHO.test(bruto) ? bruto : null;
  if (!bruto.startsWith('/') || bruto.startsWith('//')) return null;
  const saida = caminhoSeguro(bruto, '');
  return saida === '' ? null : saida;
}
