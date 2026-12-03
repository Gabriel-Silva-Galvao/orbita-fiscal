# Roteiro da entrevista: página "Nossa história" e "Quem faz a Órbita"

Criado em 03/12/2026 (PLAN-009, tarefa A3). Serve para o dono completar, com a equipe, o que ainda falta em
`src/data/equipe-historia.ts` antes de a página `/nossa-historia` e a seção da landing irem ao ar.

**Regras deste roteiro**

1. Nenhuma resposta é inventada. Onde a entrevista de 02/12/2026 já respondeu, o roteiro só aponta o lugar
   (`audit/reports/ENTREVISTA-equipe-orbita-fiscal.md`, "ENTREVISTA" daqui em diante, com o número da linha) e pede para
   confirmar ou completar. Os fatos não são copiados para este arquivo nem para o código.
2. Quem decide o que entra é o dono. Quem marca um campo como `revisado` (com `revisadoEm`) é só o dono, depois do
   parecer do advogado. Esta tarefa não marcou nada.
3. Sem número sem medição (DN-17) e sem foto sem autorização assinada (DN-21): seções 3 e 4.
4. ~~A página só vai ao ar com todos os campos `revisado`, nenhuma foto sem autorização e o parecer do advogado (DN-18).~~
   **Substituída em 03/12/2026 pela decisão do dono** (ver "Atualização de 03/12/2026" abaixo): a página vai ao ar sem essa
   trava; a revisão do dono, o parecer do advogado e as autorizações viram observação.

**Atualização de 03/12/2026 (PLAN-009-REMEDIATION, decisões do dono).** Onde este roteiro disser o contrário, vale isto:

- **Frases pessoais retiradas.** João, Mauro e Ana não têm mais `frase` (o campo saiu do tipo, dos dados e do cartão). As
  perguntas sobre `equipe[joao].frase`, `equipe[mauro].frase` e `equipe[ana].frase` (seção 2) e a parte "e frase" da A2
  (seção 3) não precisam mais ser respondidas.
- **Ana aparece como "Engenheira de computação"** (cargo formal e resumo da landing), e não mais como graduanda. A pergunta
  sobre período e declaração de matrícula (`equipe[ana].curriculo[0]`) fica como confirmação do dono: a conclusão do curso
  é fato dele.
- **"Até 10x"** é publicado como estimativa interna do escritório, sem medição formal, com a fonte visível sob o gráfico
  interativo (`solucao.comparativo`, que substitui `solucao.grafico`). A seção 4 continua valendo para qualquer número novo.
- **Autorizações viram observação** (ARES-QA-035 e ARES-QA-037; ficha geral OBS-001 no `docs/seguranca/registro.json`):
  a autorização de cada pessoa (João, Mauro e Ana) para nome, biografia e foto não trava a página. O que continua valendo
  no código é que **foto real só com `foto.autorizada: true`**, marcada só pelo dono. Os termos assinados seguem fora do
  repositório e continuam a cargo do dono; a seção 3 permanece como a lista do que perguntar a cada pessoa.
- **Parecer do advogado** (A6): passa a ser observação, não trava (risco de CDC/CONAR e de LGPD ficam com o dono; FINAL-REVIEW-6,
  seção 8).

**Como ler os caminhos.** Os caminhos entre crases são os do objeto `dados` do arquivo de dados. As três pessoas ficam em
`equipe[<id>]` com `id` = `joao`, `mauro` ou `ana` (a lista `fundadores` repete as mesmas pessoas e não é contada de novo).
Exemplo: `equipe[ana].cargoFormal`.

**Situação hoje** (conferida pelo script de checagem desta tarefa): 63 campos de texto, 8 em `a-preencher` (seção 1),
55 em `rascunho` (seção 2), nenhum `revisado`. Mais 4 itens que não são texto, mas pedem pergunta: três `foto.autorizada`
(seção 3) e `solucao.grafico` (seção 4).

---

## 1. Perguntas obrigatórias: os 8 campos `a-preencher`

Cada uma pede um fato que ainda não existe no arquivo de dados. "Respondida em parte" quer dizer que a entrevista já traz
algo, mas o campo continua a preencher.

