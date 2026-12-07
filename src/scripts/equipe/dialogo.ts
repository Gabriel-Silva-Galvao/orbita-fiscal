/**
 * Diálogos da equipe (PLAN-011, tela 1): motivo (3 a 300 caracteres) e reautenticação, sobre o padrão de
 * `equipe-modal.ts` e da seção 8 do design-orbita: `<dialog>` nativo, `showModal()`, fecha por ×, por Cancelar, pelo
 * fundo e por Esc; o foco volta a quem abriu; sem animação.
 *
 * Aqui tudo é EXEMPLO: nada é enviado, nada é guardado, nenhuma chamada de rede. Texto vindo de dados entra só por
 * `textContent`; o resultado de uma ação é clonado de um `<template>` que já está na página. Nenhum HTML é escrito.
 */

import { MSG_SEM_REDE, semConexao } from './sem-rede.ts';

export const MOTIVO_MIN = 3;
export const MOTIVO_MAX = 300;
/** Um erro só para senha e código: não diz qual dos dois falhou. */
export const MSG_REAUTH_ERRO = 'Senha ou código incorretos.';

export interface ContagemMotivo {
  tamanho: number;
  valido: boolean;
  mensagem: string;
}

/** Conta o motivo. Vale de `min` a `max` caracteres depois de tirar os espaços das pontas. */
export function contarMotivo(texto: string, min = MOTIVO_MIN, max = MOTIVO_MAX): ContagemMotivo {
  const util = texto.trim().length;
  const valido = util >= min && util <= max;
  const mensagem = util < min ? `Escreva o motivo, de ${min} a ${max} caracteres.` : util > max ? `O motivo passa de ${max} caracteres.` : '';
  return { tamanho: texto.length, valido, mensagem };
}

/** Texto do contador: "12/300 · mínimo 3". */
export function textoDoContador(texto: string, min = MOTIVO_MIN, max = MOTIVO_MAX): string {
  return `${texto.length}/${max} · mínimo ${min}`;
}

/** Junta o atalho (chip) ao motivo, separado por vírgula, sem passar do limite. */
export function acrescentar(texto: string, trecho: string, max = MOTIVO_MAX): string {
  const base = texto.trim();
  const junto = base ? `${base}, ${trecho}` : trecho;
  return junto.length > max ? junto.slice(0, max) : junto;
}

/**
 * Reautenticação de EXEMPLO: aceita qualquer senha preenchida com o código de exemplo. A resposta é a mesma para
 * senha vazia, código errado ou os dois.
 */
export function avaliarReauth(senha: string, codigo: string, esperado: string): { ok: boolean; mensagem: string } {
  const ok = senha.length > 0 && esperado.length > 0 && codigo.trim() === esperado;
  return { ok, mensagem: ok ? '' : MSG_REAUTH_ERRO };
}

// ---- Navegador -------------------------------------------------------------------------------------------------

const abridor = new WeakMap<HTMLDialogElement, HTMLElement>();

/** Abre um diálogo e guarda quem abriu, para o foco voltar a ele ao fechar. Também serve a quem encadeia diálogos (tela 6). */
export function abrirDialogo(dialogo: HTMLDialogElement, origem: HTMLElement): void {
  if (dialogo.open) return;
  abridor.set(dialogo, origem);
  dialogo.scrollTop = 0;
  dialogo.showModal();
}

function fechar(dialogo: HTMLDialogElement): void {
  if (dialogo.open) dialogo.close();
}

function mostrarMensagem(form: HTMLFormElement, campo: HTMLElement | null, texto: string): void {
  const msg = form.querySelector<HTMLElement>('[data-eq-msg]');
  if (msg) msg.textContent = texto;
  if (campo) {
    if (texto) campo.setAttribute('aria-invalid', 'true');
    else campo.removeAttribute('aria-invalid');
  }
}

