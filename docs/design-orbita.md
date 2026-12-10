# Design da Órbita: hábitos e costumes

Levantado em 03/12/2026 a partir do que já está praticado no site, no Portal, no Checkout, na página "Nossa história" e
nas telas de `/equipe`, mais as preferências que o dono deu durante o trabalho. **Todo design novo (admin, suporte,
telas futuras) começa por aqui.** Valores e arquivos citados existem hoje; se mudarem, atualize este documento no mesmo
commit.

Como ler: cada seção traz a **regra** (o que as telas já fazem de forma consistente) e, quando existe, a **decisão
para telas novas** onde o código hoje faz de dois jeitos. Essas decisões seguem a prática dominante e valem até o dono
dizer outra coisa. A lista de divergências do código atual está na seção 13.

## 0. Princípios

1. **Marca primeiro, enfeite nunca.** Verde da Órbita, serifa para títulos, muito espaço em branco. Sem efeito que não
   explique algo.
2. **Calmo e humano, não "cara de IA".** Nada exuberante: hover minimalista, nada que mexa o conteúdo. Cartões de
   pessoas seguem o estilo editorial (foto, nome, cargo), não gradiente, brilho ou inclinação 3D.
3. **Honesto.** O que ainda não é decisão aparece como "a definir", "a confirmar" ou "a preencher" (Pending). Sem
   promessa de resultado, sem "melhor", sem símbolo da OAB, sem número de ganho sem fonte (ver seção 11).
4. **Acessível por padrão.** Teclado completo, foco visível, alvo de toque de 44 px, contraste dos tokens, nada que
   dependa só de cor, `prefers-reduced-motion` respeitado.
5. **Seguro por padrão.** Valor vindo de fora entra na tela só por `textContent`; ação destrutiva pede confirmação;
   dado sensível não aparece sem necessidade (seção 12).
6. **Um jeito só.** Antes de criar um componente, procure o que existe. Se for criar, ele entra na seção 14.

## 1. Cores

Tokens em `src/styles/tokens.css` (gerado de `tokens.json`; não edite à mão). **Nunca use hex fixo**: só variáveis.

| Token | Uso |
|---|---|
| `--bg` | fundo da página |
| `--surface` | cartões, campos, balões |
| `--ink` | texto principal e títulos |
| `--mute` | apoio, legendas, rótulos (não sobre `--soft` no claro) |
| `--brand` | botão principal, links, foco, marcadores, número em destaque, overline |
| `--on-brand` | texto sobre preenchimento brand (**sempre** este, nunca `--bg`) |
| `--soft` | destaque suave: faixa de apoio, hover de botão secundário, aviso de sucesso |
| `--line` | filetes e bordas decorativas de cartão |
| `--line-strong` | borda de campo, botão secundário, estado "ainda não" tracejado (contraste 3:1) |

- **A marca não tem vermelho.** Erro se diz com borda de 2 px em `--ink` mais o sinal "!" e uma frase, nunca só com
  cor (`src/styles/forms.css`). Atenção/aviso: tinta `--brand` translúcida ou o selo de alerta da equipe.
  **Exceção (decisão D-11, 04/12/2026):** as telas da equipe usam um vermelho de perigo (`--danger`, com `--warn` e
  `--info`) só dentro de `.eq`, em `src/styles/equipe.css`; no resto do produto continua valendo a regra acima.
- Tinta translúcida: `color-mix(in srgb, var(--brand) N%, transparent)`, com N entre 10 e 22 (hover, aba ativa,
  seleção). Sombras com `color-mix` de `--ink`, não `rgb(0 0 0/…)`.
- **Tema claro e escuro** seguem o sistema (`prefers-color-scheme`) e o seletor Automático/Claro/Escuro (`of-theme` no
  `localStorage`; menu do avatar no Portal, rodapé no site). Todo componente novo usa só tokens e funciona nos dois.
  Exceções existentes e deliberadas: cartão de plano (paleta branca própria) e Checkout (sempre claro). Telas novas
  **não** abrem exceção sem decisão do dono.

## 2. Tipografia

- **Newsreader** (serifa, `--font-display`): títulos de página e seção, nome de plano, preço, nome de pessoa.
  **Hanken Grotesk** (`--font-body`): todo o resto, incluindo botões e tabelas.
