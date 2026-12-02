/**
 * Planos da Órbita (item 25 da rodada de testes, 25/11/2026): Bronze, Prata e Ouro.
 * As especificações que diferenciam os planos serão definidas no futuro: até lá, esses itens aparecem
 * como "a definir". O Ouro herda o que antes era exclusivo do Max (alertas por tema, resumo semanal,
 * acesso antecipado). Os preços também estão na API (api/app/billing.py, PLANOS): mude nos dois lugares.
 */
export type PlanSlug = 'bronze' | 'prata' | 'ouro';
/** O que a vitrine mostra: os três pagos e o Demo (PLAN-009). O Demo nunca entra em `planList`. */
export type PlanoExibido = PlanSlug | 'demo';

export interface PlanItem {
  text: string;
  pending?: 'definir' | 'confirmar';
}

export interface Plan {
  slug: PlanSlug;
  name: string;
  cents: number;
  /** Uma linha: para quem é. */
  tagline: string;
  items: PlanItem[];
  featured?: boolean;
}

/** O que vale para os três planos. */
export const comum: PlanItem[] = [
  { text: 'A base inteira: legislação, jurisprudência e consultas' },
  { text: 'A fonte em cada resposta, para conferir' },
  { text: 'Funciona dentro do Claude' },
];

/** O Demo não tem preço em centavos: aparece como "Grátis", nunca "R$ 0". Itens indecididos ficam `definir` (DN-07). */
export interface PlanoDemo {
  slug: 'demo';
  name: string;
  tagline: string;
  /** Texto do preço, no lugar de "R$ x/mês". */
  preco: string;
  items: PlanItem[];
  featured?: false;
}

export const planoDemo: PlanoDemo = {
  slug: 'demo',
  name: 'Demo',
  tagline: 'Para conhecer a Órbita antes de assinar',
  preco: 'Grátis por 7 dias',
  items: [
    { text: 'Todas as bases: legislação, jurisprudência e consultas' },
    { text: 'A fonte em cada resposta, para conferir' },
    { text: 'Sem cartão, sem Pix e sem boleto' },
    { text: 'Limite de perguntas', pending: 'definir' },
    { text: 'Recursos do Ouro', pending: 'definir' },
  ],
};

export const plans: Record<PlanSlug, Plan> = {
  bronze: {
    slug: 'bronze',
    name: 'Bronze',
    cents: 1990,
    tagline: 'Para começar a pesquisar com a fonte',
    items: [...comum, { text: 'Limite de consultas por mês', pending: 'definir' }],
  },
  prata: {
    slug: 'prata',
    name: 'Prata',
    cents: 5990,
    tagline: 'Para quem pesquisa toda semana',
    featured: true,
    items: [
      { text: 'Tudo do Bronze' },
      { text: 'Mais consultas por mês', pending: 'definir' },
      { text: 'Recursos do Prata', pending: 'definir' },
    ],
  },
  ouro: {
    slug: 'ouro',
    name: 'Ouro',
    cents: 11990,
    tagline: 'Para quem vive de pesquisa jurídica e fiscal',
    items: [
      { text: 'Tudo do Prata' },
      { text: 'Alertas por tema' },
      { text: 'Resumo semanal por área' },
      { text: 'Acesso antecipado às novidades' },
      { text: 'Limite de consultas', pending: 'definir' },
    ],
  },
};

/** Na ordem de exibição: do mais barato ao mais completo. */
export const planList: Plan[] = [plans.bronze, plans.prata, plans.ouro];

/** Ordem dos planos pagos (usada pelo card, pelo middleware e pelo destino dos pedidos). */
export const ORDEM_PAGOS: readonly PlanSlug[] = ['bronze', 'prata', 'ouro'];

/** O que a página de planos exibe: Demo (só se ligado) + pagos. Pura, para teste. */
export const vitrine = (demoLigado: boolean): (PlanoDemo | Plan)[] => (demoLigado ? [planoDemo, ...planList] : [...planList]);

/** Demo desligado por padrão (DN-15): só aparece com PUBLIC_DEMO_HABILITADO=true no build. */
export const vitrineAtual = vitrine(import.meta.env?.PUBLIC_DEMO_HABILITADO === 'true');

/** Plano de destaque e o plano de upgrade de cada um (header, Portal). */
export const upgradeDe: Partial<Record<PlanSlug, PlanSlug>> = { bronze: 'prata', prata: 'ouro' };

/** R$ 19,90, com espaço que não quebra entre o símbolo e o valor. */
export const brl = (cents: number) => {
  const v = cents / 100;
  const s = v.toLocaleString('pt-BR', { minimumFractionDigits: Number.isInteger(v) ? 0 : 2, maximumFractionDigits: 2 });
  return `R$ ${s}`;
};

/** Menor preço, para os botões "Assinar a partir de ...". */
export const aPartirDe = brl(Math.min(...planList.map((p) => p.cents)));

/**
 * Comparação dos planos (item 33): linhas agrupadas, com o valor de cada plano.
 * true = tem, false = não tem, 'definir' = ainda não definido (nunca inventar um valor), texto = o valor.
 * Quando as especificações chegarem, é aqui (e nos `items` acima) que se atualiza.
 */
export type Celula = boolean | 'definir' | string;
export interface LinhaComparacao {
  nome: string;
  valores: Record<PlanoExibido, Celula>;
  /** Planos cujo valor é só uma recomendação, a confirmar pelo dono. */
  confirmar?: PlanoExibido[];
}
const pagos = (b: Celula, p: Celula = b, o: Celula = b) => ({ bronze: b, prata: p, ouro: o });

export const comparacao: { grupo: string; linhas: LinhaComparacao[] }[] = [
  {
    grupo: 'Pesquisa',
    linhas: [
      { nome: 'A base inteira (108 bases)', valores: { demo: true, ...pagos(true) } },
      { nome: 'A fonte em cada resposta', valores: { demo: true, ...pagos(true) } },
      { nome: 'Funciona dentro do Claude', valores: { demo: true, ...pagos(true) } },
      { nome: 'Consultas por mês', valores: { demo: 'definir', ...pagos('definir') } },
    ],
  },
  {
    grupo: 'Recursos',
    linhas: [
      { nome: 'Recursos do Prata', valores: { demo: 'definir', bronze: false, prata: 'definir', ouro: 'definir' } },
      { nome: 'Alertas por tema', valores: { demo: 'definir', ...pagos(false, false, true) } },
      { nome: 'Resumo semanal por área', valores: { demo: 'definir', ...pagos(false, false, true) } },
      { nome: 'Acesso antecipado às novidades', valores: { demo: 'definir', ...pagos(false, false, true) } },
    ],
  },
  {
    grupo: 'Suporte',
    linhas: [{ nome: 'Atendimento pela equipe', valores: { demo: 'definir', ...pagos(true) } }],
  },
  {
    grupo: 'Conta e cobrança',
    linhas: [
      { nome: 'Duração', valores: { demo: '7 dias', ...pagos('mensal') } },
      // Demo com 1 aparelho é a recomendação do PLAN-009 (DN-06), ainda a confirmar.
      { nome: 'Aparelhos conectados', valores: { demo: '1', ...pagos('2') }, confirmar: ['demo'] },
      { nome: 'Usuários', valores: { demo: '1', ...pagos('1') } },
      { nome: 'Cartão, Pix ou boleto', valores: { demo: 'não precisa', ...pagos(true) } },
      { nome: 'Reembolso integral em até 7 dias', valores: { demo: 'não se aplica', ...pagos(true) } },
    ],
  },
];
