// Telas da equipe no `astro dev` em MODO REAL (PLAN-012, C0, ARES-QA-097). Rodar: npm run test:equipe-real
// Sobe `astro dev` só em 127.0.0.1, numa porta livre (nunca a 4321), COM PUBLIC_EQUIPE_API_URL apontando para uma API FALSA em Node (node:http, 127.0.0.1; PLAN-012 C4) que conta os pedidos: o servidor das páginas nunca chega à API (o navegador é quem fala) e sem --force.
// O servidor é sempre encerrado no `after`, mesmo se um teste falhar.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawn, spawnSync, type ChildProcess } from 'node:child_process';
import net from 'node:net';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { ROTAS_EQUIPE } from '../../src/equipe/rotas.mjs';

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const ASTRO = path.resolve(RAIZ, 'node_modules/astro/bin/astro.mjs');
const HOST = '127.0.0.1';

let filho: ChildProcess | null = null;
let base = '';
let saida = '';
let falsa: http.Server | null = null;
let baseFalsa = '';
const pedidosFalsa: { metodo: string; url: string; corpo: string }[] = [];
const chavesFalsa = new Map<string, number>();
// PLAN-014 C9 (D-12): bilhetes de troca de área da API falsa (bilhete -> área de destino) e a origem de cada área na configuração do site.
const bilhetesFalsa = new Map<string, 'suporte' | 'admin'>();
const ORIGENS_FALSAS = { suporte: 'http://127.0.0.1:4322', admin: 'http://127.0.0.1:4323' } as const;

const ID_FALSO = '3f2b8c1e-5a7d-4e90-9b3c-1d2e3f4a5b6c';
// PLAN-014 C7 (D-15): as ações que mudam algo levam `confirmacao` {senha, codigo} no corpo. A API falsa age como a de verdade: sem
// confirmação 403 `reautenticar`; senha ou código fora do formato 403 `confirmacao_recusada`; o mesmo código duas vezes seguidas com a
// senha certa 409 `codigo_repetido`. Só a confirmação decide; o resto da ação segue como antes.
const SENHA_FALSA = 'senha-certa-da-api-falsa';
const conf = (codigo: string, senha = SENHA_FALSA) => ({ senha, codigo });
let ultimoCodigoFalso = '';
function confirmacaoFalsa(corpo: string): { status: number; corpo: unknown } | null {
  let c: { senha?: unknown; codigo?: unknown } | undefined;
  try {
    c = JSON.parse(corpo).confirmacao;
  } catch {
    c = undefined;
  }
  if (!c || typeof c !== 'object') return { status: 403, corpo: { detail: { codigo: 'reautenticar', mensagem: 'Confirme sua senha e o código do app para continuar.' } } };
  if (c.senha !== SENHA_FALSA || typeof c.codigo !== 'string' || !/^[0-9]{6}$/.test(c.codigo)) {
    return { status: 403, corpo: { detail: { codigo: 'confirmacao_recusada', mensagem: 'Senha ou código incorretos.' } } };
  }
  if (c.codigo === ultimoCodigoFalso) return { status: 409, corpo: { detail: { codigo: 'codigo_repetido', mensagem: 'Este código já foi usado. Espere o próximo código do app.' } } };
  ultimoCodigoFalso = c.codigo;
  return null;
}