- Escala (classes globais em `global.css`): `display-xl` 3.5rem (hero, uma vez por página; 2.25rem no celular),
  `display-lg` 2.5rem (título de seção; 1.875rem no celular), `display-md` 1.75rem, `title` 1.25rem, `lead` 1.125rem
  em `--mute`, `body` 1rem, `small` 0.875rem, `label` 0.6875rem.
- **Overline**: classe `.overline` (label em caixa alta, tracking 0.06em, `--brand`) sobre o título da seção ou da
  página. Use a classe; não recrie à mão.
- Títulos `text-wrap: balance`, parágrafos `text-wrap: pretty` (já globais). Medida de linha: 58 a 65 caracteres em
  texto corrido; coluna de leitura de 760 a 780 px.
- Números que se comparam usam `font-variant-numeric: tabular-nums` (preço, totais, contagens, tabelas).
- **Todo parágrafo, item de lista e frase exibida começa com letra maiúscula** (pedido do dono). Vale para texto vindo
  de dados: use a função `maiuscula` de `CampoTexto.astro` ou escreva o dado já correto. O rótulo "A preencher"
  também começa com maiúscula quando abre um parágrafo (`Pending inicio`).
- Sem marca-texto/grifo em trechos, sem citações em destaque decorativas, sem aspas grandes.
- Pontuação: ponto médio "·" para separar itens curtos ("Cartão, Pix ou boleto · cancele quando quiser"). Sem
  travessão na prosa.

## 3. Espaço, grade e raio

- Espaçamento só pelos tokens `--space-1` a `--space-9` (4, 8, 12, 16, 24, 32, 48, 64, 96).
- Coluna `.wrap`: 1100 px de conteúdo mais gutter de 24 px (40 px a partir de 768 px). Portal limita o conteúdo a
  960 px; Equipe não limita (ferramenta densa).
- `.section`: padding vertical 64 px (96 px a partir de 768 px), filete `--line` em cima; seção alternada usa fundo
  `--surface`. `.section-head`: grid com gap 12 px, máximo de 760 px, margem de baixo de 32 px.
- **Alinhamento: à esquerda por padrão.** Centralizar só em momentos de venda (hero, chamada final, topo de /planos).
  Telas de aplicação sempre à esquerda.
- Raios: `--radius-sm` 6 (rótulos), `--radius-md` 10 (campos, itens), `--radius-lg` 14 (cartão), `--radius-xl` 16
  (cartão de destaque), `--radius-pill` (botão, aba, selo). **Use o token**; não escreva 8, 12 ou 20 soltos.
- Quebras de tela (mobile first, `min-width`): 768 px e 960 px (ver seção 13 para a escala única proposta).

## 4. Botões

- **Primário**: pílula, fundo `--brand`, texto `--on-brand`, 44 px de altura mínima (48 em bloco). **Um por bloco, no
  máximo dois por página.** Secundário: transparente, borda `--line-strong`, texto `--ink`; no hover a borda vira
  `--brand`.
- Estados: hover só em `(hover: hover) and (pointer: fine)`; `:active` com `scale(.97)`; foco com o anel global;
  `disabled` e `aria-busy` com opacidade .7, cursor de espera e texto trocado ("Enviando…", "Salvando…").
- Em formulário, botões de 52 px e largura total (`.btn-main`, `.btn-alt` de `forms.css`); dentro de cartões do
  Portal ficam `width: auto`.
- **Hover discreto** (pedido do dono): troca de cor, borda ou fundo. **Nada sobe, cresce, inclina ou brilha.** A única
  animação de hover aceita em foto é ganhar um pouco de cor e uma moldura fina de `--brand`.
- Ferramenta (equipe): botão de 8×14 px com raio `--radius-md` é aceito no contexto denso (`.bt`), principal em
  `--brand`.

## 5. Cartões, listas e fichas

- Cartão padrão: fundo `--surface`, borda 1 px `--line`, `--radius-lg`, padding `--space-5`, sem sombra, gap
  interno `--space-2` a `--space-3`. **Cartão que não é link não tem hover.**
- Cartão-link: hover só na borda (`--brand`) e, no máximo, uma barra fina que cresce. Sem elevação.
- "Ainda não existe": borda **tracejada** (`--line-strong`) e rótulo "Em preparação". "Disponível": borda sólida
  `--brand`.
