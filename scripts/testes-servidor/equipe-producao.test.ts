// Telas da equipe NÃO existem em produção (PLAN-011, §8 linha "Telas/dados de exemplo publicados", F-12). Rodar: npm run test:servidor
// Exige o build (npm run build). Sobe `npm start` (servidor/iniciar.mjs) só em 127.0.0.1, numa porta livre.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawn, type ChildProcess } from 'node:child_process';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ROTAS_EQUIPE } from '../../src/equipe/rotas.mjs';

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const ENTRADA = path.resolve(RAIZ, 'servidor/iniciar.mjs');
const BUILD = path.resolve(RAIZ, 'dist/server/entry.mjs');
const DIST = path.resolve(RAIZ, 'dist');
const HOST = '127.0.0.1';
const RODADAS = 3;

let filho: ChildProcess | null = null;
let porta = 0;
let saidaDoFilho = '';

function portaLivre(): Promise<number> {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.once('error', reject);
    s.listen(0, HOST, () => {
      const p = (s.address() as net.AddressInfo).port;
      s.close(() => resolve(p));
    });
  });
}

function aceitaConexao(p: number): Promise<boolean> {
  return new Promise((resolve) => {
    const s = net.connect(p, HOST);
    s.once('connect', () => { s.destroy(); resolve(true); });
    s.once('error', () => resolve(false));
  });
}

