/**
 * Tela de Auditoria em modo real (PLAN-014, C5, tela 10, D-16): modelo de tela puro (resposta da API -> visão) e a aplicação no DOM.
 * O modo de exemplo (sem `PUBLIC_EQUIPE_API_URL`) não passa por este arquivo.
 *
 * - Quem fala com a API é o navegador, por `equipe-api.ts` (`credentials: 'include'`). Cada leitura é um clique da pessoa e fica na
 *   auditoria da API: nada de polling, de leitura antecipada nem de repetição automática.
 * - Filtros: pessoa e ação saem das listas fechadas de `GET /auditoria/opcoes`; cliente, pedido e datas só valem no formato certo.
 *   A consulta é montada por `URLSearchParams` (em `equipe-api.ts`). Nada disso vai para a URL da página nem para o armazenamento.
 * - Paginação por `proximo` (keyset): "Carregar mais" pede a página seguinte com os MESMOS filtros da primeira.
 * - Tudo o que vem da API entra no DOM só por `textContent` (ou nó de texto), inclusive o motivo (texto livre). Nenhum HTML é escrito e
 *   nenhum endereço é montado com dado.
 * - Sem IP, aparelho nem a sequência de hashes da cadeia (Q-07); sem exportação (D-H). "Conferir a cadeia" mostra a situação e, só
 *   quando íntegra, o "carimbo" (Q-08) para a pessoa anotar fora do sistema.
 */
import {
  ACAO_DA_AUDITORIA,
  ACAO_DA_CADEIA,
  baseDoAmbiente,
  conferirCadeia,
  consultaDaAuditoria,
  eu,
  idClienteValido,
  idPedidoValido,
  listarAuditoria,
  opcoesAuditoria,
  type AuditoriaDto,
  type CadeiaDto,
  type ErroApi,
  type Eu,
  type FiltrosAuditoria,
  type ItemAuditoriaDto,
  type OpcoesAuditoriaDto,
} from '../equipe-api.ts';
import { areaConfere, formatarInstante } from './clientes-real.ts';

// ---- Textos fixos --------------------------------------------------------------------------------------------------------------

export const TEXTO_SISTEMA = 'Sistema';
export const TEXTO_SEM_VALOR = '—';
export const TEXTO_VAZIO = { titulo: 'Nenhuma linha neste filtro', texto: 'Mude os filtros ou limpe-os para ver mais linhas.' };
export const MSG_FILTRO_PESSOA = 'Escolha uma pessoa da lista.';
export const MSG_FILTRO_ACAO = 'Escolha uma ação da lista.';
export const MSG_FILTRO_CLIENTE = 'O id do cliente não é válido.';
export const MSG_FILTRO_PEDIDO = 'O número do pedido não é válido.';
export const MSG_FILTRO_DATA = 'A data não é válida.';
export const MSG_FILTRO_PERIODO = 'Use um período em que a data inicial não passe da final, com no máximo 400 dias.';
export const MSG_CADEIA_OCUPADA = 'Já há uma conferência em andamento. Espere terminar e tente de novo.';
export const MSG_CADEIA_LIMITE = 'Muitas conferências seguidas. Aguarde um pouco e tente de novo.';
export const MSG_CADEIA_FALHA = 'Não foi possível conferir a cadeia agora. Tente de novo em instantes.';

const TEXTO_MAX = 1000;
const ID_PESSOA = /^[A-Za-z0-9_-]{1,64}$/;
const CARIMBO = /^[0-9]{1,18}-[0-9a-f]{16}$/;
const ROTULO_ALVO: Record<string, string> = { conta: 'Cliente', usuario: 'Cliente', pedido: 'Pedido', reembolso: 'Pedido', equipe: 'Pessoa da equipe', membro: 'Pessoa da equipe' };

// ---- Funções puras -------------------------------------------------------------------------------------------------------------

