/**
 * Aviso de resultado ("toast") da equipe (PLAN-011, passo A): região `role="status"` educada, aviso com botão Fechar e sem timer
 * que o esconda (a informação não some sozinha). Cresce no máximo até 4 avisos: o mais antigo sai quando chega o quinto. O texto
 * entra só por `textContent`. Os botões de exemplo usam `data-eq-toast` (tom) e `data-eq-toast-texto`.
 */

import { MSG_SEM_REDE, semConexao } from './sem-rede.ts';

export type TomToast = 'ok' | 'erro' | 'info';
export const MAX_TOASTS = 4;
const TEXTO_MAX = 240;

/** Lista fechada de tons; qualquer outra coisa é "info". */
export function tomValido(bruto: unknown): TomToast {
  return bruto === 'ok' || bruto === 'erro' || bruto === 'info' ? bruto : 'info';
}

/** Texto do aviso: só string, sem espaços nas pontas, até 240 caracteres. Vazio = não mostra. */
export function textoToast(bruto: unknown): string {
  return typeof bruto === 'string' ? bruto.trim().slice(0, TEXTO_MAX) : '';
}

/** Dos avisos já na tela mais o novo, o que fica e o que sai (os mais antigos saem primeiro). */
export function limitarFila<T>(fila: readonly T[], max = MAX_TOASTS): { manter: T[]; descartar: T[] } {
  const corte = Math.max(0, fila.length - max);
  return { manter: fila.slice(corte), descartar: fila.slice(0, corte) };
}

const PALAVRA: Record<TomToast, string> = { ok: 'Feito.', erro: 'Erro.', info: 'Aviso.' };

export function mostrarToast(textoBruto: unknown, tomBruto: unknown, origem?: Element | null): void {
  const texto = textoToast(textoBruto);
  const regiao = document.querySelector<HTMLElement>('[data-eq-toasts]');
  if (!texto || !regiao) return;
  const tom = tomValido(tomBruto);
  const caixa = document.createElement('div');
  caixa.className = 'eq-toast';
  caixa.setAttribute('data-tom', tom);
  const palavra = document.createElement('strong');
  palavra.textContent = PALAVRA[tom];
  const msg = document.createElement('span');
  msg.className = 'eq-toast-texto';
  msg.textContent = texto;
  const fechar = document.createElement('button');
  fechar.type = 'button';
  fechar.className = 'eq-toast-x';
  fechar.setAttribute('aria-label', 'Fechar aviso');
  fechar.textContent = '×';
  fechar.addEventListener('click', () => {
    const irmaos = Array.from(regiao.querySelectorAll<HTMLButtonElement>('.eq-toast-x'));
    const i = irmaos.indexOf(fechar);
    caixa.remove();
    const proximo = irmaos[i + 1] ?? irmaos[i - 1];
    if (proximo) proximo.focus();
    else if (origem instanceof HTMLElement && origem.isConnected) origem.focus();
  });
  caixa.append(palavra, msg, fechar);
  regiao.append(caixa);
  const { descartar } = limitarFila(Array.from(regiao.querySelectorAll('.eq-toast')));
  descartar.forEach((t) => t.remove());
}

export function iniciarToasts(): void {
  document.querySelectorAll<HTMLElement>('[data-eq-toast]').forEach((b) => {
    b.addEventListener('click', () => {
      // Tela 11: uma ação da ficha (`data-eq-acao`) é um envio de exemplo; sem rede ela não conclui.
      if (b.hasAttribute('data-eq-acao') && semConexao()) {
        mostrarToast(MSG_SEM_REDE, 'erro', b);
        return;
      }
      mostrarToast(b.getAttribute('data-eq-toast-texto'), b.getAttribute('data-eq-toast'), b);
    });
  });
}
