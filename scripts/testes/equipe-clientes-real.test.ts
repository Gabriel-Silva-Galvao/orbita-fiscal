// Varreduras estáticas da tela 6 em modo real (PLAN-012, C4). Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, listar, semComentarios } from './equipe-util.ts';

const NOVOS = [
  'src/scripts/equipe/clientes-real.ts',
  'src/scripts/equipe/reauth-real.ts',
  'src/scripts/equipe/menu-real.ts',
  'src/components/equipe/ClientesReal.astro',
];

test('os arquivos novos do modo real existem', () => {
  for (const f of NOVOS) assert.equal(listar(f).length, 1, f);
});

test('arquivos novos: sem HTML escrito, sem armazenamento, sem Service Worker, sem rede própria, sem eval, sem timer de repetição', () => {
  for (const f of NOVOS) {
    const t = semComentarios(ler(f));
    assert.doesNotMatch(t, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|set:html|is:inline/, `${f}: API de HTML`);
    assert.doesNotMatch(t, /localStorage|sessionStorage|indexedDB|caches\.|serviceWorker|ServiceWorker|SyncManager|document\.cookie/, `${f}: armazenamento`);
    assert.doesNotMatch(t, /\bfetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon/, `${f}: rede fora do equipe-api`);
    assert.doesNotMatch(t, /\beval\(|new Function/, `${f}: eval`);
    assert.doesNotMatch(t, /setInterval|requestAnimationFrame/, `${f}: timer repetido`);
    assert.doesNotMatch(t, /\sstyle=|href="javascript:/i, `${f}: estilo inline ou javascript:`);
  }
});

test('scripts novos: texto só por textContent/.value; nenhum polling nem repetição automática', () => {
  for (const f of NOVOS.filter((x) => x.endsWith('.ts') && !x.includes('menu-real'))) {
    const t = semComentarios(ler(f));
    assert.match(t, /\.textContent =/, f);
    assert.doesNotMatch(t, /\.innerText|\.html\b/, f);
  }
  const c = semComentarios(ler('src/scripts/equipe/clientes-real.ts'));
  // O único setTimeout é o que esconde o documento (uma vez, sem repetir).
  assert.equal((c.match(/setTimeout\(/g) ?? []).length, 1);
  assert.match(c, /setTimeout\(ocultarDocumento,/);
  // O documento e o e-mail nunca vão para URL, histórico ou armazenamento; só o id vai para `?cliente=`.
  assert.doesNotMatch(c, /history\.|pushState|replaceState/);
  // Cada abertura de ficha é uma ação da pessoa: nada de laço de leitura.
  assert.doesNotMatch(c, /while \(|for \(;;\)|visibilitychange|focus', |'online', .*ficha/);
});

test('o documento inteiro nunca é embutido na página: nada de atributo data-* com o valor, e o POST só sai depois da reautenticação', () => {
  const comp = semComentarios(ler('src/components/equipe/ClientesReal.astro'));
  assert.doesNotMatch(comp, /data-eq-documento-valor|documentoInteiro/);
  const c = semComentarios(ler('src/scripts/equipe/clientes-real.ts'));
  assert.doesNotMatch(c, /setAttribute\('data-[a-z-]*(documento|valor)/);
  const i = c.indexOf('async function mostrarDocumento');
  assert.ok(i >= 0, 'mostrarDocumento não existe');
  const corpo = c.slice(i, c.indexOf('\n}\n', i));
  assert.ok(corpo.indexOf('pedirReauth(') >= 0 && corpo.indexOf('pedirReauth(') < corpo.indexOf('documentoCliente('), 'documento antes da reautenticação');
  assert.match(corpo, /if \(!confirmou\) return/);
});

test('o campo de senha só existe em JavaScript (nunca no HTML que a página serve) e usa os autocompletes certos', () => {
  const comp = ler('src/components/equipe/ClientesReal.astro');
  assert.doesNotMatch(comp, /type\s*=\s*["']?password|name="senha"|data-eq-codigo|data-eq-reauth(?!-real)/i);
  const r = semComentarios(ler('src/scripts/equipe/reauth-real.ts'));
  assert.match(r, /\.type = 'password'/);
  assert.match(r, /current-password/);
  assert.match(r, /one-time-code/);
  assert.match(r, /\.value = ''/);
  assert.doesNotMatch(r, /console\./);
});

test('só o equipe-api fala com a API: os importadores novos são os esperados, e o DialogoReauth de exemplo não mudou de regra', () => {
  for (const f of ['src/scripts/equipe/clientes-real.ts', 'src/scripts/equipe/reauth-real.ts']) assert.match(semComentarios(ler(f)), /from '\.\.\/equipe-api(\.ts)?'/, f);
  assert.doesNotMatch(semComentarios(ler('src/components/equipe/ClientesReal.astro')), /equipe-api/);
  assert.doesNotMatch(semComentarios(ler('src/components/equipe/ClientesTela.astro')), /equipe-api/);
});

test('ClientesTela: o ramo real não carrega nem desenha o JSON de exemplo (falha fechada: só o exemplo se eqReal === false)', () => {
  const t = ler('src/components/equipe/ClientesTela.astro');
  assert.match(t, /eqReal !== false/);
  assert.match(t, /<ClientesReal /);
  const r = ler('src/components/equipe/ClientesReal.astro');
  assert.doesNotMatch(r, /import\.meta\.glob|\.json/);
  for (const marca of ['data-eq-real-ficha', 'data-eq-clientes-real', 'data-eq-modelo-resultado']) assert.ok(r.includes(marca), marca);
});

test('menu e barra inferior pelo /eu só no modo real; a maquete não ganha atributo nenhum', () => {
  for (const f of ['MenuLateral', 'BarraInferior']) {
    const t = ler(`src/components/equipe/${f}.astro`);
    assert.match(t, /porAcao/);
    assert.match(t, /\{\.\.\.atributosPorAcao\(m\.id, porAcao\)\}/);
  }
  const l = semComentarios(ler('src/layouts/Equipe.astro'));
  assert.match(l, /aplicarMenuPorAcoes/);
  assert.match(l, /porAcao=\{real\}/);
});

test('barra de cima em modo real: o campo de busca não tem name (o e-mail nunca vai para a URL)', () => {
  const t = ler('src/components/equipe/BarraTopo.astro');
  assert.match(t, /name=\{real \? undefined : 'q'\}/);
});

test('C4-1: ao sair da página o documento some e o diálogo de reautenticação fecha (volta pelo cache também)', () => {
  const c = semComentarios(ler('src/scripts/equipe/clientes-real.ts'));
  assert.match(c, /addEventListener\('pagehide', esconderTudo\)/);
  assert.match(c, /addEventListener\('pageshow', \(ev\) => \{\s*if \(ev\.persisted\) esconderTudo\(\)/);
  const f = c.slice(c.indexOf('const esconderTudo'), c.indexOf("addEventListener('pagehide'"));
  assert.match(f, /ocultarDocumento\(\)/);
  assert.match(f, /dlgReauth\.open\) dlgReauth\.close\(\)/);
});

test('C4-2/C4-3: abertura automática só pela regra da busca, com botão "Abrir a ficha"; não mostrou = aviso de erro', () => {
  const c = semComentarios(ler('src/scripts/equipe/clientes-real.ts'));
  assert.match(c, /abrirSozinho\(nav\?\.type, document\.referrer, location\.origin\)/);
  assert.match(c, /'Abrir a ficha'/);
  assert.match(c, /else anunciar\('erro', MSG_DOCUMENTO_NAO_MOSTRADO\)/);
});

test('C4-6: as chamadas do equipe-api levam redirect "error"', () => {
  const a = semComentarios(ler('src/scripts/equipe-api.ts'));
  assert.equal((a.match(/redirect: 'error'/g) ?? []).length, 2);
});

test('QA-110: o diálogo de motivo não fecha nem reabre durante o envio, e fechar por qualquer caminho limpa o motivo', () => {
  const c = semComentarios(ler('src/scripts/equipe/clientes-real.ts'));
  const abrir = c.slice(c.indexOf('function abrirMotivo('));
  assert.match(abrir.slice(0, abrir.indexOf('\n', abrir.indexOf('{')) + 200), /\{\s*if \(ocupado \|\| dlgMotivo\.open\) return;/, 'abrirMotivo precisa recusar enquanto ocupado ou já aberto');
  const ocup = c.slice(c.indexOf('function definirOcupadoMotivo('), c.indexOf('function limparMotivo('));
  assert.ok(ocup.length > 0, 'definirOcupadoMotivo existe antes de limparMotivo');
  assert.match(ocup, /ocupado = sim;/);
  assert.match(ocup, /dlgMotivo\.setAttribute\('aria-busy', 'true'\)/, 'o fundo (dialogo.ts) não fecha um diálogo ocupado');
  assert.match(ocup, /dlgMotivo\.removeAttribute\('aria-busy'\)/);
  assert.match(ocup, /dlgMotivo\.querySelectorAll<HTMLButtonElement>\('\[data-eq-fechar\]'\)\.forEach\(\(b\) => \(b\.disabled = sim\)\)/, '× e Cancelar desligados durante o envio');
  assert.match(ocup, /\.disabled = sim;/, 'Enviar desligado durante o envio');
  assert.match(c, /dlgMotivo\.addEventListener\('cancel', \(ev\) => \{\s*if \(ocupado\) ev\.preventDefault\(\);/, 'Esc não fecha durante o envio');
  const fechou = c.slice(c.indexOf("dlgMotivo.addEventListener('close'"));
  assert.ok(fechou.length > 0, 'há um ouvinte de close no diálogo de motivo');
  const corpo = fechou.slice(0, fechou.indexOf('});'));
  assert.match(corpo, /limparMotivo\(\)/, 'fechar limpa o motivo (não passa de uma ação para a outra)');
  assert.match(corpo, /confirmarMotivo = null/, 'fechar esquece a ação');
  const envio = c.slice(c.indexOf("formMotivo.addEventListener('submit'"), c.indexOf('function desenharFicha('));
  assert.match(envio, /definirOcupadoMotivo\(true\)/);
  assert.match(envio, /finally \{\s*definirOcupadoMotivo\(false\);/, 'o fim do envio libera o diálogo em todo caminho');
  assert.doesNotMatch(envio, /ocupado = (true|false)/, 'o envio usa só definirOcupadoMotivo');
});
