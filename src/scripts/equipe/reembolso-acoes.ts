/**
 * Ações da tela de Reembolsos (PLAN-011, tela 7). Tudo é EXEMPLO: nada é enviado nem guardado.
 *  - Filtro rápido dos cartões ("Todos", "Prazo vencido", "Revisão manual", "Com conflito"): só mostra e esconde cartões.
 *  - Recusar: antes do motivo interno, o diálogo exige um dos motivos da lista fechada. Sem ele, o envio para aqui e a cadeia
 *    (motivo, reautenticação) não segue. Texto entra só por `textContent`.
 */
import { filtroDe, passaNoFiltro, MSG_ESCOLHA_MOTIVO } from './reembolsos';

function aplicarFiltro(painel: HTMLElement, filtro: string): void {
  const f = filtroDe(filtro);
  let visiveis = 0;
  painel.querySelectorAll<HTMLElement>('[data-eq-rb-card]').forEach((card) => {
    const mostra = passaNoFiltro(f, card.dataset.categorias ?? '');
    card.hidden = !mostra;
    if (mostra) visiveis++;
  });
  painel.querySelectorAll<HTMLButtonElement>('[data-eq-rb-filtro]').forEach((bt) => {
    bt.setAttribute('aria-pressed', bt.dataset.eqRbFiltro === f ? 'true' : 'false');
  });
  const vazio = painel.querySelector<HTMLElement>('[data-eq-rb-vazio]');
  if (vazio) vazio.hidden = visiveis > 0;
  const aviso = painel.querySelector<HTMLElement>('[data-eq-rb-contagem]');
  if (aviso) aviso.textContent = `${visiveis} pedido${visiveis === 1 ? '' : 's'} na lista`;
}

function ligarRecusa(form: HTMLFormElement): void {
  form.addEventListener('submit', (ev) => {
    const marcado = form.querySelector<HTMLInputElement>('input[type="radio"][name="motivoCliente"]:checked');
    if (marcado && !marcado.disabled) return;
    // Sem motivo da lista: o formulário não segue para o motivo interno nem para a reautenticação.
    ev.preventDefault();
    ev.stopPropagation();
    const msg = form.querySelector<HTMLElement>('[data-eq-rb-msg]');
    if (msg) msg.textContent = MSG_ESCOLHA_MOTIVO;
    form.querySelector<HTMLInputElement>('input[type="radio"]:not(:disabled)')?.focus();
  });
  form.addEventListener('change', () => {
    const msg = form.querySelector<HTMLElement>('[data-eq-rb-msg]');
    if (msg) msg.textContent = '';
  });
}

let ligado = false;

export function iniciarReembolsoAcoes(): void {
  document.querySelectorAll<HTMLFormElement>('form[data-eq-rb-recusa]').forEach(ligarRecusa);
  if (ligado) return;
  ligado = true;
  document.addEventListener('click', (ev) => {
    const alvo = ev.target as HTMLElement | null;
    const bt = alvo?.closest<HTMLElement>('[data-eq-rb-filtro]');
    if (!bt) return;
    const painel = bt.closest<HTMLElement>('[data-eq-rb-painel]');
    if (painel) aplicarFiltro(painel, bt.dataset.eqRbFiltro ?? 'todos');
  });
}
