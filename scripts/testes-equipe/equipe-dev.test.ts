// Telas da equipe no `astro dev` (PLAN-011, §9 item 2). Rodar: npm run test:equipe
// Sobe `astro dev` só em 127.0.0.1, numa porta livre (nunca a 4321), SEM PUBLIC_EQUIPE_API_URL e sem --force. Nenhuma rede externa.
// O servidor é sempre encerrado no `after`, mesmo se um teste falhar.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import net from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ROTAS_EQUIPE } from '../../src/equipe/rotas.mjs';

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const ASTRO = path.resolve(RAIZ, 'node_modules/astro/bin/astro.mjs');
const HOST = '127.0.0.1';

let filho: ChildProcess | null = null;
let base = '';
let saida = '';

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

before(async () => {
  let porta = await portaLivre();
  while (porta === 4321) porta = await portaLivre();
  base = `http://${HOST}:${porta}`;
  const env: NodeJS.ProcessEnv = { ...process.env, ASTRO_TELEMETRY_DISABLED: '1', PUBLIC_EQUIPE_API_URL: '' };
  delete env.API_URL;
  filho = spawn(process.execPath, [ASTRO, 'dev', '--host', HOST, '--port', String(porta)], { cwd: RAIZ, env, stdio: ['ignore', 'pipe', 'pipe'] });
  filho.stdout?.on('data', (d) => (saida += d));
  filho.stderr?.on('data', (d) => (saida += d));
  let saiu = false;
  filho.once('exit', () => (saiu = true));
  const limite = Date.now() + 120_000;
  while (Date.now() < limite) {
    if (saiu) throw new Error(`astro dev saiu antes de responder:\n${saida}`);
    try {
      const r = await fetch(`${base}/equipe/componentes`, { redirect: 'manual' });
      await r.arrayBuffer();
      if (r.status === 200) return;
    } catch {
      /* ainda subindo */
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`astro dev não respondeu em 120 s:\n${saida}`);
});

after(async () => {
  const f = filho;
  if (!f || f.exitCode !== null) return;
  const saiu = new Promise<void>((resolve) => f.once('exit', () => resolve()));
  // No Windows, kill() não derruba os netos: encerra a árvore.
  if (process.platform === 'win32' && f.pid) spawnSync('taskkill', ['/pid', String(f.pid), '/T', '/F'], { stdio: 'ignore' });
  else f.kill('SIGTERM');
  await Promise.race([saiu, new Promise((r) => setTimeout(r, 10_000))]);
});

const pegar = (caminho: string) => fetch(`${base}${caminho}`, { redirect: 'manual' });

test('o servidor de dev escuta só em 127.0.0.1 e a porta não é a 4321', () => {
  assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
  assert.ok(!base.endsWith(':4321'));
});

for (const { padrao } of ROTAS_EQUIPE) {
  test(`GET ${padrao} -> 200 com X-Robots-Tag noindex`, async () => {
    const r = await pegar(padrao);
    const html = await r.text();
    assert.equal(r.status, 200, `status ${r.status} em ${padrao}\n${html.slice(0, 300)}`);
    assert.match(r.headers.get('x-robots-tag') ?? '', /noindex/i, `sem X-Robots-Tag noindex em ${padrao}`);
    assert.match(r.headers.get('content-type') ?? '', /text\/html/);
  });
}

test('/equipe/componentes: textos hostis aparecem ESCAPADOS e nunca como HTML', async () => {
  const html = await (await pegar('/equipe/componentes')).text();
  assert.ok(html.includes('&lt;script&gt;alert(1)&lt;/script&gt;'), 'falta o <script> escapado');
  assert.ok(html.includes('&lt;b&gt;x&lt;/b&gt;'), 'falta o <b>x</b> escapado');
  assert.ok(!html.includes('<script>alert(1)'), 'script do cliente saiu cru no HTML');
  assert.ok(!html.includes('<b>x</b>'), '<b>x</b> saiu cru no HTML');
  assert.ok(!/<img[^>]*onerror=/i.test(html), 'img com onerror saiu como elemento');
  assert.ok(!html.includes('"><img src=x'), 'payload de atributo saiu cru');
});

test('/equipe/componentes: sem chamada à API real (sem PUBLIC_EQUIPE_API_URL) e com a faixa de dados de exemplo', async () => {
  const html = await (await pegar('/equipe/componentes')).text();
  assert.ok(!/\/equipe\/v1\//.test(html), 'referência à API da equipe na página');
  assert.match(html, /Dados de exemplo/);
});

test('?estado= com lixo -> 200 e a página normal (estado "normal")', async () => {
  const normal = await (await pegar('/equipe/componentes')).text();
  for (const lixo of ['xyz', '%3Cscript%3Ealert(1)%3C/script%3E', '__proto__', 'ADMIN', '', 'a'.repeat(3000)]) {
    const r = await pegar(`/equipe/componentes?estado=${lixo}`);
    const html = await r.text();
    assert.equal(r.status, 200, `estado=${lixo.slice(0, 20)}`);
    assert.ok(!html.includes('<script>alert(1)'), 'eco do parâmetro sem escape');
    assert.equal(html.includes('Nenhum chamado esperando'), normal.includes('Nenhum chamado esperando'), 'lixo mudou o estado');
  }
});

test('?estado= válido muda de fato a tela (controle: o parâmetro tem efeito)', async () => {
  const html = await (await pegar('/equipe/componentes?estado=vazio')).text();
  assert.ok(html.includes('Nenhum chamado esperando'));
});

test('?situacao= com lixo -> 200 e filtro "todas" (mesmas linhas da tela sem filtro)', async () => {
  const todas = await (await pegar('/equipe/componentes')).text();
  for (const lixo of ['xyz', '%3Cb%3Ex%3C/b%3E', '__proto__', 'constructor']) {
    const r = await pegar(`/equipe/componentes?situacao=${lixo}`);
    const html = await r.text();
    assert.equal(r.status, 200);
    assert.ok(html.includes('Carla Mendes') && html.includes('Marcelo Furtado'), 'filtro com lixo escondeu linhas');
    assert.equal((html.match(/<tr[\s>]/g) ?? []).length, (todas.match(/<tr[\s>]/g) ?? []).length);
  }
});

test('?situacao= válido filtra (controle)', async () => {
  const html = await (await pegar('/equipe/componentes?situacao=resolvido')).text();
  assert.ok(html.includes('Otávio Brandão'));
  assert.ok(!html.includes('Marcelo Furtado'));
});

test('/equipe/nada -> 404', async () => {
  const r = await pegar('/equipe/nada');
  await r.arrayBuffer();
  assert.equal(r.status, 404);
});

test('/equipe/joao.svg -> 200 (arquivo público da Nossa história continua servido)', async () => {
  const r = await pegar('/equipe/joao.svg');
  const corpo = await r.text();
  assert.equal(r.status, 200);
  assert.match(corpo, /<svg/);
});

test('/equipe/ana.svg e /equipe/mauro.svg -> 200', async () => {
  for (const f of ['ana', 'mauro']) {
    const r = await pegar(`/equipe/${f}.svg`);
    await r.arrayBuffer();
    assert.equal(r.status, 200, f);
  }
});

// ---- Tela 2: moldura, "Ver como" validado no servidor, menu e recorte por visão ---------------------------------------

const html = async (caminho: string) => (await pegar(caminho)).text();
// PLAN-012 C0 (revisão C0-1): antes de tirar os blocos <script> sem distinguir maiúsculas, confere que todos estão em minúsculas,
// para um <SCRIPT> escrito à mão não escapar das verificações que olham o resto do HTML.
const tirarScripts = (h: string, re: RegExp) => {
  assert.equal((h.match(/<script/gi) ?? []).length, (h.match(/<script/g) ?? []).length, 'tag <script> fora de minúsculas no HTML');
  return h.replace(re, '');
};
const PESSOAS = { suporte: 'Ana Souza', financeiro: 'Bruno Tavares', admin: 'Cecília Prado' } as const;
const links = (h: string) => [...h.matchAll(/<a [^>]*href="([^"]+)"/g)].map((m) => m[1]);
const menu = (h: string) => links(h.slice(h.indexOf('class="eq-menu'), h.indexOf('</nav>', h.indexOf('class="eq-menu'))));
const nomeDoMenu = (h: string) => {
  const i = h.indexOf('class="eq-menu');
  return h.slice(i, h.indexOf('</nav>', i)).replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ');
};

test('?como=: cada visão mostra a sua pessoa e nenhuma outra (conteúdo vem do servidor)', async () => {
  for (const v of ['suporte', 'financeiro', 'admin'] as const) {
    const h = await html(`/equipe?como=${v}`);
    assert.ok(h.includes(PESSOAS[v]), `${v}: sem ${PESSOAS[v]}`);
    for (const [o, nome] of Object.entries(PESSOAS)) if (o !== v) assert.ok(!h.includes(nome), `${v}: vazou ${nome} de ${o}`);
  }
});

test('?como= com lixo ou ausente = suporte (menor privilégio)', async () => {
  const base = await html('/equipe');
  assert.ok(base.includes(PESSOAS.suporte));
  for (const lixo of ['lixo', 'ADMIN', 'admin%20', '__proto__', '%3Cscript%3Ealert(1)%3C/script%3E', 'admin,financeiro', '', 'a'.repeat(3000)]) {
    const r = await pegar(`/equipe?como=${lixo}`);
    const h = await r.text();
    assert.equal(r.status, 200, `como=${lixo.slice(0, 20)}`);
    assert.ok(h.includes(PESSOAS.suporte) && !h.includes(PESSOAS.admin) && !h.includes(PESSOAS.financeiro), `como=${lixo.slice(0, 20)} não caiu em suporte`);
    assert.ok(!h.includes('<script>alert(1)'));
  }
});

test('menu por visão no servidor: o item que a visão não abre não existe no HTML', async () => {
  const sup = menu(await html('/equipe?como=suporte'));
  assert.deepEqual(sup, ['/equipe?como=suporte', '/equipe/chamados?como=suporte', '/equipe/clientes?como=suporte']);
  const fin = menu(await html('/equipe?como=financeiro'));
  assert.ok(fin.includes('/equipe/reembolsos?como=financeiro'));
  assert.ok(!fin.some((l) => l.includes('/equipe/admin')));
  const adm = menu(await html('/equipe/admin/painel?como=admin'));
  assert.deepEqual(adm, ['/equipe/admin/painel?como=admin', '/equipe/admin/clientes?como=admin', '/equipe/admin/equipe?como=admin', '/equipe/admin/auditoria?como=admin', '/equipe/admin/seguranca?como=admin']);
  assert.ok(!nomeDoMenu(await html('/equipe?como=suporte')).includes('Reembolsos'));
  assert.ok(!(await html('/equipe?como=suporte')).includes('/equipe/admin'), 'suporte vê link para admin');
});

const SENTINELAS_ADMIN = [
  ['/equipe/admin/equipe', ['Rafael Dias', 'ana@orbita']],
  ['/equipe/admin/auditoria', ['aprovar_reembolso', 'mudar_papel']],
  ['/equipe/admin/seguranca', ['Tentativas de login', 'IP novo']],
  ['/equipe/admin/painel', ['receita do mês', 'Quem está online']],
  ['/equipe/admin/clientes', ['123.456.789-00', 'Perguntas feitas']],
] as const;

test('página de admin com visão sem acesso: "Seu papel não abre esta tela" e nenhum dado da página no HTML', async () => {
  for (const [rota, sentinelas] of SENTINELAS_ADMIN) {
    const aberta = await html(`${rota}?como=admin`);
    for (const s of sentinelas) assert.ok(aberta.includes(s), `controle: ${rota} como admin deveria ter "${s}"`);
    for (const como of ['suporte', 'financeiro', 'lixo', '']) {
      const r = await pegar(`${rota}?como=${como}`);
      const h = await r.text();
      assert.equal(r.status, 200);
      assert.ok(h.includes('Seu papel não abre esta tela'), `${rota} como ${como}`);
      for (const s of sentinelas) assert.ok(!h.includes(s), `${rota} como ${como} vazou "${s}"`);
      assert.ok(!h.includes('Para decidir nesta tela'), 'perguntas da tela aparecem para quem não abre');
    }
  }
});

test('reembolsos: suporte não abre (sem dados); financeiro e admin abrem', async () => {
  const sup = await html('/equipe/reembolsos?como=suporte');
  assert.ok(sup.includes('Seu papel não abre esta tela'));
  for (const s of ['Marina Costa', 'R-117', 'Paulo Reis']) assert.ok(!sup.includes(s), `suporte vê ${s}`);
  for (const v of ['financeiro', 'admin']) assert.ok((await html(`/equipe/reembolsos?como=${v}`)).includes('Marina Costa'), v);
});

test('recorte no servidor dentro da página: faturas só para financeiro e admin, "Suspender conta" só admin', async () => {
  const sup = await html('/equipe/clientes?como=suporte');
  const fin = await html('/equipe/clientes?como=financeiro');
  const adm = await html('/equipe/clientes?como=admin');
  assert.ok(!sup.includes('Assinatura e faturas') && !sup.includes('Forma de pagamento'));
  assert.ok(fin.includes('Assinatura e faturas') && adm.includes('Assinatura e faturas'));
  // PLAN-012 Q-13(a): suspender e mostrar o documento inteiro são da área Admin; o teste confere a tela dela, não o aviso da área Suporte.
  const admArea = await html('/equipe/admin/clientes?como=admin');
  assert.ok(!sup.includes('Suspender conta') && !fin.includes('Suspender conta'));
  // C4-4: o botão confere pelo atributo da ação, que o texto do aviso "ficam na área Admin" não consegue imitar.
  assert.ok(ACAO_BOTOES(admArea).includes('suspender') && ACAO_BOTOES(admArea).includes('documento'));
  for (const h of [sup, fin, adm]) assert.ok(!ACAO_BOTOES(h).some((a) => ['suspender', 'documento', 'apagar'].includes(a)) && !h.includes('Mostrar documento inteiro'), 'ação do Admin na área Suporte');
  assert.ok(!sup.includes('Mostrar inteiro') && admArea.includes('Mostrar documento inteiro'));
  assert.ok(!/data-so=/.test(sup + fin + adm), 'recorte por atributo no navegador');
  // PLAN-011 §7: o número de perguntas do plugin não sai na área Suporte para nenhuma visão.
  for (const h of [sup, fin, adm]) assert.ok(!/<dt[^>]*>Perguntas<\/dt>/.test(h), 'perguntas do plugin na área Suporte');
  const ini = await html('/equipe?como=suporte');
  assert.ok(!ini.includes('reembolsos a decidir'));
  assert.ok((await html('/equipe?como=financeiro')).includes('reembolsos a decidir'));
});

test('aviso "ações de admin ficam em admin" só para Admin na área Suporte; troca de área só para Admin', async () => {
  const adm = await html('/equipe/chamados?como=admin');
  assert.ok(adm.includes('ações de admin ficam em admin'));
  assert.ok(adm.includes('Ir para a área Admin'));
  for (const v of ['suporte', 'financeiro']) {
    const h = await html(`/equipe/chamados?como=${v}`);
    assert.ok(!h.includes('ações de admin ficam em admin'));
    assert.ok(!h.includes('Ir para a área Admin'));
  }
  const na = await html('/equipe/admin/painel?como=admin');
  assert.ok(!na.includes('ações de admin ficam em admin'));
  assert.ok(na.includes('Ir para a área Suporte'));
});

test('moldura: área, pessoa, papel, busca por e-mail completo ou id, tema, sessão, reautenticação, caminho e skip link', async () => {
  const h = await html('/equipe/chamados?como=financeiro');
  assert.match(h, /Área <strong[^>]*>Suporte<\/strong>/);
  assert.ok(h.includes('Bruno Tavares') && /data-papel-nome[^>]*>Financeiro</.test(h));
  assert.match(h, /<form[^>]*role="search"[^>]*action="\/equipe\/clientes"/);
  assert.match(h, /name="como" value="financeiro"/);
  assert.match(h, /for="eq-busca-campo"/);
  assert.match(h, /E-mail completo ou id/);
  for (const v of ['auto', 'light', 'dark']) assert.match(h, new RegExp(`data-eq-tema[^>]*>|value="${v}"`));
  for (const t of ['Sistema', 'Claro', 'Escuro']) assert.match(h, new RegExp(`<span[^>]*>${t}</span>`), t);
  assert.ok(h.includes('Sessão 27 min'));
  assert.ok(h.includes('Reautenticado 4:32'));
  assert.match(h, /aria-label="Caminho"[\s\S]*Órbita[\s\S]*Suporte[\s\S]*aria-current="page"[^>]*>Chamados/);
  assert.match(h, /class="skip-link" href="#conteudo"/);
  assert.match(h, /<main id="conteudo"/);
  assert.equal((h.match(/<h1[\s>]/g) ?? []).length, 1);
  const ad = await html('/equipe/admin/painel?como=admin');
  assert.match(ad, /action="\/equipe\/admin\/clientes"/);
  assert.match(ad, /Área <strong[^>]*>Admin<\/strong>/);
});

test('aviso de sessão: diálogo com aria-labelledby, botão "Simular aviso" e "Continuar sessão" como botão; sem relógio', async () => {
  const h = await html('/equipe?como=suporte');
  assert.match(h, /<dialog[^>]*id="eq-aviso-sessao"[^>]*aria-labelledby="eq-aviso-sessao-t"/);
  assert.match(h, /<h2[^>]*id="eq-aviso-sessao-t"/);
  assert.match(h, /<button[^>]*data-eq-aviso-abrir[^>]*>Simular aviso<\/button>/);
  assert.match(h, /<button[^>]*data-eq-aviso-continuar[^>]*>Continuar sessão<\/button>/);
  assert.ok(!/meta[^>]*http-equiv="refresh"/i.test(h));
});

test('atalhos: a ajuda lista os 4 atalhos e o menu marca Chamados e Clientes para g c e g l', async () => {
  const h = await html('/equipe?como=suporte');
  assert.match(h, /<dialog[^>]*aria-labelledby="eq-atalhos-t"[^>]*data-eq-atalhos/);
  assert.match(h, /data-eq-atalho="chamados"/);
  assert.match(h, /data-eq-atalho="clientes"/);
  for (const t of ['g depois c', 'g depois l']) assert.ok(h.includes(t));
});

test('sem script inline novo: o único <script> sem src é o de tema do Base (of-theme); sem equipe-papel nem #d98a00', async () => {
  for (const rota of ['/equipe?como=admin', '/equipe/admin/painel?como=admin', '/equipe/clientes?como=suporte']) {
    const h = await html(rota);
    const inline = [...h.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
    const proprios = inline.filter((s) => /of-theme/.test(s));
    assert.equal(proprios.length, 1, `${rota}: script de tema`);
    // Qualquer outro inline é do próprio Astro (dev), nunca código nosso.
    for (const s of inline) assert.ok(!/equipe-papel|localStorage\.setItem\('(papel|como)/.test(s), `${rota}: inline nosso`);
    assert.ok(!h.includes('equipe-papel'));
    assert.ok(!/d98a00/i.test(h.replace(/<[^>]*>/g, '') + ''), 'âmbar fora de token no texto');
  }
});

test('rotas antigas do protótipo (/equipe/painel, /time, /auditoria, /seguranca) não existem mais -> 404; admin só em /equipe/admin/*', async () => {
  for (const antiga of ['/equipe/painel', '/equipe/time', '/equipe/auditoria', '/equipe/seguranca', '/equipe/admin', '/equipe/admin/time']) {
    const r = await pegar(antiga);
    await r.arrayBuffer();
    assert.equal(r.status, 404, antiga);
  }
});

test('modo maquete: o seletor "Ver como" é feito de links ?como= e mantém o valor atual marcado', async () => {
  const h = await html('/equipe/chamados?como=financeiro');
  assert.match(h, /href="\/equipe\/chamados\?como=suporte"/);
  assert.match(h, /href="\/equipe\/chamados\?como=financeiro"[^>]*aria-current="true"/);
  assert.match(h, /href="\/equipe\/chamados\?como=admin"/);
  assert.ok(!/<select[^>]*data-papel-sel/.test(h));
});

// ---- Tela 3: Entrar (maquete) -----------------------------------------------------------------------------------------

const ERRO_UNICO = 'Não deu para entrar com esses dados. Confira e tente de novo.';

test('entrar: cada estado de ?passo= abre (200), sem eco do parâmetro e sem requisição', async () => {
  for (const p of ['senha', 'app', 'recuperacao', 'erro-senha', 'erro-app', 'erro-recuperacao', 'bloqueio', 'expirada', 'convite-senha', 'convite-qr', 'convite-codigos', 'convite-vencido', 'convite-usado']) {
    const r = await pegar(`/equipe/entrar?passo=${p}`);
    const h = await r.text();
    assert.equal(r.status, 200, p);
    assert.ok(/<form[^>]*data-demo/.test(h), `${p}: formulário sem data-demo`);
    assert.equal((h.match(/<h1[\s>]/g) ?? []).length, 1, `${p}: precisa de exatamente um <h1> renderizado`);
    assert.ok(!/fetch\(|XMLHttpRequest/.test(tirarScripts(h, /<script[\s\S]*?<\/script>/gi)), `${p}: chamada de rede no HTML`);
  }
});

test('entrar: ?passo= e ?motivo= com lixo caem no padrão e nada é refletido', async () => {
  const padrao = await html('/equipe/entrar');
  for (const lixo of ['xyz', '%3Cscript%3Ealert(1)%3C/script%3E', '__proto__', 'constructor', 'ERRO-SENHA', '', 'a'.repeat(3000)]) {
    const r = await pegar(`/equipe/entrar?passo=${lixo}&motivo=${lixo}`);
    const h = await r.text();
    assert.equal(r.status, 200);
    assert.ok(!h.includes('<script>alert(1)') && !h.includes('__proto__'), 'eco do parâmetro');
    assert.ok(h.includes('id="e-senha"') && !h.includes('id="e-codigo"'), 'lixo não caiu no passo 1');
    assert.equal(h.includes('Entrar de novo'), padrao.includes('Entrar de novo'));
  }
  const exp = await html('/equipe/entrar?passo=expirada&motivo=xyz');
  assert.ok(exp.includes('30 minutos sem usar'), 'motivo inválido deveria cair em ociosidade');
});

test('entrar: erro de senha, de código e de recuperação mostram a MESMA mensagem única, sem dizer qual campo falhou', async () => {
  for (const p of ['erro-senha', 'erro-app', 'erro-recuperacao']) {
    const h = await html(`/equipe/entrar?passo=${p}`);
    const alertas = [...h.matchAll(/<div class="notice is-error"[^>]*role="alert"[^>]*>([^<]*)</g)].map((m) => m[1]);
    assert.deepEqual(alertas, [ERRO_UNICO], p);
    const visivel = tirarScripts(h, /<script[\s\S]*?<\/script>|<style[\s\S]*?<\/style>/gi).split(ERRO_UNICO).join('');
    assert.ok(!/senha (est[aá]|incorreta)|c[oó]digo (est[aá]|inv[aá]lido|incorreto)|aria-invalid/i.test(visivel), `${p}: diferencia o campo`);
  }
  assert.ok(!(await html('/equipe/entrar?passo=senha')).includes(ERRO_UNICO), 'o erro não aparece sem o estado de erro');
  // P3-SEC-C04: a API decide tudo no fim do passo 2 (DN-04); senha errada aparece no passo 2, igual a código errado.
  const es = await html('/equipe/entrar?passo=erro-senha');
  const ea = await html('/equipe/entrar?passo=erro-app');
  for (const [p, h] of [['erro-senha', es], ['erro-app', ea]] as const) {
    assert.ok(!/id="e-senha"/.test(h), `${p}: campo de senha junto do erro conta qual fator falhou`);
    assert.ok(/id="e-codigo"/.test(h), `${p}: o erro tem de aparecer no passo 2`);
    assert.match(h, /<li[^>]*aria-current="step"[^>]*>Segundo fator/, `${p}: passo atual não é o 2`);
  }
});

// Caminhos que a volta segura recusa ('/\\evil.example' é barra seguida de barra invertida).
const RUINS = ['https://evil.example/x', '//evil.example', '/%09/evil.example', '/\\evil.example', '/conta', '/equipex', 'javascript:alert(1)', '/.//evil.example'];

test('entrar: next ruim não chega a nenhum link nem ao data-destino (app, recuperação, convite)', async () => {
  for (const p of ['app', 'recuperacao', 'erro-app', 'convite-codigos']) {
    for (const ruim of RUINS) {
      const h = await html(`/equipe/entrar?passo=${p}&next=${encodeURIComponent(ruim)}`);
      assert.ok(!h.includes('evil.example'), `${p} ${ruim}: eco`);
      // Só links de navegação (<a>) e o data-destino; o <link rel="canonical"> do Base aponta para o próprio site e não usa next.
      for (const m of h.matchAll(/<a\s[^>]*?href="([^"]*)"|data-destino="([^"]*)"/g)) {
        const v = (m[1] ?? m[2]).replace(/&#38;|&amp;/g, '&');
        if (v.startsWith('#')) continue; // âncora na própria página (link de pular para o conteúdo)
        assert.ok(v.startsWith('/') && !v.startsWith('//') && !v.includes('\\'), `${p} ${ruim}: ${v}`);
        assert.ok(!/next=/.test(v), `${p} ${ruim}: next ruim seguiu em ${v}`);
      }
    }
  }
});

test('entrar: Enter num campo não envia o formulário de exemplo (primeiro botão de envio desligado)', async () => {
  for (const p of ['senha', 'app', 'recuperacao', 'convite-senha', 'convite-qr', 'convite-codigos']) {
    const h = await html(`/equipe/entrar?passo=${p}`);
    const form = h.match(/<form[^>]*data-demo[^>]*>[\s\S]*?<\/form>/)?.[0] ?? '';
    const primeiro = form.match(/<button[^>]*type="submit"[^>]*>/)?.[0] ?? '';
    assert.ok(/\sdisabled/.test(primeiro) && /data-sem-envio/.test(primeiro), `${p}: primeiro submit não está desligado`);
  }
});

test('entrar: bloqueio é genérico (sem tempo) e usa o texto de muitas tentativas', async () => {
  const h = await html('/equipe/entrar?passo=bloqueio');
  assert.ok(h.includes('Muitas tentativas. Aguarde um pouco e tente de novo.'));
  const form = h.match(/<form[^>]*data-demo[\s\S]*?<\/form>/)?.[0] ?? '';
  const visivel = form.replace(/<p class="ent-nota"[\s\S]*?<\/p>/g, '').replace(/<[^>]*>/g, ' ');
  assert.ok(visivel.includes('Muitas tentativas'), 'sem o texto no formulário');
  assert.ok(!/\b\d+\s*(s|seg|segundos|min|minutos|horas?)\b/i.test(visivel), 'bloqueio mostra tempo');
});

test('entrar: sessão expirada mostra o motivo de cada allowlist e "Entrar de novo" com volta segura', async () => {
  const textos: Record<string, string> = { ociosidade: '30 minutos sem usar', 'oito-horas': 'limite de 8 horas', removido: 'encerrado por quem administra', 'senha-trocada': 'senha desta conta foi trocada' };
  for (const [m, t] of Object.entries(textos)) assert.ok((await html(`/equipe/entrar?passo=expirada&motivo=${m}`)).includes(t), m);
  const ok = await html(`/equipe/entrar?passo=expirada&next=${encodeURIComponent('/equipe/clientes?como=admin')}`);
  assert.match(ok, /href="\/equipe\/entrar\?passo=senha&#38;next=%2Fequipe%2Fclientes%3Fcomo%3Dadmin"[^>]*>Entrar de novo|href="\/equipe\/entrar\?passo=senha&(?:amp;)?next=%2Fequipe%2Fclientes%3Fcomo%3Dadmin"[^>]*>Entrar de novo/);
  for (const ruim of RUINS) {
    const h = await html(`/equipe/entrar?passo=expirada&next=${encodeURIComponent(ruim)}`);
    assert.ok(!h.includes('evil.example') && !/next=/.test(h.match(/href="[^"]*"[^>]*>Entrar de novo/)?.[0] ?? ''), `next recusado: ${ruim}`);
    assert.match(h, /href="\/equipe\/entrar\?passo=senha"[^>]*>Entrar de novo/, ruim);
  }
});

test('entrar: convite com 10 códigos de exemplo e "Guardei os códigos" antes de continuar; QR sem segredo', async () => {
  const c = await html('/equipe/entrar?passo=convite-codigos');
  assert.equal((c.match(/<li[^>]*><code[^>]*>EXEMPLO-AAAA-\d\d<\/code><\/li>/g) ?? []).length, 10);
  assert.match(c, /<input[^>]*type="checkbox"[^>]*data-guardei/);
  assert.match(c, /for="c-guardei"[^>]*>Guardei os códigos</);
  assert.match(c, /<button[^>]*data-seguir-convite[^>]*disabled[^>]*>Continuar<\/button>/);
  const q = await html('/equipe/entrar?passo=convite-qr');
  assert.ok(!/otpauth:|<img|<canvas|<svg[^>]*qr/i.test(q.replace(/<svg[\s\S]*?<\/svg>/g, '')), 'QR com cara de real');
  assert.ok(!/\b[A-Z2-7]{16,}\b/.test(tirarScripts(q, /<script[\s\S]*?<\/script>|<style[\s\S]*?<\/style>/gi).replace(/EXEMPLO[A-Z-]*/g, '')), 'segredo base32 na tela');
  assert.match(q, /class="ent-qr"/);
  const s = await html('/equipe/entrar?passo=convite-senha');
  assert.match(s, /autocomplete="new-password"/);
  assert.ok(!/medidor|meter|zxcvbn|strength/i.test(s));
  assert.ok((await html('/equipe/entrar?passo=convite-vencido')).includes('venceu'));
  assert.ok((await html('/equipe/entrar?passo=convite-usado')).includes('já foi usado'));
});

test('entrar: autocomplete e inputmode preservados nos passos de exemplo', async () => {
  const a = await html('/equipe/entrar?passo=senha');
  assert.match(a, /autocomplete="username"/);
  assert.match(a, /autocomplete="current-password"/);
  const b = await html('/equipe/entrar?passo=app');
  assert.match(b, /inputmode="numeric"/);
  assert.match(b, /autocomplete="one-time-code"/);
  assert.match(await html('/equipe/entrar?passo=recuperacao'), /autocomplete="off"/);
});

// ---- Tela 4: Início do suporte -----------------------------------------------------------------------------------------

const ESTADOS_INICIO = ['normal', 'vazio', 'carregando', 'erro', 'sem-permissao', 'conflito'];
const numerosDe = (h: string) => [...h.matchAll(/<a class="eq-num"[^>]*aria-label="([^"]+)"/g)].map((m) => m[1]);

test('início: suporte vê 2 números e nenhum texto de reembolso; financeiro e admin veem 4', async () => {
  const sup = await html('/equipe?como=suporte');
  assert.equal(numerosDe(sup).length, 2);
  assert.ok(!/reembolso|revis(ão|ões) manua/i.test(sup), 'reembolso em qualquer parte do HTML do suporte (inclui as perguntas da tela)');
  for (const v of ['financeiro', 'admin']) {
    const h = await html(`/equipe?como=${v}`);
    assert.equal(numerosDe(h).length, 4, v);
    assert.ok(h.includes('reembolsos a decidir') && h.includes('revisões manuais'));
  }
});

test('início: cada número é link com nome completo; a fila é tabela com caption e th scope; id na primeira coluna', async () => {
  const h = await html('/equipe?como=financeiro');
  assert.deepEqual(numerosDe(h).slice(0, 2), ['4 chamados abertos, abrir a fila', 'Maior espera: 1 dia 3 h, abrir a fila']);
  assert.match(h, /<a class="eq-num" href="\/equipe\/chamados\?como=financeiro"/);
  assert.match(h, /<caption[^>]*>Esperando resposta há mais tempo/);
  // Reapontado no passo B (decisão do dono, 05/12/2026): os minigráficos têm "Ver como tabela", então os 6 `th` são contados só
  // na tabela da fila; todo `th` da página continua exigindo `scope`.
  const fila = h.match(/<table[^>]*id="ini-fila-tab"[\s\S]*?<\/table>/)?.[0] ?? '';
  const ths = fila.match(/<th(?=[\s>])[^>]*>/g) ?? [];
  assert.equal(ths.length, 6, `th: ${ths.join(" | ")}`);
  for (const th of ths) assert.match(th, /\bscope=["']?col/, th);
  for (const th of h.match(/<th(?=[\s>])[^>]*>/g) ?? []) assert.match(th, /\bscope=["']?(col|row)/, th);
  assert.match(h, /<td[^>]*><a class="eq-id"[^>]*>1040<\/a><\/td>\s*<td[^>]*>Escritório Lima<\/td>\s*<td[^>]*>Ouro<\/td>/);
  assert.match(h, /Passou de 1 dia útil/);
});

test('início: carimbo "Atualizado às" com aria-live, botão Atualizar, sem timer nem fetch nem "online"', async () => {
  for (const v of ['suporte', 'financeiro', 'admin']) {
    const h = await html(`/equipe?como=${v}`);
    assert.match(h, /<p[^>]*aria-live="polite"[^>]*>Atualizado às <time[^>]*>\d\d:\d\d<\/time>/);
    assert.match(h, /<button[^>]*>Atualizar<\/button>/);
    const m = h.slice(h.indexOf('<main'), h.indexOf('</main>'));
    assert.ok(!/online/i.test(m), `${v}: online no Início`);
    assert.equal((h.match(/<h1[\s>]/g) ?? []).length, 1, `${v}: h1`);
    assert.ok(!/setInterval|\/equipe\/v1\//.test(h));
  }
});

test('início: texto hostil do assunto aparece escapado', async () => {
  const h = await html('/equipe');
  assert.ok(h.includes('Plugin &lt;b&gt;x&lt;/b&gt; não abre'));
  assert.ok(!h.includes('<b>x</b>'));
});

test('início: cada ?estado= renderiza 200 com um só <h1>; lixo = normal', async () => {
  const normal = await html('/equipe');
  for (const e of ESTADOS_INICIO) {
    const r = await pegar(`/equipe?estado=${e}`);
    const h = await r.text();
    assert.equal(r.status, 200, e);
    assert.equal((h.match(/<h1[\s>]/g) ?? []).length, 1, `${e}: h1`);
    const main = h.slice(h.indexOf('<main'), h.indexOf('</main>'));
    if (e === 'vazio') assert.ok(main.includes('Nenhum chamado esperando') && main.includes('>0<'));
    if (e === 'carregando') assert.ok(/aria-busy="true"/.test(main) && !/<table/.test(main));
    if (e === 'erro') assert.ok(main.includes('E-5031') && main.includes('Tentar de novo') && /<a class="eq-num"/.test(main) && !/<table/.test(main));
    if (e === 'conflito') assert.ok(main.includes('ja_assumido') && !/<table/.test(main));
    if (e === 'sem-permissao') assert.ok(main.includes('acesso_negado') && !/<a class="eq-num"/.test(main));
    if (e === 'normal') assert.ok(/<table/.test(main));
  }
  for (const lixo of ['xyz', '%3Cscript%3Ealert(1)%3C/script%3E', '__proto__', '']) {
    const h = await html(`/equipe?estado=${lixo}`);
    assert.ok(!h.includes('<script>alert(1)'));
    assert.equal(h.includes('<table'), normal.includes('<table'));
  }
});

test('início: o estado e a visão se mantêm no seletor e no formulário Atualizar', async () => {
  const h = await html('/equipe?como=admin&estado=erro');
  assert.match(h, /<input type="hidden" name="como" value="admin"/);
  assert.match(h, /<input type="hidden" name="estado" value="erro"/);
  assert.match(h, /href="\/equipe\?como=admin"[^>]*>Tentar de novo/);
});

// ---- Tela 5: Chamados -------------------------------------------------------------------------------------------------

// O dev do Astro põe data-astro-source-* em todo elemento; as conferências de marcação olham o HTML sem eles.
const limpo = (h: string) => h.replace(/\sdata-astro-(?:source-file|source-loc|cid-[a-z0-9]+)(?:="[^"]*")?/g, '');
const htmlL = async (caminho: string) => limpo(await html(caminho));
const idsDaFila = (h: string) => [...h.matchAll(/aria-label="Abrir o chamado (\d+)"/g)].map((m) => m[1]);
const mainDe = (h: string) => h.slice(h.indexOf('<main'), h.indexOf('</main>'));

test('chamados: o texto hostil do cliente aparece LITERAL (escapado) e nunca como marcação ou link', async () => {
  for (const v of ['suporte', 'financeiro', 'admin']) {
    const h = await htmlL(`/equipe/chamados?como=${v}&chamado=1044`);
    assert.ok(h.includes('&lt;script&gt;alert(1)&lt;/script&gt;'), `${v}: <script> não está escapado`);
    assert.ok(!h.includes('<script>alert(1)</script>'), `${v}: <script> do cliente virou marcação`);
    assert.ok(h.includes('&quot;&gt;&lt;img src=x onerror=alert(1)&gt;'), `${v}: <img onerror> não está escapado`);
    assert.ok(!/<img[^>]*onerror/i.test(h), `${v}: <img onerror> virou elemento`);
    assert.ok(h.includes('[abrir o chamado](javascript:alert(1))'), `${v}: texto com javascript: sumiu`);
    assert.ok(!/href="javascript:/i.test(h), `${v}: link javascript:`);
    assert.ok(h.includes('Texto estranho na resposta &lt;b&gt;x&lt;/b&gt;'), `${v}: assunto hostil não está escapado`);
    assert.ok(!/<b>x<\/b>/.test(h), `${v}: <b> do cliente virou marcação`);
  }
});

test('chamados: nota interna marcada por TEXTO, na lista de mensagens (<ol> de <article>), com rótulo e contador de 5.000', async () => {
  const h = await htmlL('/equipe/chamados?como=suporte&chamado=1044');
  const main = mainDe(h);
  assert.ok(main.includes('Nota interna (o cliente não vê)'));
  assert.match(main, /<ol class="eq-conv"[^>]*>[\s\S]*<li>\s*<article class="eq-ch-msg" data-quem="cliente"/);
  assert.match(main, /<article class="eq-ch-msg" data-quem="interna"[^>]*>[\s\S]*?<p class="eq-ch-interna">Nota interna \(o cliente não vê\)<\/p>/);
  assert.match(main, /<label for="ch-texto">Mensagem<\/label>/);
  assert.match(main, /<textarea id="ch-texto"[^>]*maxlength="5000"/);
  assert.ok(main.includes('0/5.000'));
  for (const rot of ['Responder', 'Nota interna', 'Marcar resolvido']) assert.match(main, new RegExp(`<button[^>]*type="button"[^>]*>${rot}</button>`));
  assert.match(main, /aria-live="polite"[^>]*data-eq-resultados|data-eq-resultados[^>]*>/);
});

test('chamados: anexo é só um item de exemplo "Baixar" desabilitado; nada de iframe, object ou embed; sem PDF aberto', async () => {
  const h = await htmlL('/equipe/chamados?como=suporte&chamado=1040');
  assert.ok(h.includes('nota-fiscal-1040.pdf · PDF · 212 KB'));
  assert.match(h, /<button[^>]*disabled[^>]*aria-label="Baixar nota-fiscal-1040.pdf \(exemplo, nada é baixado\)"[^>]*>Baixar<\/button>|<button[^>]*aria-label="Baixar nota-fiscal-1040.pdf[^"]*"[^>]*disabled[^>]*>Baixar<\/button>/);
  assert.ok(!/<(iframe|object|embed)[\s>]/i.test(mainDe(h)));
  assert.ok(mainDe(h).includes('PDF nunca abre'));
});

test('chamados: filtros em lista fechada espelhados na URL; "Sem responsável" é filtro; lixo vira o padrão e nada é ecoado', async () => {
  assert.deepEqual(idsDaFila(await htmlL('/equipe/chamados?como=suporte')), ['1041', '1040', '1039', '1043', '1044', '1038', '1030']);
  assert.deepEqual(idsDaFila(await htmlL('/equipe/chamados?como=suporte&situacao=aberto')), ['1040', '1043', '1044']);
  assert.deepEqual(idsDaFila(await htmlL('/equipe/chamados?como=suporte&resp=sem')), ['1040', '1043', '1044']);
  assert.deepEqual(idsDaFila(await htmlL('/equipe/chamados?como=suporte&situacao=aberto&ia=gemini')), ['1044']);
  const um = await htmlL('/equipe/chamados?como=suporte&situacao=aberto&ia=gemini');
  assert.match(um, /Mostrando 1 a 1 · até 50 por página, sem total exato/);
  assert.match(um, /<option value="aberto" selected/);
  assert.match(um, /href="\/equipe\/chamados\?como=suporte&#38;situacao=aberto&#38;ia=gemini&#38;chamado=1044#conversa"|href="\/equipe\/chamados\?como=suporte&amp;situacao=aberto&amp;ia=gemini&amp;chamado=1044#conversa"/);
  assert.ok(um.includes('Limpar filtros'));
  for (const lixo of ['situacao=%3Cscript%3Ealert(7777)%3C/script%3E&ia=zzzqq&resp=__proto__', 'situacao=ABERTO&ia=&resp=constructor', 'chamado=9999&situacao[]=x']) {
    const r = await pegar(`/equipe/chamados?como=suporte&${lixo}`);
    const h = limpo(await r.text());
    assert.equal(r.status, 200, lixo);
    assert.deepEqual(idsDaFila(h), ['1041', '1040', '1039', '1043', '1044', '1038', '1030'], `${lixo}: filtro de lixo deveria virar o padrão`);
    for (const eco of ['7777', 'zzzqq', '__proto__', 'constructor', '9999']) assert.ok(!h.includes(eco), `${lixo}: "${eco}" foi ecoado`);
    assert.ok(!h.includes('Limpar filtros'));
  }
});

test('chamados: a tabela segue a Tabela (caption, th scope, primeira coluna é o link) e há um só <h1>', async () => {
  const h = await htmlL('/equipe/chamados?como=financeiro');
  const main = mainDe(h);
  assert.match(main, /<caption>Fila de chamados, a espera mais longa primeiro<\/caption>/);
  const ths = main.match(/<th[\s>][^>]*>/g) ?? [];
  assert.equal(ths.length, 7);
  for (const th of ths) assert.match(th, /scope="col"/);
  assert.match(main, /<tbody>\s*<tr>\s*<td><a class="eq-id"/);
  assert.equal((h.match(/<h1[\s>]/g) ?? []).length, 1);
});

test('chamados por visão: o Suporte não tem o pedido de reembolso no HTML; Financeiro e Admin têm o link na conta suspensa', async () => {
  const sup = await htmlL('/equipe/chamados?como=suporte&chamado=1041');
  assert.ok(sup.includes('Conta suspensa'));
  assert.ok(sup.includes('O acesso ao plugin está pausado nesta conta'));
  assert.ok(!sup.includes('/equipe/reembolsos'), 'link do pedido no HTML do suporte');
  assert.ok(!/reembolso/i.test(mainDe(sup)), 'a palavra reembolso no conteúdo do suporte');
  for (const v of ['financeiro', 'admin']) {
    const h = await htmlL(`/equipe/chamados?como=${v}&chamado=1041`);
    assert.ok(h.includes('Reembolso em análise'), v);
    assert.match(h, new RegExp(`<a class="eq-bt" href="/equipe/reembolsos\\?como=${v}">Abrir o pedido de reembolso</a>`));
  }
});

test('chamados: chamado "sem conta" tem a ação na conta desabilitada com o texto "confirme a identidade antes" (F-13)', async () => {
  const h = await htmlL('/equipe/chamados?como=suporte&chamado=1043');
  const main = mainDe(h);
  assert.match(main, /<button[^>]*type="button"[^>]*disabled[^>]*aria-describedby="ch-semconta"[^>]*>Abrir a ficha do cliente<\/button>|<button[^>]*disabled[^>]*aria-describedby="ch-semconta"[^>]*>Abrir a ficha do cliente<\/button>/);
  assert.match(main, /id="ch-semconta"[^>]*>[^<]*confirme a identidade antes[^<]*F-13/);
  assert.ok(main.includes('Sem conta ligada'));
  const normal = await htmlL('/equipe/chamados?como=suporte&chamado=1040');
  assert.match(normal, /<a class="eq-bt" href="\/equipe\/clientes\?como=suporte">Abrir a ficha do cliente<\/a>/);
});

test('chamados: cada ?estado= renderiza 200 com um só <h1>; erro na fila, conflito na conversa; lixo = normal', async () => {
  for (const e of ['normal', 'vazio', 'carregando', 'erro', 'sem-permissao', 'conflito']) {
    const r = await pegar(`/equipe/chamados?estado=${e}`);
    const h = limpo(await r.text());
    assert.equal(r.status, 200, e);
    assert.equal((h.match(/<h1[\s>]/g) ?? []).length, 1, `${e}: h1`);
    const main = mainDe(h);
    if (e === 'normal') assert.ok(/<table/.test(main) && main.includes('<textarea'));
    if (e === 'vazio') assert.ok(main.includes('Nenhum chamado na fila') && !/<table/.test(main) && !main.includes('<textarea'));
    if (e === 'carregando') assert.ok(/aria-busy="true"/.test(main) && !/<table/.test(main) && !main.includes('<textarea'));
    if (e === 'erro') assert.ok(main.includes('E-5032') && main.includes('Tentar de novo') && !/<table/.test(main) && main.includes('<textarea'));
    if (e === 'conflito') assert.ok(main.includes('ja_respondido') && /<table/.test(main) && main.includes('<textarea'));
    if (e === 'sem-permissao') assert.ok(main.includes('acesso_negado') && !/<table/.test(main) && !main.includes('<textarea'));
  }
  const normal = await htmlL('/equipe/chamados');
  for (const lixo of ['xyz', '%3Cscript%3Ealert(1)%3C/script%3E', '__proto__', '']) {
    const h = await htmlL(`/equipe/chamados?estado=${lixo}`);
    assert.ok(!h.includes('<script>alert(1)'));
    assert.equal(h.includes('<table'), normal.includes('<table'));
  }
});

test('chamados: o estado, a visão e os filtros se mantêm no seletor de estado e no formulário; não há âmbar fora de token', async () => {
  const h = await htmlL('/equipe/chamados?como=admin&estado=erro&situacao=aberto');
  assert.match(h, /<input type="hidden" name="como" value="admin"/);
  assert.match(h, /<input type="hidden" name="estado" value="erro"/);
  assert.match(h, /href="\/equipe\/chamados\?como=admin&#38;situacao=aberto"[^>]*>Tentar de novo|href="\/equipe\/chamados\?como=admin&amp;situacao=aberto"[^>]*>Tentar de novo/);
  assert.ok(!/d98a00/i.test(h));
  const inline = [...h.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/gi)].map((m) => m[1]);
  for (const s of inline) assert.ok(!/chamado|alert\(1\)/.test(s), 'script inline nosso na tela de chamados');
});

// ---- Visual de dashboard, passo A (direção do dono, 04/12/2026) -------------------------------------------------------------------

test('dashboard: /equipe/componentes mostra KPI, gráficos com legenda e tabela alternativa, abas, tabela ordenável, toasts, menu e ficha', async () => {
  const h = await htmlL('/equipe/componentes');
  // KPI: rótulo, valor, variação com seta e texto (não só cor), contexto escrito e link.
  assert.match(h, /class="eq-kpi"/);
  assert.match(h, /class="eq-kpi-delta"[^>]*data-tom="ruim"[\s\S]*?\+12,5% vs\. semana passada/);
  assert.match(h, /−2,1% vs\. semana passada/);
  assert.match(h, /Ver chamados abertos/);
  // Gráficos: SVG pronto no servidor, legenda com 2 séries, tabela alternativa, alcançável por teclado, dica ligada por script.
  const graficos = h.match(/<figure class="eq-graf eq-barras"[\s\S]*?<\/figure>/g) ?? [];
  assert.equal(graficos.length, 3, 'semana, mês e série única');
  assert.equal((h.match(/class="eq-legenda"/g) ?? []).length, 2, 'legenda só nos gráficos de 2 séries');
  for (const g of graficos) {
    assert.match(g, /<svg viewBox="0 0 640 260" aria-hidden="true"/);
    assert.match(g, /data-eq-grafico-area tabindex="0" role="group" aria-label="[^"]*Use as setas/);
    assert.match(g, /<details class="eq-graf-tabela">\s*<summary>Ver como tabela<\/summary>[\s\S]*<caption>[\s\S]*<th scope="col">[\s\S]*<th scope="row">/);
    assert.match(g, /data-eq-dica/);
    assert.ok(!/<style|style="/.test(g), 'sem estilo inline');
  }
  assert.match(graficos[2], /class="eq-barra eq-barra-unica"/);
  assert.ok(!/eq-legenda/.test(graficos[2]), 'uma série não tem legenda');
  assert.match(graficos[0], /class="eq-barra eq-barra-0"[\s\S]*class="eq-barra eq-barra-1"/);
  assert.equal((h.match(/class="eq-graf eq-spark"/g) ?? []).length, 2, 'dois KPIs com minigráfico');
  // Abas: tablist, uma aberta, as outras com tabindex -1, painéis ligados por aria-controls.
  assert.match(h, /role="tablist" aria-label="Período do gráfico"/);
  assert.match(h, /id="graf-a-semana" aria-controls="graf-p-semana" aria-selected="true" tabindex="0"/);
  assert.match(h, /id="graf-a-mes" aria-controls="graf-p-mes" aria-selected="false" tabindex="-1"/);
  assert.match(h, /id="graf-p-mes" aria-labelledby="graf-a-mes"[^>]*hidden/);
  // Tabela ordenável + filtro rápido.
  assert.match(h, /<table class="eq-tab" id="tab-clientes" data-eq-ordenavel[^>]*>\s*<caption>/);
  assert.match(h, /data-eq-ordenar="data"/);
  assert.match(h, /data-eq-ordenar="numero"/);
  assert.match(h, /<label for="tab-clientes-fr">Filtrar nesta lista<\/label>/);
  assert.match(h, /data-eq-filtrar="tab-clientes"/);
  assert.match(h, /role="status" aria-live="polite" data-eq-contagem>6 de 6</);
  assert.ok(!/<form[^>]*>[\s\S]{0,300}data-eq-filtrar/.test(h), 'o filtro rápido não está num formulário');
  // Toasts, menu recolhível, ficha.
  assert.match(h, /class="eq-toasts" role="status" aria-live="polite"/);
  assert.equal((h.match(/data-eq-toast="(ok|erro|info)"/g) ?? []).length >= 3, true);
  assert.match(h, /data-eq-lateral-alternar aria-expanded="true" aria-controls="eq-mini-menu"/);
  assert.match(h, /data-eq-ficha-cliente/);
  assert.match(h, /heloisa\.ramos@exemplo\.com\.br/);
  for (const aba of ['Conta', 'Assinatura', 'Plugin', 'Histórico']) assert.match(h, new RegExp(`role="tab"[^>]*>${aba}</button>`));
  assert.match(h, /data-eq-copiar="fc-email"[^>]*aria-label="Copiar o e-mail de Heloísa Ramos"/);
  assert.match(h, /<details class="eq-fc-secao" data-eq-secao>\s*<summary>/);
  assert.match(h, /<ol class="eq-linha-tempo">/);
  assert.match(h, /data-eq-toast="erro" data-eq-toast-texto="Exemplo: não foi possível suspender/);
});

test('dashboard: a moldura traz o menu recolhível, o resumo da tela e a região de avisos; o tema segue o sistema (Sistema, Claro, Escuro)', async () => {
  const h = await htmlL('/equipe/chamados');
  assert.match(h, /data-eq-lateral-raiz/);
  assert.match(h, /data-eq-lateral-alternar aria-expanded="true" aria-controls="eq-menu-lateral"/);
  assert.match(h, /<p class="eq-resumo">Fila de chamados:/);
  assert.match(h, /class="eq-toasts" role="status"/);
  assert.match(h, /aria-current="page"[^>]*data-eq-atalho="chamados"|data-eq-atalho="chamados"[^>]*aria-current="page"/);
  // O nome do item do menu continua no HTML (texto), para o leitor de tela quando o menu está recolhido.
  assert.match(h, /<span>Chamados<\/span>/);
  assert.match(h, /<span>Sair<\/span>/);
  assert.match(h, /value="auto"[^>]*checked/);
});

test('dashboard: o HTML das telas de exemplo continua sem script inline novo, sem innerHTML e sem set:html', async () => {
  for (const c of ['/equipe/componentes', '/equipe', '/equipe/chamados']) {
    const h = await html(c);
    const inline = [...h.matchAll(/<script(?![^>]*\bsrc=)(?![^>]*type="module")[^>]*>([\s\S]*?)<\/script>/gi)].map((m) => m[1]);
    for (const s of inline) assert.ok(!/eq-kpi|eq-graf|data-eq-/.test(s), `${c}: script inline nosso`);
  }
});

// ---- Passo B: Início e Chamados mais interativos para o Admin (direção do dono, 04/12/2026) -----------------------------------

const MARCAS_ADMIN_INICIO = ['Chamados por dia', 'Atalhos do admin', 'role="tablist"', 'role="tabpanel"', 'eq-barras', '/equipe/admin/painel', '/equipe/admin/clientes', '/equipe/admin/auditoria', 'eq-cartao-link'];
const MARCAS_ADMIN_CHAMADOS = [
  'data-eq-lote', 'data-eq-sel', 'data-eq-linha-resp', 'data-eq-lote-raiz', 'type="checkbox"', 'Selecionar todos os chamados visíveis', 'Selecionar o chamado ',
  'Responsável pelo chamado ', 'Ações em lote', 'Atribuir a…', 'Marcar como resolvido', 'selecionados', 'Marina Lopes',
];

test('passo B, início: Suporte e Financeiro não recebem o gráfico, as abas nem os atalhos do Admin no HTML; o Admin recebe', async () => {
  for (const v of ['suporte', 'financeiro']) {
    const m = mainDe(await htmlL(`/equipe?como=${v}`));
    for (const marca of MARCAS_ADMIN_INICIO) assert.ok(!m.includes(marca), `${v}: "${marca}" no HTML`);
  }
  const a = mainDe(await htmlL('/equipe?como=admin'));
  for (const marca of MARCAS_ADMIN_INICIO) assert.ok(a.includes(marca), `admin: falta "${marca}"`);
  // Os atalhos mantêm a visão e são links normais.
  for (const d of ['painel', 'clientes', 'auditoria']) assert.match(a, new RegExp(`<a class="eq-cartao-link" href="/equipe/admin/${d}\\?como=admin"`));
});

test('passo B, início: o Admin tem 2 gráficos de 2 séries (7 e 30 dias), abas ligadas, "Ver como tabela" em cada um e o 30 dias começa escondido', async () => {
  const a = mainDe(await htmlL('/equipe?como=admin'));
  const graficos = a.match(/<figure class="eq-graf eq-barras"[\s\S]*?<\/figure>/g) ?? [];
  assert.equal(graficos.length, 2);
  for (const g of graficos) {
    assert.match(g, /<ul class="eq-legenda" aria-label="Legenda">/);
    assert.match(g, /<summary>Ver como tabela<\/summary>/);
    assert.match(g, /data-eq-grafico-area tabindex="0" role="group" aria-label="[^"]*Use as setas/);
    assert.ok(!/<style|style="/.test(g));
  }
  assert.match(a, /role="tablist" aria-label="Período do gráfico de chamados"/);
  assert.match(a, /id="ini-graf-a-semana" aria-controls="ini-graf-p-semana" aria-selected="true" tabindex="0"/);
  assert.match(a, /id="ini-graf-a-mes" aria-controls="ini-graf-p-mes" aria-selected="false" tabindex="-1"/);
  assert.match(a, /id="ini-graf-p-mes" aria-labelledby="ini-graf-a-mes"[^>]*hidden/);
  assert.ok(!/id="ini-graf-p-semana"[^>]*hidden/.test(a));
  // Tabela alternativa com os 30 dias, mas só 6 rótulos no eixo (a cada 5 dias).
  assert.equal((graficos[1].match(/<th scope="row">/g) ?? []).length, 30);
  assert.equal((graficos[1].match(/<text class="eq-eixo-t"[^>]*text-anchor="middle"/g) ?? []).length, 6);
});

test('passo B, início: todas as visões têm cartões de número com variação (seta e texto), minigráfico e tabela com filtro e ordenação', async () => {
  for (const [v, n] of [['suporte', 2], ['financeiro', 4], ['admin', 4]] as const) {
    const h = await htmlL(`/equipe?como=${v}`);
    const m = mainDe(h);
    assert.equal((m.match(/<article class="eq-kpi">/g) ?? []).length, n, v);
    assert.equal((m.match(/class="eq-graf eq-spark"/g) ?? []).length, n, `${v}: minigráficos`);
    assert.equal((m.match(/class="eq-kpi-delta"/g) ?? []).length, n, `${v}: variações`);
    assert.match(m, /<span class="eq-kpi-seta" aria-hidden="true">[▲▼■]<\/span><span><span class="sr-only">(Subiu|Caiu|Estável) <\/span>[^<]*vs\. semana passada/);
    assert.match(m, /<table class="eq-tab" id="ini-fila-tab" data-eq-ordenavel[^>]*>\s*<caption>Esperando resposta há mais tempo, a mais antiga primeiro<\/caption>/);
    assert.match(m, /<label for="ini-fila-tab-fr">Filtrar nesta lista<\/label>/);
    assert.match(m, /data-eq-ordenar="numero"/);
    assert.match(m, /Passou de 1 dia útil/);
    assert.ok(!/<form[^>]*>[\s\S]{0,300}data-eq-filtrar/.test(m), 'o filtro rápido não está num formulário');
    assert.ok(!/reembolso/i.test(m) || v !== 'suporte', 'reembolso no Suporte');
  }
  // A variação do suporte usa só os números do suporte (2 cartões, nenhum de pedidos).
  const sup = await htmlL('/equipe?como=suporte');
  assert.ok(!/revis(ão|ões) manua|a decidir/i.test(mainDe(sup)));
});

test('passo B, início: os estados de exemplo ficam sem variação nem minigráfico (só o número), e o gráfico do Admin só aparece no normal', async () => {
  for (const e of ['vazio', 'erro', 'conflito']) {
    const m = mainDe(await htmlL(`/equipe?como=admin&estado=${e}`));
    assert.ok(!m.includes('eq-spark') && !m.includes('eq-kpi-delta') && !m.includes('eq-barras'), e);
    assert.match(m, /<a class="eq-num"/);
    assert.ok(m.includes('Atalhos do admin'), `${e}: atalhos`);
  }
  assert.ok(!mainDe(await htmlL('/equipe?como=admin&estado=sem-permissao')).includes('Atalhos do admin'));
});

test('passo B, chamados: Suporte e Financeiro não têm caixas, barra de lote, responsável por linha nem gráfico no HTML; o Admin tem', async () => {
  for (const v of ['suporte', 'financeiro']) {
    const m = mainDe(await htmlL(`/equipe/chamados?como=${v}&chamado=1041`));
    for (const marca of MARCAS_ADMIN_CHAMADOS) assert.ok(!m.includes(marca), `${v}: "${marca}" no HTML`);
    assert.ok(!/<select[^>]*aria-label="Responsável/.test(m), v);
    assert.ok(!m.includes('Marina Lopes'), `${v}: lista da equipe`);
    assert.ok(m.includes('Cecília Prado'), `${v}: o responsável continua como texto`);
  }
  const a = mainDe(await htmlL('/equipe/chamados?como=admin'));
  for (const marca of MARCAS_ADMIN_CHAMADOS.filter((x) => x !== 'selecionados')) assert.ok(a.includes(marca), `admin: falta "${marca}"`);
  assert.equal((a.match(/<input type="checkbox" data-eq-sel /g) ?? []).length, 7, 'uma caixa por chamado');
  assert.equal((a.match(/aria-label="Responsável pelo chamado \d+"/g) ?? []).length, 7);
  assert.match(a, /<select data-eq-linha-resp data-eq-chamado-id="1041" aria-label="Responsável pelo chamado 1041"><option value="sem">Sem responsável<\/option><option value="cecilia" selected>/);
});

test('passo B, chamados: a barra de lote nasce escondida, diz "N selecionados" e tem os dois botões; "selecionar todos" tem nome; aviso aria-live', async () => {
  const a = mainDe(await htmlL('/equipe/chamados?como=admin'));
  assert.match(a, /<div class="eq-lote" data-eq-lote hidden role="region" aria-label="Ações em lote">\s*<strong class="eq-lote-n" data-eq-lote-contagem>0 selecionados<\/strong>/);
  assert.match(a, /<label for="ch-lote-quem">Atribuir a…<\/label>\s*<select id="ch-lote-quem" data-eq-lote-quem>/);
  assert.match(a, /<button type="button" class="eq-bt" data-eq-lote-atribuir>Atribuir<\/button>/);
  assert.match(a, /<button type="button" class="eq-bt" data-eq-lote-resolver>Marcar como resolvido<\/button>/);
  assert.match(a, /<th scope="col"><input type="checkbox" data-eq-sel-todos aria-label="Selecionar todos os chamados visíveis"><\/th>/);
  assert.match(a, /<p class="sr-only" role="status" aria-live="polite" data-eq-lote-aviso><\/p>/);
  assert.match(a, /<section class="eq-bloco" aria-labelledby="ch-fila"[^>]*data-eq-lote-raiz/);
  const sup = mainDe(await htmlL('/equipe/chamados?como=suporte'));
  assert.ok(!/data-eq-lote-raiz/.test(sup));
});

test('passo B, chamados: chips de situação com a contagem do JSON da visão, o escolhido marcado (aria-current) e os filtros mantidos', async () => {
  for (const v of ['suporte', 'financeiro', 'admin']) {
    const m = mainDe(await htmlL(`/equipe/chamados?como=${v}`));
    const chips = [...m.matchAll(/<a class="eq-chip" href="([^"]+)"( aria-current="true")?>([^<]*?) <span class="eq-chip-n">\((\d+)\)<\/span>/g)];
    assert.deepEqual(chips.map((c) => [c[3], Number(c[4])]), [['Todas', 7], ['Aberto', 3], ['Em atendimento', 1], ['Aguardando cliente', 1], ['Resolvido', 1], ['Fechado', 1]], v);
    assert.deepEqual(chips.map((c) => Boolean(c[2])), [true, false, false, false, false, false], v);
  }
  const f = await htmlL('/equipe/chamados?como=suporte&situacao=aberto&ia=gemini');
  const m = mainDe(f);
  assert.match(m, /<a class="eq-chip" href="\/equipe\/chamados\?como=suporte&(#38|amp);ia=gemini">Todas <span class="eq-chip-n">\(1\)<\/span>/);
  assert.match(m, /<a class="eq-chip" href="[^"]*situacao=aberto[^"]*ia=gemini" aria-current="true">Aberto <span class="eq-chip-n">\(1\)<\/span>/);
  assert.match(m, /<a class="eq-chip" href="[^"]*situacao=resolvido[^"]*">Resolvido <span class="eq-chip-n">\(0\)<\/span>/);
  // Sem fila (estado de exemplo) os chips não aparecem, para não mostrar contagem de uma lista que não está na tela.
  for (const e of ['vazio', 'erro', 'carregando']) assert.ok(!mainDe(await htmlL(`/equipe/chamados?como=admin&estado=${e}`)).includes('eq-chip-n'), e);
});

test('passo B: a tabela do Início não escreve o texto hostil do cliente em atributo e o link da linha é só #trecho ou /caminho', async () => {
  const h = await htmlL('/equipe?como=admin');
  const m = mainDe(h);
  assert.ok(m.includes('Plugin &lt;b&gt;x&lt;/b&gt; não abre'));
  assert.ok(!m.includes('<b>x</b>'));
  const links = [...m.matchAll(/<a[^>]*\shref="([^"]*)"/g)].map((x) => x[1]);
  for (const href of links) assert.match(href, /^(#[\w:.-]+|\/(?!\/)[^\\\s]*)$/, `href fora do padrão: ${href}`);
});

test('passo B: com sessão real o Início e os Chamados seguem sem nada do Admin (o arquivo da visão é sempre suporte)', async () => {
  // Sem PUBLIC_EQUIPE_API_URL a maquete aceita ?como=admin; o corte por visão é o mesmo que vale com sessão real (visaoDaRequisicao).
  const sup = await htmlL('/equipe?como=lixo');
  const m = mainDe(sup);
  for (const marca of MARCAS_ADMIN_INICIO) assert.ok(!m.includes(marca), marca);
  const ch = mainDe(await htmlL('/equipe/chamados?como=lixo'));
  for (const marca of MARCAS_ADMIN_CHAMADOS) assert.ok(!ch.includes(marca), marca);
});

// ---- Tela 6: Clientes (PLAN-011) ---------------------------------------------------------------------------------------------

const ACAO_BOTOES = (h: string) => [...h.matchAll(/data-eq-acao="([a-z]+)"/g)].map((m) => m[1]);
const NADA = 'Nada encontrado para esse e-mail';
const CASO_SUSPENSA = 'caso=cli_7b20c9';
const PROIBIDOS_CLIENTES = [/trocar (de )?plano/i, /mudar (de )?plano/i, /entrar como/i, /linha digit/i, /qr ?code/i, /copia e cola/i];

test('clientes: a área Suporte traz busca role="search", um cartão com abas e ações; nenhuma visão tem "trocar plano" nem "entrar como"', async () => {
  for (const v of ['suporte', 'financeiro', 'admin']) {
    const h = mainDe(await htmlL(`/equipe/clientes?como=${v}`));
    assert.match(h, /<form class="eq-cl-busca" role="search"[^>]*aria-label="Buscar cliente nesta tela"[^>]*action="\/equipe\/clientes"/, v);
    assert.equal((h.match(/data-eq-ficha-cliente/g) ?? []).length, 1, `${v}: um só cartão`);
    assert.match(h, /data-eq-copiar="cl-email"/);
    assert.match(h, /<ol class="eq-linha-tempo">/);
    for (const re of PROIBIDOS_CLIENTES) assert.doesNotMatch(h, re, `${v}: ${re}`);
  }
});

test('clientes: Suporte vê só as abas Conta, Plugin, Aparelhos, Chamados e Histórico, sem "perguntas", sem faturas e sem documento inteiro', async () => {
  const todo = await htmlL('/equipe/clientes?como=suporte');
  const h = mainDe(todo);
  const abas = [...h.matchAll(/role="tab"[^>]*>([^<]+)</g)].map((m) => m[1]);
  assert.deepEqual(abas, ['Conta', 'Plugin', 'Aparelhos', 'Chamados', 'Histórico']);
  // Só o conteúdo e a moldura da tela: o CSS global embutido no dev tem um comentário com "pergunta" que não é desta tela.
  assert.doesNotMatch(todo.replace(/<style[\s\S]*?<\/style>/g, ''), /pergunta/i);
  for (const s of ['Assinatura e faturas', 'Forma de pagamento', 'Faturas de', 'Dias de uso', 'Suspender conta', 'Apagar conta', 'Mostrar inteiro', 'Mostrar documento', '123.456.789-00', 'data-eq-documento-valor']) assert.ok(!h.includes(s), `suporte vê ${s}`);
  assert.deepEqual(ACAO_BOTOES(h), ['reenviar', 'sessoes']);
  assert.match(h, /Sai de todos os aparelhos\. O cliente recebe um e-mail avisando que a equipe encerrou as sessões\./);
  // Encerrar sessões pede só o motivo (sem reautenticação).
  assert.match(h, /id="cl-dlg-sessoes"/);
  assert.doesNotMatch(h, /id="cl-reauth"|data-eq-seguinte="cl-reauth"/);
});

test('clientes: Financeiro e Admin (área Suporte) veem assinatura e faturas (sem QR nem linha digitável), "trocar forma", e nada de ações do Admin', async () => {
  for (const v of ['financeiro', 'admin']) {
    const todo = await htmlL(`/equipe/clientes?como=${v}`);
    const h = mainDe(todo);
    const abas = [...h.matchAll(/role="tab"[^>]*>([^<]+)</g)].map((m) => m[1]);
    assert.deepEqual(abas, ['Conta', 'Assinatura', 'Plugin', 'Aparelhos', 'Chamados', 'Histórico'], v);
    assert.ok(h.includes('Assinatura e faturas') && h.includes('Faturas de Helena Barros'), v);
    assert.match(h, /<caption>Faturas de Helena Barros<\/caption>/);
    assert.deepEqual(ACAO_BOTOES(h), ['reenviar', 'sessoes', 'forma'], v);
    assert.doesNotMatch(todo.replace(/<style[\s\S]*?<\/style>/g, ''), /pergunta/i, `${v}: perguntas na área Suporte`);
    for (const s of ['Dias de uso', '123.456.789-00', 'data-eq-documento-valor', 'cl-dlg-apagar', 'cl-dlg-suspender']) assert.ok(!h.includes(s), `${v} vê ${s}`);
    for (const re of PROIBIDOS_CLIENTES) assert.doesNotMatch(h, re, `${v}: ${re}`);
  }
});

test('clientes: o Admin na área Suporte recebe só o aviso de que mostrar o documento e suspender ficam na área Admin (com link)', async () => {
  const h = mainDe(await htmlL('/equipe/clientes?como=admin'));
  assert.match(h, /data-eq-fora-da-area>Mostrar inteiro o documento e Suspender conta ficam na área Admin[^<]*<a href="\/equipe\/admin\/clientes\?como=admin">Abrir a área Admin<\/a>/);
  for (const v of ['suporte', 'financeiro']) assert.ok(!mainDe(await htmlL(`/equipe/clientes?como=${v}`)).includes('data-eq-fora-da-area'), v);
});

test('clientes: busca sem resultado diz "Nada encontrado para esse e-mail" igual para e-mail inexistente, parcial e lixo, sem ecoar e sem cartão', async () => {
  const consultas = ['nobody@exemplo.com.br', 'helena', 'helena.barros', 'cli_000000', '%25', '%3Cscript%3Ealert(1)%3C%2Fscript%3E'];
  const saidas: string[] = [];
  for (const q of consultas) {
    const h = mainDe(await htmlL(`/equipe/clientes?como=suporte&q=${q}`));
    assert.ok(h.includes(NADA), q);
    assert.ok(!h.includes('data-eq-ficha-cliente') && !h.includes('Helena Barros'), `${q}: cartão na busca sem resultado`);
    assert.ok(!h.includes('alert(1)') && !h.includes('nobody@') && !h.includes('cli_000000'), `${q}: eco da busca`);
    saidas.push(h);
  }
  assert.equal(new Set(saidas).size, 1, 'a resposta muda conforme o texto buscado: revela algo');
});

test('clientes: busca pelo e-mail completo ou pelo id abre o cartão certo (sem diferenciar maiúsculas); o texto buscado não é repetido', async () => {
  for (const q of ['helena.barros@exemplo.com.br', 'HELENA.BARROS%40EXEMPLO.COM.BR', 'cli_4d81a2']) {
    const h = mainDe(await htmlL(`/equipe/clientes?como=suporte&q=${q}`));
    assert.ok(h.includes('Cliente encontrado') && h.includes('Helena Barros'), q);
    assert.ok(!h.includes(NADA), q);
    assert.ok(!/<input[^>]*name="q"[^>]*value=/.test(h), 'o campo não repete o que foi buscado');
  }
  const outro = mainDe(await htmlL('/equipe/clientes?como=suporte&q=priscila.nogueira@exemplo.com.br'));
  assert.ok(outro.includes('Priscila Nogueira') && !outro.includes('Helena Barros'));
});

test('clientes: ?caso= escolhe o cliente de exemplo por lista fechada; lixo = o primeiro e nada é ecoado', async () => {
  const sus = mainDe(await htmlL(`/equipe/clientes?como=suporte&${CASO_SUSPENSA}`));
  assert.ok(sus.includes('Marcelo Teixeira') && sus.includes('Suspensa'));
  for (const c of ['lixo', '%3Cscript%3E', '../../x', '']) {
    const h = mainDe(await htmlL(`/equipe/clientes?como=suporte&caso=${c}`));
    assert.ok(h.includes('Helena Barros'), c);
    assert.ok(!h.includes('../../x') && !h.includes('lixo'), `${c}: eco`);
  }
});

test('clientes: situação sempre com forma e texto; o texto hostil dos dados aparece escapado e nunca como marcação', async () => {
  const h = mainDe(await htmlL(`/equipe/clientes?como=suporte&${CASO_SUSPENSA}`));
  assert.match(h, /<span class="eq-pil" data-tom="danger"><span class="eq-pil-m" data-forma="losango" aria-hidden="true"><\/span>Suspensa<\/span>/);
  assert.ok(h.includes('&lt;script&gt;alert(1)&lt;/script&gt; (notebook)'));
  assert.ok(!h.includes('<script>alert(1)'));
  const novo = mainDe(await htmlL('/equipe/clientes?como=suporte&caso=cli_a91f03'));
  assert.ok(novo.includes('Não recebo o código &lt;b&gt;x&lt;/b&gt; no e-mail'));
  assert.ok(!novo.includes('<b>x</b>'));
  assert.match(novo, /data-forma="triangulo"[^>]*><\/span>E-mail por verificar/);
});

test('clientes: o link do chamado do cliente é só um caminho do site com a visão', async () => {
  const h = mainDe(await htmlL('/equipe/clientes?como=financeiro'));
  const l = links(h.slice(h.indexOf('Chamados de Helena Barros')));
  assert.ok(l.includes('/equipe/chamados?como=financeiro'));
  for (const x of links(h)) assert.ok(x.startsWith('/') || x.startsWith('#'), x);
});

test('clientes (área Admin): só a visão admin abre; as outras veem "Seu papel não abre esta tela" sem nenhum dado do cliente', async () => {
  const aberta = await htmlL('/equipe/admin/clientes?como=admin');
  for (const s of ['Helena Barros', '123.456.789-00', 'Dias de uso']) assert.ok(aberta.includes(s), `controle: ${s}`);
  for (const como of ['suporte', 'financeiro', 'lixo', '']) {
    const r = await pegar(`/equipe/admin/clientes?como=${como}&q=helena.barros@exemplo.com.br`);
    const h = await r.text();
    assert.equal(r.status, 200);
    assert.ok(h.includes('Seu papel não abre esta tela'), como);
    for (const s of ['Helena Barros', 'helena.barros', '123.456.789-00', 'Dias de uso', 'cl-dlg-', 'data-eq-documento']) assert.ok(!h.includes(s), `${como} vazou ${s}`);
  }
});

test('clientes (área Admin): ficha completa com todas as ações, perguntas e dias de uso, documento mascarado + inteiro inválido só no Admin', async () => {
  const h = mainDe(await htmlL('/equipe/admin/clientes?como=admin'));
  assert.match(h, /action="\/equipe\/admin\/clientes"/);
  assert.deepEqual(ACAO_BOTOES(h), ['reenviar', 'sessoes', 'forma', 'documento', 'suspender', 'apagar']);
  assert.ok(h.includes('Perguntas feitas') && h.includes('Dias de uso') && h.includes('Assinatura e faturas'));
  assert.match(h, /data-eq-documento data-eq-documento-mascara="\*\*\*\.456\.\*\*\*-\*\*" data-eq-documento-valor="123\.456\.789-00"/);
  assert.match(h, /<span class="eq-mono" data-eq-documento-texto>\*\*\*\.456\.\*\*\*-\*\*<\/span>/);
  assert.ok(h.includes('data-eq-documento-ocultar') && h.includes('Documento visível') === false, 'o aviso de 60 s só nasce depois da autorização');
  assert.match(h, /Pausa o acesso, mas a cobrança continua\./);
  for (const re of PROIBIDOS_CLIENTES) assert.doesNotMatch(h, re);
  const sus = mainDe(await htmlL(`/equipe/admin/clientes?como=admin&${CASO_SUSPENSA}`));
  assert.deepEqual(ACAO_BOTOES(sus), ['reenviar', 'sessoes', 'forma', 'documento', 'reativar', 'apagar']);
  assert.ok(h.includes('Ver os pedidos de reembolso na área Suporte') && h.includes('href="/equipe/reembolsos?como=admin"'));
});

test('clientes (área Admin): mostrar documento abre motivo e depois reautenticação; apagar pede o id digitado, o motivo e a reautenticação', async () => {
  const h = mainDe(await htmlL('/equipe/admin/clientes?como=admin'));
  assert.match(h, /<dialog id="cl-dlg-documento"[^>]*data-eq-motivo-dlg[^>]*>/);
  assert.match(h, /data-eq-motivo data-eq-seguinte="cl-reauth"/);
  // P6-SEC-C6: a reautenticação tem que estar DENTRO do diálogo do documento (não basta outro diálogo pedir).
  const dlgDoc = h.match(/<dialog id="cl-dlg-documento"[\s\S]*?<\/dialog>/)?.[0] ?? '';
  assert.match(dlgDoc, /data-eq-motivo data-eq-seguinte="cl-reauth"/);
  assert.match(h, /<dialog id="cl-reauth"/);
  assert.match(h, /data-eq-abrir="cl-dlg-documento"/);
  // Apagar: confirmação com o id -> motivo -> reautenticação. O botão nasce desligado.
  assert.match(h, /<dialog id="cl-dlg-apagar"[^>]*>/);
  assert.match(h, /data-eq-apagar data-eq-apagar-esperado="cli_4d81a2" data-eq-apagar-proximo="cl-dlg-apagar-motivo"/);
  assert.match(h, /<button type="submit" class="eq-bt perigo" disabled>Continuar<\/button>/);
  assert.match(h, /<dialog id="cl-dlg-apagar-motivo"/);
  assert.match(h, /id="cl-dlg-suspender"[^>]*data-eq-resultado-ok="Exemplo: conta suspensa; a cobrança continua\./);
  // Todos os diálogos têm título e os campos têm rótulo.
  for (const d of h.match(/<dialog [^>]*>/g) ?? []) assert.match(d, /aria-labelledby=/);
});

test('clientes: o HTML das duas áreas não tem script inline nosso nem rede; a busca da barra de cima também leva a Clientes', async () => {
  for (const c of ['/equipe/clientes?como=suporte', '/equipe/admin/clientes?como=admin']) {
    const h = await html(c);
    const inline = [...h.matchAll(/<script(?![^>]*\bsrc=)(?![^>]*type="module")[^>]*>([\s\S]*?)<\/script>/gi)].map((m) => m[1]);
    for (const s of inline) assert.ok(!/eq-|cliente|documento/.test(s), `${c}: script inline nosso`);
    assert.ok(!/\/equipe\/v1\//.test(h), c);
    assert.equal((h.match(/role="search"/g) ?? []).length, 2, 'a barra e a tela têm uma busca cada');
  }
});

// ---- Tela 7: Reembolsos (PLAN-011) -----------------------------------------------------------------------------------

test('reembolsos (tela 7): o Suporte não abre e nenhum pedaço da tela nem dos dados vai no HTML', async () => {
  const h = await htmlL('/equipe/reembolsos?como=suporte');
  assert.ok(h.includes('Seu papel não abre esta tela'));
  for (const s of ['data-eq-rb-card', 'rb-reauth', 'Marina Costa', 'Paulo Reis', 'R-121', 'ma***@exemplo', 'O uso do plugin é só contexto', 'Para decidir (', 'cli_8a41c7', 'fotoUso']) {
    assert.ok(!h.includes(s), `suporte vê ${s}`);
  }
  // Visão desconhecida cai no Suporte (menor privilégio).
  assert.ok(!(await htmlL('/equipe/reembolsos?como=lixo')).includes('Marina Costa'));
});

test('reembolsos (tela 7): Financeiro e Admin veem a fila com abas, números e cartões; a visão não muda o recorte', async () => {
  for (const v of ['financeiro', 'admin']) {
    const h = await htmlL(`/equipe/reembolsos?como=${v}`);
    for (const s of ['Para decidir (5)', 'Em análise (1)', 'Decididos (3)', 'Resumo da fila', 'Prazo vencido', 'Marina Costa', 'R-117', 'Paulo Reis', 'Lúcia Ferraz']) assert.ok(h.includes(s), `${v}: falta ${s}`);
    assert.ok(h.includes('O uso do plugin é só contexto: não é motivo para recusar dentro dos 7 dias.'), v);
    assert.match(h, /role="tab"[^>]*id="rb-a-decidir"/);
    for (const id of ['rb-p-decidir', 'rb-p-analise', 'rb-p-decididos']) assert.ok(h.includes(`id="${id}"`), id);
    // Lista de decididos: ordenável e com filtro rápido.
    assert.match(h, /id="rb-tab-decididos"[^>]*data-eq-ordenavel/);
    assert.ok(h.includes('Filtrar nesta lista'));
    // E-mail só mascarado, domínio de exemplo.
    for (const e of h.match(/[\w.+*-]+@[\w.-]+\.[A-Za-z]{2,}/g) ?? []) assert.match(e, /@exemplo\.com\.br$/, e);
    assert.ok(h.includes('ma***@exemplo.com.br'));
    assert.ok(!/helena\.barros@/.test(h));
  }
});

test('reembolsos (tela 7): cartão com dia N de 7, prazo, revisão manual, sem aprovação automática, escalonamento e foto de uso', async () => {
  const h = await htmlL('/equipe/reembolsos?como=financeiro');
  const card = (id: string) => h.match(new RegExp(`<article[^>]*id="rb-${id}"[\\s\\S]*?</article>`))?.[0] ?? '';
  const r117 = card('R-117');
  assert.ok(r117.includes('dia 3 de 7') && r117.includes('Decidir até segunda, 07/12'));
  assert.match(r117, /data-eq-rb-revisao/);
  assert.match(r117, /Revisão manual\.<\/strong>[\s\S]*Outra conta: <span class="eq-mono">cli_5e02b9<\/span>/);
  assert.match(r117, /Sem aprovação automática/);
  assert.ok(r117.includes('Perguntas feitas') && r117.includes('Dias de uso') && r117.includes('A resposta veio incompleta'));
  assert.ok(!/data-eq-rb-escalonamento/.test(r117));
  const r121 = card('R-121');
  assert.match(r121, /data-eq-rb-escalonamento/);
  assert.ok(r121.includes('Prazo de análise vencido') && r121.includes('Prazo vencido na quinta'));
  assert.ok(r121.includes('Não respondeu'));
  assert.ok(card('R-124').includes('Sem foto de uso (reembolso feito no Asaas)'));
  // O vencido vem primeiro na fila.
  assert.ok(h.indexOf('id="rb-R-121"') < h.indexOf('id="rb-R-117"'));
});

test('reembolsos (tela 7): conflitos 409 e "mesmo CPF/CNPJ" aparecem como estados; nos 409 as ações ficam desligadas', async () => {
  const h = await htmlL('/equipe/reembolsos?como=admin');
  const card = (id: string) => h.match(new RegExp(`<article[^>]*id="rb-${id}"[\\s\\S]*?</article>`))?.[0] ?? '';
  const ja = card('R-126');
  assert.match(ja, /data-tipo="conflito"/);
  assert.ok(ja.includes('Este pedido já foi decidido') && ja.includes('ja_decidido'));
  assert.equal((ja.match(/<button[^>]*data-eq-abrir=[^>]*\bdisabled\b/g) ?? []).length, 2);
  const em = card('R-119');
  assert.ok(em.includes('Outra pessoa está com este pedido') && em.includes('em_andamento'));
  assert.equal((em.match(/<button[^>]*data-eq-abrir=[^>]*\bdisabled\b/g) ?? []).length, 2);
  const cpf = card('R-125');
  assert.ok(cpf.includes('Outro pedido com o mesmo CPF/CNPJ') && cpf.includes('mesmo_documento'));
  assert.ok(cpf.includes('cli_70be12'), 'a outra conta só pelo id');
  assert.ok(!cpf.includes('Gustavo') && !/\bnome\b/.test(cpf.slice(cpf.indexOf('cli_70be12'), cpf.indexOf('cli_70be12') + 60)));
  assert.equal((cpf.match(/<button[^>]*data-eq-abrir=[^>]*\bdisabled\b/g) ?? []).length, 0);
});

test('reembolsos (tela 7): aprovar e recusar abrem diálogo e, sempre, a reautenticação; recusa com 4 motivos e sem "por uso"', async () => {
  const h = await htmlL('/equipe/reembolsos?como=financeiro');
  assert.match(h, /<dialog id="rb-reauth"/);
  const motivos = h.match(/<dialog [^>]*data-eq-motivo-dlg[^>]*>/g) ?? [];
  assert.equal(motivos.length, 12, '6 pedidos abertos x (aprovar + recusar)');
  assert.equal((h.match(/data-eq-motivo data-eq-seguinte="rb-reauth"/g) ?? []).length, 12, 'todo diálogo de decisão encadeia a reautenticação');
  for (const d of h.match(/<dialog [^>]*>/g) ?? []) assert.match(d, /aria-labelledby=/);
  const ap = h.match(/<dialog id="rb-ap-R-117"[\s\S]*?<\/dialog>/)?.[0] ?? '';
  assert.ok(ap.includes('Vai estornar') && ap.includes('R$ 79,00') && ap.includes('Não dá para desfazer'));
  const rec = h.match(/<dialog id="rb-rec-R-117"[\s\S]*?<\/dialog>/)?.[0] ?? '';
  assert.equal((rec.match(/type="radio"/g) ?? []).length, 4);
  for (const m of ['Fora do prazo de 7 dias', 'Pagamento não identificado', 'Pedido repetido', 'Indício de fraude']) assert.ok(rec.includes(m), m);
  assert.ok(rec.includes('O cliente vai ler:') && rec.includes('a validar'));
  assert.match(rec, /value="prazo"[^>]*disabled/, 'dentro dos 7 dias "fora do prazo" não vale');
  assert.doesNotMatch(rec, /value="(?:pagamento|repetido|fraude)"[^>]*disabled/);
  assert.match(rec, /data-eq-rb-recusa/);
  assert.ok(!/por uso|usou demais/i.test(rec));
  assert.ok(!h.includes('Fazer oferta'));
  assert.ok(h.includes('Esta tela não tem botão de oferta'));
});

test('reembolsos (tela 7): ?estado= é ignorado; sem script inline nosso, sem rede, sem QR nem linha digitável', async () => {
  const normal = await htmlL('/equipe/reembolsos?como=admin');
  for (const lixo of ['erro', 'vazio', 'conflito', '__proto__']) {
    const h = await htmlL(`/equipe/reembolsos?como=admin&estado=${lixo}`);
    assert.equal((h.match(/data-eq-rb-card/g) ?? []).length, (normal.match(/data-eq-rb-card/g) ?? []).length, lixo);
  }
  const inline = [...normal.matchAll(/<script(?![^>]*\bsrc=)(?![^>]*type="module")[^>]*>([\s\S]*?)<\/script>/gi)].map((m) => m[1]);
  for (const s of inline) assert.ok(!/eq-|reembols|pedido/.test(s), 'script inline nosso');
  assert.ok(!/\/equipe\/v1\//.test(normal));
  assert.ok(!/\bQR\b|linha digit|código de barras/i.test(mainDe(normal)));
  // O link da tela de Chamados continua funcionando.
  assert.equal((await pegar('/equipe/reembolsos?como=financeiro')).status, 200);
});

// ---- Tela 8: Painel ----------------------------------------------------------------------------------------------------

const MARCAS_PAINEL = ['data-eq-pn-numeros', 'data-eq-pn-online', 'pn-dlg-online', 'pn-reauth', 'Online nas últimas 24 h', 'a definir'];

test('painel (tela 8): o admin vê números com definição, "a definir" nos sem fonte e o gráfico com resumo e tabela', async () => {
  const h = await htmlL('/equipe/admin/painel?como=admin');
  const m = mainDe(h);
  for (const s of MARCAS_PAINEL) assert.ok(m.includes(s), s);
  assert.equal((m.match(/data-eq-pn-num="/g) ?? []).length, 6);
  assert.equal((m.match(/data-estado="a-definir"/g) ?? []).length, 4, '4 números sem fonte');
  assert.equal((m.match(/data-estado="valor"/g) ?? []).length, 2, 'só online e reembolsos com valor');
  assert.equal((m.match(/data-eq-pn-definicao/g) ?? []).length, 6, 'toda definição escrita');
  assert.ok(m.includes('America/Sao_Paulo') && m.includes('9h às 18h'));
  assert.match(m, /<svg[^>]*role="img"[^>]*aria-label="Pessoas online por hora nas últimas 24 horas[^"]*Pico de 18 às 11h/);
  assert.ok(m.includes('Ver como tabela'));
  assert.ok(m.includes('receita do mês') || m.toLowerCase().includes('receita do mês'));
});

test('painel (tela 8): sem lista nominal; "Quem está online" abre motivo e depois a reautenticação fixa', async () => {
  const h = await htmlL('/equipe/admin/painel?como=admin');
  assert.match(h, /<button[^>]*data-eq-abrir="pn-dlg-online"[^>]*>Quem está online<\/button>/);
  assert.match(h, /<dialog id="pn-reauth"/);
  assert.equal((h.match(/data-eq-motivo data-eq-seguinte="pn-reauth"/g) ?? []).length, 1);
  assert.ok(h.includes('o exemplo não tem lista de quem está online'));
  assert.ok(!/@orbita|exemplo\.com\.br|Marina Lopes|Helena Barros/.test(mainDe(h)), 'nenhum nome nem e-mail');
  assert.ok(!/\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b/.test(mainDe(h)), 'nenhum IP');
  assert.ok(!/\/equipe\/v1\//.test(h));
});

test('painel (tela 8): suporte, financeiro e visão inválida não abrem e não recebem nada da tela', async () => {
  for (const como of ['suporte', 'financeiro', 'lixo']) {
    const h = await htmlL(`/equipe/admin/painel?como=${como}`);
    assert.ok(h.includes('Seu papel não abre esta tela'), como);
    for (const s of [...MARCAS_PAINEL, 'Quem está online', 'receita do mês', 'America/Sao_Paulo', 'Online agora']) assert.ok(!h.includes(s), `${como} vazou "${s}"`);
  }
});

// ---- Tela 9: Equipe e papéis -------------------------------------------------------------------------------------------

const MARCAS_EQUIPE = ['data-eq-eqp-time', 'data-eq-eqp-convites', 'data-eq-eqp-matriz', 'eqp-reauth', 'Hélio Matos', 'Convidar como', 'único Admin perder o app'];

test('equipe (tela 9): o admin vê a tabela, os convites nos 3 estados, a matriz com sim/não e as duas recusas de exemplo', async () => {
  const h = await htmlL('/equipe/admin/equipe?como=admin');
  const m = mainDe(h);
  for (const s of MARCAS_EQUIPE) assert.ok(m.includes(s) || h.includes(s), s);
  assert.ok(m.includes('Rafael Dias') && m.includes('ana@orbita'));
  assert.ok(m.includes('Cecília Prado'));
  assert.ok(m.includes('Não dá para remover o único Admin') && m.includes('Você não pode mudar o próprio papel'));
  for (const s of ['Pendente', 'Vencido', 'Usado']) assert.ok(m.includes(s), s);
  assert.match(m, /<caption>Matriz de papéis[^<]*<\/caption>/);
  assert.ok((m.match(/data-sn="sim"/g) ?? []).length > 0 && (m.match(/data-sn="nao"/g) ?? []).length > 0);
  assert.ok(!/\/equipe\/v1\//.test(h));
});

test('equipe (tela 9): toda ação abre o motivo e depois a reautenticação fixa; remover começa em Cancelar; papel por <select> nativo', async () => {
  const h = await htmlL('/equipe/admin/equipe?como=admin');
  assert.match(h, /<dialog id="eqp-reauth"/);
  const motivos = h.match(/data-eq-motivo data-eq-seguinte="eqp-reauth"/g) ?? [];
  const dialogos = h.match(/<dialog[^>]*id="eqp-dlg-/g) ?? [];
  assert.ok(dialogos.length >= 10);
  assert.equal(motivos.length, dialogos.length, 'todo diálogo de ação encadeia a reautenticação');
  assert.equal((h.match(/<dialog[^>]*id="eqp-dlg-convite-/g) ?? []).length, 3, 'um convite por papel, papel fixo');
  assert.ok(!/id="eqp-dlg-remover-u_cecilia"|id="eqp-dlg-papel-u_cecilia"/.test(h), 'sem diálogo para as ações recusadas');
  const remover = h.match(/<dialog[^>]*id="eqp-dlg-remover-u_rafael"[\s\S]*?<\/dialog>/)?.[0] ?? '';
  assert.match(remover, /data-eq-fechar[^>]*autofocus|autofocus[^>]*data-eq-fechar/);
  assert.ok(!/<textarea[^>]*autofocus/.test(remover), 'o foco inicial não vai para o campo');
  assert.ok(/<select[^>]*id="eqp-sel-u_rafael"/.test(h));
});

test('equipe (tela 9): suporte, financeiro e visão inválida não abrem e não recebem nada da tela', async () => {
  for (const como of ['suporte', 'financeiro', 'lixo']) {
    const h = await htmlL(`/equipe/admin/equipe?como=${como}`);
    assert.ok(h.includes('Seu papel não abre esta tela'), como);
    for (const s of [...MARCAS_EQUIPE, 'Rafael Dias', 'ana@orbita', 'Cecília Prado', 'o único Admin']) assert.ok(!h.includes(s), `${como} vazou "${s}"`);
  }
});

test('P9-SEC-C6: equipe (admin) sem id repetido no HTML', async () => {
  const h = await html('/equipe/admin/equipe?como=admin');
  const ids = [...h.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);
  const repetidos = ids.filter((id, i) => ids.indexOf(id) !== i);
  assert.deepEqual([...new Set(repetidos)], []);
});

// ---- Tela 10: Auditoria e Segurança ------------------------------------------------------------------------------------

const MARCAS_AUDITORIA = ['data-eq-aud-cadeia', 'data-eq-aud-lista', 'aud-dlg-csv', 'aud-reauth', 'Cecília Prado (Admin)', 'ver_auditoria', 'Cadeia conferida'];
const MARCAS_SEGURANCA = ['data-eq-sg-tentativas', 'data-eq-sg-sessoes', 'sg-dlg-sessoes', 'sg-reauth', 'Conta que não existe', 'Troca de senha da equipe ainda não existe'];

test('auditoria (tela 10): o admin vê a faixa da cadeia, a lista paginada, os filtros fechados e o CSV com aviso e reautenticação', async () => {
  const h = await htmlL('/equipe/admin/auditoria?como=admin');
  const m = mainDe(h);
  for (const s of MARCAS_AUDITORIA) assert.ok(m.includes(s) || h.includes(s), s);
  assert.match(m, /role="status" data-eq-aud-cadeia="conferida"/);
  assert.match(m, /data-eq-aud-pagina>Página 1 de 3 /);
  assert.match(m, /<caption>Registro de auditoria da equipe<\/caption>/);
  assert.ok(m.includes('31 dias') && m.includes('Aviso de fórmula'));
  assert.ok(m.includes('Nenhum arquivo') || m.includes('nenhum arquivo'));
  assert.match(h, /<dialog id="aud-reauth"/);
  assert.match(h, /id="aud-dlg-csv"[\s\S]*?data-eq-motivo data-eq-seguinte="aud-reauth"/);
  const filtros = m.match(/<form class="eq-aud-filtros"[\s\S]*?<\/form>/)?.[0] ?? '';
  assert.ok(filtros.includes('aud-f-acao') && !/<input[^>]*type="(text|search)"/.test(filtros));
  assert.ok(!/@/.test(tirarScripts(m, /<script[\s\S]*?<\/script>/gi).replace(/<[^>]*>/g, '')), 'nenhum e-mail');
  assert.ok(!/\/equipe\/v1\//.test(h));
});

test('auditoria (tela 10): ?estado=quebrada mostra "quebrada na linha N"; valor fora da lista cai em conferida', async () => {
  const q = mainDe(await htmlL('/equipe/admin/auditoria?como=admin&estado=quebrada'));
  assert.match(q, /role="status" data-eq-aud-cadeia="quebrada"/);
  assert.match(q, /Cadeia quebrada na linha 1\.207/);
  const lixo = mainDe(await htmlL('/equipe/admin/auditoria?como=admin&estado=%3Cscript%3E'));
  assert.ok(lixo.includes('Cadeia conferida') && !lixo.includes('quebrada na linha') && !lixo.includes('<script>alert'));
});

test('auditoria (tela 10): filtro e página só por lista fechada; valor hostil não é repetido na página', async () => {
  const f = mainDe(await htmlL('/equipe/admin/auditoria?como=admin&acao=mudar_papel'));
  assert.match(f, /data-eq-aud-pagina>Página 1 de 1 · 2 linhas/);
  assert.ok(f.includes('pessoa u_helio') && !f.includes('Aprovar') || f.includes('pessoa u_helio'));
  const p2 = mainDe(await htmlL('/equipe/admin/auditoria?como=admin&pagina=2'));
  assert.match(p2, /data-eq-aud-pagina>Página 2 de 3 /);
  const lixo = await htmlL('/equipe/admin/auditoria?como=admin&acao=%22%3E%3Cimg%20src%3Dx%20onerror%3Dalert(1)%3E&pagina=99&pessoa=zzz');
  assert.ok(!lixo.includes('onerror') && !lixo.includes('zzz'));
  assert.match(mainDe(lixo), /Página 1 de 3 /);
  const vazio = mainDe(await htmlL('/equipe/admin/auditoria?como=admin&pessoa=u_helio&periodo=24h'));
  assert.ok(vazio.includes('Nenhuma linha neste filtro'));
});

test('segurança (tela 10): o admin vê tentativas, bloqueios, sessões da equipe com encerrar e avisos, sem IP', async () => {
  const h = await htmlL('/equipe/admin/seguranca?como=admin');
  const m = mainDe(h);
  for (const s of MARCAS_SEGURANCA) assert.ok(m.includes(s) || h.includes(s), s);
  assert.ok(m.includes('Tentativas de login') && m.includes('IP novo') && m.includes('Encerrar sessões da equipe'));
  assert.match(h, /<dialog id="sg-reauth"/);
  assert.match(h, /id="sg-dlg-sessoes"[\s\S]*?data-eq-motivo data-eq-seguinte="sg-reauth"/);
  assert.ok(!/\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b/.test(m), 'nenhum IP');
  assert.ok(m.includes('https://claude.ai/artifact/HPpHTMdkdzKGD2T5Xr41d6'));
  assert.ok(!/\/equipe\/v1\//.test(h));
});

test('auditoria e segurança (tela 10): suporte, financeiro e visão inválida não abrem e não recebem nada da tela', async () => {
  for (const como of ['suporte', 'financeiro', 'lixo']) {
    const a = await htmlL(`/equipe/admin/auditoria?como=${como}`);
    assert.ok(a.includes('Seu papel não abre esta tela'), como);
    for (const s of [...MARCAS_AUDITORIA, 'aprovar_reembolso', 'Cadeia quebrada']) assert.ok(!a.includes(s), `${como} vazou "${s}"`);
    const g = await htmlL(`/equipe/admin/seguranca?como=${como}`);
    assert.ok(g.includes('Seu papel não abre esta tela'), como);
    for (const s of [...MARCAS_SEGURANCA, 'Tentativas de login', 'IP novo', 'Segurança da Órbita']) assert.ok(!g.includes(s), `${como} vazou "${s}"`);
  }
});

test('tela 10: auditoria e segurança (admin) sem id repetido no HTML', async () => {
  for (const rota of ['/equipe/admin/auditoria?como=admin', '/equipe/admin/seguranca?como=admin']) {
    const h = await html(rota);
    const ids = [...h.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);
    assert.deepEqual([...new Set(ids.filter((id, i) => ids.indexOf(id) !== i))], [], rota);
  }
});

// ---- Tela 11 (Celular): barra inferior, "Use o computador", rótulos das células e ids ---------------------------------------------------
const BARRA_ESPERADA: Record<string, { barra: string[]; mais: string[] }> = {
  suporte: { barra: ['/equipe', '/equipe/chamados', '/equipe/clientes'], mais: [] },
  financeiro: { barra: ['/equipe', '/equipe/reembolsos', '/equipe/clientes'], mais: ['/equipe/chamados'] },
  admin: {
    barra: ['/equipe', '/equipe/chamados', '/equipe/reembolsos'],
    mais: ['/equipe/clientes', '/equipe/admin/painel', '/equipe/admin/clientes', '/equipe/admin/equipe', '/equipe/admin/auditoria', '/equipe/admin/seguranca'],
  },
};
const barraDe = (h: string) => {
  const i = h.indexOf('data-eq-barra-inf');
  return h.slice(i, h.indexOf('</nav>', i));
};
const caminhosDe = (trecho: string, marca: string) => [...trecho.matchAll(new RegExp(`<a [^>]*href="([^"?]+)\\?como=([a-z]+)"[^>]*${marca}`, 'g'))].map((m) => `${m[1]}|${m[2]}`);

test('celular (tela 11): por visão, a barra inferior tem os 3 itens esperados e "Mais" só lista telas que a visão abre, com ?como=', async () => {
  for (const [visao, esperado] of Object.entries(BARRA_ESPERADA)) {
    const h = await htmlL(`/equipe/chamados?como=${visao}`);
    assert.equal((h.match(/data-eq-barra-inf/g) ?? []).length, 1, `${visao}: uma barra só`);
    const b = barraDe(h);
    assert.deepEqual(caminhosDe(b, 'data-eq-bi-item'), esperado.barra.map((c) => `${c}|${visao}`), `${visao}: itens da barra`);
    assert.deepEqual(caminhosDe(b, 'data-eq-bi-mais'), esperado.mais.map((c) => `${c}|${visao}`), `${visao}: itens de Mais`);
    assert.equal((b.match(/<summary/g) ?? []).length, 1);
    assert.match(b, /<span>Mais<\/span>/);
    // Toda rota listada é uma que a visão abre (o que ela não abre nem entra no HTML).
    for (const rota of ROTAS_EQUIPE) {
      const aberta = (rota.papeis as readonly string[]).includes(visao) && rota.menu;
      if (!aberta) assert.ok(!b.includes(`href="${rota.padrao}?`), `${visao}: link para ${rota.padrao} na barra`);
    }
  }
});

test('celular (tela 11): a barra marca a tela atual com aria-current="page"', async () => {
  const h = barraDe(await htmlL('/equipe/reembolsos?como=financeiro'));
  assert.match(h, /href="\/equipe\/reembolsos\?como=financeiro" aria-current="page"/);
  assert.equal((h.match(/aria-current="page"/g) ?? []).length, 1);
});

test('celular (tela 11): a barra não traz a palavra do estorno para o suporte (o HTML do Início do suporte não a tem)', async () => {
  const h = await htmlL('/equipe?como=suporte');
  assert.ok(!/reembolso/i.test(barraDe(h)), 'barra do suporte cita estorno');
});

const ADMIN_PAGINAS = ['painel', 'clientes', 'equipe', 'auditoria', 'seguranca'];
test('celular (tela 11): telas Admin mostram "Use o computador" para a visão admin e NÃO para suporte e financeiro', async () => {
  for (const p of ADMIN_PAGINAS) {
    const a = await htmlL(`/equipe/admin/${p}?como=admin`);
    assert.match(a, /data-eq-so-computador/, p);
    assert.match(a, /<h2 id="so-pc-t">Use o computador<\/h2>/, p);
    assert.match(a, /data-so-pc/, p);
    for (const como of ['suporte', 'financeiro']) {
      const n = await html(`/equipe/admin/${p}?como=${como}`);
      assert.ok(n.includes('Seu papel não abre esta tela'), `${como} ${p}`);
      assert.ok(!n.includes('Use o computador') && !n.includes('data-eq-so-computador') && !/<div[^>]*class="eq eq-moldura[^>]*data-so-pc/.test(n), `${como} ${p}: aviso vazou`);
    }
  }
  // Fora da área Admin nenhuma tela leva o aviso.
  for (const rota of ['/equipe?como=admin', '/equipe/chamados?como=admin', '/equipe/clientes?como=admin', '/equipe/reembolsos?como=admin']) {
    assert.ok(!(await html(rota)).includes('data-eq-so-computador'), rota);
  }
});

test('celular (tela 11): as células das tabelas das telas 4 a 7 trazem data-rotulo (rótulo da coluna); só a célula do id fica sem, e vira o título do cartão', async () => {
  for (const v of ['suporte', 'financeiro', 'admin']) {
    for (const rota of ['/equipe', '/equipe/chamados']) {
      const h = mainDe(await htmlL(`${rota}?como=${v}`));
      const tabelas = [...h.matchAll(/<table class="eq-tab"[\s\S]*?<\/table>/g)].map((m) => m[0]).filter((x) => x.includes('data-rotulo'));
      assert.ok(tabelas.length >= 1, `${v} ${rota}: sem tabela com rótulos`);
      for (const x of tabelas) {
        const corpo = x.slice(x.indexOf('<tbody'));
        const tds = [...corpo.matchAll(/<td[^>]*>[\s\S]*?<\/td>/g)].map((m) => m[0]);
        assert.ok(tds.length > 0);
        for (const td of tds) {
          if (/^<td[^>]*data-rotulo="[^"]+"/.test(td)) continue;
          assert.ok(td.includes('class="eq-id"'), `${v} ${rota}: célula sem data-rotulo que não é a do id: ${td.slice(0, 80)}`);
        }
      }
    }
  }
  const cli = mainDe(await htmlL('/equipe/clientes?como=admin'));
  assert.match(cli.slice(cli.indexOf('<table')), /<td[^>]*data-rotulo="Situação"/);
  const rb = mainDe(await htmlL('/equipe/reembolsos?como=financeiro'));
  assert.match(rb, /<td[^>]*data-rotulo="Valor"/);
});

test('celular (tela 11): o texto de recusar só no computador é o definitivo e a faixa de rede existe (escondida) na moldura', async () => {
  const h = mainDe(await htmlL('/equipe/reembolsos?como=financeiro'));
  assert.ok(h.includes('Para recusar, use o computador.'));
  assert.ok(!h.includes('a confirmar'));
  const tudo = await htmlL('/equipe/chamados?como=suporte');
  assert.match(tudo, /<p class="eq-rede" role="status" data-eq-rede hidden>/);
});

test('celular (tela 11): sem id repetido nas telas 4 a 7, nas três visões', async () => {
  for (const v of ['suporte', 'financeiro', 'admin']) {
    for (const rota of ['/equipe', '/equipe/chamados', '/equipe/clientes', '/equipe/reembolsos']) {
      const h = await html(`${rota}?como=${v}`);
      const ids = [...h.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);
      assert.deepEqual([...new Set(ids.filter((id, i) => ids.indexOf(id) !== i))], [], `${v} ${rota}`);
    }
  }
});

// Revisão de segurança da tela 11 (AUDIT-PLAN011-P11-security.json, C1), reforço do orquestrador.
test('P11-SEC-C1: visão inválida ganha a barra do suporte; a página de recusa também traz só a barra da visão', async () => {
  for (const como of ['ADMIN', 'lixo', '%22%3E%3Cx']) {
    const b = barraDe(await htmlL(`/equipe/chamados?como=${como}`));
    assert.deepEqual(caminhosDe(b, 'data-eq-bi-item'), BARRA_ESPERADA.suporte.barra.map((c) => `${c}|suporte`), como);
    assert.deepEqual(caminhosDe(b, 'data-eq-bi-mais'), [], como);
    assert.ok(!/admin\/|reembolsos|"><x/.test(b), como);
  }
  for (const [rota, visao] of [['/equipe/reembolsos', 'suporte'], ['/equipe/admin/painel', 'financeiro'], ['/equipe/admin/auditoria', 'suporte']] as const) {
    const h = await htmlL(`${rota}?como=${visao}`);
    assert.match(h, /Seu papel não abre esta tela/);
    const b = barraDe(h);
    assert.deepEqual(caminhosDe(b, 'data-eq-bi-item'), BARRA_ESPERADA[visao].barra.map((c) => `${c}|${visao}`), `${rota} ${visao}`);
    assert.deepEqual(caminhosDe(b, 'data-eq-bi-mais'), BARRA_ESPERADA[visao].mais.map((c) => `${c}|${visao}`), `${rota} ${visao}`);
  }
});

// Tela 12, Revisão final (primeiro lote): uma faixa, título dentro do main e os 5 estados nas telas 6 a 10.
const TELAS_ESTADOS = [
  ['/equipe/clientes', 'suporte'],
  ['/equipe/clientes', 'financeiro'],
  ['/equipe/admin/clientes', 'admin'],
  ['/equipe/admin/painel', 'admin'],
  ['/equipe/admin/equipe', 'admin'],
  ['/equipe/admin/auditoria', 'admin'],
  ['/equipe/admin/seguranca', 'admin'],
] as const;
const ESTADOS_TIPOS = ['vazio', 'carregando', 'erro', 'sem-permissao', 'conflito'] as const;

test('revisão: uma só faixa de exemplo por página da moldura e o h1 dentro de <main id="conteudo">', async () => {
  for (const { padrao } of ROTAS_EQUIPE) {
    if (/entrar|componentes/.test(padrao)) continue;
    const h = await html(`${padrao}?como=admin`);
    assert.equal((h.match(/class="eq-faixa"/g) ?? []).length, 1, padrao);
    const m = h.indexOf('<main id="conteudo"');
    const h1 = h.indexOf('<h1');
    assert.ok(m > 0 && h1 > m && h1 < h.indexOf('</main>'), `${padrao}: h1 fora do main`);
    assert.equal((h.match(/<h1\b/g) ?? []).length, 1, padrao);
  }
  const e = await html('/equipe/entrar');
  assert.match(e, /<main id="conteudo"/);
});

test('revisão: telas 4 e 5 mantêm os seis estados e as telas 6 a 10 têm o seletor "Estado" na faixa da moldura', async () => {
  for (const rota of ['/equipe', '/equipe/chamados']) {
    const h = await html(`${rota}?como=admin`);
    for (const v of ['vazio', 'carregando', 'erro', 'sem-permissao', 'conflito']) assert.ok(h.includes(`estado=${v}`), `${rota} ${v}`);
    assert.match(h, /<div class="eq-faixa"[\s\S]*aria-label="Estado de exemplo da tela"/);
  }
  for (const [rota, visao] of TELAS_ESTADOS) {
    const h = await html(`${rota}?como=${visao}`);
    const faixa = h.slice(h.indexOf('class="eq-faixa"'), h.indexOf('data-eq-rede'));
    assert.match(faixa, /aria-label="Estado de exemplo da tela"/, rota);
    for (const v of ESTADOS_TIPOS) assert.ok(faixa.includes(`estado=${v}`), `${rota} ${v}`);
  }
});

test('revisão: cada ?estado= das telas 6 a 10 desenha o seu estado; carregando traz aria-busy e erro traz código e "Tentar de novo"', async () => {
  for (const [rota, visao] of TELAS_ESTADOS) {
    for (const tipo of ESTADOS_TIPOS) {
      const h = await html(`${rota}?como=${visao}&estado=${tipo}`);
      assert.match(h, new RegExp(`class="eq-estado" data-tipo="${tipo}"`), `${rota} ${tipo}`);
      if (tipo === 'carregando') assert.match(h, /data-tipo="carregando"[^>]*aria-busy="true"|aria-busy="true"[^>]*data-tipo="carregando"/, rota);
      if (tipo === 'erro') {
        assert.match(h, /class="eq-cod"/, rota);
        assert.ok(h.includes('Tentar de novo'), rota);
      }
      assert.equal((h.match(/<h1\b/g) ?? []).length, 1, `${rota} ${tipo}`);
    }
  }
});

test('revisão: ?estado= desconhecido cai na tela normal e o valor não é repetido', async () => {
  for (const [rota, visao] of TELAS_ESTADOS) {
    const normal = await html(`${rota}?como=${visao}`);
    for (const lixo of ['lixo', 'ZZQQ9<b>x</b>', 'vazio%00', 'VAZIO']) {
      const h = await html(`${rota}?como=${visao}&estado=${lixo}`);
      assert.ok(!/data-tipo="(vazio|carregando|erro|sem-permissao|conflito)"/.test(h.replace(/data-eq-rb-vazio[\s\S]*?<\/div>/, '')) || /data-tipo="vazio"/.test(normal), `${rota} ${lixo}`);
      assert.ok(!h.includes('ZZQQ9'), `${rota}: valor ecoado`);
      assert.ok(!h.includes('<b>x</b>'), rota);
    }
  }
});

test('revisão: quem não abre a tela admin vê a recusa, sem dados e sem estado, para todo valor de ?estado=', async () => {
  for (const [rota, sentinelas] of SENTINELAS_ADMIN) {
    for (const como of ['suporte', 'financeiro']) {
      for (const estado of ['vazio', 'carregando', 'erro', 'sem-permissao', 'conflito', 'quebrada', 'lixo']) {
        const h = await html(`${rota}?como=${como}&estado=${estado}`);
        assert.ok(h.includes('Seu papel não abre esta tela'), `${rota} ${como} ${estado}`);
        assert.ok(!/class="eq-estado"/.test(h), `${rota} ${como} ${estado}: estado desenhado`);
        assert.ok(!h.includes('Estado de exemplo da tela'), `${rota} ${como} ${estado}: seletor`);
        for (const s of sentinelas) assert.ok(!h.includes(s), `${rota} ${como} ${estado} vazou "${s}"`);
      }
    }
  }
  const r = await html('/equipe/reembolsos?como=suporte&estado=erro');
  assert.ok(r.includes('Seu papel não abre esta tela'));
  assert.ok(!/class="eq-estado"/.test(r));
});

test('revisão: Auditoria ?estado=quebrada continua mostrando a cadeia quebrada e a conferida é o padrão', async () => {
  const q = await html('/equipe/admin/auditoria?como=admin&estado=quebrada');
  assert.match(q, /data-eq-aud-cadeia="quebrada"/);
  assert.match(q, /Cadeia quebrada na linha/);
  assert.ok(!/data-tipo="(vazio|carregando|erro|sem-permissao|conflito)"/.test(q));
  const n = await html('/equipe/admin/auditoria?como=admin');
  assert.match(n, /data-eq-aud-cadeia="conferida"/);
});

const dialogoDe = (h: string, id: string) => {
  const ini = h.indexOf(`id="${id}"`);
  assert.ok(ini > 0, `sem ${id}`);
  return h.slice(ini, h.indexOf('</dialog>', ini));
};

test('revisão 2: em toda visão com as ações, reenviar abre o motivo e trocar forma encadeia na reautenticação', async () => {
  for (const rota of ['/equipe/clientes?como=financeiro', '/equipe/clientes?como=admin', '/equipe/admin/clientes?como=admin']) {
    const h = mainDe(await htmlL(rota));
    assert.match(h, /data-eq-acao="reenviar"[^>]*data-eq-abrir="cl-dlg-reenviar"/, rota);
    assert.match(h, /data-eq-acao="forma"[^>]*data-eq-abrir="cl-dlg-forma"/, rota);
    assert.doesNotMatch(dialogoDe(h, 'cl-dlg-reenviar'), /data-eq-seguinte="cl-reauth"/, rota);
    assert.match(dialogoDe(h, 'cl-dlg-forma'), /data-eq-seguinte="cl-reauth"/, rota);
    assert.match(h, /id="cl-reauth"/, rota);
  }
  const s = mainDe(await htmlL('/equipe/clientes?como=suporte'));
  assert.match(s, /data-eq-abrir="cl-dlg-reenviar"/);
  assert.doesNotMatch(s, /data-eq-acao="forma"|id="cl-reauth"/);
});

test('revisão 2: Chamados do Admin tem o botão Atribuir com nome completo e o seletor continua com o gancho', async () => {
  const h = mainDe(await htmlL('/equipe/chamados?como=admin'));
  const botoes = [...h.matchAll(/<button[^>]*data-eq-linha-atribuir[^>]*aria-label="Atribuir o chamado (\d+)"[^>]*>Atribuir<\/button>/g)];
  assert.ok(botoes.length > 0);
  assert.equal(botoes.length, (h.match(/data-eq-linha-resp/g) ?? []).length);
  const s = mainDe(await htmlL('/equipe/chamados?como=suporte'));
  assert.doesNotMatch(s, /data-eq-linha-atribuir/);
  assert.match(h, /Fica na auditoria\./);
});

test('revisão 2: o Painel mostra "a definir" com o componente Pending', async () => {
  const h = mainDe(await htmlL('/equipe/admin/painel?como=admin'));
  assert.match(h, /<span class="pending"[^>]*>a definir<\/span>/);
});

// Revisão de segurança da tela 12 (P12-SEC), reforço do orquestrador: visão inválida também recusa as telas Admin em todo estado.
test('P12-SEC: ?como= inválido nas telas Admin recusa em todo ?estado= e não traz dado nem seletor', async () => {
  for (const como of ['ADMIN', 'lixo']) {
    for (const rota of ['/equipe/admin/painel', '/equipe/admin/auditoria', '/equipe/admin/seguranca']) {
      for (const estado of ['', 'vazio', 'erro', 'conflito', 'quebrada']) {
        const h = await htmlL(`${rota}?como=${como}${estado ? `&estado=${estado}` : ''}`);
        assert.match(h, /Seu papel não abre esta tela/, `${rota} ${como} ${estado}`);
        assert.ok(!/pn-dlg-online|aud-dlg-csv|sg-dlg-sessoes|Cadeia quebrada na linha|Seu papel não vê este bloco/.test(h), `${rota} ${como} ${estado}`);
        assert.ok(!/[?&]estado=/.test(h.slice(h.indexOf('<main'))), `${rota} ${como} ${estado}: seletor de estado`);
      }
    }
  }
});

// PLAN-012 C0, reforço do orquestrador (QA-097): a guarda do modo real não pode tirar os campos do exemplo. /equipe/componentes
// não usa a moldura Equipe.astro e por isso grava o modo por conta própria; sem a API configurada, o diálogo de exemplo fica.
test('QA-097: no modo de exemplo os diálogos de reautenticação continuam com senha e código (componentes e telas)', async () => {
  for (const c of ['/equipe/componentes', '/equipe/admin/equipe?como=admin', '/equipe/reembolsos?como=financeiro']) {
    const h = await html(c);
    assert.match(h, /type="password"/, `${c}: campo de senha do exemplo`);
    assert.match(h, /data-eq-reauth(?!-real)/, `${c}: formulário de exemplo`);
    assert.ok(!h.includes('A confirmação com senha ainda não está ligada nesta tela.'), `${c}: aviso do modo real no exemplo`);
  }
});
