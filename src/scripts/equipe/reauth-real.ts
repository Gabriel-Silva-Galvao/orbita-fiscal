/**
 * Confirmação por ação nas telas 6 e 7 (PLAN-014, C7, D-15): "Confirme que é você" com senha e código do app, no MESMO pedido da ação.
 *
 * - Não existe mais janela de cinco minutos nem chamada separada de reautenticação: cada ação que muda algo pede a senha e um código novo, e
 *   a ação sai UMA vez, com `confirmacao` no corpo (feito por quem chama, dentro de `aoConfirmar`).
 * - O campo de senha NUNCA está no HTML que o servidor das páginas entrega: este módulo o cria ao abrir o diálogo e o apaga ao fechar.
 *   Senha e código são zerados logo depois de o pedido ser montado e em todo caminho (sucesso, erro, cancelar, Esc, 401); nunca ficam em
 *   variável que sobreviva ao envio, nem no armazenamento do navegador, nem na URL, nem no console.
 * - Erro da própria confirmação (senha ou código errados, código já usado, limite) mantém o diálogo aberto, com a mensagem da API, para a
 *   pessoa digitar o próximo código. Qualquer outro resultado fecha o diálogo e volta para quem chamou.
 * - Durante o envio o diálogo não fecha (Esc, ×, Cancelar, fundo) e o botão fica desligado.
 */
import { codigoValido, MSG_PADRAO, MSG_REAUTH_INVALIDA, type Confirmacao, type Resultado } from '../equipe-api.ts';
import { abrirDialogo } from './dialogo.ts';

/** O que `aoConfirmar` devolve: `fechar: true` = a ação teve um desfecho (fecha o diálogo); `false` = fica aberto com a mensagem. */
export type Desfecho = { fechar: true } | { fechar: false; mensagem: string };
export type CaminhoDoErro = 'sessao' | 'repetir' | 'fechar';

/** Confere só o formato (a API decide se a senha e o código estão certos). */
export function validarReauth(senha: unknown, codigo: unknown): { ok: boolean; mensagem: string } {
  const ok = typeof senha === 'string' && senha.length > 0 && senha.length <= 128 && typeof codigo === 'string' && codigoValido(codigo.trim());
  return { ok, mensagem: ok ? '' : MSG_REAUTH_INVALIDA };
}

/** Frase do diálogo para uma ação (`acao` = "encerrar as sessões de Ana", por exemplo). */
export function textoDaConfirmacao(acao: string): string {
  return `Para ${acao}, digite a senha e o código do app. O código vale uma vez só: se acabou de usar um, espere o próximo.`;
}

/**
 * O que fazer com o erro de uma ação enviada com confirmação: `sessao` (401: ir para o login), `repetir` (erro da confirmação ou limite:
 * o diálogo fica aberto) ou `fechar` (qualquer outro: fecha e mostra no diálogo de quem chamou).
 */
export function caminhoDoErro(e: { status: number; codigo: string; muitasTentativas?: boolean }): CaminhoDoErro {
  if (e.status === 401) return 'sessao';
  if (e.status === 429 || e.muitasTentativas === true) return 'repetir';
  if (e.status === 403 && (e.codigo === 'confirmacao_recusada' || e.codigo === 'reautenticar')) return 'repetir';
  if (e.status === 409 && e.codigo === 'codigo_repetido') return 'repetir';
  return 'fechar';
}

/** Desfecho para o diálogo a partir do resultado da ação: erro da confirmação ou limite mantém o diálogo aberto; o resto fecha. */
export function desfechoDoResultado(r: Resultado<unknown>): Desfecho {
  if (r.ok || caminhoDoErro(r.erro) !== 'repetir') return { fechar: true };
  return { fechar: false, mensagem: r.erro.mensagem };
}

function campo(rotulo: string, id: string, atributos: Record<string, string>): { bloco: HTMLElement; entrada: HTMLInputElement } {
  const bloco = document.createElement('div');
  bloco.className = 'eq-campo';
  const label = document.createElement('label');
  label.htmlFor = id;
  label.textContent = rotulo;
  const entrada = document.createElement('input');
  entrada.id = id;
  for (const [k, v] of Object.entries(atributos)) entrada.setAttribute(k, v);
  bloco.append(label, entrada);
  return { bloco, entrada };
}

/**
 * Abre o diálogo de confirmação por cima de `origem`. Ao enviar, chama `aoConfirmar({ senha, codigo })`, que precisa montar o pedido da
 * ação na hora (de forma síncrona, antes do primeiro `await`) e devolver o desfecho. Resolve com o último desfecho que fechou o diálogo, ou
 * `null` se a pessoa cancelou (× , Cancelar, Esc) sem a ação ter saído. O diálogo precisa ter `[data-cr="reauth-corpo"]` (vazio no HTML).
 */
