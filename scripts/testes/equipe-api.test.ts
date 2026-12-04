// Front da equipe com a API real (PLAN-010 F1-T9, RF-20, DN-11). Rodar: npm run test:site. Sem rede: `fetch` é simulado.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  urlBase,
  modoReal,
  lerErro,
  montarLogin,
  codigoValido,
  entrar,
  sair,
  eu,
  MSG_MUITAS_TENTATIVAS,
  MSG_SEM_REDE,
} from '../../src/scripts/equipe-api.ts';

const ler = (c: string) => readFileSync(new URL(`../../${c}`, import.meta.url), 'utf8');
const BASE = 'http://localhost:8001';

type Chamada = { url: string; init: RequestInit };
function falso(status: number, corpo?: unknown, registro: Chamada[] = []) {
  const f = (async (url: string | URL, init: RequestInit = {}) => {
    registro.push({ url: String(url), init });
    return new Response(corpo === undefined ? null : JSON.stringify(corpo), {
      status,
      headers: corpo === undefined ? {} : { 'content-type': 'application/json' },
    });
  }) as typeof fetch;
  return f;
}

test('urlBase: vazio, só espaços ou esquema estranho = sem API (maquete)', () => {
  assert.equal(urlBase(undefined), null);
  assert.equal(urlBase(''), null);
  assert.equal(urlBase('   '), null);
  assert.equal(urlBase('javascript:alert(1)'), null);
  assert.equal(urlBase('ftp://x'), null);
  assert.equal(urlBase('não é url'), null);
});

test('urlBase: aceita http(s) e tira a barra final e o caminho', () => {
  assert.equal(urlBase('http://localhost:8001'), 'http://localhost:8001');
  assert.equal(urlBase('http://localhost:8001/'), 'http://localhost:8001');
  assert.equal(urlBase(' https://api.exemplo.com.br/x '), 'https://api.exemplo.com.br');
});

test('modoReal só com URL válida', () => {
  assert.equal(modoReal(undefined), false);
  assert.equal(modoReal(''), false);
  assert.equal(modoReal(BASE), true);
});

test('lerErro: formato {detail:{codigo,mensagem}} da API da equipe', () => {
  const e = lerErro(401, { detail: { codigo: 'credenciais', mensagem: 'E-mail, senha ou código incorretos.' } });
  assert.deepEqual(e, { status: 401, codigo: 'credenciais', mensagem: 'E-mail, senha ou código incorretos.', muitasTentativas: false });
});

test('lerErro: corpo desconhecido, texto ou nulo vira mensagem padrão sem vazar o corpo', () => {
  for (const corpo of [null, undefined, 'boom', 42, { detail: 'texto' }, { detail: [{ msg: 'x' }] }, { detail: { codigo: 1 } }]) {
    const e = lerErro(500, corpo);
    assert.equal(e.status, 500);
    assert.match(e.mensagem, /^Não conseguimos concluir agora\./);
    assert.ok(!JSON.stringify(e).includes('boom'));
  }
});

test('lerErro: 429 usa mensagem genérica, ignora o texto e qualquer tempo da API', () => {
  const e = lerErro(429, { detail: { codigo: 'limite', mensagem: 'Tente em 842 segundos.' } });
  assert.equal(e.muitasTentativas, true);
  assert.equal(e.mensagem, MSG_MUITAS_TENTATIVAS);
  assert.doesNotMatch(e.mensagem, /\d/);
});

test('codigoValido: exatamente 6 algarismos ASCII', () => {
  assert.equal(codigoValido('123456'), true);
  for (const c of ['12345', '1234567', '12345a', '١٢٣٤٥٦', ' 123456', '']) assert.equal(codigoValido(c), false, c);
});

test('montarLogin: código do app XOR recuperação, nunca os dois', () => {
  assert.deepEqual(montarLogin({ email: ' Ana@x.com ', senha: 's', codigo: '123456' }), { email: 'Ana@x.com', senha: 's', codigo: '123456' });
  assert.deepEqual(montarLogin({ email: 'a@x.com', senha: 's', recuperacao: ' ABCD-EFGH ' }), { email: 'a@x.com', senha: 's', recuperacao: 'ABCD-EFGH' });
  assert.throws(() => montarLogin({ email: 'a@x.com', senha: 's' }));
  assert.throws(() => montarLogin({ email: 'a@x.com', senha: 's', codigo: '123456', recuperacao: 'X' }));
});

test('entrar: POST em /equipe/v1/sessao, JSON, credentials include, uma só requisição', async () => {
  const reg: Chamada[] = [];
  const sessao = { id: 1, nome: 'Ana', papel: 'admin', area: 'admin', expira_em: 10, ociosa_ate: 5 };
  const r = await entrar(BASE, { email: 'a@x.com', senha: 'segredo', codigo: '123456' }, falso(200, sessao, reg));
  assert.equal(reg.length, 1);
  assert.equal(reg[0].url, `${BASE}/equipe/v1/sessao`);
  assert.equal(reg[0].init.method, 'POST');
  assert.equal(reg[0].init.credentials, 'include');
  assert.equal((reg[0].init.headers as Record<string, string>)['content-type'], 'application/json');
  assert.deepEqual(JSON.parse(String(reg[0].init.body)), { email: 'a@x.com', senha: 'segredo', codigo: '123456' });
  assert.equal(r.ok, true);
  if (r.ok) assert.equal(r.dados.nome, 'Ana');
});

test('entrar: devolve codigos_restantes quando a API manda (login com recuperação)', async () => {
  const r = await entrar(BASE, { email: 'a@x.com', senha: 's', recuperacao: 'ABCD' }, falso(200, { id: 1, nome: 'A', papel: 'suporte', area: 'suporte', expira_em: 1, ociosa_ate: 1, codigos_restantes: 7 }));
  assert.equal(r.ok && r.dados.codigos_restantes, 7);
});

