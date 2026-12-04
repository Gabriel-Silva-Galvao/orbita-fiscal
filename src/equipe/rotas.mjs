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

/** @type {ReadonlyArray<{ padrao: string, arquivo: string }>} */
export const ROTAS_EQUIPE = Object.freeze([
  { padrao: '/equipe', arquivo: './src/equipe/paginas/index.astro' },
  { padrao: '/equipe/entrar', arquivo: './src/equipe/paginas/entrar.astro' },
  { padrao: '/equipe/componentes', arquivo: './src/equipe/paginas/componentes.astro' },
  { padrao: '/equipe/chamados', arquivo: './src/equipe/paginas/chamados.astro' },
  { padrao: '/equipe/clientes', arquivo: './src/equipe/paginas/clientes.astro' },
  { padrao: '/equipe/reembolsos', arquivo: './src/equipe/paginas/reembolsos.astro' },
  { padrao: '/equipe/painel', arquivo: './src/equipe/paginas/painel.astro' },
  { padrao: '/equipe/time', arquivo: './src/equipe/paginas/time.astro' },
  { padrao: '/equipe/auditoria', arquivo: './src/equipe/paginas/auditoria.astro' },
  { padrao: '/equipe/seguranca', arquivo: './src/equipe/paginas/seguranca.astro' },
]);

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