before(async () => {
  if (!existsSync(BUILD)) throw new Error('dist/server/entry.mjs não existe: rode npm run build');
  porta = await portaLivre();
  const env: NodeJS.ProcessEnv = { ...process.env, HOST, PORT: String(porta), ASTRO_NODE_LOGGING: 'disabled' };
  delete env.ASTRO_NODE_AUTOSTART;
  delete env.SERVER_CERT_PATH;
  delete env.SERVER_KEY_PATH;
  filho = spawn(process.execPath, [ENTRADA], { cwd: RAIZ, env, stdio: ['ignore', 'pipe', 'pipe'] });
  filho.stdout?.on('data', (d) => (saidaDoFilho += d));
  filho.stderr?.on('data', (d) => (saidaDoFilho += d));
  let saiu = false;
  filho.once('exit', () => (saiu = true));
  const limite = Date.now() + 15_000;
  while (Date.now() < limite) {
    if (saiu) throw new Error(`o servidor saiu antes de aceitar conexões:\n${saidaDoFilho}`);
    if (await aceitaConexao(porta)) return;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error(`o servidor não aceitou conexões em 15 s:\n${saidaDoFilho}`);
});

after(async () => {
  const f = filho;
  if (!f || f.exitCode !== null) return;
  const saiu = new Promise<void>((resolve) => f.once('exit', () => resolve()));
  f.kill();
  await saiu;
});

const pegar = async (caminho: string) => {
  const r = await fetch(`http://${HOST}:${porta}${caminho}`, { redirect: 'manual' });
  const corpo = await r.text();
  return { codigo: r.status, corpo, cab: r.headers };
};

const CAMINHOS_404 = [...new Set(['/equipe', '/equipe/componentes', '/equipe/entrar', '/equipe/entrar?passo=convite-codigos', '/equipe/entrar?passo=expirada&motivo=removido', ...ROTAS_EQUIPE.map((r) => r.padrao)])];

for (const caminho of CAMINHOS_404) {
  test(`produção: GET ${caminho} -> 404 sem conteúdo da equipe (${RODADAS} rodadas)`, async () => {
    for (let rodada = 1; rodada <= RODADAS; rodada++) {
      const r = await pegar(caminho);
      assert.equal(r.codigo, 404, `rodada ${rodada}: ${caminho} deu ${r.codigo}`);
      assert.ok(!/Dados de exemplo|Carla Mendes|Rafael Duarte/.test(r.corpo), `rodada ${rodada}: ${caminho} vazou dado de exemplo`);
    }
  });
}

test('produção: GET /equipe/ só redireciona para /equipe (trailingSlash never), que dá 404', async () => {
  const r = await pegar('/equipe/');
  assert.ok(r.codigo === 404 || (r.codigo === 301 && r.cab.get('location') === '/equipe'), `/equipe/ deu ${r.codigo} -> ${r.cab.get('location')}`);
  assert.ok(!/Dados de exemplo|Carla Mendes/.test(r.corpo));
});

test(`produção: /equipe/ana.svg, joao.svg e mauro.svg -> 200 (Nossa história) (${RODADAS} rodadas)`, async () => {
  for (let rodada = 1; rodada <= RODADAS; rodada++) {
    for (const f of ['ana', 'joao', 'mauro']) {
      const r = await pegar(`/equipe/${f}.svg`);
      assert.equal(r.codigo, 200, `rodada ${rodada}: /equipe/${f}.svg deu ${r.codigo}`);
      assert.match(r.corpo, /<svg/);
    }
  }
});

// ---- dist/ sem marcadores --------------------------------------------------------------------------------------------

const MARCADORES = [
  'Dados de exemplo', 'Carla Mendes', 'Rafael Duarte', 'equipe-exemplo', 'src/equipe', 'componentes.json', 'exemplo.com.br', 'alert(1)',
  'Bruno Tavares', 'Cecília Prado', 'eq-aviso-sessao', 'Simular aviso', 'equipe-papel',
  'EXEMPLO-AAAA-01', 'Esperando resposta há mais tempo', 'Tiago Lacerda', 'inicio-estados', 'area-suporte', 'Passou de 1 dia útil', 'Guardei os códigos', 'Quadro de exemplo', 'Estados do exemplo', 'ent-qr',
  // Tela 5 (Chamados): página, dados por visão e texto comum não podem ir para o dist/.
  'Nota interna (o cliente não vê)', 'chamados-textos', 'Vítor Almeida', 'Fila de chamados', 'confirme a identidade antes', 'Remetente sem conta',
  // Visual de dashboard, passo A: peças compartilhadas e dados de exemplo (KPI, gráficos, ficha do cliente) não podem ir para o dist/.
  'Heloísa Ramos', 'heloisa.ramos', 'Ver como tabela', 'Filtrar nesta lista', 'eq-kpi', 'eq-graf', 'data-eq-ficha-cliente', 'Chamados por dia, últimos 7 dias',
  'Mostrar aviso de sucesso', 'Menu lateral recolhível', 'Ítalo Barreto', 'eq-toasts', 'data-eq-lateral',
  // Passo B: interação do Admin em Início e Chamados (dados, textos e controles de exemplo) não vai para o dist/.
  'Atalhos do admin', 'Responsável pelo chamado', 'Selecionar todos os chamados visíveis', 'data-eq-lote', 'data-eq-sel', 'data-eq-linha-resp',
  'Marina Lopes', 'Período do gráfico de chamados', 'eq-cartao-link', 'Nada foi alterado de verdade',
  // PLAN-012 C4 (modo real): marcadores de cada arquivo novo (menu, reauth, esqueleto da tela, contrato da API) não vão para o dist/.
  'data-eq-clientes-real', 'data-eq-menu-acao', 'cr-dlg-reauth', 'Digite a senha e o código do app para continuar', '/clientes/busca', '/sessao/reautenticar',
  // PLAN-012 C7 (Reembolsos no modo real): esqueleto, diálogo de decisão, chave de idempotência e textos fixos não vão para o dist/.
  'data-eq-reembolsos-real', 'rbr-dlg-decisao', 'rbr-dlg-reauth', 'Idempotency-Key', 'idempotency-key', 'Conferir de novo', 'Decida no computador', '/decisao',
  // Tela 6 (Clientes): página, cartão, dados por visão e o documento de exemplo (inválido) não vão para o dist/.
  'Helena Barros', 'cli_4d81a2', 'Nada encontrado para esse e-mail', 'eq-cl-busca', 'data-eq-documento', 'documentoInteiro', '123.456.789-00',
  'Teixeira Consultoria', 'Apagar a conta de', 'Mostrar documento inteiro', 'area-admin', 'eq-autorizado', 'Perguntas feitas',
  // Tela 7 (Reembolsos): página, cartão, diálogos, dados por visão e frases fixas não vão para o dist/.
  'Marina Costa', 'Paulo Reis', 'Lúcia Ferraz', 'cli_8a41c7', 'eq-rb-', 'data-eq-rb-card', 'rb-reauth', 'motivosRecusa', 'fotoUso',
  'O uso do plugin é só contexto', 'Sem foto de uso', 'Recusar só no computador', 'Outro pedido com o mesmo CPF/CNPJ', 'O cliente vai ler:',
  // Tela 8 (Painel): componente, dados e frases fixas não vão para o dist/.
  'data-eq-pn-numeros', 'pn-dlg-online', 'Reembolsos com valor', 'Online nas últimas 24 h', 'Pico de pessoas online por dia', 'não tem lista de quem está online',
  // Tela 9 (Equipe e papéis): componente, dados e frases fixas não vão para o dist/.
  'eqp-reauth', 'eqp-tab-time', 'Hélio Matos', 'ana@orbita.exemplo', 'Convidar como', 'único Admin perder o app', 'data-eq-eqp-',
  // P9-SEC-C11: marcadores que só existem no JSON (pegam o arquivo de dados num pacote, não só o HTML).
  'dominioEquipe', 'u_cecilia', 'recusaProprioPapel',
  // Tela 10 (Auditoria e Segurança): componentes, dados e frases fixas não vão para o dist/.
  'aud-dlg-csv', 'sg-dlg-sessoes', 'data-eq-aud-cadeia', 'data-eq-sg-tentativas', 'Cadeia quebrada na linha', 'Tentativas de login da equipe',
  // Só no JSON (pegam o arquivo de dados num pacote, não só o HTML).
  'quebradaNaLinha', 'periodosCsv', 'avisosConfig', 'estadosBloqueio', 'Conta que não existe', 'Relatório mensal, últimos 31 dias',
  // Tela 11 (Celular): barra inferior, aviso das telas Admin e texto de sem rede não vão para o dist/.
  'data-eq-barra-inf', 'eq-barra-inf', 'data-eq-so-computador', 'Use o computador', 'Para recusar, use o computador', 'Não enviado: sem conexão', 'data-rotulo', 'data-eq-mais',
  'A conexão voltou. Tente enviar de novo.',
  // Tela 12 (Revisão final): estados de exemplo das telas (texto e códigos que só existem no JSON comum) não vão para o dist/.
  'telas-estados', 'Seu papel não vê este bloco', 'Estado de exemplo da tela', 'registro_mudou', 'bloqueio_mudou',
];

function arquivosDe(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = path.join(dir, n);
    return statSync(p).isDirectory() ? arquivosDe(p) : [p];
  });
}

