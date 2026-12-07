/**
 * Menu e barra inferior pelo papel da sessão real (PLAN-012, C4, Q-12). Com sessão real o servidor das páginas não sabe o papel
 * (o cookie é da API), então a moldura desenha todos os itens da área ESCONDIDOS (`hidden` + `data-eq-menu-acao`) e este módulo só
 * abre os que a lista `acoes` do `GET /eu` libera. Falha fechada: sem `/eu`, nada abre. O servidor continua conferindo cada rota.
 * Funções puras + uma aplicação no DOM; nada é guardado nem enviado.
 */

/** Ação da matriz (`api/app/servicos/permissoes.py`) que um papel precisa ter para ver cada item do menu. */
export const ACAO_DO_MENU: Readonly<Record<string, string>> = Object.freeze({
  inicio: 'ver_propria_sessao',
  chamados: 'chamados_ler_responder',
  clientes: 'buscar_cliente',
  reembolsos: 'ver_reembolsos',
  painel: 'equipe_auditoria_seguranca_painel',
  'admin-clientes': 'buscar_cliente',
  equipe: 'equipe_auditoria_seguranca_painel',
  auditoria: 'equipe_auditoria_seguranca_painel',
  seguranca: 'equipe_auditoria_seguranca_painel',
});

/** O item do menu abre para quem tem estas ações? Item ou lista desconhecidos: não. */
export function menuVisivel(id: string, acoes: readonly string[] | undefined): boolean {
  const precisa = Object.hasOwn(ACAO_DO_MENU, id) ? ACAO_DO_MENU[id] : undefined;
  return precisa !== undefined && Array.isArray(acoes) && acoes.includes(precisa);
}

/**
 * Atributos do item do menu em modo real: a ação que o abre e o estado inicial escondido (falha fechada). Sem sessão real: nada.
 * Fica aqui para os componentes de menu continuarem sem atributo de esconder (a maquete filtra no servidor).
 */
export function atributosPorAcao(id: string, porAcao: boolean): Record<string, string | boolean> {
  if (!porAcao) return {};
  return { 'data-eq-menu-acao': Object.hasOwn(ACAO_DO_MENU, id) ? ACAO_DO_MENU[id] : 'nenhuma', hidden: true };
}

/** Abre os itens da moldura (menu lateral e barra inferior) que as ações liberam. */
export function aplicarMenuPorAcoes(acoes: readonly string[]): void {
  document.querySelectorAll<HTMLElement>('[data-eq-menu-acao]').forEach((no) => {
    const precisa = no.getAttribute('data-eq-menu-acao') ?? '';
    no.hidden = !(Array.isArray(acoes) && precisa !== '' && acoes.includes(precisa));
  });
}
