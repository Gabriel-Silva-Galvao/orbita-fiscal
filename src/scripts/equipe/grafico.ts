/**
 * Gráficos da equipe (PLAN-011, passo A do visual de dashboard). As contas (escala, eixo, caminhos SVG) são funções puras
 * usadas no SERVIDOR pelas peças `Sparkline.astro` e `GraficoBarras.astro` (o SVG sai pronto no HTML) e testadas sem navegador.
 * No navegador, `iniciarGraficos` só liga a dica (tooltip) por ponteiro e por teclado: lê atributos de dados e escreve só com
 * `textContent`/atributos de lista fechada. Nenhuma rede, nenhum timer, nenhum HTML escrito.
 *
 * Regras do dataviz (marks-and-anatomy, interaction): barra com no máximo 24 px e topo arredondado de 4 px, linha de 2 px, ponto final
 * de 8 px com anel da cor da superfície, grade de 1 px, texto nos tokens de texto, legenda a partir de 2 séries, dica que melhora mas
 * nunca é o único caminho (toda leitura existe também na tabela "Ver como tabela"). Sem eixo duplo.
 */

// ---- Contas puras --------------------------------------------------------------------------------------------------------

export interface Eixo {
  max: number;
  passo: number;
  ticks: number[];
}

/** Eixo vertical com números redondos (0, 5, 10...). Valores negativos ou inválidos contam como 0; a base é sempre 0. */
export function eixoLinear(maxDado: number, alvoTicks = 4): Eixo {
  const m = Number.isFinite(maxDado) && maxDado > 0 ? maxDado : 0;
  if (m === 0) return { max: 1, passo: 1, ticks: [0, 1] };
  const bruto = m / Math.max(1, alvoTicks);
  const grandeza = 10 ** Math.floor(Math.log10(bruto));
  const passo = [1, 2, 2.5, 5, 10].map((f) => f * grandeza).find((p) => p >= bruto) ?? 10 * grandeza;
  const max = Math.ceil(m / passo - 1e-9) * passo;
  const ticks: number[] = [];
  for (let v = 0; v <= max + passo / 1e6; v += passo) ticks.push(Math.round(v * 1e6) / 1e6);
  return { max, passo, ticks };
}

/** Mapeia `v` do domínio [d0, d1] para a imagem [i0, i1]. Domínio vazio cai no começo da imagem. */
export function escalar(v: number, d0: number, d1: number, i0: number, i1: number): number {
  if (d1 === d0) return i0;
  return i0 + ((v - d0) / (d1 - d0)) * (i1 - i0);
}

const n1 = (n: number) => (Math.round(n * 10) / 10).toString();

/** `M x y L x y ...` com uma casa decimal. Listas de tamanhos diferentes usam o menor. */
export function caminhoLinha(xs: readonly number[], ys: readonly number[]): string {
  const n = Math.min(xs.length, ys.length);
  let d = '';
  for (let i = 0; i < n; i++) d += `${i === 0 ? 'M' : 'L'}${n1(xs[i])} ${n1(ys[i])}`;
  return d;
}

/** Área sob a linha, fechada na base. */
export function caminhoArea(xs: readonly number[], ys: readonly number[], base: number): string {
  const n = Math.min(xs.length, ys.length);
  if (n === 0) return '';
  return `${caminhoLinha(xs, ys)}L${n1(xs[n - 1])} ${n1(base)}L${n1(xs[0])} ${n1(base)}Z`;
}

/** Barra de coluna: base reta e topo arredondado (raio limitado à metade da largura e à altura). */
export function caminhoBarra(x: number, y: number, w: number, h: number, raio = 4): string {
  if (!(w > 0) || !(h > 0)) return '';
  const r = Math.max(0, Math.min(raio, w / 2, h));
  const base = y + h;
  return `M${n1(x)} ${n1(base)}V${n1(y + r)}a${n1(r)} ${n1(r)} 0 0 1 ${n1(r)} ${n1(-r)}H${n1(x + w - r)}a${n1(r)} ${n1(r)} 0 0 1 ${n1(r)} ${n1(r)}V${n1(base)}Z`;
}