### 1.1 João

#### Q01 · `equipe[joao].desde`
**Em que mês e ano o João fundou o escritório? Existe um documento que mostre essa data (contrato social, registro)?**
Respondida em parte: ENTREVISTA, João, linha 21 ("cerca de 5 anos", estimativa do dono, "confirmar a data"). Falta a data.
Resposta do dono: ______________________

#### Q02 · `equipe[joao].fotoCampo`
**O João quer aparecer com foto? Se sim: quem tira, quando, e ele assina a autorização de uso (seção 3, A4)?**
Respondida em parte: ENTREVISTA, "Decisões do dono", linha 42 ("por enquanto só as iniciais"). Falta saber se haverá foto
algum dia e a autorização.
Resposta do dono: ______________________

### 1.2 Mauro

#### Q03 · `equipe[mauro].desde`
**Em que mês e ano o Mauro entrou no escritório (ou virou sócio)? A data é a mesma do João?**
Respondida em parte: ENTREVISTA, Mauro, linha 31 ("mesma época do João, cerca de 5 anos, a confirmar"). Falta a data.
Resposta do dono: ______________________

#### Q04 · `equipe[mauro].fotoCampo`
**O Mauro quer aparecer com foto? Se sim: quem tira, quando, e ele assina a autorização (seção 3, A4)?**
Respondida em parte: ENTREVISTA, "Decisões do dono", linha 42.
Resposta do dono: ______________________

### 1.3 Ana

#### Q05 · `equipe[ana].cargoFormal`
**Qual é o título formal do cargo da Ana no escritório (como está no contrato ou na carteira)? O texto "Governança e
implementação de IA" é só a descrição do que ela faz ou é o cargo?**
Respondida em parte: ENTREVISTA, Ana, linha 6 ("título formal [a confirmar]").
Resposta do dono: ______________________

#### Q06 · `equipe[ana].fotoCampo`
**A Ana quer aparecer com foto? Se sim: quem tira, quando, e ela assina a autorização (seção 3, A4)?**
Respondida em parte: ENTREVISTA, Ana, linha 17 ("Foto: [a confirmar]") e "Decisões do dono", linha 42.
Resposta do dono: ______________________

### 1.4 Escritório: linha do tempo

#### Q07 · `linhaDoTempo[0].ano`
**Em que ano (e mês, se souber) o escritório começou a usar IA no trabalho? A conta de "três anos" parte de quando?**
Respondida em parte: ENTREVISTA, "Decisões do dono", linha 44 ("últimos 3 anos" vale para o escritório todo) e "Escritório",
linha 57 (o "desde quando" continua `[a confirmar]`). Falta o ano. Com o ano, "há três anos" (em `landing.texto` e
`tresAnos`) pode virar "desde <ano>", que não envelhece.
Resposta do dono: ______________________

#### Q08 · `linhaDoTempo[0].marco`
**Qual foi o marco real daquele ano (um fato que aconteceu no escritório)? Quais outros marcos entram na linha do tempo
(um por ano, no máximo)? Sem nome de cliente e sem número que não tenha fonte (seção 4).**
Não respondida: a entrevista não traz nenhum marco.
Resposta do dono: ______________________

---

## 2. Confirmação do que está em `rascunho` (ainda não `revisado`)

Os 55 campos abaixo já têm texto, tirado da entrevista. Para cada um o dono confirma que está certo, a pessoa autoriza o
texto final e a fonte (diploma, ato, contrato) existe (seção 4). A pergunta específica de cada campo vem na terceira coluna.
"Entrevista" aponta onde o fato foi dito. Toda linha leva, além da pergunta própria, a pergunta-padrão
**P0: o texto está certo, a pessoa autoriza e há comprovante quando for fato verificável?**

### 2.1 João

