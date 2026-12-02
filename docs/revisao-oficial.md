# Revisão oficial dos textos do site

Aberto em 30/11/2026. Junta o que foi pedido na revisão dos textos: o que já mudou, o que fica marcado para rever
depois e onde está a revisão jurídica.

---

## 1. Feito em 30/11/2026

| # | Pedido | Onde | O que mudou |
|---|---|---|---|
| 1 | Trocar "a norma, a súmula ou o julgado" por "o dispositivo legal" | Página inicial, texto principal (`src/components/Hero.astro`) | "…devolve a resposta com o dispositivo legal para você conferir." |
| 2 | Tirar "Cartão, Pix ou boleto · cancele quando quiser · funciona no Claude" | Página inicial, texto principal (`Hero.astro`) | Linha removida |
| 5 | Tirar a pergunta "E se a IA errar?" | Página inicial, "Antes de assinar" (`src/pages/index.astro`) | Pergunta removida; "Posso cancelar quando quiser?" passou a abrir primeiro |
| 6 | "Funciona com qual IA?" com as IAs escolhidas | Página inicial, "Antes de assinar" | "Com o Claude, o ChatGPT, o Gemini e o Copilot…", com link para a página Instalar |
| 8 | Tirar "O plugin não aparece no Claude" | Ajuda (`src/pages/ajuda.astro` e a busca do Portal em `src/data/ajuda.ts`) | Pergunta removida; o passo 2 da página Instalar agora leva à pergunta "Como instalo o plugin no Claude?" |
| 9 | Resposta curta sobre dados | Ajuda ("O que acontece com meus dados e minhas consultas?") e página inicial ("O que acontece com meus dados?") | "Confira os Termos de uso e a Política de privacidade.", os dois com link |
| 10 | Novo texto da caixa de consentimento | Formulário de contato da Ajuda (`src/components/Contact.astro`) | "Concordo que a Órbita use estes dados conforme descrito na Política de Privacidade." (com link), sem a limitação "só para responder a esta mensagem" |

## 2. Para rever depois

| # | O que | Onde está | Quando rever |
|---|---|---|---|
| 3 | Seção "Três passos, sem treinamento" | Página inicial, seção "Como funciona" (`src/pages/index.astro`, `#como-funciona`) | Depois de publicar o plugin na loja do Claude: conferir se os passos (assinar, instalar, perguntar) batem com o caminho real |
| 4 | Seção "Na IA que você já usa" | Página inicial, seção `#ias` (`src/components/AiConnections.astro`) | Junto com o item 3: como cada IA aparece, o que já está disponível e o que é "em breve" |
| 7 | Pergunta "Como instalo o plugin no Claude?" | Ajuda, primeira pergunta (`src/pages/ajuda.astro`, `#instalar`) | Depois de publicar o plugin: o nome real do menu de plugins no Claude (hoje marcado "a confirmar") e os passos |

## 2.1 Pendente para o advogado: Demo e limite de aparelhos (PLAN-009)

Trechos novos, em rascunho. Todos aparecem só com o Demo ligado (`PUBLIC_DEMO_HABILITADO=true`) e levam o rótulo
"a confirmar" no site. Os números (7 dias, 2 aparelhos, 1 no Demo, 3 desconexões em 30 dias, 30 dias sem uso, 24 meses
de guarda da marca, 90 dias de guarda dos aparelhos) são os padrões provisórios do PLAN-009 e dependem da decisão do dono.

| # | O que o advogado confere | Onde está |
|---|---|---|
| D1 | Cláusula do Demo: teste gratuito de 7 dias, sem cartão, um por pessoa, recusa para quem já foi assinante ou já usou o Demo, fim do acesso ao plugin no prazo | `src/pages/termos.astro`, seção `#demo` |
| D2 | Limite de aparelhos conectados (2 nos planos pagos, 1 no Demo), desconexão pelo cliente (3 a cada 30 dias, mais pelo suporte) e liberação automática por 30 dias sem uso | `src/pages/termos.astro`, seção `#demo` |
| D3 | Marca irreversível do e-mail para impedir Demo repetido, guardada depois da exclusão da conta (base legal e prazo) | `src/pages/privacidade.astro`, seção `#demo-aparelhos` |
| D4 | Endereço IP só em memória (até 24 h) para limitar ativações repetidas; dados dos aparelhos (nome da IA, datas) por até 90 dias | `src/pages/privacidade.astro`, seção `#demo-aparelhos` |
| D5 | Frases do Demo na Ajuda e na página inicial ("Como funciona o Demo?", "Posso testar antes de assinar?"), sem promessa de limite de perguntas | `src/pages/ajuda.astro`, `src/pages/index.astro` |

## 3. Revisão jurídica

O arquivo Word `docs/revisao-juridica.docx` reúne todos os textos do site que ainda precisam de revisão jurídica,
com uma explicação simples de onde cada um aparece no site. A Política de privacidade e os Termos de uso já estão
escritos no site; vão no arquivo para revisão, não para serem escritos do zero.
