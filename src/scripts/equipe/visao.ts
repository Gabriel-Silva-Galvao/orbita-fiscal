/**
 * Valores que vêm da URL nas telas da equipe (PLAN-011): sempre por lista fechada.
 * Nada aqui toca em DOM, rede ou armazenamento: são funções puras, testáveis em Node.
 * Valor fora da lista cai no padrão (para a visão, o padrão é o menor privilégio).
 */

export const VISOES = ['suporte', 'financeiro', 'admin'] as const;
export type Visao = (typeof VISOES)[number];

export const ESTADOS = ['normal', 'vazio', 'carregando', 'erro', 'sem-permissao', 'conflito'] as const;
export type Estado = (typeof ESTADOS)[number];

/** Devolve `bruto` se estiver na lista; senão o padrão. Não aceita nada que não seja texto. */
export function daLista<T extends string>(bruto: unknown, permitidos: readonly T[], padrao: T): T {
  if (typeof bruto !== 'string') return padrao;
  return (permitidos as readonly string[]).includes(bruto) ? (bruto as T) : padrao;
}

/** `?como=`: suporte, financeiro ou admin; qualquer outro valor vira suporte (menor privilégio). */
export function visaoDe(bruto: unknown): Visao {
  return daLista(bruto, VISOES, 'suporte');
}

/**
 * Visão da requisição: com sessão real é sempre `suporte` (Q-P5); na maquete vem de `?como=`, por lista fechada.
 * Fonte única da moldura e das páginas que precisam escolher o JSON da visão antes de a moldura renderizar.
 */
export function visaoDaRequisicao(busca: URLSearchParams, real: boolean): Visao {
  return real ? 'suporte' : visaoDe(busca.get('como'));
}

/** Seletor "Estado" da faixa de exemplo (lista fechada, rótulos fixos). Fonte única das páginas da moldura. */
export const ESTADOS_FAIXA: ReadonlyArray<{ valor: string; rotulo: string }> = [
  { valor: 'normal', rotulo: 'Normal' },
  { valor: 'vazio', rotulo: 'Vazio' },
  { valor: 'carregando', rotulo: 'Carregando' },
  { valor: 'erro', rotulo: 'Erro' },
  { valor: 'sem-permissao', rotulo: 'Sem permissão' },
  { valor: 'conflito', rotulo: 'Conflito' },
];
/** Auditoria: os mesmos estados mais `quebrada` (exemplo da cadeia quebrada, aprovado na tela 10). */
export const ESTADOS_AUDITORIA: ReadonlyArray<{ valor: string; rotulo: string }> = [
  ...ESTADOS_FAIXA,
  { valor: 'quebrada', rotulo: 'Cadeia quebrada' },
];

/** `?estado=`: estado de exemplo da tela; qualquer outro valor vira `normal`. */
export function estadoDe(bruto: unknown): Estado {
  return daLista(bruto, ESTADOS, 'normal');
}

// ---- Menu e acesso por visão (PLAN-011, tela 2) -----------------------------------------------------------------------
// "Ver como" é ferramenta de revisão, não controle de acesso: o servidor de dev escolhe o que desenhar com estas funções.

export type Area = 'suporte' | 'admin';

/** Forma mínima de uma rota de `src/equipe/rotas.mjs` para o menu. */
export interface RotaDoMenu {
  padrao: string;
  area: Area | null;
  papeis: readonly string[];
  menu?: { id: string; rotulo: string; icone: string };
}

export interface ItemDoMenu {
  id: string;
  rotulo: string;
  icone: string;
  padrao: string;
  href: string;
}

/** `caminho?como=<visão>`: o parâmetro vai em todo link da moldura, para a visão não se perder ao navegar. */
export function comVisao(caminho: string, visao: Visao): string {
  return `${caminho}?como=${visao}`;
}

/** A visão abre a rota? Rota sem lista de papéis não abre para ninguém (nega por padrão). */
export function podeAbrir(papeis: readonly string[] | undefined, visao: Visao): boolean {
  return Array.isArray(papeis) && papeis.includes(visao);
}

/** Itens do menu da área, só os que a visão abre (o que ela não abre nem entra na lista). */
export function itensDoMenu(rotas: readonly RotaDoMenu[], area: Area, visao: Visao): ItemDoMenu[] {
  return rotas
    .filter((r) => r.area === area && r.menu && podeAbrir(r.papeis, visao))
    .map((r) => ({ ...r.menu!, padrao: r.padrao, href: comVisao(r.padrao, visao) }));
}

// ---- Barra inferior do celular (PLAN-011, tela 11) --------------------------------------------------------------------
// Mapa FECHADO no código (nunca em JSON): os 3 itens da barra por visão, pelo id do menu. O resto vai em "Mais". Cada id precisa
// ser uma rota que a visão abre; `itensDaBarra` descarta o que não for, então a visão nunca ganha um link que não pode abrir.

export const BARRA_INFERIOR: Readonly<Record<Visao, readonly [string, string, string]>> = Object.freeze({
  suporte: Object.freeze(['inicio', 'chamados', 'clientes'] as const),
  financeiro: Object.freeze(['inicio', 'reembolsos', 'clientes'] as const),
  admin: Object.freeze(['inicio', 'chamados', 'reembolsos'] as const),
});

export interface ItemDaBarra extends ItemDoMenu {
  area: Area;
}

/** Os 3 itens da barra e os de "Mais" (o restante do menu que a visão abre, nas duas áreas), todos já com `?como=`. */
export function itensDaBarra(rotas: readonly RotaDoMenu[], visao: Visao): { barra: ItemDaBarra[]; mais: ItemDaBarra[] } {
  const todos: ItemDaBarra[] = (['suporte', 'admin'] as const).flatMap((area) => itensDoMenu(rotas, area, visao).map((i) => ({ ...i, area })));
  const ids = BARRA_INFERIOR[visao];
  const barra = ids.map((id) => todos.find((i) => i.id === id)).filter((i): i is ItemDaBarra => i !== undefined);
  const mais = todos.filter((i) => !ids.includes(i.id));
  return { barra, mais };
}
