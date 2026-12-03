/**
 * Lógica pura do comparativo "sem x com a Órbita" (PLAN-009-REMEDIATION, R5b). Sem DOM, sem Astro: testável em `node --test`.
 * A escala vem de dados.solucao.comparativo.escala e é a mesma em todas as tarefas (a estimativa é do trabalho como um todo).
 * Nenhum número de ganho é escrito aqui: tudo sai da escala recebida.
 */
export interface Escala {
  sem: number;
  com: number;
}

/** Limita o progresso (0 a 1). Valor inválido (NaN) vale 0. */
const limitar = (p: number): number => (Number.isFinite(p) ? Math.min(1, Math.max(0, p)) : 0);

/** Valor inteiro exibido na contagem: começa em `escala.sem`, termina em `escala.com` e nunca passa dele. */
export function valorNoProgresso(escala: Escala, progresso: number): number {
  const v = escala.sem + (escala.com - escala.sem) * limitar(progresso);
  return Math.min(escala.com, Math.max(escala.sem, Math.round(v)));
}

/** Largura da barra em % do valor máximo da escala (0 a 100). */
export function larguraPercentual(escala: Escala, valor: number): number {
  if (!Number.isFinite(valor) || valor <= 0) return 0;
  return Math.min(100, (valor / escala.com) * 100);
}

/** "4x" durante a contagem; "até 10x" no valor final. */
export function rotuloDoValor(escala: Escala, valor: number): string {
  return valor >= escala.com ? `até ${escala.com}x` : `${valor}x`;
}

/** Valores inteiros, em ordem, da contagem de `sem` até `com`. */
export function passosDaContagem(escala: Escala): number[] {
  const passos: number[] = [];
  for (let v = escala.sem; v <= escala.com; v++) passos.push(v);
  return passos;
}