export function pedirReauth(dialogo: HTMLDialogElement, origem: HTMLElement, texto: string, aoConfirmar: (c: Confirmacao) => Promise<Desfecho>): Promise<Desfecho | null> {
  const corpo = dialogo.querySelector<HTMLElement>('[data-cr="reauth-corpo"]');
  if (!corpo || dialogo.open) return Promise.resolve(null);
  return new Promise<Desfecho | null>((resolve) => {
    const form = document.createElement('form');
    form.noValidate = true;
    const aviso = document.createElement('p');
    aviso.className = 'eq-validade';
    aviso.id = 'cr-reauth-v';
    aviso.textContent = texto;
    const s = campo('Senha', 'cr-reauth-s', { name: 'senha', autocomplete: 'current-password', maxlength: '128', 'aria-describedby': 'cr-reauth-v cr-reauth-e' });
    s.entrada.type = 'password';
    const k = campo('Código do app autenticador', 'cr-reauth-k', { name: 'codigo', inputmode: 'numeric', maxlength: '6', autocomplete: 'one-time-code', 'aria-describedby': 'cr-reauth-e' });
    k.entrada.type = 'text';
    const msg = document.createElement('p');
    msg.className = 'eq-msg';
    msg.id = 'cr-reauth-e';
    msg.setAttribute('data-eq-msg', '');
    msg.setAttribute('aria-live', 'polite');
    const acoes = document.createElement('div');
    acoes.className = 'eq-acoes fim';
    const cancelar = document.createElement('button');
    cancelar.type = 'button';
    cancelar.className = 'eq-bt';
    cancelar.setAttribute('data-eq-fechar', '');
    cancelar.textContent = 'Cancelar';
    const enviar = document.createElement('button');
    enviar.type = 'submit';
    enviar.className = 'eq-bt principal';
    enviar.textContent = 'Confirmar';
    acoes.append(cancelar, enviar);
    form.append(aviso, s.bloco, k.bloco, msg, acoes);
    corpo.replaceChildren(form);

    const ouvintes = new AbortController();
    let enviando = false;
    let pendente: Promise<Desfecho> | null = null;
    let concluiu: Desfecho | null = null;

    const zerar = (): void => {
      s.entrada.value = '';
      k.entrada.value = '';
    };
    // Durante o envio nada fecha o diálogo: o fundo (dialogo.ts) respeita aria-busy, × e Cancelar ficam desligados e o Esc é recusado.
    const ocupar = (sim: boolean): void => {
      enviando = sim;
      if (sim) dialogo.setAttribute('aria-busy', 'true');
      else dialogo.removeAttribute('aria-busy');
      enviar.disabled = sim;
      s.entrada.readOnly = sim;
      k.entrada.readOnly = sim;
      dialogo.querySelectorAll<HTMLButtonElement>('[data-eq-fechar]').forEach((b) => (b.disabled = sim));
    };

    form.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      if (enviando) return;
      const v = validarReauth(s.entrada.value, k.entrada.value);
      if (!v.ok) {
        msg.textContent = v.mensagem;
        return;
      }
      msg.textContent = '';
      ocupar(true);
      let desfecho: Desfecho;
      try {
        try {
          pendente = aoConfirmar({ senha: s.entrada.value, codigo: k.entrada.value.trim() });
        } finally {
          zerar();
        }
        desfecho = (await pendente) ?? { fechar: false, mensagem: MSG_PADRAO };
      } catch {
        desfecho = { fechar: false, mensagem: MSG_PADRAO };
      }
      pendente = null;
      zerar();
      ocupar(false);
      if (desfecho.fechar) {
        concluiu = desfecho;
        if (dialogo.open) dialogo.close();
        return;
      }
      if (dialogo.open) {
        msg.textContent = desfecho.mensagem;
        s.entrada.focus();
      }
    });

    dialogo.addEventListener('cancel', (ev) => {
      if (enviando) ev.preventDefault();
    }, { signal: ouvintes.signal });

    // Fechar por qualquer caminho zera os campos. Se um navegador fechar o diálogo no meio do envio, quem chamou espera o desfecho real
    // (nunca recebe "cancelado" por uma ação que já saiu).
    dialogo.addEventListener(
      'close',
      () => {
        zerar();
        ouvintes.abort();
        const fim = (d: Desfecho | null): void => {
          zerar();
          corpo.replaceChildren();
          resolve(d);
        };
        if (pendente) void pendente.then((d) => fim(d), () => fim({ fechar: false, mensagem: MSG_PADRAO }));
        else fim(concluiu);
      },
      { once: true },
    );
    abrirDialogo(dialogo, origem);
    s.entrada.focus();
  });
}