const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null);
const lista = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);
const corta = (v: unknown): string => (typeof v === 'string' ? v.slice(0, TEXTO_MAX) : '');
const inteiroPositivo = (v: unknown): number | null => (typeof v === 'number' && Number.isSafeInteger(v) && v >= 1 ? v : null);
const milhar = (n: number): string => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '.');

export interface OpcaoView {
  id: string;
  rotulo: string;
}
export interface OpcoesView {
  pessoas: OpcaoView[];
  acoes: OpcaoView[];
}

/** Opções dos filtros: só itens com id de formato certo; pessoa removida ganha a marca. Nada fora disso entra na lista fechada. */
export function montarOpcoes(dto: OpcoesAuditoriaDto | null | undefined): OpcoesView {
  const pessoas: OpcaoView[] = [];
  for (const bruto of lista(obj(dto)?.pessoas)) {
    const p = obj(bruto);
    if (!p || typeof p.id !== 'string' || !ID_PESSOA.test(p.id)) continue;
    const nome = corta(p.nome).trim() || 'Sem nome';
    const papel = corta(p.papel).trim();
    pessoas.push({ id: p.id, rotulo: `${nome}${papel ? ` (${papel})` : ''}${p.removida === true ? ' · removida' : ''}` });
  }
  const acoes: OpcaoView[] = [];
  for (const bruto of lista(obj(dto)?.acoes)) {
    const a = obj(bruto);
    if (!a || typeof a.id !== 'string' || !ID_PESSOA.test(a.id)) continue;
    acoes.push({ id: a.id, rotulo: corta(a.rotulo).trim() || a.id });
  }
  return { pessoas, acoes };
}

export interface CamposDoFiltro {
  pessoa: string;
  acao: string;
  cliente: string;
  pedido: string;
  de: string;
  ate: string;
}
export type ResultadoFiltros = { ok: true; filtros: FiltrosAuditoria } | { ok: false; mensagem: string };

/** Confere os campos do formulário: pessoa e ação só das listas, cliente e pedido no formato, datas e período pela mesma regra da API. */
export function validarFiltros(campos: CamposDoFiltro, opcoes: OpcoesView): ResultadoFiltros {
  const filtros: FiltrosAuditoria = {};
  if (campos.pessoa !== '') {
    if (!opcoes.pessoas.some((p) => p.id === campos.pessoa)) return { ok: false, mensagem: MSG_FILTRO_PESSOA };
    filtros.pessoa = campos.pessoa;
  }
  if (campos.acao !== '') {
    if (!opcoes.acoes.some((a) => a.id === campos.acao)) return { ok: false, mensagem: MSG_FILTRO_ACAO };
    filtros.acao = campos.acao;
  }
  if (campos.cliente.trim() !== '') {
    const uid = idClienteValido(campos.cliente);
    if (!uid) return { ok: false, mensagem: MSG_FILTRO_CLIENTE };
    filtros.cliente = uid;
  }
  if (campos.pedido.trim() !== '') {
    const n = idPedidoValido(campos.pedido);
    if (!n) return { ok: false, mensagem: MSG_FILTRO_PEDIDO };
    filtros.pedido = n;
  }
  if (campos.de !== '') filtros.de = campos.de;
  if (campos.ate !== '') filtros.ate = campos.ate;
  // A mesma conferência que vale na hora de enviar: formato de data, ordem e no máximo 400 dias.
  if (consultaDaAuditoria({ de: filtros.de, ate: filtros.ate }) === null) {
    const soDatas = (['de', 'ate'] as const).some((k) => filtros[k] !== undefined && consultaDaAuditoria({ [k]: filtros[k] }) === null);
    return { ok: false, mensagem: soDatas ? MSG_FILTRO_DATA : MSG_FILTRO_PERIODO };
  }
  return { ok: true, filtros };
}

export interface LinhaView {
  id: number;
  quando: string;
  pessoa: string;
  acao: string;
  alvo: string;
  motivo: string;
}