function anunciarResultado(tom: 'ok' | 'erro', texto: string): void {
  const regiao = document.querySelector<HTMLElement>('[data-eq-resultados]');
  const modelo = document.querySelector<HTMLTemplateElement>('template[data-eq-modelo-resultado]');
  const molde = modelo?.content.firstElementChild;
  if (!regiao || !molde) return;
  const no = molde.cloneNode(true) as HTMLElement;
  no.dataset.tom = tom;
  const alvo = no.querySelector<HTMLElement>('[data-eq-resultado-texto]');
  if (alvo) alvo.textContent = texto;
  regiao.appendChild(no);
  no.scrollIntoView({ block: 'nearest' });
}

/** Quem precisa agir depois que o motivo (e, se houver, a reautenticação) foi aceito escuta este evento. Só carrega o id do diálogo. */
function avisarAutorizado(id: string): void {
  document.dispatchEvent(new CustomEvent('eq-autorizado', { detail: { id } }));
}

const MOTIVO = 'textarea[name="motivo"]';

function enviarMotivo(form: HTMLFormElement): void {
  // P9-SEC-C5: sempre o campo do motivo, mesmo que o diálogo traga outros campos (slot).
  const campo = form.querySelector<HTMLTextAreaElement>(MOTIVO);
  if (!campo) return;
  const c = contarMotivo(campo.value);
  mostrarMensagem(form, campo, c.valido ? '' : c.mensagem);
  if (!c.valido) {
    campo.focus();
    return;
  }
  const dialogo = form.closest('dialog');
  const seguinte = document.getElementById(form.dataset.eqSeguinte ?? '');
  const botao = form.querySelector<HTMLElement>('button[type="submit"]');
  if (seguinte instanceof HTMLDialogElement && botao) {
    // Reautenticação por cima do diálogo de motivo: o motivo digitado fica onde está.
    abrirDialogo(seguinte, botao);
    return;
  }
  if (form.dataset.eqSeguinte) {
    // P7-SEC-C5: pediu um passo seguinte (reautenticação) que não está na página. Para aqui; nunca concluir sem ele.
    mostrarMensagem(form, campo, 'Não foi possível pedir a confirmação. Recarregue a página.');
    return;
  }
  if (semConexao()) {
    // Tela 11: sem rede nada conclui; o motivo digitado fica no campo e nada é guardado para depois.
    mostrarMensagem(form, null, MSG_SEM_REDE);
    return;
  }
  if (dialogo) {
    // Sem reautenticação depois: a ação de exemplo termina aqui (resultado na página e aviso para quem escuta).
    const area = dialogo.querySelector<HTMLTextAreaElement>(MOTIVO);
    if (area) area.value = '';
    dialogo.querySelector<HTMLElement>('[data-eq-contador]')?.replaceChildren(document.createTextNode(textoDoContador('')));
    fechar(dialogo);
    if (dialogo.dataset.eqResultadoOk) anunciarResultado('ok', dialogo.dataset.eqResultadoOk);
    avisarAutorizado(dialogo.id);
  }
}

function enviarReauth(form: HTMLFormElement): void {
  const senha = form.querySelector<HTMLInputElement>('input[type="password"]');
  const codigo = form.querySelector<HTMLInputElement>('input[data-eq-codigo]');
  if (!senha || !codigo) return;
  if (semConexao()) {
    // Tela 11: sem rede nada conclui; senha e código ficam como estão (o motivo, por baixo, também).
    mostrarMensagem(form, null, MSG_SEM_REDE);
    return;
  }
  const r = avaliarReauth(senha.value, codigo.value, form.dataset.eqCodigoExemplo ?? '');
  if (!r.ok) {
    codigo.value = '';
    mostrarMensagem(form, null, r.mensagem);
    senha.setAttribute('aria-invalid', 'true');
    codigo.setAttribute('aria-invalid', 'true');
    senha.focus();
    return;
  }
  mostrarMensagem(form, null, '');
  senha.removeAttribute('aria-invalid');
  codigo.removeAttribute('aria-invalid');
  senha.value = '';
  codigo.value = '';
  const dialogo = form.closest('dialog');
  if (dialogo) fechar(dialogo);
  // Se havia um motivo aberto por baixo, a ação termina: fecha e limpa o motivo.
  const motivo = document.querySelector<HTMLDialogElement>('dialog[data-eq-motivo-dlg][open]');
  if (motivo) {
    const area = motivo.querySelector<HTMLTextAreaElement>(MOTIVO);
    if (area) area.value = '';
    motivo.querySelector<HTMLElement>('[data-eq-contador]')?.replaceChildren(document.createTextNode(textoDoContador('')));
    fechar(motivo);
    anunciarResultado('ok', motivo.dataset.eqResultadoOk ?? '');
    avisarAutorizado(motivo.id);
  } else {
    anunciarResultado('ok', form.dataset.eqResultadoReauth ?? '');
  }
}

