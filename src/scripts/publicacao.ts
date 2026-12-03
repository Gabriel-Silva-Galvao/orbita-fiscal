/**
 * Indicador de revisão e checagem de alegações (PLAN-009, RF-A04/RF-A05; PLAN-009-REMEDIATION, R5). Funções puras, sem Astro.
 * Decisão do dono (03/12/2026): `publicavel()` NÃO é mais trava de página. Ele só diz se a revisão completa do dono (campos
 * `revisado`, com data, fotos autorizadas) já existe, como indicador da observação. `alegacoesSemFonte()` continua valendo:
 * número de ganho sem `fonte` reprova o teste.
 */
export type Situacao = 'a-preencher' | 'rascunho' | 'revisado';

export interface CampoBase {
  texto: string;
  situacao: Situacao;
  revisadoEm?: string;
  fonte?: string;
  dica?: string;
}

const PENDENTE = /a preencher/i;

const ehCampo = (v: unknown): v is CampoBase =>
  typeof v === 'object' && v !== null && typeof (v as CampoBase).texto === 'string' && typeof (v as CampoBase).situacao === 'string';

const ehFoto = (v: unknown): v is { autorizada: boolean } =>
  typeof v === 'object' && v !== null && 'src' in v && 'autorizada' in v;

/** Percorre qualquer estrutura (objetos, listas) e devolve todos os campos de texto, sem repetir o mesmo objeto. */
export function coletarCampos(dados: unknown): CampoBase[] {
  const vistos = new Set<object>();
  const achados: CampoBase[] = [];
  const andar = (v: unknown): void => {
    if (typeof v !== 'object' || v === null || vistos.has(v)) return;
    vistos.add(v);
    if (ehCampo(v)) {
      achados.push(v);
      return;
    }
    for (const item of Object.values(v)) andar(item);
  };
  andar(dados);
  return achados;
}

function coletarFotos(dados: unknown): { autorizada: boolean }[] {
  const vistos = new Set<object>();
  const fotos: { autorizada: boolean }[] = [];
  const andar = (v: unknown): void => {
    if (typeof v !== 'object' || v === null || vistos.has(v)) return;
    vistos.add(v);
    if (ehFoto(v)) {
      fotos.push(v);
      return;
    }
    for (const item of Object.values(v)) andar(item);
  };
  andar(dados);
  return fotos;
}

/**
 * Só publica quando TODOS os campos estão `revisado`, com `revisadoEm`, sem "a preencher" no texto,
 * e toda foto é autorizada. Sem campos, não publica.
 */
export function publicavel(dados: unknown): boolean {
  const campos = coletarCampos(dados);
  if (campos.length === 0) return false;
  const camposOk = campos.every(
    (c) => c.situacao === 'revisado' && !!c.revisadoEm && c.revisadoEm.trim() !== '' && !PENDENTE.test(c.texto) && c.texto.trim() !== '',
  );
  return camposOk && coletarFotos(dados).every((f) => f.autorizada === true);
}

const ALEGACAO = [
  /\b\d+\s?x\b/i, // 10x, 10 x
  /\b(\d+|duas|dois|tr[eê]s|quatro|cinco|seis|sete|oito|nove|dez|vinte|cem|mil)\s+vezes\b/i, // 10 vezes, dez vezes ("muitas vezes" não conta)
  /\bvezes\s+mais\b/i,
  /\b\d+(?:[.,]\d+)?\s?%/, // 80%
  /\bmultiplic/i,
];

/** Campos com alegação numérica de ganho ("10x", "10 vezes", "dez vezes mais", "80%") sem `fonte` preenchida. */
export function alegacoesSemFonte<T extends { texto: string; fonte?: string }>(campos: T[]): T[] {
  return campos.filter((c) => ALEGACAO.some((re) => re.test(c.texto)) && !(c.fonte && c.fonte.trim() !== ''));
}
