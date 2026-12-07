/**
 * Reautenticação real nas telas 6 e 7 (PLAN-012, C4): `POST /equipe/v1/sessao/reautenticar` com senha e código do app.
 *
 * - O campo de senha NUNCA está no HTML que o servidor das páginas entrega: este módulo o cria ao abrir o diálogo e o apaga ao
 *   fechar (senha e código são zerados em todo caminho: sucesso, erro, cancelar, Esc). Nada é guardado no navegador e nada vai ao
 *   console.
 * - O cookie novo da sessão chega pelo navegador (HttpOnly): o JavaScript não o vê. Quem pediu a reautenticação só envia a
 *   ação protegida DEPOIS de esta função devolver `true`.
 * - Um envio por clique; sem repetição automática. Erro de senha ou código é um só (a mensagem é a da API).
 */
import { reautenticar, codigoValido, MSG_REAUTH_INVALIDA } from '../equipe-api.ts';
import { abrirDialogo } from './dialogo.ts';

export const MSG_REAUTH_VALIDADE = 'Digite a senha e o código do app para continuar. Vale 5 min.';

/** Confere só o formato (a API decide se a senha e o código estão certos). */
export function validarReauth(senha: unknown, codigo: unknown): { ok: boolean; mensagem: string } {
  const ok = typeof senha === 'string' && senha.length > 0 && senha.length <= 128 && typeof codigo === 'string' && codigoValido(codigo.trim());
  return { ok, mensagem: ok ? '' : MSG_REAUTH_INVALIDA };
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
 * Abre o diálogo de reautenticação por cima de `origem` e resolve `true` só quando a API aceitou a senha e o código; `false` se a
 * pessoa cancelou ou fechou. O diálogo precisa ter `[data-cr="reauth-corpo"]` (vazio no HTML).
 */
export function pedirReauth(base: string, dialogo: HTMLDialogElement, origem: HTMLElement): Promise<boolean> {
  const corpo = dialogo.querySelector<HTMLElement>('[data-cr="reauth-corpo"]');
  if (!corpo) return Promise.resolve(false);
  return new Promise<boolean>((resolve) => {
    const form = document.createElement('form');
    form.noValidate = true;
    const aviso = document.createElement('p');
    aviso.className = 'eq-validade';
    aviso.id = 'cr-reauth-v';
    aviso.textContent = MSG_REAUTH_VALIDADE;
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

    let confirmou = false;
    let enviando = false;
    const zerar = (): void => {
      s.entrada.value = '';
      k.entrada.value = '';
    };

    form.addEventListener('submit', (ev) => {
      ev.preventDefault();
      if (enviando) return;
      const v = validarReauth(s.entrada.value, k.entrada.value);
      if (!v.ok) {
        msg.textContent = v.mensagem;
        return;
      }
      msg.textContent = '';
      enviando = true;
      enviar.disabled = true;
      void reautenticar(base, { senha: s.entrada.value, codigo: k.entrada.value.trim() }).then((r) => {
        enviando = false;
        enviar.disabled = false;
        zerar();
        if (r.ok) {
          confirmou = true;
          if (dialogo.open) dialogo.close();
          return;
        }
        msg.textContent = r.erro.mensagem;
        s.entrada.focus();
      });
    });

    dialogo.addEventListener(
      'close',
      () => {
        zerar();
        corpo.replaceChildren();
        resolve(confirmou);
      },
      { once: true },
    );
    abrirDialogo(dialogo, origem);
  });
}
