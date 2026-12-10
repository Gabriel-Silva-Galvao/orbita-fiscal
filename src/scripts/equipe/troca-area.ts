/**
 * Um login, duas áreas, no navegador (PLAN-014, C9, D-12). Funções puras, `fetch` injetável (via `equipe-api`).
 *
 * - A escolha "Suporte" ou "Administração" só aparece para o Admin e é só visual: quem decide é o servidor, no bilhete e no resgate.
 * - Trocar de área = pedir um bilhete de uso único à API e abrir o endereço devolvido, SE a origem dele for exatamente a da área de
 *   destino (lista vinda da configuração do site, `origensDasAreas`); a API nunca escolhe para onde o navegador vai.
 * - A página `/equipe/entrar/area` lê o bilhete do fragmento, TIRA-O da barra antes de qualquer pedido e o manda só no corpo do
 *   resgate. O bilhete nunca é guardado (nem armazenamento, nem cookie), registrado no console, posto em URL de pedido ou escrito no HTML.
 */
import {
  MSG_TROCA_RECUSADA,
  bilheteValido,
  destinoDaTroca,
  mensagemDaTroca,
  pedirTrocaDeArea,
  resgatarBilhete,
  type Destino,
  type OrigensDasAreas,
} from '../equipe-api.ts';

/** Reexportada para a página de resgate importar de um lugar só (a base da API vem da configuração do site). */
export { baseDoAmbiente } from '../equipe-api.ts';

type Buscar = typeof fetch;

export const HOME_DA_AREA: Readonly<Record<Destino, string>> = Object.freeze({ suporte: '/equipe', admin: '/equipe/admin/painel' });
export const ROTULO_DA_AREA: Readonly<Record<Destino, string>> = Object.freeze({ suporte: 'Suporte', admin: 'Administração' });

export function areaValida(x: unknown): x is Destino {
  return x === 'suporte' || x === 'admin';
}

export function outraArea(area: Destino): Destino {
  return area === 'admin' ? 'suporte' : 'admin';
}

/** A escolha de área e o botão "Trocar de área" só existem para o Admin (visual; o servidor confere de novo em cada pedido). */
export function mostraEscolhaDeArea(papel: unknown): boolean {
  return papel === 'admin';
}

/** O bilhete do fragmento (`#b=<bilhete>`, exato), ou `null`. */
export function lerBilhete(hash: unknown): string | null {
  if (typeof hash !== 'string' || !hash.startsWith('#b=')) return null;
  const b = hash.slice(3);
  return bilheteValido(b) ? b : null;
}

export type DesfechoDaEscolha = { tipo: 'ir'; para: string } | { tipo: 'erro'; mensagem: string; semSessao: boolean };

/**
 * A pessoa escolheu uma área. A atual só entra (nenhum pedido). A outra pede o bilhete; o endereço devolvido só vale se a origem
 * for a da área de destino na configuração, senão o texto único de recusa.
 */
export async function escolherArea(
  base: string,
  areaAtual: Destino,
  destino: Destino,
  origens: OrigensDasAreas,
  buscar: Buscar = fetch,
): Promise<DesfechoDaEscolha> {
  if (!areaValida(destino)) return { tipo: 'erro', mensagem: MSG_TROCA_RECUSADA, semSessao: false };
  if (destino === areaAtual) return { tipo: 'ir', para: HOME_DA_AREA[destino] };
  const r = await pedirTrocaDeArea(base, destino, buscar);
  if (!r.ok) return { tipo: 'erro', mensagem: mensagemDaTroca(r.erro), semSessao: r.erro.status === 401 };
  const para = destinoDaTroca(r.dados.url, destino, origens);
  if (!para) return { tipo: 'erro', mensagem: MSG_TROCA_RECUSADA, semSessao: false };
  return { tipo: 'ir', para };
}

export interface EntradaDoResgate {
  /** `location.hash` no momento da abertura. */
  hash: string;
  /** Caminho e consulta atuais, sem fragmento (para onde a barra volta). */
  endereco: string;
  /** `history.replaceState(null, '', endereco)`; injetado para o teste ver a ordem. */
  substituir: (endereco: string) => void;
  base: string;
  buscar?: Buscar;
}

export type DesfechoDoResgate = { tipo: 'ok'; home: string } | { tipo: 'erro'; mensagem: string };

/**
 * Resgata o bilhete do fragmento. Ordem fixa (D-B): 1) lê, 2) apaga o fragmento da barra, 3) só então pede. Sem `await` antes do passo 2.
 * Fragmento ruim ou vazio: não faz pedido. Erro qualquer: o texto único, salvo `ip_recusado` e 429 (mensagem da API).
 */
export async function abrirComBilhete(e: EntradaDoResgate): Promise<DesfechoDoResgate> {
  let bilhete = lerBilhete(e.hash);
  if (e.hash !== '') e.substituir(e.endereco);
  if (!bilhete) return { tipo: 'erro', mensagem: MSG_TROCA_RECUSADA };
  const r = await resgatarBilhete(e.base, bilhete, e.buscar ?? fetch);
  bilhete = null;
  if (!r.ok) return { tipo: 'erro', mensagem: mensagemDaTroca(r.erro) };
  return { tipo: 'ok', home: areaValida(r.dados.area) ? HOME_DA_AREA[r.dados.area] : HOME_DA_AREA.suporte };
}
