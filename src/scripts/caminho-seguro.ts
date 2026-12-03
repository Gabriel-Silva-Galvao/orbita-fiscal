/**
 * Destino do ?next= depois de entrar: só caminhos deste site.
 *
 * ARES-SEC-004 (open redirect): a conferência antiga só barrava "//" e "/\" no começo. "/%09/site" (TAB depois da
 * barra) passava; o navegador remove TAB e quebra de linha de endereços e o destino virava "//site", outro domínio.
 * Agora: caractere de controle ou barra invertida em qualquer lugar é recusado, e o caminho é resolvido como URL
 * para conferir que continua na mesma origem.
 *
 * ARES-SEC-004 reapareceu (REVIEW-008/013, PLAN-008/009): "/.//evil.example", "/x/..//evil.example" e "/%2e//evil.example"
 * passam na conferência da entrada e a normalização WHATWG os devolve como "//evil.example" na mesma origem. Por isso a
 * SAÍDA também é conferida: se começa com "//" ou "/\", volta ao padrão.
 */
const BASE = 'https://orbita.invalid';
const PROIBIDO = /[\u0000-\u001f\u007f\\]/;

export function caminhoSeguro(next: string | null | undefined, padrao = '/conta'): string {
  if (!next || !next.startsWith('/') || next.startsWith('//') || PROIBIDO.test(next)) return padrao;
  try {
    const u = new URL(next, BASE);
    if (u.origin !== BASE) return padrao;
    const saida = u.pathname + u.search + u.hash;
    // A normalização de "." / ".." / %2e pode transformar uma entrada segura em "//host" (outro domínio no navegador):
    // confere a SAÍDA, não só a entrada (SEC-004 reapareceu, REVIEW-008/013; PLAN-008/009).
    if (saida.startsWith('//') || saida.startsWith('/\\')) return padrao;
    return saida;
  } catch {
    return padrao;
  }
}
