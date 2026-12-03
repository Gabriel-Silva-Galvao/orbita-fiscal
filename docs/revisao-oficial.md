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
| D6 | Frase "Os limites de uso do Demo ainda serão definidos" e "a sua conta continua" depois do fim do Demo: se o termo pode ir ao ar sem o limite escrito e se a promessa de que a conta continua é aceitável | `src/pages/termos.astro`, seção `#demo` |
| D7 | Aceite dos termos exigido para ativar o Demo (`aceite_termos`, só `true` é aceito): se o aceite remete à cláusula do Demo e às marcas guardadas (e-mail, IP, aparelhos) descritas na Política de privacidade | `api/` (rota `POST /billing/demo`), `src/pages/termos.astro` (`#demo`), `src/pages/privacidade.astro` (`#demo-aparelhos`) |

## 2.2 Pendente para o advogado: página "Nossa história" (PLAN-009, tarefa A3)

**Atualização de 03/12/2026 (decisão do dono):** a página `/nossa-historia` e o resumo "Quem faz a Órbita" na landing
**estão no ar em produção, sem trava de 404**. O parecer do advogado e a revisão do dono (DN-18, substituída) passam a ser
**observação, não trava** (ficha OBS-001 no `registro.json`; risco de LGPD e de CDC/CONAR fica com o dono). O que mudou:
sem frases pessoais, a Ana é "Engenheira de computação", o "até 10x" é estimativa interna com a fonte visível sob o gráfico
interativo (`solucao.comparativo`, que substituiu `solucao.grafico`), e foto real só com `foto.autorizada: true`. Os itens
abaixo seguem como lista do que o advogado pode conferir; N3 e N4 já não valem para a "graduanda" e as frases, que saíram.

Alguns campos da página seguem em `rascunho`, e só o dono marca `revisado`. O que falta de
fato, pergunta por pergunta, está em `docs/historia-entrevista.md`. Os fatos (nomes, cargos, formações, conselhos, datas)
vêm da entrevista do dono de 02/12/2026 e ainda **não têm comprovante**; o advogado pode pedir os documentos antes de opinar.
Os artigos de lei citados abaixo são só indicação, a conferir pelo advogado: nenhum foi validado.

| # | O que o advogado confere | Onde está |
|---|---|---|
| N1 | Frase de eficiência "em até 10x", o gráfico "1x contra 10x" e o texto da base ("estimativa interna, sem medição formal"): se pode ir ao ar sem medição, se "até" dispensa a prova, se a redação da base basta ou se o número sai (CDC art. 37 e 38, CONAR e regras de publicidade da advocacia, a conferir). O PLAN-009 recomendava não publicar número sem base (DN-17); o dono pediu a frase em 03/12/2026 e, nesse mesmo dia, decidiu publicar como estimativa interna, com a fonte visível; o parecer jurídico é observação | `src/data/equipe-historia.ts`: `solucao.eficiencia`, `solucao.comparativo` (antes `solucao.grafico`), `solucao.baseEficiencia`; seção "A resposta" da página |
| N2 | Alegações sobre o produto e sobre outras IAs: "gasta bem menos capacidade e acerta mais", "a IA de uso geral não foi pensada para o jurídico", "cansaram de ver a IA errar a lei", "uma IA bem treinada e uma resposta sem a lei certa", "eficiência que a tecnologia nos permite". Se há comparação indevida, promessa de resultado ou afirmação sem base | `src/data/equipe-historia.ts`: `solucao.texto`, `aprendizados[0]`, `aprendizados[1]`, `abertura.subtitulo`, `equipe[mauro].frase` |
| N3 | Títulos e credenciais de advogados na página: "Sócio Fundador", "Sócio", formações e especializações, "mais de 17 anos", "quase 10 anos", "ex-conselheiro" do CART-BH, de conselhos estaduais e do Conselho de Contribuintes de MG, e a Ana como "graduanda" (a landing diz "engenheira de computação"). Se a forma é permitida pela regra de publicidade da advocacia (Código de Ética e Disciplina da OAB e Provimento 205/2021, a conferir) e que comprovantes guardar | `src/data/equipe-historia.ts`: `curriculo` e `papel` das três pessoas, `landing.texto` |
| N4 | Frases atribuídas às pessoas e trechos narrados: "aqui o seu problema recebe a atenção e o rigor de quem já decidiu em conselhos de recursos" (pode ser lida como promessa de resultado ou captação), as frases do Mauro e da Ana, e os três trechos genéricos de história pessoal (sem caso real; **retirados em 03/12/2026 por decisão do dono, PLAN-010 T-bio**). Se o tom é sóbrio o bastante e se os trechos narrados sem caso real podem ser lidos como relato de caso | `src/data/equipe-historia.ts`: `equipe[joao].frase`, `equipe[mauro].frase`, `equipe[ana].frase`, `trajetoria[*]` (a chave `generico` deixou de existir) |
| N5 | Dados pessoais e imagem da equipe (nome, formação, trajetória, frase e, no futuro, foto): base legal (consentimento por escrito, LGPD, e uso de imagem, Código Civil art. 20, a conferir), modelo do termo de autorização por pessoa (texto final, finalidade, prazo, direito de retirar a qualquer momento), onde guardar os termos e em quanto tempo retirar um conteúdo após o pedido | `docs/historia-entrevista.md`, seção 3; `src/data/equipe-historia.ts`: `foto.autorizada` (hoje `false`) |
| N6 | Trecho de privacidade: se a Política de privacidade precisa citar a página "Nossa história" e o tratamento de dados da equipe (hoje ela só descreve dados de clientes), ou se o termo individual de cada pessoa basta; e, para o Demo, se os itens D3, D4 e D7 cobrem o que o Demo guarda (marca do e-mail, IP em memória, aparelhos) | `src/pages/privacidade.astro` (seções de dados coletados e `#demo-aparelhos`) |

## 3. Revisão jurídica

O arquivo Word `docs/revisao-juridica.docx` reúne todos os textos do site que ainda precisam de revisão jurídica,
com uma explicação simples de onde cada um aparece no site. A Política de privacidade e os Termos de uso já estão
escritos no site; vão no arquivo para revisão, não para serem escritos do zero.
