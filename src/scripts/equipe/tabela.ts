/**
 * Tabela da equipe (PLAN-011, tela 1): ordenação por botão no cabeçalho, com `aria-sort`.
 * Ordena movendo as linhas que já existem (nenhum HTML é escrito); o texto do cliente nunca é reinterpretado.
 * A ordenação é estável: valores iguais mantêm a ordem em que estavam.
 */

export type Direcao = 'ascending' | 'descending';
export type TipoColuna = 'texto' | 'numero' | 'data';

/** Compara dois valores já em texto. Números por valor; texto por ordem do português, sem diferenciar acento ou caixa. */
export function comparar(a: string, b: string, tipo: TipoColuna): number {
  if (tipo === 'numero' || tipo === 'data') {
    // Data: texto ISO (AAAA-MM-DD ou com hora) vira milissegundos; inválida fica antes de todas.
    const na = tipo === 'data' ? Date.parse(a) : Number(a);
    const nb = tipo === 'data' ? Date.parse(b) : Number(b);
    const va = Number.isFinite(na) ? na : Number.NEGATIVE_INFINITY;
    const vb = Number.isFinite(nb) ? nb : Number.NEGATIVE_INFINITY;
    return va === vb ? 0 : va < vb ? -1 : 1;
  }
  return a.localeCompare(b, 'pt-BR', { sensitivity: 'base' });
}

/** Ordena uma cópia dos itens; empate mantém a ordem original (estável). */
export function ordenar<T>(itens: readonly T[], valor: (item: T) => string, tipo: TipoColuna, direcao: Direcao): T[] {
  const sinal = direcao === 'ascending' ? 1 : -1;
  return itens
    .map((item, indice) => ({ item, indice }))
    .sort((x, y) => sinal * comparar(valor(x.item), valor(y.item), tipo) || x.indice - y.indice)
    .map((x) => x.item);
}

/** Ciclo do botão: sem ordem (ou outra coluna) -> crescente -> decrescente -> crescente. */
export function proximaDirecao(atual: string | null): Direcao {
  return atual === 'ascending' ? 'descending' : 'ascending';
}

function iniciarTabela(tabela: HTMLTableElement): void {
  const corpo = tabela.tBodies[0];
  if (!corpo) return;
  const cabecas = Array.from(tabela.querySelectorAll<HTMLTableCellElement>('thead th'));
  const aviso = tabela.closest<HTMLElement>('[data-eq-tabela]')?.querySelector<HTMLElement>('[data-eq-ordem-aviso]');

  tabela.querySelectorAll<HTMLButtonElement>('button[data-eq-ordenar]').forEach((botao) => {
    botao.addEventListener('click', () => {
      const th = botao.closest('th');
      if (!th) return;
      const indice = cabecas.indexOf(th);
      if (indice < 0) return;
      const direcao = proximaDirecao(th.getAttribute('aria-sort'));
      const tipo: TipoColuna = botao.dataset.eqOrdenar === 'numero' ? 'numero' : botao.dataset.eqOrdenar === 'data' ? 'data' : 'texto';
      const linhas = Array.from(corpo.rows);
      const ordenadas = ordenar(linhas, (l) => l.cells[indice]?.dataset.valor ?? l.cells[indice]?.textContent ?? '', tipo, direcao);
      ordenadas.forEach((l) => corpo.appendChild(l));
      cabecas.forEach((c) => c.removeAttribute('aria-sort'));
      th.setAttribute('aria-sort', direcao);
      if (aviso) {
        const nome = botao.dataset.eqNome ?? '';
        aviso.textContent = `Ordenado por ${nome}, ${direcao === 'ascending' ? 'crescente' : 'decrescente'}.`;
      }
    });
  });
}

export function iniciarTabelas(): void {
  document.querySelectorAll<HTMLTableElement>('table[data-eq-ordenavel]').forEach(iniciarTabela);
}
