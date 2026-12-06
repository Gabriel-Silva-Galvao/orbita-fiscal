// Tela 5, Chamados (PLAN-011): varredura estática, dados por visão e funções puras. Rodar: npm run test:site
// O HTML renderizado (escape do texto hostil, filtros, "sem conta") é conferido em scripts/testes-equipe/equipe-dev.test.ts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, listar, caminhosDeChaves, textosDe, VISOES, AUSENTES_POR_VISAO, semComentarios } from './equipe-util.ts';
import { filtrar, textoContador, avaliarEnvio, RESPOSTA_MAX, MSG_VAZIA } from '../../src/scripts/equipe/chamados.ts';
import { daLista } from '../../src/scripts/equipe/visao.ts';

const PAGINA = 'src/equipe/paginas/chamados.astro';
const SCRIPT = 'src/scripts/equipe/chamados.ts';
// Só comentários de documentação (`/** ... */`): o glob '.../area-suporte/*/chamados.json' contém "/*" e não é comentário.
const dados = (v: string) => JSON.parse(ler(`src/equipe/dados/area-suporte/${v}/chamados.json`));
const textos = () => JSON.parse(ler('src/equipe/dados/comum/chamados-textos.json'));

test('tela 5: há um chamados.json por visão e só esses (mais o texto comum)', () => {
  const achados = listar('src/equipe/dados', /chamados.*\.json$/);
  assert.deepEqual(achados, [...VISOES.map((v) => `src/equipe/dados/area-suporte/${v}/chamados.json`), 'src/equipe/dados/comum/chamados-textos.json'].sort());
});

test('tela 5: o JSON do suporte não tem reembolso (nem chave, nem texto, nem link); financeiro e admin têm o link do pedido', () => {
  const bruto = ler('src/equipe/dados/area-suporte/suporte/chamados.json');
  assert.doesNotMatch(bruto, /reembols/i);
  assert.doesNotMatch(bruto, /"link"/);
  for (const re of AUSENTES_POR_VISAO.suporte) assert.deepEqual(caminhosDeChaves(dados('suporte')).filter((c) => re.test(c)), [], String(re));
  for (const v of ['financeiro', 'admin']) {
    const suspenso = dados(v).chamados.find((c: { conta: string }) => c.conta === 'suspensa');
    assert.match(suspenso.faixa.texto, /Reembolso em análise/);
    assert.equal(suspenso.faixa.link.href, '/equipe/reembolsos');
  }
});

test('tela 5: as 3 visões têm os mesmos chamados; só a faixa da conta suspensa muda', () => {
  const sem = (v: string) => dados(v).chamados.map((c: Record<string, unknown>) => ({ ...c, faixa: undefined }));
  assert.deepEqual(sem('suporte'), sem('financeiro'));
  assert.deepEqual(sem('financeiro'), sem('admin'));
  assert.equal(dados('suporte').chamados.filter((c: { faixa?: unknown }) => c.faixa).length, 1);
});

test('tela 5: filtros fechados com as 5 situações de docs/suporte.md, IA, Responsável e "Sem responsável"', () => {
  for (const v of VISOES) {
    const f = dados(v).filtros;
    assert.deepEqual(f.situacao.map((o: { valor: string }) => o.valor), ['todas', 'aberto', 'em_atendimento', 'aguardando', 'resolvido', 'fechado']);
    assert.deepEqual(f.situacao.slice(1).map((o: { rotulo: string }) => o.rotulo), ['Aberto', 'Em atendimento', 'Aguardando cliente', 'Resolvido', 'Fechado']);
    assert.ok(f.resp.some((o: { valor: string; rotulo: string }) => o.valor === 'sem' && o.rotulo === 'Sem responsável'));
    assert.ok(f.ia.length >= 5);
  }
});

