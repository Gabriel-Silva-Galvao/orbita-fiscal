/**
 * Telas da equipe: fonte única das rotas (PLAN-011, T1a).
 *
 * Estas rotas só são registradas no `astro dev` (integração local em `astro.config.mjs`). As páginas ficam em
 * `src/equipe/paginas/`, fora de `src/pages/`, então `astro build` não as conhece nem leva os dados de exemplo.
 * O middleware continua respondendo 404 em `/equipe` fora do dev (defesa em profundidade).
 *
 * Regra: nenhum padrão pode casar `/equipe/*.svg`; `public/equipe/{ana,joao,mauro}.svg` são servidos em produção
 * pela Nossa história. Os padrões abaixo são caminhos exatos, sem parâmetro e sem curinga.
 */

/**
 * Cada rota: `area` (suporte ou admin; `null` = fora da moldura, tela própria), `papeis` (quem abre; fonte única para o
 * menu e para a moldura) e, quando entra no menu lateral, `menu` (id, rótulo, ícone). A área Admin fica em `/equipe/admin/*`
 * (Q-P2): espelha os futuros `suporte.` e `admin.`. Nada aqui é controle de acesso real: "Ver como" é ferramenta de revisão.
 *
 * @typedef {'suporte' | 'financeiro' | 'admin'} Papel
 * @typedef {{ id: string, rotulo: string, icone: string }} ItemMenu
 */
const TODOS = Object.freeze(['suporte', 'financeiro', 'admin']);
const SO_ADMIN = Object.freeze(['admin']);

/** @type {ReadonlyArray<{ padrao: string, arquivo: string, area: 'suporte' | 'admin' | null, papeis: ReadonlyArray<Papel>, menu?: ItemMenu }>} */
export const ROTAS_EQUIPE = Object.freeze([
  { padrao: '/equipe', arquivo: './src/equipe/paginas/index.astro', area: 'suporte', papeis: TODOS, menu: { id: 'inicio', rotulo: 'Início', icone: 'solar:home-2-linear' } },
  { padrao: '/equipe/entrar', arquivo: './src/equipe/paginas/entrar.astro', area: null, papeis: TODOS },
  { padrao: '/equipe/entrar/area', arquivo: './src/equipe/paginas/entrar-area.astro', area: null, papeis: TODOS },
  { padrao: '/equipe/componentes', arquivo: './src/equipe/paginas/componentes.astro', area: null, papeis: TODOS },
  { padrao: '/equipe/chamados', arquivo: './src/equipe/paginas/chamados.astro', area: 'suporte', papeis: TODOS, menu: { id: 'chamados', rotulo: 'Chamados', icone: 'solar:chat-round-dots-linear' } },
  { padrao: '/equipe/clientes', arquivo: './src/equipe/paginas/clientes.astro', area: 'suporte', papeis: TODOS, menu: { id: 'clientes', rotulo: 'Clientes', icone: 'solar:user-id-linear' } },
  { padrao: '/equipe/reembolsos', arquivo: './src/equipe/paginas/reembolsos.astro', area: 'suporte', papeis: Object.freeze(['financeiro', 'admin']), menu: { id: 'reembolsos', rotulo: 'Reembolsos', icone: 'solar:card-recive-linear' } },
  { padrao: '/equipe/admin/painel', arquivo: './src/equipe/paginas/admin/painel.astro', area: 'admin', papeis: SO_ADMIN, menu: { id: 'painel', rotulo: 'Painel', icone: 'solar:chart-2-linear' } },
  { padrao: '/equipe/admin/clientes', arquivo: './src/equipe/paginas/admin/clientes.astro', area: 'admin', papeis: SO_ADMIN, menu: { id: 'admin-clientes', rotulo: 'Clientes', icone: 'solar:user-id-linear' } },
  { padrao: '/equipe/admin/equipe', arquivo: './src/equipe/paginas/admin/equipe.astro', area: 'admin', papeis: SO_ADMIN, menu: { id: 'equipe', rotulo: 'Equipe e papéis', icone: 'solar:users-group-rounded-linear' } },
  { padrao: '/equipe/admin/auditoria', arquivo: './src/equipe/paginas/admin/auditoria.astro', area: 'admin', papeis: SO_ADMIN, menu: { id: 'auditoria', rotulo: 'Auditoria', icone: 'solar:document-text-linear' } },
  { padrao: '/equipe/admin/seguranca', arquivo: './src/equipe/paginas/admin/seguranca.astro', area: 'admin', papeis: SO_ADMIN, menu: { id: 'seguranca', rotulo: 'Segurança', icone: 'solar:shield-check-linear' } },
]);

/** Rota da moldura pelo caminho exato (sem barra final). `undefined` = caminho fora da lista (a moldura nega por padrão). */
export function rotaDe(caminho) {
  return ROTAS_EQUIPE.find((r) => r.padrao === caminho);
}

/**
 * Integração do Astro que registra as rotas da equipe só no `astro dev`.
 * Em `astro build` e `astro preview` não injeta nada.
 * @returns {import('astro').AstroIntegration}
 */
export function equipeSoNoDev() {
  return {
    name: 'equipe-so-no-dev',
    hooks: {
      'astro:config:setup': ({ command, injectRoute }) => {
        if (command !== 'dev') return;
        for (const r of ROTAS_EQUIPE) {
          injectRoute({ pattern: r.padrao, entrypoint: r.arquivo, prerender: false });
        }
      },
    },
  };
}