- Ficha de dados (`.kv`): linhas com rótulo `--mute` e valor em peso 600, números tabulares.
- Pessoa (cartão editorial): retrato 4:5 em tons de cinza, nome em serifa, cargo em caixa alta `--mute`, botão
  "Ler currículo". Pop-up de currículo **sem imagem**, centralizado.

## 6. Formulários

Base compartilhada em `src/styles/forms.css`. Use-a; não recrie campos.

- Rótulo **sempre visível** acima (500), dica em 0.8125rem `--mute`. Campo de 48 px, borda 1 px `--line-strong`,
  `--radius-md`, fundo `--surface`, 16 px (evita zoom no celular), foco com outline de 3 px `--brand`.
- `novalidate` e validação própria: no envio (e no blur depois de preenchido); foco vai ao **primeiro campo
  inválido**; erro por campo com `aria-invalid`, "!" e frase em `aria-live="polite"`; erro do formulário em
  `.notice.is-error` com `role="alert"`.
- Mensagens em pt-BR, segunda pessoa, frase curta, dizendo o que fazer. Padrões: "Não conseguimos concluir agora.
  Tente de novo em instantes." e "Não conseguimos falar com o servidor. Confira sua conexão e tente de novo." Quando a
  API manda mensagem, ela prevalece (`detail.mensagem` ou `descricao`). Sucesso: "Pronto:…" ou "Nome salvo."
- Código de 6 dígitos: campo de 9ch com `letter-spacing: .3em`, `inputmode="numeric"`,
  `autocomplete="one-time-code"`.
- Campo honeypot só em formulários públicos; nunca mensagem que diga se um e-mail existe.

## 7. Estados da interface

| Estado | Padrão |
|---|---|
| Vazio | caixa de borda tracejada `--line-strong`, texto `--mute` que explica o que aparecerá |
| Carregando | três blocos `--soft` que "respiram" (só com movimento permitido); a lateral repete o último estado |
| Erro | frase de próximo passo e botão "Tentar de novo" |
| Sucesso | `.notice.is-ok` (`--soft` e borda `--brand`), `role="status"` |
| Demonstração | `.demo`: borda tracejada `--brand` e "Modo de demonstração." |
| Recurso de outro plano | `.bloqueado`: borda tracejada `--brand` e o que libera |
| Situação (Portal) | texto: ok em `--brand` 600; alerta em `--ink` 700 |
| Situação (equipe) | pílula: padrão `--brand` 16%, neutra `--mute` 18%, alerta (ver seção 13) |

## 8. Diálogos e pop-ups

Padrão único: o do cartão de currículo (`CartaoEquipe.astro` + `src/scripts/equipe-modal.ts`).

- `<dialog>` nativo, `showModal()`, **centralizado** (`margin: auto`), largura `min(720px, 92vw)` (460 px para
  confirmação curta), altura máxima `min(86vh, 760px)`, borda superior de 4 px `--brand`.
- Fundo `--ink` 55% com desfoque de 4 px. Entra com fade e `scale(.96)` em 0,3 s; sai em 0,18 s; sem animação com
  movimento reduzido.
- Fecha por **×** (44 px), clique no fundo e **Esc**; devolve o foco a quem abriu; trava a rolagem da página;
  `data-lenis-prevent`.
- **Sem imagem dentro do pop-up.** Ação destrutiva: o foco abre no botão seguro ("Cancelar", "Manter").
- Confirmar ação destrutiva: reembolso e exclusão usam dois passos (certeza, depois confirmação final com a frase
  "não dá para desfazer"); ação irreversível de conta exige digitar a palavra ("EXCLUIR"). **Na equipe, toda ação pede
  motivo** (até 300 caracteres, lista quando houver) e reautenticação por senha quando a regra do admin pedir.

## 9. Movimento

- Só existe com a classe `<html>.anim`, que o `Base.astro` liga quando **não** há `prefers-reduced-motion` e o motor
  carregou. Sem ela, nada some nem se esconde. Global: com movimento reduzido, `transition-duration` e
  `animation-duration` são 0.
- Entrada: `data-reveal` (sobe 28 px, 0,8 s) e `data-split` em títulos. **Nunca anima o `h1` do hero** (LCP).
- Curvas: use `--ease-out` (`cubic-bezier(.23,1,.32,1)`) para entradas e `--ease-in-out` para ida e volta. Durações:
  120 a 200 ms (resposta de clique), 300 a 450 ms (painéis), até 800 ms (entrada de seção).
