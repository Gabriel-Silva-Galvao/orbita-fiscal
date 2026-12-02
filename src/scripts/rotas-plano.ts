/**
 * Para onde vai um pedido a /assinar/<plano> ou /upgrade/<plano> (item 33 da rodada de testes, com o Demo do PLAN-009).
 * Regra pura, extraída de src/middleware.ts para ser testada sem servidor. A API decide de verdade; aqui só se
 * escolhe o redirecionamento certo para quem já tem plano, para a compra nova e para o Demo.
 */
import { caminhoSeguro } from './caminho-seguro.ts';
import { ORDEM_PAGOS, type PlanSlug } from '../data/plans.ts';

export type RotaPedido = 'assinar' | 'upgrade';
export type AlvoPedido = PlanSlug | 'demo';

/** Resposta de GET /billing/plano (com o campo aditivo `demo`, PLAN-009 §5.5). */
export interface PlanoAtual {
  plano: PlanSlug | 'demo' | null;
  status_acesso: string | null;
  tem_acesso: boolean;
  demo?: { termina_em: string | null; encerrado: boolean } | null;
}

const AVISO = (a: string) => `/conta/plano?aviso=${a}`;

/**
 * Devolve o caminho para redirecionar, ou `null` quando o pedido segue para a página.
 * `atual` ausente (API não respondeu com plano) equivale a "sem plano".
 */
export function destinoDoPedido(rota: RotaPedido, alvo: AlvoPedido, atual: PlanoAtual | undefined): string | null {
  // Pagamento pendente vale para qualquer pedido, Demo inclusive.
  if (atual?.status_acesso === 'pendente') return AVISO('pendente');

  const pagoAtual = atual?.plano && atual.plano !== 'demo' && atual.tem_acesso ? atual.plano : null;

  if (alvo === 'demo') {
    if (rota === 'upgrade') return '/planos'; // não existe "upgrade para o Demo"
    if (pagoAtual) return AVISO('ja-assina');
    if (atual?.demo?.encerrado) return AVISO('demo-usado');
    return null; // sem plano, ou Demo vigente (a API é idempotente)
  }

  if (pagoAtual) {
    const de = ORDEM_PAGOS.indexOf(pagoAtual);
    const para = ORDEM_PAGOS.indexOf(alvo);
    if (para === de) return AVISO('ja-assina');
    if (para < de) return AVISO('menor');
    if (rota === 'assinar') return `/upgrade/${alvo}`; // plano maior: tela de upgrade
    return null;
  }
  // Sem plano pago ativo (inclui quem está no Demo): /upgrade vira compra nova.
  if (rota === 'upgrade') return `/assinar/${alvo}`;
  return null;
}

/** /entrar com sessão: vai ao Checkout do plano escolhido (Demo inclusive); senão, só um caminho do próprio site. */
export function destinoJaLogado(plano: string | null | undefined, next: string | null | undefined): string {
  if (plano && (plano === 'demo' || (ORDEM_PAGOS as readonly string[]).includes(plano))) return `/assinar/${plano}`;
  return caminhoSeguro(next);
}
