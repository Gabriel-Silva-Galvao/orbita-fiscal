/**
 * Ações da ficha do cliente (PLAN-011, tela 6). Tudo é EXEMPLO: nada é enviado nem guardado.
 *  - "Mostrar documento": depois do motivo e da reautenticação (evento `eq-autorizado` de `dialogo.ts`) o documento INVÁLIDO de
 *    exemplo aparece por 60 s e some sozinho (o único timer destas telas; só esconde, nunca renova sessão). Nunca vai para URL.
 *  - "Apagar conta": o botão só liga quando o id digitado é igual ao do cliente; depois abre o diálogo de motivo.
 * Texto entra só por `textContent` e `.value`.
 */
import { abrirDialogo } from './dialogo';
import { AVISO_DOCUMENTO_OCULTO, DOCUMENTO_SEGUNDOS, avisoDocumento, confirmaId } from './clientes';

const DIALOGO_DOCUMENTO = 'cl-dlg-documento';
let temporizador: number | undefined;

function ocultarDocumento(): void {
  if (temporizador !== undefined) window.clearTimeout(temporizador);
  temporizador = undefined;
  document.querySelectorAll<HTMLElement>('[data-eq-documento]').forEach((doc) => {
    const texto = doc.querySelector<HTMLElement>('[data-eq-documento-texto]');
    if (texto) texto.textContent = doc.getAttribute('data-eq-documento-mascara') ?? '';
    doc.removeAttribute('data-eq-visivel');
    const bt = doc.querySelector<HTMLButtonElement>('[data-eq-documento-ocultar]');
    if (bt) bt.hidden = true;
    const aviso = doc.querySelector<HTMLElement>('[data-eq-documento-aviso]');
    if (aviso) aviso.textContent = AVISO_DOCUMENTO_OCULTO;
  });
}

function mostrarDocumento(): void {
  const docs = document.querySelectorAll<HTMLElement>('[data-eq-documento]');
  if (docs.length === 0) return;
  docs.forEach((doc) => {
    const valor = doc.getAttribute('data-eq-documento-valor');
    const texto = doc.querySelector<HTMLElement>('[data-eq-documento-texto]');
    if (!valor || !texto) return;
    texto.textContent = valor;
    doc.setAttribute('data-eq-visivel', '');
    const bt = doc.querySelector<HTMLButtonElement>('[data-eq-documento-ocultar]');
    if (bt) bt.hidden = false;
    const aviso = doc.querySelector<HTMLElement>('[data-eq-documento-aviso]');
    if (aviso) aviso.textContent = avisoDocumento();
  });
  if (temporizador !== undefined) window.clearTimeout(temporizador);
  temporizador = window.setTimeout(ocultarDocumento, DOCUMENTO_SEGUNDOS * 1000);
}

function ligarApagar(form: HTMLFormElement): void {
  const campo = form.querySelector<HTMLInputElement>('input[data-eq-apagar-id]');
  const botao = form.querySelector<HTMLButtonElement>('button[type="submit"]');
  const id = form.getAttribute('data-eq-apagar-esperado') ?? '';
  if (!campo || !botao) return;
  const dialogo = form.closest('dialog');
  const atualizar = () => {
    botao.disabled = !confirmaId(campo.value, id);
  };
  campo.addEventListener('input', atualizar);
  form.addEventListener('submit', (ev) => {
    ev.preventDefault();
    const msg = form.querySelector<HTMLElement>('[data-eq-msg]');
    if (!confirmaId(campo.value, id)) {
      if (msg) msg.textContent = 'O id digitado não é igual ao do cliente.';
      campo.setAttribute('aria-invalid', 'true');
      campo.focus();
      return;
    }
    if (msg) msg.textContent = '';
    campo.removeAttribute('aria-invalid');
    campo.value = '';
    atualizar();
    const proximo = document.getElementById(form.getAttribute('data-eq-apagar-proximo') ?? '');
    const gatilho = dialogo ? document.querySelector<HTMLElement>(`[data-eq-abrir="${dialogo.id}"]`) : null;
    if (dialogo?.open) dialogo.close();
    if (proximo instanceof HTMLDialogElement && gatilho) abrirDialogo(proximo, gatilho);
  });
  atualizar();
}

let ligado = false;

export function iniciarClienteAcoes(): void {
  document.querySelectorAll<HTMLFormElement>('form[data-eq-apagar]').forEach(ligarApagar);
  document.querySelectorAll<HTMLButtonElement>('[data-eq-documento-ocultar]').forEach((bt) => bt.addEventListener('click', ocultarDocumento));
  if (ligado) return;
  ligado = true;
  document.addEventListener('eq-autorizado', (ev) => {
    const id = (ev as CustomEvent<{ id?: unknown }>).detail?.id;
    if (id === DIALOGO_DOCUMENTO) mostrarDocumento();
  });
}