- Troca de página: View Transitions (cabeçalho fixo; página sai 160 ms e entra 340 ms). Átomo de carregamento após
  250 ms de espera.
- **Não anima:** Checkout; área da equipe ("marca + ferramenta": densa, sem animação, sem fotos); texto digitado ao
  vivo fora das demonstrações; hover que mova conteúdo.
- Cartão de pessoa: cortina da foto e nome/cargo em cascata na entrada (só com `.anim`); hover = moldura fina e um pouco
  de cor. Sem tilt, brilho que segue o cursor, botão magnético ou "respiração" da foto (retirados a pedido do dono).

## 10. Ícones, imagens e marca

- Ícones: Iconify em linha via `Icon.astro` (Solar "-linear" para interface, MDI para marcas), 16 a 24 px,
  `aria-hidden` quando decorativos. Check de 16 px com traço arredondado 2 px. Setas "→" em texto, com `aria-hidden`.
- Símbolo atômico (`Symbol.astro`, `MiniAtomo`): só em logo, carregamento e marcos; órbitas em `--line`.
- Fotos de pessoa: só com autorização (`autorizada: true`); até lá, ilustração neutra com iniciais. Imagens com
  `loading="lazy"`, `width`/`height` e `alt` descritivo (ou vazio se decorativa).

## 11. Voz e texto

- Português do Brasil, segunda pessoa, direto, sem exclamação. Títulos dizem o resultado, não a categoria.
- Evitar: "melhor", promessa de resultado, símbolo da OAB, linguagem de IA ("revolucionário", "inteligente").
- Número de ganho ("10x", "N%", "vezes mais") exige `fonte` no dado; hoje o único em uso é o "até 10x" de
  "Nossa história", publicado como **estimativa interna**, com a fonte visível sob o gráfico; a revisão jurídica
  (CDC art. 37) e a do dono são observação, não trava.
- Citação legal curta e explícita quando relevante ("Reembolso integral em até 7 dias da compra (CDC, art. 49)").
- Texto de interface nunca usa o nome de cliente nem exemplo com dado real.
- Texto do dono ainda não revisado fica como `rascunho`; o que falta é `a preencher` com dica do que entra.

## 12. Segurança visível na interface

- Valor externo (nome, e-mail, mensagem da API ou do cliente) entra **só por `textContent`**, `replaceChildren` ou
  `createElement`. Proibido `innerHTML` e `set:html` com dado que não seja constante da própria página.
- Dado sensível: CPF/CNPJ mascarado (completo só ao Admin, com motivo); cartão só com os 4 últimos dígitos; nunca
  mostrar senha, código ou o texto das perguntas dos clientes.
- Mensagens uniformes que não revelam existência de conta, motivo de recusa de Demo ou detalhe interno.
- Papel é conferido na API; a tela só espelha ("No sistema real a API responde 403").
- Sessão e reautenticação visíveis: "sessão expira em 30 min" na equipe; senha de novo para ações sensíveis.
- Link com `?next=` só para caminho seguro do próprio site.

## 13. Divergências do código atual e padrão para telas novas

O levantamento achou o mesmo elemento feito de mais de um jeito. **Telas novas seguem a coluna da direita.** Corrigir
as antigas fica para uma etapa de limpeza (não está no PLAN-009).