test('dist/ não contém nenhum marcador dos dados ou das páginas de exemplo da equipe', () => {
  const arquivos = arquivosDe(DIST);
  assert.ok(arquivos.length > 20, `dist/ quase vazio (${arquivos.length} arquivos)`);
  const achados: string[] = [];
  for (const p of arquivos) {
    if (/\.(png|jpe?g|webp|avif|ico|woff2?|ttf|otf|gif|mp4|webm)$/i.test(p)) continue;
    const t = readFileSync(p, 'utf8');
    for (const m of MARCADORES) if (t.includes(m)) achados.push(`${path.relative(DIST, p)}: "${m}"`);
  }
  assert.deepEqual(achados, []);
});

test('dist/ não tem página nem módulo das rotas da equipe (só os SVGs da Nossa história em dist/client/equipe)', () => {
  const equipe = path.join(DIST, 'client', 'equipe');
  const nomes = existsSync(equipe) ? readdirSync(equipe).sort() : [];
  assert.deepEqual(nomes, ['ana.svg', 'joao.svg', 'mauro.svg']);
  const modulos = arquivosDe(DIST).filter((p) => /equipe/i.test(path.relative(DIST, p).replace(/\\/g, '/').replace(/^client\/equipe\/(ana|joao|mauro)\.svg$/, '')));
  assert.deepEqual(modulos.map((p) => path.relative(DIST, p)), [], 'arquivo com "equipe" no nome dentro de dist/');
});