let ligado = false;

export function iniciarDialogos(): void {
  if (ligado) return;
  ligado = true;

  document.addEventListener('click', (ev) => {
    const alvo = ev.target as HTMLElement | null;
    if (!alvo) return;

    const gatilho = alvo.closest<HTMLElement>('[data-eq-abrir]');
    if (gatilho) {
      const d = document.getElementById(gatilho.dataset.eqAbrir ?? '');
      if (d instanceof HTMLDialogElement) abrirDialogo(d, gatilho);
      return;
    }
    if (alvo.closest('[data-eq-fechar]')) {
      const d = alvo.closest('dialog');
      if (d) fechar(d);
      return;
    }
    const chip = alvo.closest<HTMLElement>('[data-eq-chip]');
    if (chip) {
      const form = chip.closest('form');
      const area = form?.querySelector<HTMLTextAreaElement>(MOTIVO);
      if (form && area) {
        area.value = acrescentar(area.value, chip.dataset.eqChip ?? '');
        area.dispatchEvent(new Event('input', { bubbles: true }));
        area.focus();
      }
      return;
    }
    if (alvo.closest('[data-eq-demo-botao]')) {
      anunciarResultado('ok', 'Exemplo: a tela real tentaria de novo. Nada foi enviado.');
      return;
    }
    const dispensar = alvo.closest('[data-eq-dispensar]');
    if (dispensar) {
      dispensar.closest('.eq-resultado')?.remove();
      return;
    }
    // Clique no fundo: o alvo é o próprio <dialog> (o conteúdo fica em .eq-dlg-corpo, com padding).
    // Um diálogo ocupado (aria-busy, envio em andamento) não fecha pelo fundo.
    if (alvo instanceof HTMLDialogElement && alvo.hasAttribute('data-eq-dialogo') && alvo.getAttribute('aria-busy') !== 'true') fechar(alvo);
  });

  document.addEventListener('input', (ev) => {
    const alvo = ev.target;
    if (!(alvo instanceof HTMLTextAreaElement) || !alvo.closest('[data-eq-motivo]')) return;
    const form = alvo.closest('form')!;
    const c = contarMotivo(alvo.value);
    form.querySelector<HTMLElement>('[data-eq-contador]')?.replaceChildren(document.createTextNode(textoDoContador(alvo.value)));
    // O erro some assim que o motivo passa a valer.
    if (c.valido) mostrarMensagem(form, alvo, '');
  });

  document.addEventListener('submit', (ev) => {
    const form = ev.target;
    if (!(form instanceof HTMLFormElement) || !form.hasAttribute('data-eq-demo')) return;
    ev.preventDefault();
    if (form.hasAttribute('data-eq-motivo')) enviarMotivo(form);
    else if (form.hasAttribute('data-eq-reauth')) enviarReauth(form);
  });

  // "close" não borbulha: captura. Devolve o foco a quem abriu.
  document.addEventListener(
    'close',
    (ev) => {
      const d = ev.target;
      if (!(d instanceof HTMLDialogElement) || !d.hasAttribute('data-eq-dialogo')) return;
      d.querySelectorAll<HTMLElement>('[data-eq-msg]').forEach((m) => (m.textContent = ''));
      abridor.get(d)?.focus();
    },
    true,
  );
}
