/**
 * Tema da equipe (PLAN-011, Q-P6): reaproveita a chave `of-theme` e o script de `Base.astro` (sem script inline novo).
 * Sistema = sem `data-theme` e sem chave; Claro/Escuro = `data-theme` e chave. Valor guardado só passa por lista fechada.
 */
export type Tema = 'auto' | 'light' | 'dark';

const CHAVE = 'of-theme';

/** Qualquer coisa que não seja `light` ou `dark` (storage adulterado, null) é "auto". */
export function temaValido(bruto: unknown): Tema {
  return bruto === 'light' || bruto === 'dark' ? bruto : 'auto';
}

export function lerTema(): Tema {
  try {
    return temaValido(localStorage.getItem(CHAVE));
  } catch {
    return 'auto';
  }
}

export function aplicarTema(tema: Tema): void {
  const raiz = document.documentElement;
  if (tema === 'auto') raiz.removeAttribute('data-theme');
  else raiz.setAttribute('data-theme', tema);
  try {
    if (tema === 'auto') localStorage.removeItem(CHAVE);
    else localStorage.setItem(CHAVE, tema);
  } catch {
    /* Sem armazenamento: o tema vale só nesta página. */
  }
}

/** Liga o seletor de rádios `[data-eq-tema]` (valores auto, light, dark). */
export function iniciarTema(): void {
  const radios = document.querySelectorAll<HTMLInputElement>('input[data-eq-tema]');
  const atual = lerTema();
  radios.forEach((r) => {
    r.checked = r.value === atual;
    r.addEventListener('change', () => {
      if (r.checked) aplicarTema(temaValido(r.value));
    });
  });
}