test('entrar: erro 401 traz detail.mensagem e não ecoa a senha', async () => {
  const r = await entrar(BASE, { email: 'a@x.com', senha: 'segredo-unico', codigo: '123456' }, falso(401, { detail: { codigo: 'credenciais', mensagem: 'Dados incorretos.' } }));
  assert.equal(r.ok, false);
  if (!r.ok) {
    assert.equal(r.erro.mensagem, 'Dados incorretos.');
    assert.ok(!JSON.stringify(r.erro).includes('segredo-unico'));
  }
});

test('entrar: 429 e falha de rede', async () => {
  const a = await entrar(BASE, { email: 'a@x.com', senha: 's', codigo: '123456' }, falso(429, { detail: { codigo: 'x', mensagem: 'em 60 s' } }));
  assert.ok(!a.ok && a.erro.muitasTentativas && a.erro.mensagem === MSG_MUITAS_TENTATIVAS);
  const b = await entrar(BASE, { email: 'a@x.com', senha: 's', codigo: '123456' }, (async () => {
    throw new TypeError('fetch failed');
  }) as typeof fetch);
  assert.ok(!b.ok && b.erro.status === 0 && b.erro.mensagem === MSG_SEM_REDE);
});

test('sair: DELETE com credentials include; 204 é sucesso', async () => {
  const reg: Chamada[] = [];
  const r = await sair(BASE, falso(204, undefined, reg));
  assert.equal(reg[0].url, `${BASE}/equipe/v1/sessao`);
  assert.equal(reg[0].init.method, 'DELETE');
  assert.equal(reg[0].init.credentials, 'include');
  assert.equal(r.ok, true);
});

test('eu: GET /equipe/v1/eu; 401 vira erro com status 401', async () => {
  const reg: Chamada[] = [];
  const ok = await eu(BASE, falso(200, { id: 1, nome: 'Ana', papel: 'financeiro', area: 'suporte', expira_em: 1, ociosa_ate: 1, reauth_ate: null, acoes: ['a'] }, reg));
  assert.equal(reg[0].url, `${BASE}/equipe/v1/eu`);
  assert.equal(reg[0].init.credentials, 'include');
  assert.ok(ok.ok && ok.dados.papel === 'financeiro');
  const no = await eu(BASE, falso(401, { detail: { codigo: 'sem_sessao', mensagem: 'Entre de novo.' } }));
  assert.ok(!no.ok && no.erro.status === 401);
});

test('entrar.astro: sem "chave física" (D-07); campos acessíveis; erro em role="alert"', () => {
  const t = ler('src/equipe/paginas/entrar.astro');
  assert.doesNotMatch(t, /chave f[ií]sica/i);
  assert.match(t, /autocomplete="username"/);
  assert.match(t, /autocomplete="current-password"/);
  assert.match(t, /autocomplete="one-time-code"/);
  assert.match(t, /inputmode="numeric"/);
  assert.match(t, /pattern="\[0-9\]\{6\}"/);
  assert.match(t, /role="alert"/);
  assert.match(t, /equipe-api/);
});

test('docs/design-equipe.md: sem "chave física obrigatória"', () => {
  assert.doesNotMatch(ler('docs/design-equipe.md'), /chave f[ií]sica obrigat/i);
});

// Alterado por decisão do dono em 04/12/2026 (Q-P3 vale mais que §9 e §11.3 do PLAN-011): "Ver como" deixou de ser um
// <select> com localStorage e virou `?como=` validado no servidor de dev. Este teste agora guarda o que continua valendo
// (formulários de demonstração, modo real) e proíbe o papel guardado no navegador. Os outros testes deste arquivo não mudaram.
test('maquete sem a URL: "Ver como" por ?como= (sem papel no navegador); modo real segue e esconde "Ver como"', async () => {
  const { listar } = await import('./equipe-util.ts');
  const l = ler('src/layouts/Equipe.astro');
  assert.match(l, /form\[data-demo\]/);
  assert.match(ler('src/equipe/paginas/entrar.astro'), /data-demo/);
  assert.match(l, /modoReal\(/);
  // Nenhum papel no navegador: a chave antiga não existe e a moldura e os scripts da equipe não escrevem papel em storage.
  assert.doesNotMatch(l, /equipe-papel|data-papel-sel/);
  assert.doesNotMatch(l, /localStorage|sessionStorage/);
  for (const f of listar('src/scripts/equipe', /\.ts$/)) {
    const s = ler(f);
    assert.doesNotMatch(s, /equipe-papel/, `${f}: chave antiga`);
    // O único armazenamento é o tema (`of-theme`), em tema.ts.
    if (/localStorage|sessionStorage/.test(s)) assert.equal(f, 'src/scripts/equipe/tema.ts', `${f}: armazenamento fora do tema`);
  }
  assert.doesNotMatch(ler('src/scripts/equipe/tema.ts'), /setItem\([^)]*(papel|como|visao)/);
  // O componente "Ver como" é usado, e só no ramo da maquete: com sessão real ele não é renderizado.
  assert.match(l, /import VerComo from/);
  assert.match(l, /\{!real && \(\s*<div class="eq-faixa-acoes">\s*<VerComo /);
  assert.equal((l.match(/<VerComo\b/g) ?? []).length, 1);
});

test('equipe-api.ts não toca em cookie nem em storage e não guarda segredo', () => {
  const t = ler('src/scripts/equipe-api.ts');
  assert.doesNotMatch(t, /document\.cookie|localStorage|sessionStorage/);
  assert.doesNotMatch(t, /innerHTML/);
});
