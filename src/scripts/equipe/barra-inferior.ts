/**
 * "Mais" da barra inferior do celular (PLAN-011, tela 11): o `<details>` já abre e fecha sozinho pelo teclado; aqui só se
 * acrescenta fechar com Esc (o foco volta ao "Mais") e fechar ao tocar fora. Nada é guardado, nenhuma chamada de rede.
 */

export function iniciarBarraInferior(): void {
  const mais = document.querySelector<HTMLDetailsElement>('details[data-eq-mais]');
  if (!mais) return;
  document.addEventListener('keydown', (ev) => {
    if (ev.key !== 'Escape' || !mais.open) return;
    mais.open = false;
    mais.querySelector<HTMLElement>('summary')?.focus();
  });
  document.addEventListener('click', (ev) => {
    const alvo = ev.target;
    if (mais.open && alvo instanceof Node && !mais.contains(alvo)) mais.open = false;
  });
}