| Campo | Entrevista | Pergunta (além de P0) |
|---|---|---|
| `equipe[joao].nome` | seção João | Grafia exata do nome. O nome inteiro pode aparecer? (A1) |
| `equipe[joao].papel` | linha 20 | O título "Sócio Fundador" é o do contrato social? "Fundador" é só dele? |
| `equipe[joao].contribuicao` | linha 54 | "O contencioso tributário" descreve bem a área dele? |
| `equipe[joao].resumoLanding` | linhas 20 e 54 | A linha curta da landing diz o que ele quer que diga? |
| `equipe[joao].curriculo[0]` | linha 22 | Graduação em Direito (UFMG): ano de formatura e diploma. |
| `equipe[joao].curriculo[1]` | linha 22 | Especialização em Direito Tributário (IBET): concluída? certificado? |
| `equipe[joao].curriculo[2]` | linha 22 | Especialização em Direito Público (PUC Minas): concluída? certificado? |
| `equipe[joao].curriculo[3]` | linha 23 | "Mais de 17 anos": contados a partir de qual ano? "Alta complexidade" é descrição dele ou precisa de exemplo? |
| `equipe[joao].curriculo[4]` | linha 24 | Quais conselhos administrativos estaduais e o CART-BH, em que períodos, com que documento (nomeação, ata, certidão)? |
| `equipe[joao].curriculo[5]` | linha 24 | Conselho de Contribuintes de MG: período e documento. |
| `equipe[joao].trajetoria[0]` | linhas 22 e 23 | Repete o currículo (`repetido`). "Tributos federais e municipais" está certo? |
| `equipe[joao].trajetoria[1]` | linha 24 | Repete o currículo (`repetido`). Mesmas perguntas do `curriculo[4]` e `[5]`. |
| `equipe[joao].trajetoria[2]` | linha 26 | A visão de que a IA seria o futuro desde o começo: ele confirma a frase narrada? |
| `equipe[joao].trajetoria[3]` | linhas 25 e 41 | Trecho genérico "Atrás de cada processo existe uma família…", retirado em 03/12/2026 por decisão do dono (PLAN-010, T-bio); a chave `generico` deixou de existir. Existe um caso real que ele possa contar, sem nome de cliente e com autorização e sigilo? Se sim, o trecho volta com o fato. |
| `equipe[joao].frase` | linha 43 (escolha A) | Ele aprova esta frase como dele? "Quem já decidiu em conselhos de recursos" é alegação de experiência: precisa de comprovante e do advogado (N4). |

### 2.2 Mauro

| Campo | Entrevista | Pergunta (além de P0) |
|---|---|---|
| `equipe[mauro].nome` | seção Mauro | Grafia exata do nome. O nome inteiro pode aparecer? (A1) |
| `equipe[mauro].papel` | linha 31 | "Sócio" é o título do contrato social? |
| `equipe[mauro].contribuicao` | linha 54 | "A visão contábil e financeira" descreve bem a área dele? |
| `equipe[mauro].resumoLanding` | linhas 31 e 33 | A linha curta da landing ("advogado e contador") diz o que ele quer? |
| `equipe[mauro].curriculo[0]` | linha 32 | Graduação em Direito (UFMG): ano e diploma. |
| `equipe[mauro].curriculo[1]` | linha 32 | Especialização em Direito Tributário (IBET): concluída? certificado? |
| `equipe[mauro].curriculo[2]` | linha 32 | Graduação em Ciências Contábeis (IBMEC): ano e diploma. |
| `equipe[mauro].curriculo[3]` | linha 33 | "Advogado e contador, quase 10 anos": contados a partir de quando? Os dois registros profissionais estão regulares? (não se publica o número) |
| `equipe[mauro].curriculo[4]` | linha 33 | "Tributos federais, estaduais e municipais" e "consultoria estratégica": ele confirma o alcance? |
| `equipe[mauro].trajetoria[0]` | linhas 32 e 33 | Repete o currículo (`repetido`). Mesmas perguntas dos itens acima. |
| `equipe[mauro].trajetoria[1]` | linha 35 | A visão de que a IA seria o futuro desde o começo: ele confirma a frase narrada? |
| `equipe[mauro].trajetoria[2]` | linhas 34 e 41 | Trecho genérico "Ser advogado e contador ao mesmo tempo muda o olhar…", retirado em 03/12/2026 por decisão do dono (PLAN-010, T-bio). Existe um exemplo contábil-tributário real (linha 37) que ele possa contar, sem nome de cliente e com autorização? Se sim, o trecho volta com o fato. |
| `equipe[mauro].frase` | linha 43 (escolha B) | Ele aprova esta frase como dele? "Eficiência que a tecnologia nos permite" é alegação a revisar (N2). |