| Tema | Hoje | Padrão para telas novas |
|---|---|---|
| Botão | 6 variantes de raio e altura (`.plan-cta`, `.cp-btn`, `.emp-btn`, `.btn-send`, `.ver-planos-btn`) | `Button.astro` (pílula 44 px); forms usam `.btn-main/.btn-alt` |
| Texto sobre brand | `--bg` em alguns, `--on-brand` em outros | sempre `--on-brand` |
| Raio de cartão | 20 px solto, 16, 8, 10, 12 | tokens (`--radius-lg` cartão, `--radius-xl` destaque) |
| Cor fixa | cartão de plano, comparação, contato empresarial, Checkout usam hex; verde `#10634f` repetido | só tokens; para o preto de sombra usar `color-mix` de `--ink` |
| Sombra | sem token | criar `--shadow-1` e `--shadow-2` quando a primeira tela precisar |
| Curva | `cubic-bezier(.2,.8,.2,1)` muito usada sem token | `--ease-out` do token |
| Quebras | 480, 520, 560, 600, 640, 760, 768, 860, 900, 960… | **560, 768, 960** |
| Diálogo | reembolso difere do padrão (sem ×, sem fundo, sem trava de rolagem) | o padrão da seção 8 |
| Aviso (`avisar`) | 3 versões com padrão invertido (erro/info/sucesso) | um helper só, `tipo` obrigatório: `erro`, `info`, `ok` |
| Erro de campo | Portal usa `<p role="status">` solto; Entrar e Checkout usam `.msg` + "!" + `aria-invalid` | o de `forms.css` (`.msg`) |
| Foco | 3 px na maioria; 2 px em busca e selo do plugin | 3 px, offset 2 a 3 px |
| Alvo de toque | filtros de 36 a 40 px, `.cp-btn` sem altura | 44 px |
| Tabela | Portal th normal 500; equipe th caixa alta 0.75rem | Portal: texto normal; ferramenta densa: caixa alta |
| Pílula de alerta | `#d98a00` fora de token | token `--warn` novo, definido junto com o tema escuro da equipe |
| Hover com movimento | `.pergunta:hover` sobe 2 px | sem movimento |
| Checkout | paleta azul própria e fonte do sistema | exceção declarada; não replicar |
| Pending | cinza (`.plan-pend`, `.cp-def`) em alguns lugares | `Pending.astro` (tracejado `--brand`) |

## 14. Componentes e arquivos de referência

Reaproveite antes de criar: `Button`, `Icon`, `Logo`, `Symbol`, `Photo`, `Caminho` (breadcrumb com JSON-LD), `Faq`,
`Pending`, `CampoTexto`, `CartaoEquipe`, `FormaPagamento`, `ComparativoTarefas` (barras "sem x com" por tarefa:
`<fieldset>` de rádios nativos, tabela equivalente para leitor de tela, fonte visível, movimento só com `html.anim`;
script `src/scripts/comparativo-tarefas.ts`); layouts `Base`, `Portal`, `Focus`, `Equipe`, `Legal`;
estilos `tokens.css`, `global.css`, `forms.css`; motor `src/scripts/motion.ts`; modal `equipe-modal.ts`.

**Telas da equipe (PLAN-011, passo 1, só no `astro dev`).** Páginas em `src/equipe/paginas/`, rotas em
`src/equipe/rotas.mjs` (a integração de `astro.config.mjs` as registra só em `command === 'dev'`). Componentes em
`src/components/equipe/`, estilos em `src/styles/equipe.css` (tudo sob `.eq`), scripts puros em `src/scripts/equipe/`.
Catálogo: `/equipe/componentes`.

| Componente | O que é e regras |
|---|---|
| `Pilula` | situação = texto + marcador de forma (círculo, vazado, triângulo, losango; `aria-hidden`) + token (`--brand`, `--warn`, `--info`, `--danger`, `--mute`). Nunca só cor; um vocabulário por entidade. |
| `Tabela` | `caption`, `th scope`, ordenação por botão com `aria-sort` (`tabela.ts`, estável, move as linhas existentes), filtro em lista fechada na URL, "Mostrando 1 a N" sem total, limite 50, primeira coluna é o link. Linha de 36 px (44 px abaixo de 768 px). |
| `Ficha` | `<dl>` em duas colunas; ausente = "Não informado"; campo sensível mascarado, botão "Mostrar" abre o motivo, legenda "Registrado ao revelar". |
| `DialogoMotivo` | `<dialog>` do padrão da seção 8: título é a ação, motivo de 3 a 300 com contador, chips, aviso "Fica na auditoria…", foco no campo, Esc, foco volta (`dialogo.ts`). |
| `DialogoReauth` | "Confirme que é você" (D-15, PLAN-014 C7): senha + código do app, **pedidos a cada ação que muda algo**, sem validade (nada de "Vale 5 min"), erro único, retoma sem perder o motivo; código repetido pede para esperar o próximo. Na tela real a senha e o código vão no corpo da própria ação. Os componentes de exemplo (maquete, só no `astro dev` sem API) ainda trazem o texto antigo "Vale 5 min" (ficha ARES-QA-117). |
| `Estado` | vazio, carregando (esqueleto sem animação, `aria-busy`), erro (mensagem, código, "Tentar de novo"), sem permissão, conflito. |
| `ResultadoAcao` | aviso na página (`aria-live="polite"`) que fica até ser dispensado; resultado novo vem de um `<template>` clonado. |
| `BannerAmbiente` | faixa "Dados de exemplo" com o seletor "Estado" (`?estado=`, lista fechada). |
| `Estado` com `repetir` | (tela 4) no erro, "Tentar de novo" vira link para a mesma tela (funciona sem JavaScript); sem `repetir` continua botão de exemplo. Números do Início: lista de links `eq-num` (valor + rótulo, `aria-label` com o nome completo). |

