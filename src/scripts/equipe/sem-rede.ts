/**
 * Sem rede nas telas da equipe (PLAN-011, tela 11). Nada é enfileirado: sem conexão, o envio não acontece, o que a pessoa
 * digitou fica onde está e a tela diz "não enviado". Não existe Service Worker, armazenamento nem sincronização em segundo plano.
 * Aqui só se lê `navigator.onLine` (sinal do navegador) e se liga uma faixa `role="status"` que muda com os eventos de rede.
 * O texto entra só por `textContent`.
 */

export const MSG_SEM_REDE = 'Não enviado: sem conexão. Nada fica guardado para enviar depois; tente de novo quando a conexão voltar.';
export const MSG_FAIXA_SEM_REDE = 'Sem conexão. O que você enviar agora não é enviado e nada fica guardado.';
export const MSG_FAIXA_VOLTOU = 'A conexão voltou. Tente enviar de novo.';

/** O navegador diz que está sem rede? (`undefined` ou `true` contam como "com rede": só `false` bloqueia.) */
export function semConexao(): boolean {
  return typeof navigator !== 'undefined' && navigator.onLine === false;
}

/** Liga a faixa `[data-eq-rede]` (já na página, escondida) aos eventos de rede. Não guarda nada. */
export function iniciarAvisoDeRede(): void {
  const faixa = document.querySelector<HTMLElement>('[data-eq-rede]');
  if (!faixa) return;
  const mostrar = (texto: string): void => {
    faixa.textContent = texto;
    faixa.hidden = false;
  };
  window.addEventListener('offline', () => mostrar(MSG_FAIXA_SEM_REDE));
  window.addEventListener('online', () => mostrar(MSG_FAIXA_VOLTOU));
  if (semConexao()) mostrar(MSG_FAIXA_SEM_REDE);
}
