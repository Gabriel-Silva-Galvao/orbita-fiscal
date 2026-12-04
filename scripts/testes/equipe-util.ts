// Ajudas compartilhadas dos testes das telas da equipe (PLAN-011). Não é teste (nome sem ".test.ts").
import { readFileSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');

export const ler = (rel: string): string => readFileSync(path.resolve(RAIZ, rel), 'utf8');

/**
 * Tira comentários (`/* *\/`, `//` de linha e `<!-- -->`) para as varreduras estáticas.
 * Antes, `/*` e `//` dentro de texto entre aspas numa só linha são protegidos: um glob como `'../dados/*\/inicio.json'`
 * não pode abrir um "comentário" que engole o resto do arquivo e esconde código das varreduras (achado na tela 5).
 */
export function semComentarios(t: string): string {
  const MARCA_BLOCO = '\u0000B';
  const MARCA_LINHA = '\u0000L';
  const protegido = t.replace(/'[^'\n]*'|"[^"\n]*"|`[^`\n]*`/g, (s) => s.replaceAll('/*', MARCA_BLOCO).replaceAll('//', MARCA_LINHA));
  return protegido
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/(^|[^:])\/\/[^\n]*/g, '$1')
    .replaceAll(MARCA_BLOCO, '/*')
    .replaceAll(MARCA_LINHA, '//');
}

/** Lista arquivos (caminho relativo à raiz, com "/") sob `rel` cujo nome casa `ext`. Aceita arquivo único. */
export function listar(rel: string, ext: RegExp = /./): string[] {
  const abs = path.resolve(RAIZ, rel);
  let st;
  try {
    st = statSync(abs);
  } catch {
    return [];
  }
  if (st.isFile()) return ext.test(abs) ? [rel] : [];
  const saida: string[] = [];
  for (const nome of readdirSync(abs)) saida.push(...listar(`${rel}/${nome}`, ext));
  return saida.sort();
}

/** Todas as chaves de um JSON, como caminhos "a.b[].c". */
export function caminhosDeChaves(valor: unknown, prefixo = ''): string[] {
  if (Array.isArray(valor)) return valor.flatMap((v) => caminhosDeChaves(v, `${prefixo}[]`));
  if (valor && typeof valor === 'object') {
    return Object.entries(valor).flatMap(([k, v]) => {
      const p = prefixo ? `${prefixo}.${k}` : k;
      return [p, ...caminhosDeChaves(v, p)];
    });
  }
  return [];
}

/** Todos os textos (valores string) de um JSON. */
export function textosDe(valor: unknown): string[] {
  if (typeof valor === 'string') return [valor];
  if (Array.isArray(valor)) return valor.flatMap(textosDe);
  if (valor && typeof valor === 'object') return Object.values(valor).flatMap(textosDe);
  return [];
}

// ---- Dígitos verificadores oficiais ---------------------------------------------------------------------------------

export function cpfDigitosValidos(so: string): boolean {
  if (!/^\d{11}$/.test(so)) return false;
  const d = so.split('').map(Number);
  const calc = (n: number) => {
    let s = 0;
    for (let i = 0; i < n; i++) s += d[i] * (n + 1 - i);
    const r = (s * 10) % 11;
    return r === 10 ? 0 : r;
  };
  return calc(9) === d[9] && calc(10) === d[10];
}

export function cnpjDigitosValidos(so: string): boolean {
  if (!/^\d{14}$/.test(so)) return false;
  const d = so.split('').map(Number);
  const calc = (n: number) => {
    const pesos = n === 12 ? [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2] : [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
    let s = 0;
    for (let i = 0; i < n; i++) s += d[i] * pesos[i];
    const r = s % 11;
    return r < 2 ? 0 : 11 - r;
  };
  return calc(12) === d[12] && calc(13) === d[13];
}

export const RE_CPF = /(?<!\d)\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)/g;
export const RE_CNPJ = /(?<!\d)\d{2}\.?\d{3}\.?\d{3}\/?\d{4}-?\d{2}(?!\d)/g;

// ---- Matriz por papel (PLAN-011 §7). Vale a partir da tela 2: cada visão traz o seu JSON ---------------------------------
// Acrescentar uma tela/visão é acrescentar dado aqui, não código de teste.

export const VISOES = ['suporte', 'financeiro', 'admin'] as const;
export type Visao = (typeof VISOES)[number];

/** Chaves que NÃO podem existir no JSON da visão (percurso de chaves, nome final ou trecho do caminho). */
export const AUSENTES_POR_VISAO: Record<Visao, RegExp[]> = {
  suporte: [/perguntas/i, /diasDeUso/i, /documentoInteiro/i, /assinatura/i, /fatura/i, /reembolso/i, /auditoria/i, /seguranca/i],
  financeiro: [/perguntas/i, /diasDeUso/i, /documentoInteiro/i, /auditoria/i, /seguranca/i],
  admin: [],
};

/** Chaves proibidas em qualquer JSON de qualquer visão. */
export const CHAVES_PROIBIDAS = /^(senha|password|token|segredo|secret|totp|hash|cookie|sessao|ip|ipCliente|textoDaPergunta|temaAlerta)$|totp|segredo|senhaHash|tokenDe/i;
