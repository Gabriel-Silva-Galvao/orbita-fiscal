/**
 * Pop-up "Ler currículo" (PLAN-009, §5.8) com <dialog> nativo. Delegação de eventos no documento:
 *  - [data-cv-abrir="<id>"] abre o <dialog id="<id>"> com showModal() e guarda o botão que abriu;
 *  - fecha com o botão ×, clique no fundo (backdrop) e Esc; o foco volta ao botão que abriu;
 *  - trava a rolagem do fundo enquanto aberto (e pausa o Lenis, se houver).
 * Fade + leve subida vêm do CSS do componente (classe .saindo na saída); com movimento reduzido fecha na hora.
 * Não escreve HTML: só alterna classes e estilos.
 */
const raiz = document.documentElement;
const abridor = new WeakMap<HTMLDialogElement, HTMLElement>();
const reduzido = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function travar(travado: boolean) {
  raiz.style.overflow = travado ? 'hidden' : '';
  const lenis = (window as unknown as { __lenis?: { stop(): void; start(): void } }).__lenis;
  if (travado) lenis?.stop();
  else lenis?.start();
}

function abrir(dialogo: HTMLDialogElement, origem: HTMLElement) {
  if (dialogo.open) return;
  abridor.set(dialogo, origem);
  dialogo.classList.remove('saindo');
  dialogo.scrollTop = 0;
  dialogo.showModal();
  travar(true);
}

function fechar(dialogo: HTMLDialogElement) {
  if (!dialogo.open || dialogo.classList.contains('saindo')) return;
  if (reduzido()) {
    dialogo.close();
    return;
  }
  dialogo.classList.add('saindo');
  window.setTimeout(() => dialogo.close(), 180);
}

if (!(window as unknown as { __cvPronto?: boolean }).__cvPronto) {
  (window as unknown as { __cvPronto?: boolean }).__cvPronto = true;

  document.addEventListener('click', (ev) => {
    const alvo = ev.target as HTMLElement | null;
    if (!alvo) return;
    const botao = alvo.closest<HTMLElement>('[data-cv-abrir]');
    if (botao) {
      const d = document.getElementById(botao.dataset.cvAbrir ?? '');
      if (d instanceof HTMLDialogElement) abrir(d, botao);
      return;
    }
    const fecha = alvo.closest('[data-cv-fechar]');
    if (fecha) {
      const d = fecha.closest('dialog');
      if (d) fechar(d);
      return;
    }
    /* Clique no fundo: o alvo é o próprio <dialog> (o conteúdo fica em .cv-corpo, com padding). */
    if (alvo instanceof HTMLDialogElement && alvo.hasAttribute('data-cv')) {
      fechar(alvo);
      return;
    }
    /* Card inteiro clicável (mouse ou toque). O botão "Ler currículo" segue sendo o caminho por teclado. */
    const card = alvo.closest<HTMLElement>('[data-cv-card]');
    if (card) {
      const d = document.getElementById(card.dataset.cvCard ?? '');
      const origem = card.querySelector<HTMLElement>('[data-cv-abrir]') ?? card;
      if (d instanceof HTMLDialogElement) abrir(d, origem);
    }
  });

  /* Esc: o navegador dispara "cancel"; interceptamos para fechar com a animação de saída. */
  document.addEventListener(
    'cancel',
    (ev) => {
      const d = ev.target;
      if (d instanceof HTMLDialogElement && d.hasAttribute('data-cv')) {
        ev.preventDefault();
        fechar(d);
      }
    },
    true,
  );

  /* "close" não borbulha: captura na fase de captura. Devolve o foco e a rolagem. */
  document.addEventListener(
    'close',
    (ev) => {
      const d = ev.target;
      if (!(d instanceof HTMLDialogElement) || !d.hasAttribute('data-cv')) return;
      d.classList.remove('saindo');
      travar(false);
      abridor.get(d)?.focus();
    },
    true,
  );
}
