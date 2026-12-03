// Cartão editorial da equipe + pop-up "Ler currículo" (PLAN-009, §5.8). Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { dados } from '../../src/data/equipe-historia.ts';
import { publicavel, coletarCampos } from '../../src/scripts/publicacao.ts';

const raiz = (c: string) => new URL(`../../${c}`, import.meta.url);
const ler = (c: string) => readFileSync(raiz(c), 'utf8');
const ARQUIVOS_NOVOS = ['src/components/CartaoEquipe.astro', 'src/scripts/equipe-modal.ts'];

test('cada pessoa tem currículo não vazio, só em rascunho (nunca revisado)', () => {
  for (const p of dados.equipe) {
    assert.ok(Array.isArray(p.curriculo) && p.curriculo.length >= 3, `${p.id} sem currículo`);
    for (const c of p.curriculo) {
      assert.equal(c.situacao, 'rascunho');
      assert.equal(c.revisadoEm, undefined);
      assert.ok(c.texto.trim().length > 5);
    }
  }
});

test('currículo traz só os fatos da entrevista', () => {
  const txt = (id: string) => dados.equipe.find((p) => p.id === id)!.curriculo.map((c) => c.texto).join('\n');
  assert.match(txt('joao'), /UFMG/);
  assert.match(txt('joao'), /IBET/);
  assert.match(txt('joao'), /PUC Minas/);
  assert.match(txt('joao'), /17 anos/);
  assert.match(txt('joao'), /CART-BH/);
  assert.match(txt('mauro'), /IBMEC/);
  assert.match(txt('mauro'), /quase 10 anos/);
  assert.match(txt('ana'), /CEFET-MG/);
  assert.match(txt('ana'), /2 anos/);
});

test('cargos exibidos no cartão', () => {
  const papel = (id: string) => dados.equipe.find((p) => p.id === id)!.papel.texto;
  assert.equal(papel('joao'), 'Sócio Fundador');
  assert.equal(papel('mauro'), 'Sócio');
  assert.equal(papel('ana'), 'Governança e implementação de IA');
});

test('foto substituta: SVG existente, autorizada:false, alt "Foto de <nome> em breve"', () => {
  for (const p of dados.equipe) {
    assert.ok(p.foto, `${p.id} sem foto`);
    assert.equal(p.foto!.autorizada, false);
    assert.match(p.foto!.src, /^\/equipe\/[a-z-]+\.svg$/);
    assert.equal(p.foto!.alt, `Foto de ${p.nome.texto} em breve`);
    assert.ok(existsSync(raiz(`public${p.foto!.src}`)), `arquivo ausente: ${p.foto!.src}`);
  }
});

test('SVGs não contêm script nem a palavra placeholder', () => {
  for (const p of dados.equipe) {
    const svg = ler(`public${p.foto!.src}`);
    assert.doesNotMatch(svg, /<script|onload=|placeholder/i);
  }
});

test('a trava de publicação continua fechada e nenhum campo é revisado', () => {
  assert.equal(publicavel(dados), false);
  assert.equal(coletarCampos(dados).filter((c) => c.situacao === 'revisado').length, 0);
});