### 2.3 Ana

| Campo | Entrevista | Pergunta (além de P0) |
|---|---|---|
| `equipe[ana].nome` | seção Ana | O sobrenome entra? Grafia exata. O nome pode aparecer? (A1) |
| `equipe[ana].papel` | linha 6 | "Governança e implementação de IA" é descrição de função ou cargo? (ver Q05) |
| `equipe[ana].contribuicao` | linha 54 | "A tecnologia e a IA" descreve bem a área dela? |
| `equipe[ana].resumoLanding` | linha 6 | A linha curta da landing diz o que ela quer que diga? |
| `equipe[ana].desde` | linha 10 | "2 anos no escritório": desde qual mês e ano? Frase relativa ("há 2 anos") envelhece; trocar por data? |
| `equipe[ana].curriculo[0]` | linha 7 | Graduanda em Engenharia de Computação (CEFET-MG): em que período está? Há declaração de matrícula? |
| `equipe[ana].curriculo[1]` | linha 8 | "Cerca de 2 anos em TI": desde quando? Desenvolvimento, automação e infraestrutura, tudo isso? |
| `equipe[ana].curriculo[2]` | linha 11 | "Primeiro emprego na área": ela autoriza divulgar isso? |
| `equipe[ana].curriculo[3]` | linha 9 | "Responsável pela governança e implementação de IA": as três frentes (capacitação, curadoria de bases, soluções) estão certas? |
| `equipe[ana].curriculo[4]` | linha 9 | Desenvolvimento web, integrações via API, automações no Microsoft 365 e análise de dados: confirma a lista? |
| `equipe[ana].trajetoria[0]` | linhas 7, 8 e 11 | Repete o currículo (`repetido`). Mesmas perguntas dos itens acima. |
| `equipe[ana].trajetoria[1]` | linha 9 | Repete o currículo (`repetido`). Quais bases ela cuida hoje? |
| `equipe[ana].trajetoria[2]` | linha 13 | "Usa IA desde o início das IAs": ela confirma a frase narrada? |
| `equipe[ana].trajetoria[3]` | linha 12 | Trecho genérico "Começou criando sistemas…", retirado em 03/12/2026 por decisão do dono (PLAN-010, T-bio). A entrevista deixou "qual sistema, para quem, o que mudou" a confirmar. Qual foi o primeiro sistema que ela criou e para quem? "Toda a base que a Órbita consulta" é exato? |
| `equipe[ana].frase` | linha 16 | A redação do arquivo difere da dita na entrevista. Ela aprova o texto final? |

### 2.4 Escritório e página

| Campo | Entrevista | Pergunta (além de P0) |
|---|---|---|
| `abertura.titulo` | linha 44 | "Usamos IA no direito tributário todos os dias": vale para o escritório todo, todos os dias? |
| `abertura.subtitulo` | linhas 14 e 44 | "Cansaram de ver a IA errar a lei" afirma algo sobre IAs de terceiros: os três concordam com o tom? O advogado revisa (N2). |
| `landing.titulo` | linha 54 | O título "Quem está por trás da Órbita" serve? (DN-20: sem "MVP") |
| `landing.texto` | linhas 44 e 54 | "Engenheira de computação": a Ana é graduanda (`equipe[ana].curriculo[0]`). Trocar o termo? O dono decide. "Há três anos": ver Q07. "A base de leis e julgados com a fonte": descreve o que o plugin entrega hoje? |
| `quemCriou` | linhas 54 e 55 | João, Ana e Mauro, cada um com a sua área: está certo? Mais alguém participou e quer ser citado? |
| `tresAnos` | linhas 44 e 57 | "O escritório inteiro usa IA há três anos": ver Q07. "Profissional por profissional, aprendendo a perguntar, a conferir e a organizar a base": é o que aconteceu? |
| `aprendizados[0]` | linha 14 | A cena (IA sem a lei certa, sem acesso à documentação, resposta sem fonte ou com fonte errada): qual IA e quando? Houve caso (sem nome de cliente)? |
| `aprendizados[1]` | linha 14 | "A IA de uso geral não foi pensada para o jurídico": é opinião do escritório. O advogado revisa (N2). |
| `solucao.texto` | linhas 15 e 55 | "Gasta bem menos capacidade e acerta mais": há medição? A entrevista deixou os números de redução e de acerto `[a confirmar]`. Seção 4. |
| `solucao.eficiencia` | linha 58; decisão de 03/12/2026 no arquivo de dados | Seção 4 (DN-17). |
| `solucao.baseEficiencia` | linha 58; decisão de 03/12/2026 no arquivo de dados | Seção 4 (DN-17). |
| `convite.titulo` | linha 55 | "Use a base que nós mesmos usamos": o escritório usa a mesma base que o cliente recebe? |