**Moldura da equipe (PLAN-011, passo 2).** `layouts/Equipe.astro` com `MenuLateral` (itens já filtrados pela visão no servidor; links levam `?como=`), `BarraTopo` (área, pessoa, papel, busca por e-mail completo ou id, `SeletorTema`, "Sessão 27 min", "Reautenticado 4:32" simulado, só na maquete: no modo real não existe janela de reautenticação (D-15); botão "Trocar de área" acima de "Sair" no menu lateral, só no modo real e só para o Admin (D-12, C9); lista de atalhos), `VerComo` (links `?como=suporte|financeiro|admin`, lista fechada, outro valor = suporte), `AvisoSessao` (`<dialog>` com `aria-labelledby`, "Continuar sessão" só por clique, foco volta) e `SoPara` (trecho que só algumas visões veem, recortado no servidor). Scripts `tema.ts`, `aviso-sessao.ts`, `atalhos.ts` (atalhos só navegam e nunca valem dentro de campos). Quem abre cada tela vem de `src/equipe/rotas.mjs`; a área Admin fica em `/equipe/admin/*`.

**Visual de dashboard da equipe (PLAN-011, passo A, direção do dono de 04/12/2026).** O dono pediu primeiro fundo branco; depois
voltou atrás: a área da equipe usa o padrão da Órbita (tema pelo sistema ou pela escolha, fontes, superfícies, verde da marca, raios),
só mais intuitiva: título da página com uma linha dizendo para que serve (`eq-resumo`), cartões com borda de 1 px e sem sombra,
item ativo do menu com barra de 3 px e negrito (não só cor), tabela compacta com cabeçalho fixo e linha com hover e foco, estado
sempre com forma ou seta e texto, número sempre com rótulo e contexto ("vs. semana passada"). Peças novas (todas em `/equipe/componentes`,
scripts em `src/scripts/equipe/`, sem dependência e sem `innerHTML`):

| Peça | O que é e regras |
|---|---|
| `TabelaDados` | opt-in `ordenavel` (botão com `aria-sort`; texto em português, número e data ISO; `tabela.ts`) e `filtroRapido`; primeira coluna é o link. |
| `FiltroRapido` | "Filtrar nesta lista": esconde linhas na hora, sem formulário e sem envio, contagem "N de M" em região `aria-live` (`filtro-rapido.ts`). |
| `Toasts` e `toast.ts` | região `role="status"` educada; aviso com "Feito.", "Erro." ou "Aviso.", botão Fechar, sem timer; no máximo 4. |
| `CartaoKpi` | rótulo, valor, variação com seta e palavra contra um período escrito, minigráfico e link opcionais. |
| `Sparkline`, `GraficoBarras` | SVG pronto no servidor (`grafico.ts`): barra até 24 px com topo de 4 px, grade de 1 px, eixo a partir de 0, um eixo só, legenda a partir de 2 séries, dica por mouse e por setas (Esc fecha) e "Ver como tabela". Uma série usa `--brand`; duas usam `--serie-1` e `--serie-2` (`#257de0`/`#e0601a` no claro, `#338ced`/`#e76624` no escuro, validadas com o `validate_palette.js` do dataviz). |
| `Abas` | controle segmentado `role="tablist"`, setas, Home e End, ativação automática (`abas.ts`). |
| Menu lateral recolhível | botão com `aria-expanded`; recolhido só ícones, nomes continuam para o leitor de tela; estado não guardado (`lateral.ts`). |
| `FichaCliente` | cartão do cliente: nome, plano e situação, "Copiar" e-mail e id (toast, com campo de reserva se a área de transferência faltar), abas Conta, Assinatura, Plugin e Histórico, seções `details`, linha do tempo e ações de exemplo (`ficha-cliente.ts`). Usada na tela 6. |

