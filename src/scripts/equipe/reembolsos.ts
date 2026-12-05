/**
 * Funções puras da tela de Reembolsos (PLAN-011, tela 7). Nada aqui toca em DOM, rede ou armazenamento.
 * Tudo é EXEMPLO: o "dia N de 7" e o prazo vêm prontos nos dados; aqui só se decide o que a tela mostra.
 */

export const DIAS_DO_DIREITO = 7;

export type Aba = 'decidir' | 'analise' | 'decididos';
export type Conflito = 'ja_decidido' | 'em_andamento' | 'mesmo_documento';
export type FiltroPedido = 'todos' | 'vencido' | 'revisao' | 'conflito';
export const FILTROS: readonly FiltroPedido[] = ['todos', 'vencido', 'revisao', 'conflito'];

export interface PedidoResumo {
  id: string;
  situacao: 'para_decidir' | 'em_analise' | 'decidido';
  diaN: number;
  vencido: boolean;
  revisaoManual: boolean;
  conflito?: Conflito | null;
}

export interface MotivoRecusa {
  id: string;
  rotulo: string;
  textoCliente: string;
  /** Só vale depois do dia 7 (fora do prazo). */
  soDepoisDoDia7?: boolean;
}

export const ABA_DA_SITUACAO: Record<PedidoResumo['situacao'], Aba> = {
  para_decidir: 'decidir',
  em_analise: 'analise',
  decidido: 'decididos',
};

export function abaDe(p: Pick<PedidoResumo, 'situacao'>): Aba {
  return ABA_DA_SITUACAO[p.situacao];
}

/** Contagem por aba (os cartões de número e os rótulos das abas). */
export function contarPorAba(pedidos: readonly Pick<PedidoResumo, 'situacao'>[]): Record<Aba, number> {
  const c: Record<Aba, number> = { decidir: 0, analise: 0, decididos: 0 };
  for (const p of pedidos) c[abaDe(p)]++;
  return c;
}

export function contarVencidos(pedidos: readonly Pick<PedidoResumo, 'situacao' | 'vencido'>[]): number {
  return pedidos.filter((p) => p.situacao !== 'decidido' && p.vencido).length;
}

/** Vencido primeiro, depois o que tem mais dias desde a compra (o direito acaba antes), depois o id. */
export function ordenarPorUrgencia<T extends Pick<PedidoResumo, 'id' | 'vencido' | 'diaN'>>(pedidos: readonly T[]): T[] {
  return [...pedidos].sort((a, b) => Number(b.vencido) - Number(a.vencido) || b.diaN - a.diaN || a.id.localeCompare(b.id, 'pt-BR'));
}

/** "dia 3 de 7"; depois do dia 7 o texto continua verdadeiro ("dia 9, passou dos 7"). */
export function textoDia(diaN: number): string {
  return diaN > DIAS_DO_DIREITO ? `dia ${diaN}, passou dos ${DIAS_DO_DIREITO}` : `dia ${diaN} de ${DIAS_DO_DIREITO}`;
}

/** Categorias de um pedido para o filtro rápido dos cartões (texto simples, vira `data-categorias`). */
export function categoriasDe(p: Pick<PedidoResumo, 'vencido' | 'revisaoManual' | 'conflito'>): string {
  const c: string[] = [];
  if (p.vencido) c.push('vencido');
  if (p.revisaoManual) c.push('revisao');
  if (p.conflito) c.push('conflito');
  return c.join(' ');
}

/** O filtro vem de lista fechada; qualquer outro valor vira "todos". */
export function filtroDe(bruto: unknown): FiltroPedido {
  return typeof bruto === 'string' && (FILTROS as readonly string[]).includes(bruto) ? (bruto as FiltroPedido) : 'todos';
}

export function passaNoFiltro(filtro: FiltroPedido, categorias: string): boolean {
  return filtro === 'todos' || categorias.split(' ').includes(filtro);
}

/**
 * Motivos de recusa que a pessoa pode escolher agora. A lista é fechada (4 itens) e NUNCA tem "recusar por uso": dentro dos
 * 7 dias o reembolso é direito do cliente. "Fora do prazo" só vale depois do dia 7.
 */
export function motivosDisponiveis(motivos: readonly MotivoRecusa[], diaN: number): (MotivoRecusa & { disponivel: boolean })[] {
  return motivos.map((m) => ({ ...m, disponivel: !m.soDepoisDoDia7 || diaN > DIAS_DO_DIREITO }));
}

/** O motivo escolhido tem de estar na lista e estar disponível. */
export function motivoValido(motivos: readonly MotivoRecusa[], diaN: number, escolhido: unknown): boolean {
  return typeof escolhido === 'string' && motivosDisponiveis(motivos, diaN).some((m) => m.id === escolhido && m.disponivel);
}

export const MSG_ESCOLHA_MOTIVO = 'Escolha um dos motivos da lista para o cliente.';