---

## 3. Autorizações (DN-21)

Cada pessoa citada assina uma autorização antes de a página ir ao ar. Perguntas ao dono (e depois a cada pessoa):

- **A1. Nome.** Cada uma das três pessoas autoriza o uso do nome (e das iniciais no avatar) na página `/nossa-historia` e
  na seção da landing? Em que forma (termo assinado)? Os termos ficam fora do repositório, porque trazem dado pessoal. Onde
  serão guardados e por quem?
- **A2. Texto final.** Cada pessoa leu e aprovou o texto final de nome, cargo, currículo, trajetória e frase? A frase entre
  aspas é declaração dela: ela precisa concordar com a redação exata.
- **A3. Trajetória.** Os três trechos genéricos (antes em `equipe[joao].trajetoria[3]`, `equipe[mauro].trajetoria[2]` e
  `equipe[ana].trajetoria[3]`) foram **retirados em 03/12/2026 por decisão do dono (PLAN-010, T-bio)**; a trajetória que
  sobra é narrada pela Órbita só com fatos da entrevista. A pergunta "existe um caso real?" continua aberta. A DN-22 (primeira pessoa ou narrada) segue em aberto: qual
  será? Se um caso real entrar, o cliente autorizou e o sigilo está preservado (ENTREVISTA, João, linha 25)? Sem nome de
  cliente em nenhum caso.
- **A4. Foto.** Hoje o retrato é uma ilustração neutra, não foto de pessoa, e `foto.autorizada` está `false`:
  `equipe[joao].foto.autorizada`, `equipe[mauro].foto.autorizada`, `equipe[ana].foto.autorizada`. A decisão de 02/12/2026
  (ENTREVISTA, linha 42) é "só as iniciais por enquanto". Para trocar por foto real: a pessoa assina a autorização de uso
  da imagem (finalidade, onde aparece, por quanto tempo, direito de retirada); a foto é feita para isso e guardada no próprio
  site, não em banco de imagens; o texto alternativo diz "Foto de <nome>". `autorizada: true` só junto da autorização e só
  pelo dono.
- **A5. Retirada.** Como uma pessoa pede para sair da página? Quem recebe o pedido, em que prazo o conteúdo é retirado
  (basta voltar o campo para `rascunho`; ver T-22 do PLAN-009)? Qual e-mail de contato?
- **A6. Advogado.** Quem é o advogado que revisa a página (DN-18)? Qual a data prevista do parecer? A página só sai com o
  parecer, e os itens dele estão em `docs/revisao-oficial.md`, seção 2.2.
- **A7. Outras pessoas.** Mais alguém da equipe deve aparecer? Cada nova pessoa entra com a mesma estrutura e os mesmos
  campos, e com a mesma autorização.

---

## 4. Fontes exigidas para número e alegação (DN-17: sem número sem medição)

Regra: nenhuma alegação de ganho, tempo, acerto ou capacidade entra na página sem uma fonte que o leitor possa conferir, e
número sem medição documentada não entra. "Até" não dispensa a prova (CDC art. 37 e 38; CONAR; regras de publicidade da
advocacia; a conferir pelo advogado). Perguntas por alegação:

