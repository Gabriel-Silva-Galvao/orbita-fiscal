/**
 * Aviso de expiração da sessão (PLAN-011, tela 2). EXEMPLO: nada é enviado, nada é guardado e não há relógio: o aviso só
 * abre quando a pessoa aperta "Simular aviso" na faixa de exemplo. A sessão só "continua" por clique em "Continuar sessão"
 * (nunca por tecla, por movimento do mouse ou por tempo). Esc e "Fechar" dispensam o aviso sem renovar nada.
 * O foco volta ao botão que abriu. Texto entra só por `textContent`.
 */

/** Minutos de sessão ao entrar (exemplo) e quando o aviso aparece. */
export const SESSAO_MIN = 30;
export const AVISO_AOS_MIN = 28;
/** Minutos que sobram quando o aviso aparece. */
export const RESTANTE_NO_AVISO = SESSAO_MIN - AVISO_AOS_MIN;
/** Valor mostrado na barra ao abrir a tela (exemplo). */
export const SESSAO_INICIAL_MIN = 27;

/** "Sessão 27 min". Só aceita inteiros de 0 a 30; o resto cai em 0. */
export function textoSessao(min: number): string {
  const m = Number.isInteger(min) && min >= 0 && min <= SESSAO_MIN ? min : 0;
  return `Sessão ${m} min`;
}

/** Frase do aviso: singular e plural certos. */
export function textoAviso(min: number): string {
  return `Sua sessão acaba em ${min} ${min === 1 ? 'minuto' : 'minutos'}. Continue para não perder o que está fazendo.`;
}

const abridor = new WeakMap<HTMLDialogElement, HTMLElement>();

function atualizarBarra(min: number): void {
  document.querySelectorAll<HTMLElement>('[data-eq-sessao]').forEach((el) => (el.textContent = textoSessao(min)));
}

function abrir(dialogo: HTMLDialogElement, origem: HTMLElement): void {
  if (dialogo.open) return;
  abridor.set(dialogo, origem);
  const frase = dialogo.querySelector<HTMLElement>('[data-eq-aviso-texto]');
  if (frase) frase.textContent = textoAviso(RESTANTE_NO_AVISO);
  atualizarBarra(RESTANTE_NO_AVISO);
  dialogo.showModal();
  dialogo.querySelector<HTMLElement>('[data-eq-aviso-continuar]')?.focus();
}

function devolverFoco(dialogo: HTMLDialogElement): void {
  const origem = abridor.get(dialogo);
  if (origem && origem.isConnected) origem.focus();
}

let ligado = false;

export function iniciarAvisoSessao(): void {
  if (ligado) return;
  ligado = true;
  const dialogo = document.querySelector<HTMLDialogElement>('dialog[data-eq-aviso]');
  if (!dialogo) return;
  // `close` dispara por Esc, por "Fechar" e por "Continuar sessão": o foco volta nos três casos.
  dialogo.addEventListener('close', () => devolverFoco(dialogo));

  document.addEventListener('click', (ev) => {
    const alvo = ev.target as HTMLElement | null;
    if (!alvo) return;
    const simular = alvo.closest<HTMLElement>('[data-eq-aviso-abrir]');
    if (simular) return abrir(dialogo, simular);
    if (alvo.closest('[data-eq-aviso-continuar]')) {
      // Único caminho que renova a sessão (de exemplo): um clique.
      atualizarBarra(SESSAO_MIN);
      dialogo.close();
      return;
    }
    if (alvo.closest('[data-eq-aviso-fechar]')) return dialogo.close();
    if (alvo === dialogo) dialogo.close();
  });
}
