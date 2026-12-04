/**
 * Filtro rápido "Filtrar nesta lista" (PLAN-011, passo A): esconde as linhas de uma tabela que não casam com o que a pessoa digita.
 * Só no navegador, nada é enviado nem guardado (o campo não está dentro de formulário). Conta "N de M" numa região `aria-live`.
 */

/** Minúsculas, sem acento, espaços colapsados: "  Órbita  Fiscal " vira "orbita fiscal". */
export function normalizar(texto: string): string {
  return texto
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .trim();
}

/** Todas as palavras da consulta precisam aparecer no texto (sem acento nem caixa). Consulta vazia casa com tudo. */
export function corresponde(texto: string, consulta: string): boolean {
  const alvo = normalizar(texto);
  const palavras = normalizar(consulta).split(' ').filter(Boolean);
  return palavras.every((p) => alvo.includes(p));
}

export function textoContagem(visiveis: number, total: number): string {
  return `${visiveis} de ${total}`;
}

function ligarFiltro(campo: HTMLInputElement): void {
  const tabela = document.getElementById(campo.getAttribute('data-eq-filtrar') ?? '');
  if (!(tabela instanceof HTMLTableElement) || !tabela.tBodies[0]) return;
  const linhas = Array.from(tabela.tBodies[0].rows);
  const textos = linhas.map((l) => l.textContent ?? '');
  const caixa = campo.closest<HTMLElement>('[data-eq-filtro-rapido]');
  const contagem = caixa?.querySelector<HTMLElement>('[data-eq-contagem]');
  const vazio = tabela.closest<HTMLElement>('[data-eq-tabela]')?.querySelector<HTMLElement>('[data-eq-filtro-vazio]');
  const aplicar = () => {
    let visiveis = 0;
    linhas.forEach((l, i) => {
      const casa = corresponde(textos[i], campo.value);
      l.hidden = !casa;
      if (casa) visiveis++;
    });
    if (contagem) contagem.textContent = textoContagem(visiveis, linhas.length);
    if (vazio) vazio.hidden = visiveis !== 0;
  };
  campo.addEventListener('input', aplicar);
  aplicar();
}

export function iniciarFiltrosRapidos(): void {
  document.querySelectorAll<HTMLInputElement>('input[data-eq-filtrar]').forEach(ligarFiltro);
}
