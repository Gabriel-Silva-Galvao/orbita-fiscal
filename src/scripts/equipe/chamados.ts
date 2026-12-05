/**
 * Chamados da equipe (PLAN-011, tela 5): filtro da fila (servidor) e a caixa de resposta (navegador).
 *
 * - `filtrar` e `textoContador` são funções puras: a página as usa no servidor e os testes as chamam em Node.
 * - A caixa de resposta é EXEMPLO: nada é enviado, nada é guardado, nenhuma chamada de rede. O texto da resposta pronta entra
 *   no campo só por `.value`; o resultado é clonado de um `<template>` que já está na página e preenchido por `textContent`.
 *   Nenhum HTML é escrito.
 */

import { MSG_SEM_REDE, semConexao } from './sem-rede.ts';

/** Limite da mensagem (docs/suporte.md, seção 3): 5.000 caracteres. */
export const RESPOSTA_MAX = 5000;
export const MSG_VAZIA = 'Escreva a mensagem antes de enviar.';

export interface Filtros {
  situacao: string;
  ia: string;
  resp: string;
}

export interface LinhaFiltravel {
  situacao: string;
  ia: string;
  responsavel: string;
}

/** Aplica os 3 filtros (valores já validados por lista fechada). "todas"/"todos" não filtram; "sem" casa quem não tem responsável. */
export function filtrar<T extends LinhaFiltravel>(linhas: readonly T[], f: Filtros): T[] {
  return linhas.filter(
    (l) => (f.situacao === 'todas' || l.situacao === f.situacao) && (f.ia === 'todas' || l.ia === f.ia) && (f.resp === 'todos' || l.responsavel === f.resp),
  );
}

/**
 * Quantos chamados há em cada situação (e o total em "todas"), respeitando os filtros de IA e de responsável (a situação é o que
 * os chips trocam). Só conta o que está na lista; situação fora de `valores` não entra em nenhuma. Passo B (PLAN-011).
 */
export function contarPorSituacao<T extends LinhaFiltravel>(linhas: readonly T[], valores: readonly string[], f: Filtros): Record<string, number> {
  const saida: Record<string, number> = {};
  for (const v of valores) saida[v] = filtrar(linhas, { ...f, situacao: v }).length;
  return saida;
}

/** "12/5.000". */
export function textoContador(tamanho: number, max = RESPOSTA_MAX): string {
  return `${tamanho.toLocaleString('pt-BR')}/${max.toLocaleString('pt-BR')}`;
}

export type AcaoChamado = 'responder' | 'nota' | 'resolver';

/** Responder e nota interna precisam de texto; marcar resolvido não. */
export function avaliarEnvio(acao: AcaoChamado, texto: string): { ok: boolean; mensagem: string } {
  if (acao === 'resolver') return { ok: true, mensagem: '' };
  return texto.trim().length > 0 ? { ok: true, mensagem: '' } : { ok: false, mensagem: MSG_VAZIA };
}

// ---- Navegador -------------------------------------------------------------------------------------------------

function anunciar(texto: string): void {
  const regiao = document.querySelector<HTMLElement>('[data-eq-resultados]');
  const molde = document.querySelector<HTMLTemplateElement>('template[data-eq-modelo-resultado]')?.content.firstElementChild;
  if (!regiao || !molde) return;
  const no = molde.cloneNode(true) as HTMLElement;
  no.dataset.tom = 'ok';
  const alvo = no.querySelector<HTMLElement>('[data-eq-resultado-texto]');
  if (alvo) alvo.textContent = texto;
  regiao.appendChild(no);
  no.scrollIntoView({ block: 'nearest' });
}

let ligado = false;

export function iniciarChamados(): void {
  if (ligado) return;
  const raiz = document.querySelector<HTMLElement>('[data-eq-chamado]');
  const campo = raiz?.querySelector<HTMLTextAreaElement>('textarea[data-eq-ch-texto]');
  if (!raiz || !campo) return;
  ligado = true;
  const contador = raiz.querySelector<HTMLElement>('[data-eq-ch-contador]');
  const msg = raiz.querySelector<HTMLElement>('[data-eq-ch-msg]');

  const atualizar = (): void => {
    if (contador) contador.textContent = textoContador(campo.value.length);
  };
  const aviso = (texto: string): void => {
    if (msg) msg.textContent = texto;
    if (texto) campo.setAttribute('aria-invalid', 'true');
    else campo.removeAttribute('aria-invalid');
  };

  campo.addEventListener('input', () => {
    atualizar();
    if (campo.value.trim().length > 0) aviso('');
  });

  raiz.addEventListener('click', (ev) => {
    const alvo = ev.target as HTMLElement | null;
    if (!alvo) return;

    if (alvo.closest('[data-eq-ch-pronta-usar]')) {
      const lista = raiz.querySelector<HTMLSelectElement>('select[data-eq-ch-pronta]');
      const opcao = lista?.selectedOptions[0];
      if (!opcao || !opcao.dataset.texto) return;
      campo.value = opcao.dataset.texto.slice(0, RESPOSTA_MAX);
      aviso('');
      atualizar();
      campo.focus();
      return;
    }

    const botao = alvo.closest<HTMLElement>('[data-eq-ch-acao]');
    if (!botao) return;
    const acao = botao.dataset.eqChAcao as AcaoChamado;
    if (acao !== 'responder' && acao !== 'nota' && acao !== 'resolver') return;
    const r = avaliarEnvio(acao, campo.value);
    aviso(r.mensagem);
    if (!r.ok) {
      campo.focus();
      return;
    }
    if (semConexao()) {
      // Tela 11: sem rede nada conclui; a mensagem digitada fica no campo e nada é guardado para depois.
      if (msg) msg.textContent = MSG_SEM_REDE;
      return;
    }
    if (acao !== 'resolver') {
      campo.value = '';
      atualizar();
    }
    anunciar(botao.dataset.eqChOk ?? '');
  });
}
