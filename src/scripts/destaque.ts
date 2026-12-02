/**
 * Funções puras de texto para "Nossa história" (PLAN-009). Sem HTML: quem renderiza (Astro) escapa o texto na
 * interpolação. Nada aqui cria texto novo: só recorta o que já existe. (O grifo/marca-texto foi removido por decisão do dono.)
 */

/** Separa um parágrafo em frases (depois de . ! ?), mantendo a pontuação. */
export function dividirFrases(texto: string): string[] {
  return texto
    .split(/(?<=[.!?])\s+/)
    .map((f) => f.trim())
    .filter(Boolean);
}

/**
 * Lê o padrão "N fontes contra M" de um texto de prova (N = com a Órbita, M = sem). Devolve null se o padrão não
 * existir ou se o maior valor for zero. O número vem do texto dos dados; nada é inventado aqui.
 */
export function extrairContraste(texto: string): { com: number; sem: number } | null {
  const m = /(\d+)\s+fontes?\s+contra\s+(\d+)/i.exec(texto);
  if (!m) return null;
  const com = Number(m[1]);
  const sem = Number(m[2]);
  if (!Number.isFinite(com) || !Number.isFinite(sem) || Math.max(com, sem) <= 0) return null;
  return { com, sem };
}