export interface GeometriaBarras {
  banda: number;
  larguraBarra: number;
  espaco: number;
  /** x inicial do grupo de barras da categoria `i`. */
  inicioGrupo: (i: number) => number;
}

/** Barras agrupadas: no máximo 24 px de largura, 2 px entre barras vizinhas, ar sobrando na banda. */
export function geometriaBarras(nCategorias: number, nSeries: number, larguraUtil: number, x0 = 0): GeometriaBarras {
  const nc = Math.max(1, nCategorias);
  const ns = Math.max(1, nSeries);
  const banda = larguraUtil / nc;
  const espaco = 2;
  const larguraBarra = Math.max(1, Math.min(24, Math.floor((banda * 0.7 - (ns - 1) * espaco) / ns)));
  const grupo = ns * larguraBarra + (ns - 1) * espaco;
  return { banda, larguraBarra, espaco, inicioGrupo: (i) => x0 + i * banda + (banda - grupo) / 2 };
}

/** Índice do x mais próximo (empate fica com o primeiro). -1 se a lista é vazia. */
export function indiceMaisProximo(x: number, xs: readonly number[]): number {
  let melhor = -1;
  let dist = Infinity;
  xs.forEach((v, i) => {
    const d = Math.abs(v - x);
    if (d < dist) {
      dist = d;
      melhor = i;
    }
  });
  return melhor;
}

/** Teclado do gráfico: setas andam um ponto sem dar a volta, Home e End vão às pontas. `null` = tecla ignorada. */
export function proximoIndice(atual: number | null, tecla: string, total: number): number | null {
  if (total <= 0) return null;
  const ultimo = total - 1;
  switch (tecla) {
    case 'ArrowRight':
    case 'ArrowDown':
      return atual === null ? 0 : Math.min(ultimo, atual + 1);
    case 'ArrowLeft':
    case 'ArrowUp':
      return atual === null ? ultimo : Math.max(0, atual - 1);
    case 'Home':
      return 0;
    case 'End':
      return ultimo;
    default:
      return null;
  }
}

/** Centro da dica em px, sem sair da área. */
export function posicaoDica(xPx: number, larguraArea: number, larguraDica: number): number {
  const meia = larguraDica / 2;
  if (larguraDica >= larguraArea) return larguraArea / 2;
  return Math.min(Math.max(xPx, meia), larguraArea - meia);
}

/** Lê uma lista de textos de um atributo JSON. Qualquer coisa que não seja lista de textos vira lista vazia (máximo 12 itens). */
export function lerLista(bruto: string | null | undefined): string[] {
  if (!bruto) return [];
  try {
    const v: unknown = JSON.parse(bruto);
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string').slice(0, 12) : [];
  } catch {
    return [];
  }
}

export interface DeltaTexto {
  sentido: 'alta' | 'queda' | 'estavel';
  seta: string;
  palavra: string;
  texto: string;
}

/** Variação em % para o cartão KPI: seta e palavra além da cor ("▲ Subiu +12,5%"). */
export function textoDelta(valor: number): DeltaTexto {
  if (!Number.isFinite(valor) || Math.abs(valor) < 0.05) return { sentido: 'estavel', seta: '■', palavra: 'Estável', texto: '0%' };
  const abs = Math.abs(valor).toLocaleString('pt-BR', { maximumFractionDigits: 1, minimumFractionDigits: Number.isInteger(valor) ? 0 : 1 });
  return valor > 0
    ? { sentido: 'alta', seta: '▲', palavra: 'Subiu', texto: `+${abs}%` }
    : { sentido: 'queda', seta: '▼', palavra: 'Caiu', texto: `−${abs}%` };
}

