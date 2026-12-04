/**
 * Abas (controle segmentado) da equipe (PLAN-011, passo A): `role="tablist"`, setas, Home e End; ativação automática.
 * Só troca `aria-selected`, `tabindex` e `hidden` dos painéis que as abas apontam por `aria-controls`. Nada é guardado.
 */

/** Próxima aba por teclado: as setas dão a volta; Home e End vão às pontas. `null` = tecla ignorada. */
export function proximaAba(atual: number, tecla: string, total: number): number | null {
  if (total <= 0) return null;
  switch (tecla) {
    case 'ArrowRight':
    case 'ArrowDown':
      return (atual + 1) % total;
    case 'ArrowLeft':
    case 'ArrowUp':
      return (atual - 1 + total) % total;
    case 'Home':
      return 0;
    case 'End':
      return total - 1;
    default:
      return null;
  }
}

function ligarAbas(lista: HTMLElement): void {
  const abas = Array.from(lista.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
  if (abas.length === 0) return;
  const painel = (a: HTMLElement) => {
    const id = a.getAttribute('aria-controls');
    return id ? document.getElementById(id) : null;
  };
  const selecionar = (indice: number, foco: boolean) => {
    abas.forEach((a, i) => {
      const on = i === indice;
      a.setAttribute('aria-selected', String(on));
      a.tabIndex = on ? 0 : -1;
      const p = painel(a);
      if (p) p.hidden = !on;
    });
    if (foco) abas[indice].focus();
  };
  abas.forEach((a, i) => {
    a.addEventListener('click', () => selecionar(i, false));
    a.addEventListener('keydown', (e) => {
      const n = proximaAba(i, e.key, abas.length);
      if (n === null) return;
      e.preventDefault();
      selecionar(n, true);
    });
  });
  const inicial = abas.findIndex((a) => a.getAttribute('aria-selected') === 'true');
  selecionar(inicial >= 0 ? inicial : 0, false);
}

export function iniciarAbas(): void {
  document.querySelectorAll<HTMLElement>('[data-eq-abas]').forEach(ligarAbas);
}
