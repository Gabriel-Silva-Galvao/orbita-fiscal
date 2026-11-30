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

## 3. Revisão jurídica

O arquivo Word `docs/revisao-juridica.docx` reúne todos os textos do site que ainda precisam de revisão jurídica,
com uma explicação simples de onde cada um aparece no site. A Política de privacidade e os Termos de uso já estão
escritos no site; vão no arquivo para revisão, não para serem escritos do zero.