/** Se a variação é boa, ruim ou neutra, conforme o que é "melhor" para a métrica. Só ajuda a escolher o tom (nunca é a única pista). */
export function tomDoDelta(sentido: DeltaTexto['sentido'], melhorQuando: 'subir' | 'descer' | 'neutro'): 'bom' | 'ruim' | 'neutro' {
  if (sentido === 'estavel' || melhorQuando === 'neutro') return 'neutro';
  return (sentido === 'alta') === (melhorQuando === 'subir') ? 'bom' : 'ruim';
}

// ---- No navegador: dica por ponteiro e teclado -------------------------------------------------------------------------

function ligarGrafico(raiz: HTMLElement): void {
  const area = raiz.querySelector<HTMLElement>('[data-eq-grafico-area]');
  const svg = raiz.querySelector<SVGSVGElement>('svg');
  const dica = raiz.querySelector<HTMLElement>('[data-eq-dica]');
  if (!area || !svg || !dica) return;
  const pontos = Array.from(raiz.querySelectorAll<SVGElement>('[data-eq-ponto]'));
  if (pontos.length === 0) return;
  const xs = pontos.map((p) => Number(p.getAttribute('data-x')));
  const series = lerLista(raiz.getAttribute('data-series'));
  let ativo: number | null = null;

  const esconder = () => {
    ativo = null;
    dica.hidden = true;
    pontos.forEach((p) => p.removeAttribute('data-ativo'));
  };

  const mostrar = (i: number) => {
    const ponto = pontos[i];
    if (!ponto) return;
    ativo = i;
    pontos.forEach((p, j) => (j === i ? p.setAttribute('data-ativo', '') : p.removeAttribute('data-ativo')));
    const valores = lerLista(ponto.getAttribute('data-valores'));
    const cab = document.createElement('p');
    cab.className = 'eq-dica-cab';
    cab.textContent = ponto.getAttribute('data-rotulo') ?? '';
    const linhas = valores.map((v, k) => {
      const li = document.createElement('p');
      li.className = 'eq-dica-linha';
      const chave = document.createElement('span');
      chave.className = 'eq-chave';
      chave.setAttribute('data-serie', series.length > 1 ? String(Math.min(k, 7)) : 'unica');
      const forte = document.createElement('strong');
      forte.textContent = v;
      const nome = document.createElement('span');
      nome.textContent = series[k] ?? '';
      li.append(chave, forte, nome);
      return li;
    });
    dica.replaceChildren(cab, ...linhas);
    dica.hidden = false;
    const caixa = svg.getBoundingClientRect();
    const larg = svg.viewBox.baseVal.width || caixa.width || 1;
    const alt = svg.viewBox.baseVal.height || caixa.height || 1;
    const xPx = (Number(ponto.getAttribute('data-x')) / larg) * caixa.width;
    const yPx = (Number(ponto.getAttribute('data-y')) / alt) * caixa.height;
    const centro = posicaoDica(xPx, area.clientWidth, dica.offsetWidth);
    dica.style.left = `${Math.round(centro)}px`;
    dica.style.top = `${Math.round(Math.max(yPx, dica.offsetHeight + 8))}px`;
  };

  svg.addEventListener('pointermove', (e) => {
    const caixa = svg.getBoundingClientRect();
    if (caixa.width === 0) return;
    const larg = svg.viewBox.baseVal.width || caixa.width;
    const x = ((e.clientX - caixa.left) / caixa.width) * larg;
    const i = indiceMaisProximo(x, xs);
    if (i >= 0 && i !== ativo) mostrar(i);
  });
  svg.addEventListener('pointerleave', () => {
    if (document.activeElement !== area) esconder();
  });
  area.addEventListener('focus', () => {
    if (ativo === null) mostrar(0);
  });
  area.addEventListener('blur', esconder);
  area.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      esconder();
      return;
    }
    const i = proximoIndice(ativo, e.key, pontos.length);
    if (i === null) return;
    e.preventDefault();
    mostrar(i);
  });
}

export function iniciarGraficos(): void {
  document.querySelectorAll<HTMLElement>('[data-eq-grafico]').forEach(ligarGrafico);
}