/** Uma linha da tabela. Item sem id ou sem instante válido some (`null`). Só estes campos existem: a tela nunca tem IP, aparelho nem hash. */
export function montarLinha(item: ItemAuditoriaDto | null | undefined): LinhaView | null {
  const i = obj(item);
  const id = inteiroPositivo(i?.id);
  if (!i || id === null) return null;
  const quando = formatarInstante(i.quando);
  if (!quando) return null;
  const p = obj(i.pessoa);
  const nome = p ? corta(p.nome).trim() : '';
  const papel = p ? corta(p.papel).trim() : '';
  const pessoa = p ? `${nome || 'Pessoa removida'}${papel ? ` (${papel})` : ''}` : TEXTO_SISTEMA;
  const a = obj(i.alvo);
  const tipo = a ? corta(a.tipo).trim().slice(0, 40) : '';
  const alvoId = a ? corta(a.id).trim().slice(0, 64) : '';
  const rotuloTipo = tipo ? (Object.hasOwn(ROTULO_ALVO, tipo) ? ROTULO_ALVO[tipo] : tipo) : '';
  const alvo = rotuloTipo || alvoId ? `${rotuloTipo}${rotuloTipo && alvoId ? ' ' : ''}${alvoId}` : TEXTO_SEM_VALOR;
  return {
    id,
    quando,
    pessoa,
    acao: corta(i.acaoRotulo).trim() || corta(i.acao).trim() || TEXTO_SEM_VALOR,
    alvo,
    motivo: corta(i.motivo).trim() || TEXTO_SEM_VALOR,
  };
}

export interface PaginaView {
  linhas: LinhaView[];
  /** Id da última linha desta página quando há mais; vira `antes` do próximo pedido (keyset). */
  proximo: number | null;
}

export function montarPagina(dto: AuditoriaDto | null | undefined): PaginaView {
  const linhas: LinhaView[] = [];
  for (const bruto of lista(obj(dto)?.itens)) {
    const l = montarLinha(bruto as ItemAuditoriaDto);
    if (l) linhas.push(l);
  }
  return { linhas, proximo: inteiroPositivo(obj(dto)?.proximo) };
}

export interface CadeiaView {
  tom: 'brand' | 'danger' | 'warn';
  titulo: string;
  texto: string;
  /** "Carimbo: <id>-<16 hex>" só quando íntegra e no formato certo. */
  carimbo: string | null;
}

/** A faixa da conferência. O carimbo só aparece na íntegra (Q-08); quebrada e incompleta nunca o mostram. */
export function descreverCadeia(dto: CadeiaDto | null | undefined): CadeiaView {
  const d = obj(dto) ?? {};
  const conferidas = inteiroPositivo(d.linhasConferidas);
  const total = conferidas === null ? 'As linhas' : `${milhar(conferidas)} ${conferidas === 1 ? 'linha conferida' : 'linhas conferidas'}`;
  if (d.situacao === 'integra') {
    const carimbo = typeof d.carimbo === 'string' && CARIMBO.test(d.carimbo) ? `Carimbo: ${d.carimbo}` : null;
    return {
      tom: 'brand',
      titulo: 'Cadeia íntegra.',
      texto: `${total}, da primeira à última, sem nenhuma alteração. Anote o carimbo fora do sistema, de vez em quando: se um dia ele não bater com o que você anotou, alguém mexeu no fim do registro.`,
      carimbo,
    };
  }
  if (d.situacao === 'quebrada') {
    const linha = inteiroPositivo(d.quebradaNaLinha);
    return {
      tom: 'danger',
      titulo: linha === null ? 'Cadeia quebrada.' : `Cadeia quebrada na linha ${milhar(linha)}.`,
      texto: 'Uma linha foi alterada ou apagada. Não apague nada: guarde uma cópia do banco e investigue.',
      carimbo: null,
    };
  }
  const ultima = inteiroPositivo(obj(d.ultimaLinha)?.id);
  return {
    tom: 'warn',
    titulo: 'Conferência incompleta.',
    texto: `${total}${ultima === null ? '' : `, até a linha ${milhar(ultima)}`}. O tempo acabou antes do fim do registro; tente de novo.`,
    carimbo: null,
  };
}

