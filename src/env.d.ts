interface ImportMetaEnv {
  /** Só o texto "true" liga o Demo na vitrine (DN-15: desligado por padrão em produção). */
  readonly PUBLIC_DEMO_HABILITADO?: string;
}

declare namespace App {
  interface Locals {
    /** Preenchido pelo middleware com a resposta de GET {API_URL}/auth/sessao. Vazio em demonstração. */
    usuario?: { id: string; email: string; nome?: string; plano?: 'bronze' | 'prata' | 'ouro' | 'demo' };
    /** Item 33: plano atual (GET {API_URL}/billing/plano), preenchido nas rotas de compra e de upgrade. */
    planoAtual?: {
      plano: 'bronze' | 'prata' | 'ouro' | 'demo' | null;
      status_acesso: string | null;
      tem_acesso: boolean;
      demo?: { termina_em: string | null; encerrado: boolean } | null;
    };
  }
}
