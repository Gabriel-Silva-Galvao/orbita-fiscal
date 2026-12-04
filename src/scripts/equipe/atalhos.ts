/**
 * Atalhos de teclado da moldura (PLAN-011, tela 2): `/` busca, `g` e depois `c` chamados, `g` e depois `l` clientes,
 * `?` lista de atalhos. Só NAVEGAM ou abrem uma lista: nenhum atalho executa ação com efeito.
 * Nunca disparam quando a pessoa digita (campo de texto, seleção, área de texto, editável) nem com Ctrl, Alt ou Meta.
 */

export type AcaoAtalho = 'buscar' | 'chamados' | 'clientes' | 'ajuda';

export interface TeclaEntrada {
  key: string;
  ctrlKey?: boolean;
  altKey?: boolean;
  metaKey?: boolean;
  /** `tagName` do alvo e se ele é editável (contentEditable). */
  alvo?: { tag?: string; editavel?: boolean; tipo?: string } | null;
}

export interface EstadoAtalho {
  /** `g` foi apertado e espera a segunda tecla. */
  aguardaG: boolean;
}

export const ESTADO_INICIAL: EstadoAtalho = Object.freeze({ aguardaG: false });

const TAGS_DE_DIGITACAO = new Set(['INPUT', 'TEXTAREA', 'SELECT']);
/** Tipos de `<input>` em que o teclado não digita texto (botão, caixa, rádio): atalho pode valer. */
const TIPOS_SEM_TEXTO = new Set(['button', 'checkbox', 'radio', 'submit', 'reset', 'range', 'color', 'file', 'image']);

/** A pessoa está digitando? Se sim, nenhum atalho dispara. */
export function digitando(alvo: TeclaEntrada['alvo']): boolean {
  if (!alvo) return false;
  if (alvo.editavel) return true;
  const tag = (alvo.tag ?? '').toUpperCase();
  if (!TAGS_DE_DIGITACAO.has(tag)) return false;
  if (tag === 'INPUT' && TIPOS_SEM_TEXTO.has((alvo.tipo ?? '').toLowerCase())) return false;
  return true;
}

/** Interpreta uma tecla. Devolve a ação (se houver) e o próximo estado. Função pura. */
export function interpretarTecla(e: TeclaEntrada, estado: EstadoAtalho = ESTADO_INICIAL): { acao: AcaoAtalho | null; estado: EstadoAtalho } {
  const limpo = { acao: null, estado: ESTADO_INICIAL } as const;
  if (digitando(e.alvo) || e.ctrlKey || e.altKey || e.metaKey) return { ...limpo };
  if (estado.aguardaG) {
    if (e.key === 'c') return { acao: 'chamados', estado: ESTADO_INICIAL };
    if (e.key === 'l') return { acao: 'clientes', estado: ESTADO_INICIAL };
    return { ...limpo }; // qualquer outra tecla cancela o "g"
  }
  if (e.key === 'g') return { acao: null, estado: { aguardaG: true } };
  if (e.key === '/') return { acao: 'buscar', estado: ESTADO_INICIAL };
  if (e.key === '?') return { acao: 'ajuda', estado: ESTADO_INICIAL };
  return { ...limpo };
}

/** Lista mostrada na ajuda (a mesma que a página desenha, para o teste conferir que não há ação com efeito). */
export const LISTA_DE_ATALHOS: ReadonlyArray<{ teclas: string; faz: string; acao: AcaoAtalho }> = Object.freeze([
  { teclas: '/', faz: 'Ir para a busca de cliente', acao: 'buscar' },
  { teclas: 'g depois c', faz: 'Ir para Chamados', acao: 'chamados' },
  { teclas: 'g depois l', faz: 'Ir para Clientes', acao: 'clientes' },
  { teclas: '?', faz: 'Mostrar esta lista', acao: 'ajuda' },
]);

// ---- Navegador -------------------------------------------------------------------------------------------------

let ligado = false;
let origemDaAjuda: HTMLElement | null = null;

function abrirAjuda(d: HTMLDialogElement): void {
  if (d.open) return;
  origemDaAjuda = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  d.showModal();
}

export function iniciarAtalhos(): void {
  if (ligado) return;
  ligado = true;
  let estado: EstadoAtalho = ESTADO_INICIAL;
  const ajuda = document.querySelector<HTMLDialogElement>('dialog[data-eq-atalhos]');
  // Esc, "Fechar" e o fundo fecham; o foco volta a quem abriu.
  ajuda?.addEventListener('close', () => {
    if (origemDaAjuda && origemDaAjuda.isConnected) origemDaAjuda.focus();
    origemDaAjuda = null;
  });
  document.addEventListener('click', (ev) => {
    const alvo = ev.target as HTMLElement | null;
    if (!alvo || !ajuda) return;
    const abrir = alvo.closest<HTMLElement>('[data-eq-atalhos-abrir]');
    if (abrir) return abrirAjuda(ajuda);
    if (alvo.closest('[data-eq-atalhos-fechar]') || alvo === ajuda) ajuda.close();
  });
  document.addEventListener('keydown', (ev) => {
    // Com um diálogo aberto, o teclado é do diálogo.
    if (document.querySelector('dialog[open]')) {
      estado = ESTADO_INICIAL;
      return;
    }
    const el = ev.target as HTMLElement | null;
    const r = interpretarTecla(
      { key: ev.key, ctrlKey: ev.ctrlKey, altKey: ev.altKey, metaKey: ev.metaKey, alvo: el ? { tag: el.tagName, editavel: el.isContentEditable, tipo: (el as HTMLInputElement).type } : null },
      estado,
    );
    estado = r.estado;
    if (!r.acao) return;
    if (r.acao === 'buscar') {
      const campo = document.querySelector<HTMLInputElement>('[data-eq-busca-campo]');
      if (!campo) return;
      ev.preventDefault();
      campo.focus();
    } else if (r.acao === 'ajuda') {
      const d = document.querySelector<HTMLDialogElement>('dialog[data-eq-atalhos]');
      if (!d) return;
      ev.preventDefault();
      abrirAjuda(d);
    } else {
      // Navega só para um link do próprio menu (já filtrado pela visão no servidor): item ausente = nada acontece.
      const link = document.querySelector<HTMLAnchorElement>(`a[data-eq-atalho="${r.acao}"]`);
      if (!link) return;
      ev.preventDefault();
      location.assign(link.href);
    }
  });
}
