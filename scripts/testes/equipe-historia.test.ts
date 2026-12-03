// PLAN-010 T-bio: os trechos narrados sem caso real foram retirados (decisão do dono, 03/12/2026).
// Rodar: npm run test:site
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { dados } from '../../src/data/equipe-historia.ts';

const FRASES_RETIRADAS = [
  'Atrás de cada processo existe uma família',
  'Ser advogado e contador ao mesmo tempo muda o olhar',
  'Começou criando sistemas que facilitam a vida dos colegas',
];

/** Percorre objetos e listas; devolve o caminho de cada chave `generico` e de cada texto que contém uma frase retirada. */
function achados(no: unknown, caminho = 'dados', saida: { generico: string[]; frases: string[] } = { generico: [], frases: [] }) {
  if (typeof no === 'string') {
    for (const frase of FRASES_RETIRADAS) if (no.includes(frase)) saida.frases.push(`${caminho}: ${frase}`);
  } else if (Array.isArray(no)) {
    no.forEach((item, i) => achados(item, `${caminho}[${i}]`, saida));
  } else if (no && typeof no === 'object') {
    for (const [chave, valor] of Object.entries(no)) {
      if (chave === 'generico') saida.generico.push(`${caminho}.${chave}`);
      achados(valor, `${caminho}.${chave}`, saida);
    }
  }
  return saida;
}

test('nenhum objeto dos dados da Nossa história tem a chave `generico`', () => {
  assert.deepEqual(achados(dados).generico, []);
});

test('as três frases narradas sem caso real não aparecem nos dados', () => {
  assert.deepEqual(achados(dados).frases, []);
});

test('nenhum campo de texto da equipe ficou vazio depois da retirada', () => {
  for (const pessoa of dados.equipe) {
    for (const item of [...pessoa.trajetoria, ...pessoa.curriculo]) {
      assert.ok(item.texto.trim().length > 0, `${pessoa.id}: item vazio`);
    }
    assert.ok(pessoa.trajetoria.length > 0, `${pessoa.id}: trajetória vazia`);
  }
});
