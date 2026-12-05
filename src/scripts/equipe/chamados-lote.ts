/**
 * Seleção em lote e responsável na linha, só para o Admin (PLAN-011, passo B). TUDO é exemplo: nenhuma ação muda um chamado, nada é
 * enviado nem guardado. O resultado aparece num aviso (`toast.ts`, texto por `textContent`). Os controles só existem no HTML da visão
 * Admin (recorte no servidor, `SoPara`); sem eles, `iniciarLote` não faz nada.
 *
 * As funções puras (rótulo da contagem, estado do "selecionar todos", texto do resultado) são chamadas pela página e pelos testes.
 */
import { mostrarToast } from './toast.ts';
import { MSG_SEM_REDE, semConexao } from './sem-rede.ts';

export type EstadoTodos = 'nenhum' | 'alguns' | 'todos';
export type AcaoLote = 'atribuir' | 'resolver';

/** "1 selecionado", "3 selecionados" (zero também no plural). */
export function textoSelecionados(n: number): string {
  const total = Number.isFinite(n) && n > 0 ? Math.floor(n) : 0;
  return `${total} ${total === 1 ? 'selecionado' : 'selecionados'}`;
}

/** Estado da caixa "selecionar todos os visíveis": nenhum, alguns (indeterminada) ou todos. */
export function estadoDoTodos(selecionados: number, visiveis: number): EstadoTodos {
  if (selecionados <= 0 || visiveis <= 0) return 'nenhum';
  return selecionados >= visiveis ? 'todos' : 'alguns';
}

/** Marca ou desmarca um id na lista (sem repetir, sem mexer na original). */
export function alternarSelecao(atuais: readonly string[], id: string, marcado: boolean): string[] {
  const resto = atuais.filter((x) => x !== id);
  return marcado ? [...resto, id] : resto;
}

/** "Selecionar todos" marca (ou desmarca) só os visíveis; o que está escondido por filtro nunca entra. */
export function selecionarVisiveis(atuais: readonly string[], visiveis: readonly string[], marcado: boolean): string[] {
  const fora = atuais.filter((x) => !visiveis.includes(x));
  return marcado ? [...fora, ...visiveis] : fora;
}

/** Texto do resultado de exemplo de uma ação em lote. `nome` só vale para "atribuir". */
export function textoResultadoLote(acao: AcaoLote, n: number, nome: string): string {
  const q = n === 1 ? '1 chamado' : `${Math.max(0, Math.floor(n))} chamados`;
  const fim = 'Nada foi alterado de verdade.';
  if (acao === 'resolver') return `Exemplo: ${q} ${n === 1 ? 'seria marcado' : 'seriam marcados'} como resolvido${n === 1 ? '' : 's'}. ${fim}`;
  return `Exemplo: ${q} ${n === 1 ? 'seria atribuído' : 'seriam atribuídos'} a ${nome}. ${fim}`;
}

/** Resultado de exemplo da troca de responsável numa linha. `valor` "sem" = nenhuma pessoa. */
export function textoResultadoLinha(id: string, valor: string, nome: string): string {
  const quem = valor === 'sem' ? 'ficaria sem responsável' : `ficaria com ${nome}`;
  return `Exemplo: o chamado ${id} ${quem}. Nada foi alterado de verdade.`;
}

// ---- Navegador -------------------------------------------------------------------------------------------------

let ligado = false;

export function iniciarLote(): void {
  if (ligado) return;
  const raiz = document.querySelector<HTMLElement>('[data-eq-lote-raiz]');
  const barra = raiz?.querySelector<HTMLElement>('[data-eq-lote]');
  const todos = raiz?.querySelector<HTMLInputElement>('input[data-eq-sel-todos]');
  if (!raiz || !barra || !todos) return;
  ligado = true;
  const caixas = Array.from(raiz.querySelectorAll<HTMLInputElement>('input[data-eq-sel]'));
  const contagem = barra.querySelector<HTMLElement>('[data-eq-lote-contagem]');
  const aviso = raiz.querySelector<HTMLElement>('[data-eq-lote-aviso]');
  const quem = barra.querySelector<HTMLSelectElement>('select[data-eq-lote-quem]');
  const visiveis = () => caixas.filter((c) => !c.closest('tr')?.hidden);
  const marcados = () => caixas.filter((c) => c.checked);

  const atualizar = (): void => {
    const sel = marcados().length;
    const vis = visiveis();
    const estado = estadoDoTodos(vis.filter((c) => c.checked).length, vis.length);
    todos.checked = estado === 'todos';
    todos.indeterminate = estado === 'alguns';
    const texto = textoSelecionados(sel);
    if (contagem) contagem.textContent = texto;
    if (aviso) aviso.textContent = sel > 0 ? texto : '';
    barra.hidden = sel === 0;
    caixas.forEach((c) => c.closest('tr')?.toggleAttribute('data-selecionada', c.checked));
  };
  const limpar = (): void => {
    caixas.forEach((c) => (c.checked = false));
    atualizar();
    todos.focus();
  };

  caixas.forEach((c) => c.addEventListener('change', atualizar));
  todos.addEventListener('change', () => {
    const marcar = todos.checked;
    visiveis().forEach((c) => (c.checked = marcar));
    atualizar();
  });

  barra.querySelector('[data-eq-lote-limpar]')?.addEventListener('click', limpar);
  barra.querySelector<HTMLElement>('[data-eq-lote-atribuir]')?.addEventListener('click', (ev) => {
    const opcao = quem?.selectedOptions[0];
    if (!quem || !opcao || quem.value === '') {
      mostrarToast('Escolha para quem atribuir antes de continuar.', 'erro', ev.currentTarget as Element);
      quem?.focus();
      return;
    }
    if (semConexao()) {
      mostrarToast(MSG_SEM_REDE, 'erro', ev.currentTarget as Element);
      return;
    }
    const n = marcados().length;
    mostrarToast(textoResultadoLote('atribuir', n, opcao.textContent ?? ''), 'ok', todos);
    limpar();
  });
  barra.querySelector<HTMLElement>('[data-eq-lote-resolver]')?.addEventListener('click', (ev) => {
    if (semConexao()) {
      mostrarToast(MSG_SEM_REDE, 'erro', ev.currentTarget as Element);
      return;
    }
    mostrarToast(textoResultadoLote('resolver', marcados().length, ''), 'ok', todos);
    limpar();
  });

  // O seletor só ESCOLHE (setas do teclado não atribuem); o botão "Atribuir" da linha aplica.
  raiz.querySelectorAll<HTMLElement>('[data-eq-linha-atribuir]').forEach((bt) => {
    const id = bt.getAttribute('data-eq-chamado-id') ?? '';
    const s = Array.from(raiz.querySelectorAll<HTMLSelectElement>('select[data-eq-linha-resp]')).find((x) => x.getAttribute('data-eq-chamado-id') === id);
    if (!s) return;
    bt.addEventListener('click', () => {
      if (semConexao()) {
        mostrarToast(MSG_SEM_REDE, 'erro', bt);
        return;
      }
      mostrarToast(textoResultadoLinha(id, s.value, s.selectedOptions[0]?.textContent ?? ''), 'ok', bt);
    });
  });
  atualizar();
}
