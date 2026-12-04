/**
 * Ficha do cliente (PLAN-011, passo A): "Copiar" do e-mail e do id e "Expandir tudo". Os dados são de exemplo.
 * Copiar usa `navigator.clipboard.writeText` quando existe e avisa com um toast; sem ele (ou se for recusado) mostra o valor num
 * campo só de leitura já selecionado para a pessoa copiar com Ctrl+C. O valor só entra por `.value` e `textContent`.
 * Nada é enviado: o texto copiado nunca sai do navegador, e as abas são as de `abas.ts`.
 */
import { mostrarToast } from './toast.ts';

const COPIA_MAX = 254;

/** O que vai para a área de transferência: só texto, sem espaços nas pontas, até 254 caracteres. */
export function textoParaCopiar(bruto: unknown): string {
  return typeof bruto === 'string' ? bruto.trim().slice(0, COPIA_MAX) : '';
}

export function mensagemCopia(ok: boolean, rotulo: string): string {
  return ok ? `${rotulo} copiado.` : `Não foi possível copiar sozinho. Selecione o ${rotulo.toLowerCase()} abaixo e use Ctrl+C.`;
}

export function rotuloExpandir(todasAbertas: boolean): string {
  return todasAbertas ? 'Recolher tudo' : 'Expandir tudo';
}

async function copiar(texto: string): Promise<boolean> {
  try {
    if (!navigator.clipboard || typeof navigator.clipboard.writeText !== 'function') return false;
    await navigator.clipboard.writeText(texto);
    return true;
  } catch {
    return false;
  }
}

function ligarFicha(ficha: HTMLElement): void {
  ficha.querySelectorAll<HTMLButtonElement>('[data-eq-copiar]').forEach((bt) => {
    bt.addEventListener('click', async () => {
      const fonte = document.getElementById(bt.getAttribute('data-eq-copiar') ?? '');
      const texto = textoParaCopiar(fonte?.textContent);
      const rotulo = bt.getAttribute('data-eq-copiar-rotulo') ?? 'Valor';
      if (!texto) return;
      const ok = await copiar(texto);
      const reserva = ficha.querySelector<HTMLInputElement>('[data-eq-copiar-reserva]');
      if (ok) {
        if (reserva) reserva.hidden = true;
        mostrarToast(mensagemCopia(true, rotulo), 'ok', bt);
        return;
      }
      if (reserva) {
        reserva.hidden = false;
        reserva.value = texto;
        reserva.focus();
        reserva.select();
      }
      mostrarToast(mensagemCopia(false, rotulo), 'info', bt);
    });
  });
  const expandir = ficha.querySelector<HTMLButtonElement>('[data-eq-expandir]');
  const secoes = Array.from(ficha.querySelectorAll<HTMLDetailsElement>('details[data-eq-secao]'));
  if (expandir && secoes.length > 0) {
    expandir.addEventListener('click', () => {
      const abrir = !secoes.every((d) => d.open);
      secoes.forEach((d) => (d.open = abrir));
      expandir.textContent = rotuloExpandir(abrir);
    });
  }
}

export function iniciarFichasCliente(): void {
  document.querySelectorAll<HTMLElement>('[data-eq-ficha-cliente]').forEach(ligarFicha);
}