test('tela 5: os dados trazem os casos pedidos (hostil literal, nota interna, anexo, sem conta, conta suspensa, as 5 situações)', () => {
  const d = dados('admin');
  const textosDeMensagens = d.chamados.flatMap((c: { mensagens: { texto: string }[] }) => c.mensagens.map((m) => m.texto));
  assert.ok(textosDeMensagens.includes('<script>alert(1)</script>'));
  assert.ok(textosDeMensagens.some((t: string) => t.startsWith('"><img src=x onerror=')));
  assert.ok(textosDeMensagens.some((t: string) => t.includes('javascript:')));
  assert.ok(d.chamados.some((c: { mensagens: { quem: string }[] }) => c.mensagens.some((m) => m.quem === 'interna')));
  assert.ok(d.chamados.some((c: { mensagens: { anexos?: unknown[] }[] }) => c.mensagens.some((m) => m.anexos?.length)));
  assert.ok(d.chamados.some((c: { conta: string }) => c.conta === 'sem-conta'));
  assert.deepEqual([...new Set(d.chamados.map((c: { situacao: string }) => c.situacao))].sort(), ['aberto', 'aguardando', 'em_atendimento', 'fechado', 'resolvido']);
  for (const m of d.chamados.flatMap((c: { mensagens: { anexos?: { tipo: string }[] }[] }) => c.mensagens.flatMap((x) => x.anexos ?? []))) assert.match(m.tipo, /^(PNG|JPG|PDF)$/);
  for (const c of d.chamados) assert.ok(c.mensagens.every((m: { anexos?: unknown[] }) => (m.anexos?.length ?? 0) <= 3));
});

test('tela 5: o chamado "sem conta" não tem plano nem e-mail fora de @exemplo.com.br, e o canal é e-mail', () => {
  const c = dados('suporte').chamados.find((x: { conta: string }) => x.conta === 'sem-conta');
  assert.equal(c.canal, 'E-mail');
  assert.equal(c.plano, null);
  for (const v of VISOES) for (const e of ler(`src/equipe/dados/area-suporte/${v}/chamados.json`).match(/[\w.+-]+@[\w.-]+/g) ?? []) assert.match(e, /@exemplo\.com\.br$/);
});

test('tela 5: textos comuns: contador de 5.000, anexos PNG/JPG/PDF, 5 MB, 3 por mensagem, PDF nunca abre; estados com código de erro curto', () => {
  const t = textos();
  assert.match(t.anexos.regra, /PNG, JPG ou PDF, até 5 MB cada e 3 por mensagem/);
  assert.match(t.anexos.regra, /PDF nunca abre/);
  assert.equal(t.respostasProntas.length >= 3, true);
  for (const k of ['vazio', 'carregando', 'erro', 'sem-permissao', 'conflito']) assert.ok(t.estados[k].titulo, k);
  assert.equal(RESPOSTA_MAX, 5000);
  assert.equal(textoContador(0), '0/5.000');
  assert.equal(textoContador(1234), '1.234/5.000');
});

