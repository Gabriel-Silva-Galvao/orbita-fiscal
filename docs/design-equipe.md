# Design das telas de suporte e admin

Plano de 30/11/2026 para desenhar as telas da equipe antes de construí-las de verdade. As regras de acesso, dados e
segurança estão em `docs/suporte.md` e `docs/admin.md`; aqui fica só o design.

## 1. Decisões (30/11/2026)

| Tema | Decisão |
|---|---|
| Estilo | **Marca + ferramenta:** cores, fontes e logo da Órbita, mas denso e direto (tabelas, filtros, atalhos), sem animação nem fotos. |
| Telas | **Computador primeiro.** No celular, só consultas rápidas (ver um chamado, aprovar um reembolso), sem tabelas largas. |
| Tema | **Segue o sistema** (claro ou escuro), com botão para trocar. |
| Aprovação | **Nas telas de `/equipe`** (só no `astro dev`, com dados de exemplo): uma tela por vez, aprovada antes da próxima. |

Ainda valem as decisões anteriores: subdomínios `suporte.` e `admin.`, app autenticador, sem "entrar como o cliente",
reembolso decidido pela equipe, chamados próprios pelo Portal e por e-mail, só uma pessoa na equipe em dias úteis.

## 2. Passo a passo

Cada passo termina com a tela aberta em `/equipe/...` para você aprovar, e um commit.

1. **Base visual.** Cores do tema escuro, escala de texto mais compacta e os componentes comuns: tabela com filtro e
   ordenação, pílula de situação, ficha de dados, diálogo de motivo (toda ação da equipe pede motivo), aviso de
   reautenticação, estados vazio, carregando e erro. Uma página `/equipe/componentes` mostra todos.
2. **Moldura.** Menu lateral por área (Suporte ou Admin), barra de cima com a área, a pessoa, o papel, a busca de
   cliente e o botão de tema; a troca "Ver como" para revisar os três papéis.
3. **Entrar.** E-mail e senha, código do app, códigos de recuperação, sessão expirada.
4. **Início do suporte.** A fila do dia e os números que importam ao abrir.
5. **Chamados.** Lista com filtros e a conversa com o cliente.
6. **Clientes.** Busca e ficha (conta, assinatura, plugin, histórico), com as ações permitidas a cada papel.
7. **Reembolsos.** Pedidos em análise com prazo, foto de uso, questionário, aprovar ou recusar com motivo da lista.
8. **Painel (admin).** Assinantes, receita, online nas últimas 24 h, alertas.
9. **Equipe e papéis.** Convidar, mudar papel, remover, resetar o segundo fator.
10. **Auditoria e Segurança.** Registro filtrável, conferência da cadeia, alertas e configuração da API.
11. **Celular.** As consultas rápidas no telefone.
12. **Revisão final.** Acessibilidade (teclado, contraste, leitores de tela), consistência e limpeza de excessos.

## 3. Perguntas que ficam para cada passo

Feitas na hora do passo, porque dependem de ver a tela:

- **Início (4):** quais números aparecem ao abrir; aviso de chamado novo (e-mail, som ou nada); meta de tempo de
  resposta.
- **Chamados (5):** situações (aberto, aguardando cliente, resolvido; falta alguma?); anexos (tipos e tamanho, F-04).
- **Clientes (6):** o Suporte vê datas e perguntas por IA ou só ativo e inativo; quais ações o Suporte faz sozinho.
- **Reembolsos (7):** oferta de retenção aqui ou no pop-up do cliente; validação do texto com o jurídico.
- **Painel (8):** quais números entram; o Suporte vê os online sem nomes.
- **Equipe (9):** lista de IPs para o `admin.`. A v1 usa só o app autenticador (D-07); a chave física fica para depois.
- **Auditoria e Segurança (10):** exportação em CSV; resposta ao pedido da LGPD de quem viu os dados; alertas por
  e-mail na hora.

## 4. Decisões por tela

### Tela 1 (04/12/2026)

Componentes (`/equipe/componentes`), decididas pelo dono:

1. **Cores de situação (Q-P7, D-11): opção A.** Tokens `--warn`, `--danger` (vermelho) e `--info` só no escopo da equipe
   (`src/styles/equipe.css`, sob `.eq`), fora de `tokens.json` e `tokens.css`. Promover ao design system é decisão futura.
2. **Densidade:** uma só (linha de 36 px no computador, 44 px abaixo de 768 px), sem alternador.
3. **Acessibilidade (Q-P4):** sem ferramenta nova; testes estáticos, script de contraste e passada manual com teclado e
   NVDA na tela 12.
4. **Nomes de exemplo:** mantidos.
