/**
 * Menu lateral recolhível (PLAN-011, passo A): o botão `[data-eq-lateral-alternar]` troca `data-recolhido` na raiz
 * `[data-eq-lateral-raiz]` e `aria-expanded` nele mesmo. O estado NÃO é guardado (recarregar volta ao menu aberto).
 */

export function valorAria(recolhido: boolean): 'true' | 'false' {
  return recolhido ? 'false' : 'true';
}

export function iniciarLateral(): void {
  document.querySelectorAll<HTMLButtonElement>('[data-eq-lateral-alternar]').forEach((bt) => {
    const raiz = bt.closest<HTMLElement>('[data-eq-lateral-raiz]');
    if (!raiz) return;
    bt.addEventListener('click', () => {
      const recolhido = !raiz.hasAttribute('data-recolhido');
      if (recolhido) raiz.setAttribute('data-recolhido', '');
      else raiz.removeAttribute('data-recolhido');
      bt.setAttribute('aria-expanded', valorAria(recolhido));
    });
  });
}