test('componentes novos: <dialog> nativo, sem set:html, sem a palavra placeholder na tela', () => {
  for (const f of [...ARQUIVOS_NOVOS, 'src/components/EquipeResumo.astro', 'src/pages/nossa-historia.astro']) {
    assert.ok(existsSync(raiz(f)), `não existe: ${f}`);
    const s = ler(f);
    assert.doesNotMatch(s, /set:html|innerHTML|dangerouslySetInnerHTML/, f);
    assert.doesNotMatch(s, /placeholder/i, f);
  }
  const c = ler('src/components/CartaoEquipe.astro');
  assert.match(c, /<dialog/);
  assert.match(c, /Ler currículo/);
  assert.match(c, /aria-label=\{?[`"]Fechar/);
  assert.match(ler('src/scripts/equipe-modal.ts'), /showModal\(\)/);
});

test('pop-up: Esc/fundo/foco devolvido, e respeita prefers-reduced-motion', () => {
  const js = ler('src/scripts/equipe-modal.ts');
  assert.match(js, /focus\(\)/);
  assert.match(js, /click/);
  assert.match(js, /close/);
  assert.match(ler('src/components/CartaoEquipe.astro'), /prefers-reduced-motion/);
});

test('landing e página usam o mesmo cartão e sem enfeites orbitais', () => {
  for (const f of ['src/components/EquipeResumo.astro', 'src/pages/nossa-historia.astro']) {
    const s = ler(f);
    assert.match(s, /CartaoEquipe/, f);
    assert.doesNotMatch(s, /nh-orb|eq-anel|nh-anel|animation: spin/, f);
  }
  assert.match(ler('src/components/EquipeResumo.astro'), /Conheça a nossa história/);
  assert.match(ler('src/pages/nossa-historia.astro'), /Conheça toda a equipe|Ver os planos/);
});

test('sem grifo/marca-texto em nenhum lugar e sem a seção de citações em destaque', () => {
  for (const f of [
    'src/components/CampoTexto.astro',
    'src/components/EquipeResumo.astro',
    'src/components/CartaoEquipe.astro',
    'src/pages/nossa-historia.astro',
  ]) {
    assert.doesNotMatch(ler(f), /grifo|<mark|destacar|destaque=|\.is-on|data-split/i, f);
  }
  assert.doesNotMatch(ler('src/pages/nossa-historia.astro'), /Uma palavra de cada um|nh-frase|<blockquote/);
});

// Substituído: mudança de contrato decidida pelo dono em 03/12/2026, PLAN-009-REMEDIATION R5d (sem frases pessoais).
test('sem frase pessoal: o cartão não renderiza p.frase e continua sem aspas decorativas nem blockquote', () => {
  const c = ler('src/components/CartaoEquipe.astro');
  assert.doesNotMatch(c, /p\.frase/);
  assert.doesNotMatch(c, /<blockquote|cv-frase|u201C|\\201C/i);
});

test('pop-up centralizado: margin auto, sem posição fixa no topo, fundo com desfoque e surge do centro (scale 0.96)', () => {
  const c = ler('src/components/CartaoEquipe.astro');
  assert.match(c, /margin:\s*auto/);
  assert.match(c, /max-height:\s*min\(86vh/);
  assert.match(c, /92vw/);
  assert.match(c, /backdrop-filter:\s*blur/);
  assert.match(c, /scale\(0\.96\)|scale:\s*0\.96/);
  const ini = c.indexOf('.cv {');
  const cv = c.slice(ini, c.indexOf('}', ini));
  assert.doesNotMatch(cv, /(^|[\s;{])top:|(^|[\s;{])inset:|position:\s*(fixed|absolute)/);
  assert.equal(existsSync(raiz('src/scripts/historia-motion.ts')), false, 'script de grifo/linha do tempo removido');
});

test('cartão: card inteiro clicável (delegação) e botão Ler currículo segue focável', () => {
  const c = ler('src/components/CartaoEquipe.astro');
  assert.match(c, /data-cv-card/);
  assert.match(c, /<button type="button" class="ler"/);
  assert.match(ler('src/scripts/equipe-modal.ts'), /\[data-cv-card\]/);
});

test('hover minimalista: sem faixa, zoom, tilt, brilho nem movimento do conteúdo; só a foto ganha cor', () => {
  const c = ler('src/components/CartaoEquipe.astro');
  assert.doesNotMatch(c, /class="faixa"|scale\(1\.[1-9]|@keyframes respirar|rotateX|perspective/);
  assert.match(c, /\.retrato::after[\s\S]*inset 0 0 0 2px var\(--brand\)/);
  assert.match(c, /clip-path/);
  assert.match(c, /\(hover: hover\) and \(pointer: fine\)/);
  assert.match(c, /prefers-reduced-motion/);
  assert.match(c, /\.cartao:hover \.retrato img \{\s*filter:/);
  assert.doesNotMatch(c, /dashed|animation:[^;]*spin|orbit/i);
});

// Substituído: mudança de contrato decidida pelo dono em 03/12/2026, PLAN-009-REMEDIATION R5b (comparativo interativo
// por tarefa no lugar do gráfico fixo; a fonte "estimativa interna" fica no componente).
test('comparativo interativo "sem x com a Órbita" no lugar do gráfico fixo, em volta da frase da eficiência', () => {
  const p = ler('src/pages/nossa-historia.astro');
  assert.match(p, /<ComparativoTarefas comparativo=\{dados\.solucao\.comparativo\}/);
  assert.doesNotMatch(p, /nh-grafico|dados\.solucao\.grafico|baseEficiencia|nh-numeros|nh-num-com/);
  assert.match(p, /campo=\{dados\.solucao\.eficiencia\}/);
  const comp = ler('src/components/ComparativoTarefas.astro');
  assert.match(comp, /data-comparativo/);
  assert.match(comp, /comparativo\.fonte/);
  assert.match(comp, /@media \(prefers-reduced-motion: reduce\)/);
});

test('pop-up sem imagem', () => {
  const c = ler('src/components/CartaoEquipe.astro');
  assert.doesNotMatch(c, /cv-foto/);
  const dialog = c.slice(c.indexOf('<dialog id='), c.indexOf('</dialog>'));
  assert.ok(dialog.length > 50);
  assert.doesNotMatch(dialog, /<img|<figure/);
});

test('parágrafos começam com maiúscula: CampoTexto capitaliza o texto exibido', () => {
  const c = ler('src/components/CampoTexto.astro');
  assert.match(c, /toLocaleUpperCase\('pt-BR'\)/);
  assert.match(c, /maiuscula\(campo\.texto\)/);
});

test('pop-up: "Na Órbita" não repete o que já está em curriculo, e o trecho genérico não usa itálico', () => {
  const c = ler('src/components/CartaoEquipe.astro');
  assert.match(c, /!t\.repetido/);
  assert.doesNotMatch(c, /<em>/);
  for (const p of dados.equipe) {
    const mostradas = p.trajetoria.filter((t) => !t.repetido);
    assert.ok(mostradas.length >= 1, `${p.id} sem trajetória própria`);
    for (const t of mostradas) {
      assert.doesNotMatch(t.texto, /UFMG|IBET|IBMEC|CEFET|PUC Minas|CART-BH|conselheiro|curadoria|Bacharel|Graduanda/i, `${p.id}: repete o currículo`);
    }
  }
  const joao = dados.equipe.find((p) => p.id === 'joao')!;
  assert.ok(joao.trajetoria.some((t) => t.repetido && /conselheiro/.test(t.texto)));
});

test('script do cartão: só a entrada (sem tilt nem efeito magnético)', () => {
  const js = ler('src/scripts/equipe-cartao.ts');
  assert.doesNotMatch(js, /MAX_GRAUS|pointermove|--tx/);
  assert.doesNotMatch(js, /set:html|innerHTML/);
  assert.match(js, /IntersectionObserver/);
});
