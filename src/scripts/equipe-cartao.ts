/**
 * Entrada dos cartões da equipe (PLAN-009, §5.8). Não escreve HTML: só põe `.is-in` quando o cartão entra na tela
 * (a cortina da foto e a cascata do nome/cargo são CSS, só com <html>.anim). Sem tilt, brilho nem efeito magnético
 * (removidos por pedido do dono: o hover é minimalista).
 */
const cards = Array.from(document.querySelectorAll<HTMLElement>('[data-cv-card]'));

/* Entrada: sem IntersectionObserver, mostra tudo. */
if ('IntersectionObserver' in window) {
  const io = new IntersectionObserver(
    (itens) => {
      for (const it of itens) {
        if (!it.isIntersecting) continue;
        it.target.classList.add('is-in');
        io.unobserve(it.target);
      }
    },
    { threshold: 0.15 },
  );
  cards.forEach((c) => io.observe(c));
} else {
  cards.forEach((c) => c.classList.add('is-in'));
}
