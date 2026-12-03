/**
 * Ponto de entrada de produção do site: `npm start` (node servidor/iniciar.mjs).
 *
 * Sobe o MESMO servidor do adaptador (porta, host, HTTPS e logs iguais aos de `node dist/server/entry.mjs`: HOST, PORT,
 * SERVER_CERT_PATH, SERVER_KEY_PATH e ASTRO_NODE_LOGGING) e instala antes a guarda do ARES-SEC-035
 * (servidor/guarda.mjs). Não inicie o site por `node dist/server/entry.mjs` nem exponha `npm run preview`: eles não
 * passam pela guarda.
 *
 * Falha fechada: qualquer problema (build ausente, adaptador diferente do esperado, erro ao subir) sai com código 1,
 * com mensagem clara e sem porta aberta. O módulo carregado é sempre dist/server/entry.mjs (caminho fixo, sem variável
 * de ambiente que escolha o módulo).
 */
import { protegerServidor } from './guarda.mjs';

// Impede o entry.mjs de subir sozinho: quem sobe é este arquivo, depois de poder instalar a guarda.
process.env.ASTRO_NODE_AUTOSTART = 'disabled';

function falhar(mensagem, erro) {
  console.error(`[orbita] ${mensagem}`);
  if (erro) console.error(erro);
  process.exit(1);
}

let modulo;
try {
  modulo = await import(new URL('../dist/server/entry.mjs', import.meta.url).href);
} catch (erro) {
  falhar('não foi possível carregar dist/server/entry.mjs (rode npm run build).', erro);
}

if (typeof modulo.startServer !== 'function') {
  falhar('dist/server/entry.mjs não exporta startServer(): o adaptador mudou; o site não foi iniciado.');
}

let servidor;
try {
  servidor = modulo.startServer();
} catch (erro) {
  falhar('erro ao iniciar o servidor do adaptador.', erro);
}

try {
  protegerServidor(servidor.server.server);
} catch (erro) {
  try {
    servidor.server.server.close();
  } catch {
    // o processo termina logo abaixo
  }
  falhar('a guarda do servidor não pôde ser instalada; o site não foi iniciado.', erro);
}

servidor.done.catch((erro) => {
  console.error(erro);
  process.exit(1);
});
