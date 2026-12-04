import { defineConfig, envField } from 'astro/config';

import react from '@astrojs/react';
import node from '@astrojs/node';
import sitemap from '@astrojs/sitemap';
import { equipeSoNoDev } from './src/equipe/rotas.mjs';

// Plano A (24/11/2026): o site inteiro em Astro. Páginas públicas são estáticas; as rotas do
// assinante declaram `prerender = false` e rodam no servidor Node. React entra só como ilha.
// Regra de negócio fica na API em Python/FastAPI (API_URL); o Astro só protege rotas e repassa.
export default defineConfig({
  site: 'https://orbitafiscal.com.br',
  trailingSlash: 'never',
  // SEO (etapa 8a): sitemap só com as páginas públicas. Conta, Instalar, Checkout e Entrar ficam de fora
  // (e levam noindex pelo layout Focus e pelo cabeçalho X-Robots-Tag do middleware).
  integrations: [
    react(),
    sitemap({
      filter: (page) => !/\/(conta|instalar|assinar|entrar|app|equipe)(\/|$)/.test(new URL(page).pathname),
    }),
    // PLAN-011 (T1a): as telas da equipe (src/equipe/paginas) só são registradas no `astro dev`; o build nem as conhece.
    equipeSoNoDev(),
  ],
  adapter: node({
    mode: 'standalone',
  }),
  env: {
    schema: {
      API_URL: envField.string({ context: 'server', access: 'secret', optional: true, url: true }),
    },
  },
});