| Alegação | Campo | Que fonte o dono precisa trazer | Situação hoje |
|---|---|---|---|
| "Eficiência aumenta em até 10x" | `solucao.eficiencia` | Medição documentada: data, quem mediu, quantas pesquisas, tempo antes e depois, método. Ou a frase sai sem número (opção (a) do PLAN-009, DN-17). | Só a "estimativa interna, sem medição formal" dita em 03/12/2026. A entrevista de 02/12 decidiu "sem horas e sem multiplicador" (ENTREVISTA, linha 51) e deixou a base `[a confirmar]` (linha 58). O dono confirma qual vale? |
| Gráfico "1x contra 10x" | `solucao.grafico` | A mesma medição do item acima. | Referência de 1 contra 10, não é medição. |
| Texto da base do "até 10x" | `solucao.baseEficiencia` | O que exatamente foi estimado, por quem, em que período, com quantos casos. | Estimativa interna, sem medição. Uma "fonte" que diz "estimativa interna" não é medição: o advogado decide se o texto basta (N1). |
| "Gasta bem menos capacidade e acerta mais" | `solucao.texto` | Medição de tokens e de acerto, ou texto sem comparativo. | A entrevista deixou os números `[a confirmar]` (ENTREVISTA, Ana, linha 15). |
| "Mais de 17 anos", "quase 10 anos", "cerca de 2 anos", "2 anos no escritório" | `equipe[joao].curriculo[3]`, `equipe[mauro].curriculo[3]`, `equipe[ana].curriculo[1]`, `equipe[ana].desde` | Ano de início de cada contagem e um comprovante (currículo assinado, carteira, contrato). | Só a fala do dono. |
| Formações (UFMG, IBET, PUC Minas, IBMEC, CEFET-MG) | `curriculo` das três pessoas | Diploma, certificado ou declaração de matrícula (a Ana é graduanda). | Só a fala do dono. |
| Cargos nos conselhos (CART-BH, conselhos estaduais, Conselho de Contribuintes de MG) | `equipe[joao].curriculo[4]`, `equipe[joao].curriculo[5]` | Ato de nomeação, ata ou certidão do órgão, com o período. | Só a fala do dono. |
| "Sócio Fundador" e "Sócio" | `equipe[joao].papel`, `equipe[mauro].papel` | Contrato social e alterações. | Só a fala do dono. |
| "Quem já decidiu em conselhos de recursos" | `equipe[joao].frase` | O mesmo comprovante dos conselhos, e o advogado diz se a frase é promessa de resultado (N4). | Só a fala do dono. |
| "O escritório inteiro usa IA há três anos" | `landing.texto`, `tresAnos` | A data de início (Q07). | A entrevista decidiu que vale para o escritório todo (linha 44), sem data. |
| "A mesma base que nós usamos" | `convite.titulo` | Confirmação de que é a mesma base. | Sem fonte. |

**Se um número do comparativo entrar na página** (não está no arquivo de dados hoje): a fonte é o comparativo do site
(`src/data/comparacao.ts`, "A mesma pergunta. Com e sem a Órbita", Claude Opus 5.5, 16/11/2026). Ele mede fontes citadas e
palavras, **não horas nem tokens**; a entrevista também registra que em 2 de 5 casos a resposta sem o plugin trouxe itens
que a com plugin não cobriu (ENTREVISTA, linhas 46 a 51). O texto não pode dizer que o plugin "sempre cobre mais". O mesmo
vale para qualquer "em segundos" do rascunho: só com medição.

---

## 5. Depois da entrevista

1. O dono anota as respostas (aqui ou em um arquivo novo em `audit/reports/`) e junta os comprovantes e os termos
   assinados, fora do repositório.
2. Em outra tarefa, os fatos confirmados entram em `src/data/equipe-historia.ts`. Os campos continuam `rascunho`.
3. O advogado revisa a página (itens N1 a N6 de `docs/revisao-oficial.md`).
4. Só então o dono marca cada campo `revisado`, com `revisadoEm`, e `foto.autorizada: true` onde houver foto e termo.
5. Rodar `npm run test:site` (a trava de publicação e o teste de alegações sem fonte).