**Passo B (Início e Chamados, mais interação para o Admin).** O número vira `CartaoKpi` com variação e minigráfico (só com os números que a visão já vê); a fila do Início é `TabelaDados` (ordena e "Filtrar nesta lista"). Só no Admin: gráfico "Chamados por dia" com abas 7/30 dias, cartão "Atalhos do admin", e em Chamados a seleção por linha com "selecionar todos os visíveis", a barra de ações em lote ("N selecionados", "Atribuir a…", "Marcar como resolvido") e o responsável por linha; tudo mostra só um aviso de exemplo (`chamados-lote.ts`). O recorte é no servidor (`SoPara` mais dado só no JSON do Admin): Suporte e Financeiro não recebem esses controles no HTML. Os chips de situação com contagem valem para todas as visões. Link de dado em `TabelaDados` e `CartaoKpi` passa por `hrefSeguro` (`#trecho` ou `/caminho`; o resto vira texto).

Tokens `--warn`, `--danger` e `--info` existem só em `equipe.css` (bloco 1, Q-P7 aguardando o dono: opção A com vermelho ou
opção B no padrão atual da marca); não estão em `tokens.json`. Tema: mesma chave `of-theme` do Portal e do `Base.astro`.

Estrutura de página de aplicação: menu lateral de 248 a 264 px com itens de 40 a 42 px (atual com marcador de 3 px em
`--brand`), cabeçalho de 72 px com o título da página em serifa 1.375rem, caminho "Órbita › Área › Página" no topo,
rodapé curto. No celular, o Portal usa barra inferior de 5 itens (60 px, "Mais" abre folha de baixo); a equipe usa só
consultas rápidas.

Cartão do cliente (tela 6 do PLAN-011, `CartaoCliente.astro`, sobre a `FichaCliente`): um só cartão com tudo do cliente para a visão (abas Conta, Assinatura só para Financeiro e Admin, Plugin, Aparelhos, Chamados e Histórico), copiar e-mail e id, seções que abrem e uma lista de ações com a ajuda escrita de cada uma. Situação sempre com forma e texto. Documento inteiro só na área Admin, depois de motivo e reautenticação, por 60 segundos e sem ir para a URL. Apagar pede o id digitado. Busca só por e-mail completo ou id, e a resposta sem resultado é igual para qualquer texto.

## 15. Telas de admin e suporte (contexto que já está decidido)

Fontes: `docs/design-equipe.md`, `docs/admin.md`, `docs/suporte.md`.

- **Marca + ferramenta:** cores, fontes e logo da Órbita, mas **denso e direto** (tabelas, filtros, atalhos), **sem
  animação e sem fotos**. Computador primeiro; no celular só consulta rápida (ver chamado, aprovar reembolso).
- **Tema segue o sistema**, com botão para trocar. O tema escuro da equipe usa os tokens escuros; a escala de texto
  compacta (corpo 0.875rem, tabela 0.875rem, th 0.75rem) e o token `--warn` entram no passo 1 do plano de design.
- Componentes a criar no passo 1 (não existem ainda): tabela com filtro e ordenação, pílula de situação, ficha de
  dados, **diálogo de motivo**, aviso de reautenticação, estados vazio/carregando/erro, página `/equipe/componentes`.
- Auditoria: toda ação da equipe tem motivo, aparece no histórico e na cadeia de hashes; a tela mostra quem fez, quando
  e por quê, nunca o dado sensível em claro.

## 16. Checklist para qualquer design novo

1. Só tokens (cor, espaço, raio, fonte); nenhum hex; funciona nos dois temas?
2. Títulos em serifa, corpo em Hanken, overline na classe; parágrafos começam com maiúscula?
3. Um botão primário por bloco; hover só troca cor ou borda; foco visível; 44 px de alvo?
4. Formulário usa `forms.css`; erro com "!" e frase; foco no primeiro inválido; mensagens em pt-BR?
5. Vazio, carregando, erro e sucesso estão desenhados?
6. Pop-up no padrão da seção 8 (centralizado, sem imagem, ×/fundo/Esc, foco devolvido)?
7. Movimento só com `.anim`; nada move conteúdo no hover; `prefers-reduced-motion` testado?
8. Valor externo só por `textContent`; dado sensível mascarado; ação destrutiva com confirmação e motivo?
9. Texto sem promessa, sem "melhor", sem número de ganho sem fonte; o que não é decisão vira "a definir"?
10. Telas mobile (560, 768, 960) revisadas; a equipe só com consulta rápida no celular?
