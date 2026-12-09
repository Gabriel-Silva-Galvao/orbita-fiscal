// D-14 (PLAN-014, C2): tela de entrar da equipe. Rodar: npm run test:site
// (1) o contorno de foco dos campos fica colado à borda, só nesta tela (regra local em entrar.astro, sem mexer no global.css);
// (2) o erro único passa a ser o texto neutro da D-14, igual para e-mail inexistente, senha errada e código errado,
//     e continua aparecendo só no passo 2 (um único aviso role="alert" no ramo real).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ler, semComentarios } from './equipe-util.ts';

const PAGINA = 'src/equipe/paginas/entrar.astro';
const TEXTO_D14 = 'Não deu para entrar com esses dados. Confira e tente de novo.';

function estilo(t: string): string {
  const m = t.match(/<style>([\s\S]*?)<\/style>/);
  assert.ok(m, 'entrar.astro sem bloco <style>');
  return m[1];
}

test('D-14: o contorno de foco dos campos fica colado ao campo, só na tela de entrar', () => {
  const css = semComentarios(estilo(ler(PAGINA)));
  const regra = css.match(/\.ent-form \.field input:focus-visible\s*\{([^}]*)\}/);
  assert.ok(regra, 'falta a regra local .ent-form .field input:focus-visible');
  assert.match(regra[1], /outline-offset:\s*0\s*;/, 'o contorno precisa ficar colado (outline-offset: 0)');
  const t = ler(PAGINA);
  assert.doesNotMatch(t, /import\s+['"][^'"]*global\.css['"]/, 'a tela de entrar não importa o global.css');
  assert.doesNotMatch(css, /:global\(/, 'a regra é local, não vaza para outras telas');
  assert.match(ler('src/styles/forms.css'), /outline-offset:\s*2px/, 'forms.css (todas as outras telas) continua igual');
});

test('D-14: o erro único é o texto neutro, o mesmo no exemplo e na API', () => {
  const dados = JSON.parse(ler('src/equipe/dados/comum/entrar.json'));
  assert.equal(dados.erroUnico, TEXTO_D14);
  const api = ler('api/app/servicos/identidade_equipe.py');
  assert.match(api, /ErroDeNegocio\(401, "credenciais_invalidas", "Não deu para entrar com esses dados\. Confira e tente de novo\."\)/);
  assert.doesNotMatch(api, /E-mail, senha ou código incorretos/, 'o texto antigo, que cita o e-mail, saiu da API');
});

test('D-14: o aviso de erro continua um só e fica fora do passo 1', () => {
  const t = ler(PAGINA);
  assert.equal((t.match(/role="alert" data-erro/g) ?? []).length, 1, 'um único aviso de erro no ramo real');
  const passo1 = t.slice(t.indexOf('data-passo="1"'), t.indexOf('data-passo="2"'));
  assert.doesNotMatch(passo1, /data-erro|erroUnico/, 'o passo 1 não mostra erro (de propósito: o erro aparece no passo 2)');
});