/** API falsa mínima: responde o suficiente para provar que `equipe-api.ts` fala o contrato certo por HTTP de verdade. */
function subirApiFalsa(): Promise<void> {
  return new Promise((resolve, reject) => {
    falsa = http.createServer((req, res) => {
      let corpo = '';
      req.on('data', (d) => (corpo += d));
      req.on('end', () => {
        pedidosFalsa.push({ metodo: req.method ?? '', url: req.url ?? '', corpo });
        const json = (status: number, o: unknown) => {
          res.writeHead(status, { 'content-type': 'application/json', 'cache-control': 'no-store' });
          res.end(JSON.stringify(o));
        };
        if (req.method === 'POST' && req.url === '/equipe/v1/clientes/busca') return json(200, { cliente: JSON.parse(corpo).termo === 'ana@exemplo.com.br' ? { id: ID_FALSO, nome: 'Ana' } : null });
        if (req.method === 'GET' && req.url === `/equipe/v1/clientes/${ID_FALSO}`) return json(200, { conta: { id: ID_FALSO, nome: 'Ana' }, acoes: [] });
        if (req.method === 'POST' && req.url === `/equipe/v1/clientes/${ID_FALSO}/sessoes/encerrar`) {
          const recusa = confirmacaoFalsa(corpo);
          return recusa ? json(recusa.status, recusa.corpo) : json(200, { encerradas: 1 });
        }
        if (req.method === 'POST' && req.url === `/equipe/v1/clientes/${ID_FALSO}/documento`) {
          const recusa = confirmacaoFalsa(corpo);
          return recusa ? json(recusa.status, recusa.corpo) : json(200, { tipo: 'CPF', documento: '123.456.789-09', validoAte: '2030-01-01T00:00:00Z' });
        }
        // PLAN-012 C7: Reembolsos. A decisão responde 202 na primeira vez e 200 na repetição com a mesma chave (como a API de verdade).
        if (req.method === 'GET' && req.url?.startsWith('/equipe/v1/reembolsos?')) return json(200, { itens: [], contagens: { paraDecidir: 0, emAnalise: 0, decididos: 0, vencidos: 0 }, proximoCursor: null });
        if (req.method === 'GET' && req.url === '/equipe/v1/reembolsos/7') return json(200, { id: 7, situacao: 'em_analise', aba: 'para_decidir', motivosRecusa: [] });
        if (req.method === 'POST' && req.url === '/equipe/v1/reembolsos/7/decisao') {
          const recusa = confirmacaoFalsa(corpo);
          if (recusa) return json(recusa.status, recusa.corpo);
          const chave = String(req.headers['idempotency-key'] ?? '');
          const vistas = chavesFalsa.get(chave) ?? 0;
          chavesFalsa.set(chave, vistas + 1);
          return vistas === 0 ? json(202, { codigo: 'nao_confirmado' }) : json(200, { pedido: { id: 7, situacao: 'aprovado' } });
        }
        // PLAN-014 C5: Auditoria (D-16). A lista devolve uma linha com `<script>` no motivo; a conferência devolve íntegra com carimbo.
        if (req.method === 'GET' && req.url === '/equipe/v1/auditoria/opcoes') return json(200, { pessoas: [{ id: 'p_1', nome: 'Ana', papel: 'admin', removida: false }], acoes: [{ id: 'ver_ficha', rotulo: 'Abriu a ficha' }] });
        if (req.method === 'GET' && req.url?.startsWith('/equipe/v1/auditoria?')) return json(200, { itens: [{ id: 9, quando: '2026-12-09T15:30:00Z', pessoa: null, acao: 'ver_ficha', acaoRotulo: 'Abriu a ficha', alvo: { tipo: 'conta', id: ID_FALSO }, motivo: '<script>x</script>' }], proximo: 9 });
        if (req.method === 'POST' && req.url === '/equipe/v1/auditoria/cadeia') return json(200, { situacao: 'integra', linhasConferidas: 9, primeiraLinha: { id: 1, quando: '2026-12-01T10:00:00Z' }, ultimaLinha: { id: 9, quando: '2026-12-09T15:30:00Z' }, carimbo: '9-0123456789abcdef' });
        // PLAN-014 C9 (D-12): troca de área. Age como a API de verdade: o bilhete é de uso único (a segunda vez, 403 `troca_recusada`, o mesmo
        // texto de qualquer recusa), o destino fora da lista é 422, e a URL devolvida é a da origem da área de destino com o bilhete no fragmento.
        if (req.method === 'POST' && req.url === '/equipe/v1/sessao/area') {
          let destino: unknown;
          try {
            destino = JSON.parse(corpo).destino;
          } catch {
            destino = undefined;
          }
          if (destino !== 'suporte' && destino !== 'admin') return json(422, { detail: { codigo: 'validacao', mensagem: 'Confira os dados enviados.' } });
          const bilhete = `b${bilhetesFalsa.size}_${'x'.repeat(40)}`;
          bilhetesFalsa.set(bilhete, destino);
          return json(200, { bilhete, url: `${ORIGENS_FALSAS[destino]}/equipe/entrar/area#b=${bilhete}` });
        }
        if (req.method === 'POST' && req.url === '/equipe/v1/sessao/area/resgate') {
          let bilhete: unknown;
          try {
            bilhete = JSON.parse(corpo).bilhete;
          } catch {
            bilhete = undefined;
          }
          if (typeof bilhete !== 'string' || !/^[A-Za-z0-9_-]{1,64}$/.test(bilhete)) return json(422, { detail: { codigo: 'validacao', mensagem: 'Confira os dados enviados.' } });
          const destino = bilhetesFalsa.get(bilhete);
          bilhetesFalsa.delete(bilhete);
          if (!destino) return json(403, { detail: { codigo: 'troca_recusada', mensagem: 'Não deu para abrir esta área. Entre de novo.' } });
          return json(200, { id: 1, nome: 'Ana', papel: 'admin', area: destino, expira_em: 4102444800, ociosa_ate: 4102444800 });
        }
        return json(404, { detail: { codigo: 'nao_achei', mensagem: 'Sem esta rota.' } });
      });
    });
    falsa.once('error', reject);
    falsa.listen(0, HOST, () => {
      baseFalsa = `http://${HOST}:${(falsa!.address() as net.AddressInfo).port}`;
      resolve();
    });
  });
}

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
  await subirApiFalsa();
  const env: NodeJS.ProcessEnv = { ...process.env, ASTRO_TELEMETRY_DISABLED: '1', PUBLIC_EQUIPE_API_URL: baseFalsa };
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
  falsa?.close();
  const f = filho;
  if (!f || f.exitCode !== null) return;
  const saiu = new Promise<void>((resolve) => f.once('exit', () => resolve()));
  // No Windows, kill() não derruba os netos: encerra a árvore.
  if (process.platform === 'win32' && f.pid) spawnSync('taskkill', ['/pid', String(f.pid), '/T', '/F'], { stdio: 'ignore' });
  else f.kill('SIGTERM');
  await Promise.race([saiu, new Promise((r) => setTimeout(r, 10_000))]);
});