test('tela 5: a página não tem #d98a00, hex, script inline, set:html, innerHTML, timer nem rede; um <h1> só vem da moldura', () => {
  const bruto = ler(PAGINA);
  const t = semComentarios(bruto);
  assert.doesNotMatch(bruto, /#d98a00/i);
  assert.deepEqual(bruto.match(/(?<![\w&])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b/g) ?? [], []);
  assert.doesNotMatch(t, /is:inline|set:html|innerHTML|outerHTML|insertAdjacentHTML|document\.write/);
  assert.doesNotMatch(t, /setInterval|setTimeout|requestAnimationFrame|fetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon/);
  assert.doesNotMatch(t, /<h1[\s>]/);
  // O único <script> é o bundle do Astro (sem atributos): só liga o contador e o resultado de exemplo.
  assert.deepEqual(t.match(/<script\b[^>]*>/gi), ['<script>']);
  assert.doesNotMatch(t, /<iframe|<object|<embed/);
});

test('tela 5: o script do navegador só escreve texto (textContent/value) e não usa rede nem timer', () => {
  const t = semComentarios(ler(SCRIPT));
  assert.doesNotMatch(t, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|set:html|eval\(|new Function/);
  assert.doesNotMatch(t, /setInterval|setTimeout|requestAnimationFrame|fetch\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon|localStorage|sessionStorage/);
  assert.match(t, /\.textContent =/);
});

test('tela 5: textarea com rótulo, maxlength 5000 e contador; ações sem efeito são botões type="button"', () => {
  const t = ler(PAGINA);
  assert.match(t, /<label for="ch-texto">Mensagem<\/label>/);
  assert.match(t, /<textarea id="ch-texto"[^>]*maxlength=\{RESPOSTA_MAX\}/);
  assert.match(t, /id="ch-cont"[^>]*data-eq-ch-contador>\{textoContador\(0\)\}/);
  for (const rot of ['Responder', 'Nota interna', 'Marcar resolvido']) assert.match(t, new RegExp(`<button type="button" class="eq-bt[^"]*"[^>]*>${rot}</button>`));
});

test('tela 5: "Nota interna (o cliente não vê)" é texto da página, e o anexo é um item de exemplo (sem iframe/object/embed)', () => {
  const t = ler(PAGINA);
  assert.match(t, /<p class="eq-ch-interna">Nota interna \(o cliente não vê\)<\/p>/);
  assert.match(t, /aria-label="Anexos de exemplo"/);
  assert.match(t, /<button type="button" class="eq-bt" disabled aria-label=\{`Baixar /);
});

test('tela 5: com sessão real o ?estado= de exemplo não vale, e a página importa de equipe-api só `modoReal`', () => {
  const t = semComentarios(ler(PAGINA));
  assert.match(t, /const estado = real \? 'normal' : estadoDe\(/);
  assert.deepEqual([...t.matchAll(/import \{([^}]*)\} from '[^']*equipe-api'/g)].map((m) => m[1].trim()), ['modoReal']);
  assert.equal((t.match(/equipe-api/g) ?? []).length, 1);
});

test('tela 5: o JSON da visão é o único carregado (glob lazy) e nada de online nem equipe-exemplo', () => {
  const t = semComentarios(ler(PAGINA));
  assert.match(t, /import\.meta\.glob\('\.\.\/dados\/area-suporte\/\*\/chamados\.json', \{ import: 'default' \}\)/);
  assert.doesNotMatch(t, /equipe-exemplo|online/i);
});

test('tela 5: o suporte nem tem a palavra "reembolso" em dados; a página só mostra o link que a visão tem no JSON', () => {
  const t = semComentarios(ler(PAGINA));
  assert.doesNotMatch(t, /reembols/i);
  assert.match(t, /atual\.faixa\.link && </);
});

// ---- funções puras -------------------------------------------------------------------------------------------------

const LINHAS = [
  { id: '1', situacao: 'aberto', ia: 'claude', responsavel: 'sem' },
  { id: '2', situacao: 'aberto', ia: 'chatgpt', responsavel: 'cecilia' },
  { id: '3', situacao: 'resolvido', ia: 'claude', responsavel: 'cecilia' },
];
const TODOS = { situacao: 'todas', ia: 'todas', resp: 'todos' };

test('filtrar: sem filtro devolve tudo; cada filtro e a combinação restringem; "sem" é Sem responsável', () => {
  assert.deepEqual(filtrar(LINHAS, TODOS).map((l) => l.id), ['1', '2', '3']);
  assert.deepEqual(filtrar(LINHAS, { ...TODOS, situacao: 'aberto' }).map((l) => l.id), ['1', '2']);
  assert.deepEqual(filtrar(LINHAS, { ...TODOS, ia: 'claude' }).map((l) => l.id), ['1', '3']);
  assert.deepEqual(filtrar(LINHAS, { ...TODOS, resp: 'sem' }).map((l) => l.id), ['1']);
  assert.deepEqual(filtrar(LINHAS, { situacao: 'aberto', ia: 'claude', resp: 'cecilia' }), []);
});

test('filtros por lista fechada: lixo vira o padrão e nada é ecoado (daLista com as opções do JSON)', () => {
  const sit = dados('suporte').filtros.situacao.map((o: { valor: string }) => o.valor);
  for (const x of ['<script>', "' OR 1=1", '__proto__', 'constructor', 'ABERTO', ' aberto', 'aberto,fechado', null, undefined, 1, [], {}, 'a'.repeat(5000)]) {
    assert.equal(daLista(x, sit, 'todas'), 'todas');
  }
  assert.equal(daLista('aguardando', sit, 'todas'), 'aguardando');
});

test('avaliarEnvio: responder e nota interna pedem texto; marcar resolvido não', () => {
  assert.deepEqual(avaliarEnvio('responder', '  \n '), { ok: false, mensagem: MSG_VAZIA });
  assert.deepEqual(avaliarEnvio('nota', ''), { ok: false, mensagem: MSG_VAZIA });
  assert.equal(avaliarEnvio('responder', 'Olá').ok, true);
  assert.equal(avaliarEnvio('resolver', '').ok, true);
});

test('tela 5: nenhum texto de mensagem passa de 5.000 caracteres e todo texto de dado é texto simples (sem rede)', () => {
  for (const v of VISOES) for (const t of textosDe(dados(v))) {
    assert.ok(t.length <= RESPOSTA_MAX, `${v}: texto grande`);
    assert.doesNotMatch(t, /https?:\/\//);
  }
});
