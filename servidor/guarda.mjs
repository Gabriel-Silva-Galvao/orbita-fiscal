/**
 * Guarda do servidor do site (ARES-SEC-035, PLAN-008 / PLAN-009 bloco S).
 *
 * O servidor estático do @astrojs/node (serve-static.js) monta o Location do 301 de "barra final" com o caminho CRU da
 * requisição, antes de qualquer middleware do Astro. No Windows, "\" (ou "%5c") vira separador de pasta e "//host/.."
 * vira um diretório de dist/client; o 301 sai com "Location: //evil.example/..%5c_astro": o navegador lê isso como
 * outro domínio. Esta guarda recusa o request-target malformado ANTES do handler do adaptador, em qualquer sistema.
 *
 * Regras, aplicadas só ao CAMINHO (o trecho antes do primeiro "?" ou "#"; a query não é inspecionada):
 *   R1  começa com "//"
 *   R2  contém "\"
 *   R3  contém "%5c" (qualquer combinação de maiúsculas e minúsculas)
 *   R4  não começa com "/" (forma absoluta "http://host/..." ou de autoridade "host:443"); "*" é aceito
 *   R5  contém byte de controle ou espaço cru, [\x00-\x20\x7f] (ARES-QA-034; não depende do parser do Node;
 *       "%09" e "%20" codificados continuam aceitos)
 *
 * Sem efeito colateral ao importar. Nenhuma regra faz log do request-target (evita injeção de log).
 */

/** Devolve true quando o request-target deve ser recusado com 400. */
export function alvoRecusado(alvo) {
  if (alvo === undefined || alvo === null || alvo === '') return false; // o adaptador trata
  if (typeof alvo !== 'string') return true;
  if (alvo === '*') return false; // OPTIONS * é válido
  let fim = alvo.length;
  for (let i = 0; i < alvo.length; i++) {
    const c = alvo[i];
    if (c === '?' || c === '#') {
      fim = i;
      break;
    }
  }
  const caminho = alvo.slice(0, fim);
  if (!caminho.startsWith('/')) return true; // R4
  if (caminho.startsWith('//')) return true; // R1
  if (caminho.includes('\\')) return true; // R2
  if (/%5c/i.test(caminho)) return true; // R3 (linear: sem volta atrás)
  if (/[\x00-\x20\x7f]/.test(caminho)) return true; // R5 (linear; não loga o alvo)
  return false;
}

/**
 * Troca o único ouvinte de "request" do http.Server por outro que aplica a guarda e delega ao original.
 * Falha fechada: se o servidor não tiver exatamente 1 ouvinte (o adaptador mudou por dentro), lança Error.
 */
export function protegerServidor(httpServer) {
  const ouvintes = httpServer.listeners('request');
  if (ouvintes.length !== 1) {
    throw new Error(
      `esperava exatamente 1 ouvinte de "request" no servidor do adaptador e encontrei ${ouvintes.length}; a guarda não foi instalada`,
    );
  }
  const original = ouvintes[0];
  httpServer.removeListener('request', original);
  httpServer.on('request', (req, res) => {
    if (alvoRecusado(req.url)) {
      res.writeHead(400, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('Bad request.');
      return;
    }
    original(req, res);
  });
}