// ---- DOM -----------------------------------------------------------------------------------------------------------------------

type Atributos = Record<string, string>;

function no<K extends keyof HTMLElementTagNameMap>(tag: K, classe?: string, texto?: string, attrs?: Atributos): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (classe) e.className = classe;
  if (texto !== undefined) e.textContent = texto;
  if (attrs) for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
}

const COLUNAS = ['Quando', 'Pessoa', 'Ação', 'Cliente ou alvo', 'Motivo'] as const;

export function iniciarAuditoriaReal(): void {
  const raiz = document.querySelector<HTMLElement>('[data-eq-auditoria-real]');
  const base = baseDoAmbiente();
  if (!raiz || !base) return;
  const q = <T extends HTMLElement>(sel: string): T => raiz.querySelector<T>(sel) as T;
  const conteudo = q<HTMLElement>('[data-aud="conteudo"]');
  const caixaEstado = q<HTMLElement>('[data-aud="estado"]');
  const form = q<HTMLFormElement>('form[data-aud="filtros"]');
  const selPessoa = q<HTMLSelectElement>('select[data-aud="pessoa"]');
  const selAcao = q<HTMLSelectElement>('select[data-aud="acao"]');
  const campoCliente = q<HTMLInputElement>('input[data-aud="cliente"]');
  const campoPedido = q<HTMLInputElement>('input[data-aud="pedido"]');
  const campoDe = q<HTMLInputElement>('input[data-aud="de"]');
  const campoAte = q<HTMLInputElement>('input[data-aud="ate"]');
  const msgFiltro = q<HTMLElement>('[data-aud="msg-filtro"]');
  const botaoFiltrar = q<HTMLButtonElement>('button[data-aud="filtrar"]');
  const botaoLimpar = q<HTMLButtonElement>('button[data-aud="limpar"]');
  const caixaTabela = q<HTMLElement>('[data-aud="tabela"]');
  const contagem = q<HTMLElement>('[data-aud="contagem"]');
  const botaoMais = q<HTMLButtonElement>('button[data-aud="mais"]');
  const botaoCadeia = q<HTMLButtonElement>('button[data-aud="cadeia"]');
  const faixa = q<HTMLElement>('[data-aud="faixa"]');
  const faixaTitulo = q<HTMLElement>('[data-aud="faixa-titulo"]');
  const faixaTexto = q<HTMLElement>('[data-aud="faixa-texto"]');
  const faixaCarimbo = q<HTMLElement>('[data-aud="faixa-carimbo"]');
  const modeloEstado = q<HTMLTemplateElement>('template[data-eq-real-estado]');

  let opcoes: OpcoesView = { pessoas: [], acoes: [] };
  /** Os filtros da PRIMEIRA página valem para todas as seguintes até a pessoa filtrar de novo. */
  let filtrosAtuais: FiltrosAuditoria = {};
  let proximo: number | null = null;
  let tbody: HTMLTableSectionElement | null = null;
  let total = 0;
  let consulta = 0;
  let lendo = false;
  let conferindo = false;

  const irParaEntrar = (e: ErroApi): boolean => {
    if (e.status !== 401) return false;
    location.replace('/equipe/entrar');
    return true;
  };

  const mostrarEstado = (tipo: 'vazio' | 'carregando' | 'erro' | 'sem-permissao', titulo: string, texto: string, alvo: HTMLElement = caixaEstado): void => {
    const molde = modeloEstado.content.firstElementChild?.cloneNode(true) as HTMLElement | undefined;
    if (!molde) return;
    molde.setAttribute('data-tipo', tipo);
    molde.setAttribute('role', tipo === 'erro' ? 'alert' : 'status');
    if (tipo === 'carregando') molde.setAttribute('aria-busy', 'true');
    molde.querySelector<HTMLElement>('[data-cr="estado-titulo"]')!.textContent = titulo;
    molde.querySelector<HTMLElement>('[data-cr="estado-texto"]')!.textContent = texto;
    const esq = molde.querySelector<HTMLElement>('[data-cr="esqueleto"]');
    if (esq) esq.hidden = tipo !== 'carregando';
    alvo.replaceChildren(molde);
  };

  const erroDeLeitura = (e: ErroApi, alvo: HTMLElement): void => {
    if (irParaEntrar(e)) return;
    if (e.status === 403) return mostrarEstado('sem-permissao', 'Sem permissão', e.mensagem, alvo);
    mostrarEstado('erro', 'Não foi possível abrir a auditoria', e.mensagem, alvo);
  };

  const escreverContagem = (): void => {
    contagem.textContent = total === 0 ? '' : `${total} ${total === 1 ? 'linha' : 'linhas'} mostradas${proximo === null ? '. Não há mais.' : '.'}`;
  };

  function criarTabela(): HTMLTableSectionElement {
    const envoltorio = no('div', 'eq-tab-wrap', undefined, { role: 'region', 'aria-label': 'Rolagem: Registro de auditoria da equipe', tabindex: '0' });
    const tabela = no('table', 'eq-tab');
    tabela.append(no('caption', undefined, 'Registro de auditoria da equipe'));
    const cab = no('tr');
    for (const c of COLUNAS) cab.append(no('th', undefined, c, { scope: 'col' }));
    tabela.append(no('thead'));
    tabela.tHead!.append(cab);
    const corpo = no('tbody');
    tabela.append(corpo);
    envoltorio.append(tabela);
    caixaTabela.replaceChildren(envoltorio);
    return corpo;
  }

  function acrescentar(linhas: LinhaView[]): void {
    for (const l of linhas) {
      const tr = no('tr');
      tr.append(no('td', undefined, l.quando), no('td', undefined, l.pessoa), no('td', undefined, l.acao), no('td', 'eq-mono', l.alvo), no('td', 'eq-livre', l.motivo));
      tbody!.append(tr);
    }
    total += linhas.length;
  }

  /** Pede uma página. `recomecar`: filtro novo (zera a tabela); senão é "Carregar mais" com os mesmos filtros. */
  async function ler(recomecar: boolean): Promise<void> {
    if (lendo) return;
    lendo = true;
    const minha = ++consulta;
    botaoFiltrar.disabled = true;
    botaoMais.disabled = true;
    if (recomecar) {
      caixaTabela.replaceChildren();
      botaoMais.hidden = true;
      contagem.textContent = '';
      mostrarEstado('carregando', 'Carregando a auditoria', 'Abrir a lista fica na auditoria.');
    }
    try {
      const r = await listarAuditoria(base!, filtrosAtuais, recomecar ? undefined : proximo);
      if (minha !== consulta) return;
      if (!r.ok) {
        if (recomecar) return erroDeLeitura(r.erro, caixaEstado);
        if (irParaEntrar(r.erro)) return;
        msgFiltro.textContent = r.erro.mensagem;
        return;
      }
      const pagina = montarPagina(r.dados);
      if (recomecar) {
        caixaEstado.replaceChildren();
        total = 0;
        if (pagina.linhas.length === 0) {
          proximo = null;
          mostrarEstado('vazio', TEXTO_VAZIO.titulo, TEXTO_VAZIO.texto);
          return;
        }
        tbody = criarTabela();
      }
      acrescentar(pagina.linhas);
      proximo = pagina.proximo;
      botaoMais.hidden = proximo === null;
      escreverContagem();
    } finally {
      lendo = false;
      botaoFiltrar.disabled = false;
      botaoMais.disabled = false;
    }
  }

  function preencher(sel: HTMLSelectElement, itens: OpcaoView[]): void {
    const primeira = sel.querySelector('option');
    sel.replaceChildren(...(primeira ? [primeira] : []));
    for (const o of itens) sel.append(no('option', undefined, o.rotulo, { value: o.id }));
  }

  const campos = (): CamposDoFiltro => ({
    pessoa: selPessoa.value,
    acao: selAcao.value,
    cliente: campoCliente.value,
    pedido: campoPedido.value,
    de: campoDe.value,
    ate: campoAte.value,
  });

  form.addEventListener('submit', (ev) => {
    ev.preventDefault();
    if (lendo) return;
    const v = validarFiltros(campos(), opcoes);
    if (!v.ok) {
      msgFiltro.textContent = v.mensagem;
      return;
    }
    msgFiltro.textContent = '';
    filtrosAtuais = v.filtros;
    void ler(true);
  });
  botaoLimpar.addEventListener('click', () => {
    if (lendo) return;
    form.reset();
    msgFiltro.textContent = '';
    filtrosAtuais = {};
    void ler(true);
  });
  botaoMais.addEventListener('click', () => {
    if (proximo !== null) void ler(false);
  });

  // ---- Conferir a cadeia: um clique, um pedido; o botão fica desligado até a resposta ---------------------------------------------
  const escreverFaixa = (tom: string, titulo: string, texto: string, carimbo: string | null): void => {
    faixa.hidden = false;
    faixa.setAttribute('data-tom', tom);
    faixaTitulo.textContent = titulo;
    faixaTexto.textContent = texto;
    faixaCarimbo.textContent = carimbo ?? '';
    faixaCarimbo.hidden = carimbo === null;
  };
  botaoCadeia.addEventListener('click', () => {
    if (conferindo) return;
    conferindo = true;
    botaoCadeia.disabled = true;
    botaoCadeia.setAttribute('aria-busy', 'true');
    escreverFaixa('warn', 'Conferindo a cadeia.', 'Isto pode levar alguns segundos. Não feche a página.', null);
    void conferirCadeia(base!)
      .then((r) => {
        if (r.ok) {
          const v = descreverCadeia(r.dados);
          return escreverFaixa(v.tom, v.titulo, v.texto, v.carimbo);
        }
        if (irParaEntrar(r.erro)) return;
        if (r.erro.status === 409) return escreverFaixa('warn', 'Conferência em andamento.', MSG_CADEIA_OCUPADA, null);
        if (r.erro.status === 429) return escreverFaixa('warn', 'Muitas conferências.', MSG_CADEIA_LIMITE, null);
        if (r.erro.status === 403) return escreverFaixa('warn', 'Sem permissão.', r.erro.mensagem, null);
        escreverFaixa('warn', 'Não foi possível conferir.', r.erro.mensagem || MSG_CADEIA_FALHA, null);
      })
      .finally(() => {
        conferindo = false;
        botaoCadeia.disabled = false;
        botaoCadeia.removeAttribute('aria-busy');
      });
  });

  // ---- Partida: confirma a sessão (`/eu`), depois as opções e a primeira página ---------------------------------------------------
  conteudo.hidden = true;
  mostrarEstado('carregando', 'Confirmando a sessão', 'Um instante.');
  void eu(base).then(async (r) => {
    if (!r.ok) {
      if (irParaEntrar(r.erro)) return;
      return mostrarEstado('erro', 'Sessão não confirmada', r.erro.mensagem);
    }
    const sessao: Eu = r.dados;
    if (!areaConfere(sessao, 'admin')) {
      return mostrarEstado('sem-permissao', 'Esta tela é de outra área', 'A Auditoria é da área Admin. Entre nessa área para usá-la.');
    }
    if (!sessao.acoes.includes(ACAO_DA_AUDITORIA)) {
      return mostrarEstado('sem-permissao', 'Seu papel não abre esta tela', 'A auditoria não está liberada para o seu papel.');
    }
    botaoCadeia.hidden = !sessao.acoes.includes(ACAO_DA_CADEIA);
    const o = await opcoesAuditoria(base);
    if (!o.ok) {
      if (irParaEntrar(o.erro)) return;
      return erroDeLeitura(o.erro, caixaEstado);
    }
    opcoes = montarOpcoes(o.dados);
    preencher(selPessoa, opcoes.pessoas);
    preencher(selAcao, opcoes.acoes);
    caixaEstado.replaceChildren();
    conteudo.hidden = false;
    void ler(true);
  });
}