const pegar = (caminho: string) => fetch(`${base}${caminho}`, { redirect: 'manual' });
const SEM_SENHA = /type\s*=\s*["']?password/i;

test('modo real: o servidor sobe só em 127.0.0.1 e a moldura marca data-real', async () => {
  assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
  const h = await (await pegar('/equipe/clientes')).text();
  assert.match(h, /data-real/, 'a moldura não entrou em modo real');
});

for (const { padrao } of ROTAS_EQUIPE) {
  test(`modo real: ${padrao} não tem campo de senha (type="password"), salvo /equipe/entrar`, async () => {
    const r = await pegar(padrao);
    const h = await r.text();
    assert.equal(r.status, 200, `status ${r.status} em ${padrao}`);
    if (padrao === '/equipe/entrar') return assert.match(h, SEM_SENHA, 'controle: a tela de entrar precisa ter o campo de senha');
    assert.doesNotMatch(h, SEM_SENHA, `${padrao}: campo de senha fora da tela de entrar`);
    assert.doesNotMatch(h, /data-eq-codigo|name="senha"/i, `${padrao}: campo de senha ou código`);
  });
}

// Nota: com sessão real a visão é sempre "suporte" (Q-P5) e nenhuma tela ainda pede reautenticação real; os diálogos só
// aparecem no HTML quando a tela abre uma ficha ou um pedido. O texto do aviso e o botão desligado são provados no teste
// estático (equipe-reauth-real.test.ts); aqui vale o que sai de fato no HTML de cada rota.
test('modo real: nenhuma rota traz o formulário de reautenticação de exemplo nem a nota do código de exemplo', async () => {
  for (const { padrao } of ROTAS_EQUIPE) {
    const h = await (await pegar(padrao)).text();
    assert.doesNotMatch(h, /data-eq-reauth(?!-real)/, `${padrao}: formulário de reautenticação de exemplo`);
    assert.ok(!h.includes('Neste exemplo vale o código'), `${padrao}: nota do código de exemplo no modo real`);
  }
});

// Reforço do orquestrador (C0): /equipe/componentes não usa a moldura; com sessão real o diálogo de reautenticação dela
// aparece no HTML e precisa mostrar o aviso, sem campo (aqui o aviso é provado no HTML, não só no teste estático).
test('modo real: /equipe/componentes mostra o aviso "ainda não está ligada" e o Confirmar desligado', async () => {
  const h = await (await pegar('/equipe/componentes')).text();
  assert.match(h, /data-eq-reauth-real/);
  assert.ok(h.includes('A confirmação com senha ainda não está ligada nesta tela.'));
  assert.match(h, /<button type="submit" class="eq-bt principal" disabled[^>]*>Confirmar<\/button>/);
});

test('controle: a regra pega um type="PASSWORD" escrito em maiúsculas ou sem aspas', () => {
  assert.match('<input type="PASSWORD">', SEM_SENHA);
  assert.match('<input type=password>', SEM_SENHA);
});

// ---- PLAN-012 C4: telas de Clientes ligadas à API (o desenho no navegador é conferido à mão, no ponto P1) -----------------

const EXEMPLOS = ['Helena Barros', 'cli_4d81a2', 'helena.barros@exemplo.com.br', '123.456.789-00', 'data-eq-documento-valor', 'Cliente de exemplo aberto', 'Só nesta maquete'];

for (const caminho of ['/equipe/clientes', '/equipe/admin/clientes']) {
  test(`modo real: ${caminho} não traz dado de exemplo e traz a faixa, os modelos e o esqueleto da tela real`, async () => {
    const h = await (await pegar(caminho)).text();
    for (const e of EXEMPLOS) assert.ok(!h.includes(e), `${caminho}: dado de exemplo "${e}" no HTML`);
    assert.match(h, /data-eq-clientes-real/);
    assert.match(h, /<template[^>]*data-eq-real-ficha/);
    assert.match(h, /<template[^>]*data-eq-modelo-resultado/);
    assert.ok(h.includes('Sessão real.') && h.includes('mostra dados reais da API'), 'faixa da tela real');
    assert.ok(!h.includes('O conteúdo das telas ainda é de exemplo'), 'faixa de exemplo numa tela real');
    assert.doesNotMatch(h, SEM_SENHA);
    assert.doesNotMatch(h, /data-eq-demo/, 'formulário de exemplo numa tela real');
    // Falha fechada: menu e barra inferior nascem escondidos e só abrem pelo /eu.
    assert.match(h, /<li[^>]*data-eq-menu-acao="[a-z_]+"[^>]*hidden/);
  });
}

// ---- PLAN-012 C7: tela de Reembolsos ligada à API (o desenho no navegador é conferido à mão, no ponto P2) -------------------------------

const EXEMPLOS_REEMBOLSOS = ['Marina Costa', 'Paulo Reis', 'Lúcia Ferraz', 'cli_8a41c7', 'data-eq-rb-card', 'rb-reauth', 'O cliente vai ler:', 'Sem foto de uso', 'Outro pedido com o mesmo CPF/CNPJ', 'Fazer oferta'];

test('modo real: /equipe/reembolsos não traz dado de exemplo e traz a faixa, os 4 modelos, os diálogos e o aviso "Decida no computador."', async () => {
  const r = await pegar('/equipe/reembolsos');
  assert.equal(r.status, 200);
  const h = await r.text();
  for (const e of EXEMPLOS_REEMBOLSOS) assert.ok(!h.includes(e), `dado de exemplo "${e}" no HTML`);
  assert.match(h, /data-eq-reembolsos-real/);
  assert.equal((h.match(/<template(?=[\s>])/g) ?? []).length >= 4, true);
  for (const t of ['data-eq-real-estado', 'data-eq-real-pedido', 'data-eq-real-detalhe', 'data-eq-modelo-resultado']) assert.match(h, new RegExp(`<template[^>]*${t}`), t);
  assert.ok(h.includes('rbr-dlg-decisao') && h.includes('rbr-dlg-reauth'));
  assert.ok(h.includes('Conferir de novo') && h.includes('Decida no computador.'));
  assert.ok(h.includes('Sessão real.') && h.includes('mostra dados reais da API'), 'faixa da tela real');
  assert.ok(!h.includes('O conteúdo das telas ainda é de exemplo'), 'faixa de exemplo numa tela real');
  assert.doesNotMatch(h, SEM_SENHA);
  assert.doesNotMatch(h, /data-eq-demo|data-eq-reauth(?!-real)/, 'formulário de exemplo numa tela real');
  assert.match(h, /<li[^>]*data-eq-menu-acao="ver_reembolsos"[^>]*hidden/, 'o menu de Reembolsos nasce escondido e só abre pelo /eu');
});

test('modo real: /equipe/reembolsos não tem nenhum botão de decidir no HTML do servidor (eles só existem no navegador, por largura)', async () => {
  const h = await (await pegar('/equipe/reembolsos')).text();
  assert.doesNotMatch(h, /Aprovar e estornar|data-eq-abrir="rb-/);
  assert.equal((h.match(/data-rbr-botao/g) ?? []).length, 0, 'botão de decidir já no HTML');
});

// ---- PLAN-014 C5: tela de Auditoria ligada à API (o desenho no navegador é conferido à mão, no ponto P3) ---------------------------------

const EXEMPLOS_AUDITORIA = ['aud-tab', 'aud-reauth', 'aud-dlg-csv', 'Exportar CSV', 'Cadeia conferida', 'data-eq-aud-cadeia', 'data-eq-aud-csv', 'Linhas no registro', 'Registro de auditoria da equipe: exemplo'];

test('modo real: /equipe/admin/auditoria renderiza a tela real, sem dado de exemplo, sem exportação e sem IP, aparelho ou hash', async () => {
  const r = await pegar('/equipe/admin/auditoria');
  assert.equal(r.status, 200);
  const h = await r.text();
  assert.match(h, /data-eq-auditoria-real/, 'não montou a tela real');
  for (const e of EXEMPLOS_AUDITORIA) assert.ok(!h.includes(e), `maquete ou dado de exemplo "${e}" no HTML`);
  for (const marca of ['data-aud="filtros"', 'data-aud="pessoa"', 'data-aud="acao"', 'data-aud="de"', 'data-aud="ate"', 'data-aud="cadeia"', 'data-aud="mais"', 'Conferir a cadeia']) assert.ok(h.includes(marca), marca);
  assert.match(h, /<template[^>]*data-eq-real-estado/);
  assert.match(h, /role="status"/);
  assert.doesNotMatch(h, SEM_SENHA);
  assert.doesNotMatch(h, /data-eq-demo|data-eq-reauth(?!-real)/, 'formulário de exemplo numa tela real');
  assert.ok(!h.includes('<script>x</script>'), 'texto da API no HTML do servidor');
  assert.ok(h.includes('Sessão real.') && h.includes('mostra dados reais da API'), 'faixa da tela real');
  assert.match(h, /<li[^>]*data-eq-menu-acao="equipe_auditoria_seguranca_painel"[^>]*hidden/, 'o menu de Auditoria nasce escondido e só abre pelo /eu');
});

test('modo real: as outras telas seguem com a faixa "conteúdo de exemplo"', async () => {
  const h = await (await pegar('/equipe/chamados')).text();
  assert.ok(h.includes('O conteúdo das telas ainda é de exemplo'));
});

test('modo real: o servidor das páginas nunca falou com a API (quem fala é o navegador)', () => {
  assert.equal(pedidosFalsa.length, 0, `a API falsa recebeu: ${JSON.stringify(pedidosFalsa)}`);
});

test('equipe-api contra um servidor HTTP de verdade: busca pelo corpo, ficha e encerrar sessões', async () => {
  const api = await import('../../src/scripts/equipe-api.ts');
  const sem = () => false;
  const achou = await api.buscarCliente(baseFalsa, 'ana@exemplo.com.br', fetch, sem);
  assert.ok(achou.ok && achou.dados.cliente?.id === ID_FALSO);
  const nada = await api.buscarCliente(baseFalsa, 'ninguem@exemplo.com.br', fetch, sem);
  assert.ok(nada.ok && nada.dados.cliente === null);
  const ficha = await api.fichaCliente(baseFalsa, ID_FALSO, fetch, sem);
  assert.ok(ficha.ok && ficha.dados.conta?.nome === 'Ana');
  const enc = await api.encerrarSessoes(baseFalsa, ID_FALSO, 'Pedido do cliente', conf('111111'), fetch, sem);
  assert.ok(enc.ok && enc.dados.encerradas === 1);
  assert.ok(pedidosFalsa.every((p) => !p.url.includes('@') && !p.url.includes('ana')), 'e-mail na URL');
  const busca = pedidosFalsa.filter((p) => p.url.endsWith('/clientes/busca'));
  assert.equal(busca.length, 2);
  assert.equal(JSON.parse(busca[0].corpo).termo, 'ana@exemplo.com.br');
  const re = await api.reautenticar(baseFalsa, { senha: 'x', codigo: '123456' }, fetch, sem);
  assert.ok(!re.ok && re.erro.status === 404);
  const caida = await api.encerrarSessoes('http://127.0.0.1:9', ID_FALSO, 'Pedido do cliente', conf('111112'), fetch, sem);
  assert.ok(!caida.ok && caida.erro.codigo === 'nao_confirmado');
});

test('equipe-api contra um servidor HTTP de verdade: fila, detalhe e a decisão com a mesma Idempotency-Key ("Conferir de novo")', async () => {
  const api = await import('../../src/scripts/equipe-api.ts');
  const sem = () => false;
  const fila = await api.filaReembolsos(baseFalsa, { aba: 'para_decidir', vencido: true }, fetch, sem);
  assert.ok(fila.ok && Array.isArray(fila.dados.itens));
  const det = await api.detalheReembolso(baseFalsa, 7, fetch, sem);
  assert.ok(det.ok && det.dados.id === 7);
  const chave = api.novaChaveDeDecisao();
  const corpo = { acao: 'aprovar' as const, motivo: 'Dentro do prazo' };
  const a = await api.decidirReembolso(baseFalsa, 7, { ...corpo, confirmacao: conf('222222') }, chave, fetch, sem);
  assert.ok(!a.ok && a.erro.codigo === 'nao_confirmado' && a.erro.status === 202, 'a primeira resposta é 202');
  const b = await api.decidirReembolso(baseFalsa, 7, { ...corpo, confirmacao: conf('333333') }, chave, fetch, sem);
  assert.ok(b.ok && b.dados.pedido?.situacao === 'aprovado', 'a repetição com a mesma chave conclui');
  const outra = await api.decidirReembolso(baseFalsa, 7, { ...corpo, confirmacao: conf('444444') }, api.novaChaveDeDecisao(), fetch, sem);
  assert.ok(!outra.ok && outra.erro.codigo === 'nao_confirmado', 'um diálogo novo tem outra chave');
  assert.equal(chavesFalsa.get(chave), 2);
  assert.equal(chavesFalsa.size, 2);
  const posts = pedidosFalsa.filter((p) => p.url.endsWith('/decisao'));
  assert.equal(posts.length, 3, 'a API falsa recebeu exatamente 3 POSTs: nada repete sozinho');
  assert.ok(pedidosFalsa.every((p) => !p.url.includes('Dentro') && !p.url.includes('motivo')), 'texto digitado na URL');
});

test('equipe-api contra um servidor HTTP de verdade: opções, lista por keyset (`antes`) e conferência da cadeia (POST `{}`)', async () => {
  const api = await import('../../src/scripts/equipe-api.ts');
  const sem = () => false;
  const antes = pedidosFalsa.length;
  const op = await api.opcoesAuditoria(baseFalsa, fetch, sem);
  assert.ok(op.ok && op.dados.pessoas?.[0]?.id === 'p_1');
  const p1 = await api.listarAuditoria(baseFalsa, { acao: 'ver_ficha', cliente: ID_FALSO }, undefined, fetch, sem);
  assert.ok(p1.ok && p1.dados.proximo === 9 && p1.dados.itens?.[0]?.motivo === '<script>x</script>');
  const p2 = await api.listarAuditoria(baseFalsa, { acao: 'ver_ficha', cliente: ID_FALSO }, 9, fetch, sem);
  assert.ok(p2.ok);
  const c = await api.conferirCadeia(baseFalsa, fetch, sem);
  assert.ok(c.ok && c.dados.situacao === 'integra' && c.dados.carimbo === '9-0123456789abcdef');
  const meus = pedidosFalsa.slice(antes);
  assert.deepEqual(meus.map((x) => `${x.metodo} ${x.url}`), [
    'GET /equipe/v1/auditoria/opcoes',
    `GET /equipe/v1/auditoria?acao=ver_ficha&cliente=${ID_FALSO}`,
    `GET /equipe/v1/auditoria?acao=ver_ficha&cliente=${ID_FALSO}&antes=9`,
    'POST /equipe/v1/auditoria/cadeia',
  ]);
  assert.equal(meus[3].corpo, '{}');
  const ruim = await api.listarAuditoria(baseFalsa, { pessoa: 'a b' }, undefined, fetch, sem);
  assert.ok(!ruim.ok && ruim.erro.codigo === 'consulta_invalida');
  assert.equal(pedidosFalsa.length, antes + 4, 'consulta inválida saiu pela rede');
});

test('D-15 contra um servidor HTTP de verdade: a confirmação vai no corpo; sem ela, 403 reautenticar; senha errada, 403 confirmacao_recusada; o mesmo código, 409 codigo_repetido', async () => {
  const api = await import('../../src/scripts/equipe-api.ts');
  const sem = () => false;
  const antes = pedidosFalsa.length;
  const doc = await api.documentoCliente(baseFalsa, ID_FALSO, 'Pedido do cliente', conf('555551'), fetch, sem);
  assert.ok(doc.ok && doc.dados.documento === '123.456.789-09');
  // Código repetido com a senha certa: a mensagem da API chega inteira e o status é 409 (não é "Não confirmado" nem erro de sessão).
  const repetido = await api.documentoCliente(baseFalsa, ID_FALSO, 'Pedido do cliente', conf('555551'), fetch, sem);
  assert.ok(!repetido.ok && repetido.erro.status === 409 && repetido.erro.codigo === 'codigo_repetido');
  assert.equal(repetido.erro.mensagem, 'Este código já foi usado. Espere o próximo código do app.');
  // Senha errada: 403 com o texto único (não 401, para a tela não achar que a sessão caiu).
  const errada = await api.encerrarSessoes(baseFalsa, ID_FALSO, 'Conta em risco', conf('555552', 'outra-senha'), fetch, sem);
  assert.ok(!errada.ok && errada.erro.status === 403 && errada.erro.codigo === 'confirmacao_recusada' && errada.erro.mensagem === 'Senha ou código incorretos.');
  // O código seguinte, certo, passa.
  const certa = await api.encerrarSessoes(baseFalsa, ID_FALSO, 'Conta em risco', conf('555553'), fetch, sem);
  assert.ok(certa.ok && certa.dados.encerradas === 1);
  // Decisão sem confirmação: mesmo 403 `reautenticar` de antes (a API nunca decide sem ela).
  const sem_ = await api.decidirReembolso(baseFalsa, 7, { acao: 'aprovar', motivo: 'Dentro do prazo' }, api.novaChaveDeDecisao(), fetch, sem);
  assert.ok(!sem_.ok && sem_.erro.status === 403 && sem_.erro.codigo === 'reautenticar');
  const meus = pedidosFalsa.slice(antes);
  assert.equal(meus.length, 5);
  assert.ok(meus.every((p) => !p.url.includes(SENHA_FALSA) && !p.url.includes('555') && !p.url.includes('?')), 'senha ou código na URL');
  for (const p of meus.slice(0, 4)) {
    const c = JSON.parse(p.corpo).confirmacao;
    assert.deepEqual(Object.keys(c).sort(), ['codigo', 'senha'], 'a confirmação leva só senha e código');
  }
  assert.equal(JSON.parse(meus[4].corpo).confirmacao, undefined);
});

// ---- PLAN-014 C9 (D-12): um login, duas áreas -------------------------------------------------------------------------------

test('D-12 contra um servidor HTTP de verdade: pedir o bilhete, validar a origem do endereço e resgatar uma vez só', async () => {
  const api = await import('../../src/scripts/equipe-api.ts');
  const area = await import('../../src/scripts/equipe/troca-area.ts');
  const antes = pedidosFalsa.length;
  const r = await area.escolherArea(baseFalsa, 'suporte', 'admin', ORIGENS_FALSAS);
  assert.equal(r.tipo, 'ir');
  if (r.tipo !== 'ir') return;
  assert.ok(r.para.startsWith(`${ORIGENS_FALSAS.admin}/equipe/entrar/area#b=`), r.para);
  const bilhete = area.lerBilhete(r.para.slice(r.para.indexOf('#')));
  assert.ok(bilhete);
  // Resgate: a sessão nasce na área do bilhete; a segunda vez, o mesmo texto único.
  const ok = await area.abrirComBilhete({ hash: `#b=${bilhete}`, endereco: '/equipe/entrar/area', substituir: () => {}, base: baseFalsa });
  assert.deepEqual(ok, { tipo: 'ok', home: '/equipe/admin/painel' });
  const de_novo = await api.resgatarBilhete(baseFalsa, bilhete!);
  assert.ok(!de_novo.ok && de_novo.erro.status === 403 && de_novo.erro.codigo === 'troca_recusada');
  // Entrar na área atual não chama a API; destino fora da lista nem sai da máquina.
  const mesma = await area.escolherArea(baseFalsa, 'admin', 'admin', ORIGENS_FALSAS);
  assert.deepEqual(mesma, { tipo: 'ir', para: '/equipe/admin/painel' });
  const fora = await api.pedirTrocaDeArea(baseFalsa, 'financeiro' as never);
  assert.ok(!fora.ok);
  // O bilhete só viaja no corpo: nenhuma URL pedida o contém, nenhum pedido leva consulta.
  const meus = pedidosFalsa.slice(antes);
  assert.equal(meus.length, 3, JSON.stringify(meus.map((p) => p.url)));
  assert.deepEqual(meus.map((p) => `${p.metodo} ${p.url}`), ['POST /equipe/v1/sessao/area', 'POST /equipe/v1/sessao/area/resgate', 'POST /equipe/v1/sessao/area/resgate']);
  assert.ok(meus.every((p) => !p.url.includes(bilhete!) && !p.url.includes('?')), 'bilhete ou consulta na URL');
  assert.deepEqual(JSON.parse(meus[0].corpo), { destino: 'admin' });
  assert.deepEqual(JSON.parse(meus[1].corpo), { bilhete });
});

test('D-12 contra um servidor HTTP de verdade: sem a origem de destino na configuração, o endereço da API não é seguido', async () => {
  const area = await import('../../src/scripts/equipe/troca-area.ts');
  const r = await area.escolherArea(baseFalsa, 'suporte', 'admin', { suporte: ORIGENS_FALSAS.suporte, admin: null });
  assert.deepEqual(r, { tipo: 'erro', mensagem: 'Não deu para abrir esta área. Entre de novo.', semSessao: false });
  const outra = await area.escolherArea(baseFalsa, 'suporte', 'admin', { suporte: ORIGENS_FALSAS.suporte, admin: 'http://127.0.0.1:4999' });
  assert.equal(outra.tipo, 'erro');
});

test('modo real: a página de resgate abre sem campo de senha, sem bilhete no HTML e com o caminho de volta para entrar', async () => {
  const h = await (await pegar('/equipe/entrar/area')).text();
  assert.match(h, /<h1[^>]*>Abrindo a área<\/h1>/);
  assert.match(h, /data-status/);
  assert.match(h, /href="\/equipe\/entrar"/);
  assert.doesNotMatch(h, SEM_SENHA);
  assert.ok(!h.includes('#b='), 'fragmento de bilhete no HTML da página');
  // O fragmento nem chega ao servidor das páginas; mesmo assim, uma consulta com "b=" não é repetida na página.
  const h2 = await (await pegar('/equipe/entrar/area?b=SEGREDO_NA_CONSULTA')).text();
  assert.ok(!h2.includes('SEGREDO_NA_CONSULTA'), 'a consulta foi repetida na página');
});

test('modo real: a escolha de área nasce escondida em /equipe/entrar e "Trocar de área" nasce escondido na moldura; "Sair" avisa das duas áreas', async () => {
  const e = await (await pegar('/equipe/entrar')).text();
  assert.match(e, /<div[^>]*class="[^"]*ent-escolha[^"]*"[^>]*data-escolha[^>]*hidden/);
  assert.match(e, /data-escolher="suporte"[^>]*>Suporte</);
  assert.match(e, /data-escolher="admin"[^>]*>Administração</);
  const m = await (await pegar('/equipe/clientes')).text();
  assert.match(m, /<button[^>]*data-trocar-area[^>]*hidden[^>]*>[\s\S]*?Trocar de área<\/span>/);
  assert.match(m, /data-sair[^>]*title="Sair encerra as áreas abertas com este login\."|title="Sair encerra as áreas abertas com este login\."[^>]*data-sair/);
});
