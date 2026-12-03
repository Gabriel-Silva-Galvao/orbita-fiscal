/**
 * Conteúdo de "Nossa história" e do resumo "Quem faz a Órbita" (PLAN-009, RF-A02 a RF-A05, §5.8).
 *
 * Fonte dos fatos: entrevista com o dono, 02/12/2026 (audit/reports/ENTREVISTA-equipe-orbita-fiscal.md), e o
 * rascunho de texto (RASCUNHO-conteudo-nossa-historia-orbita-fiscal.md). Nada aqui foi inventado.
 *
 * Situação de cada campo:
 *  - 'a-preencher': o dono ainda não deu o fato; o texto é "a preencher" e a `dica` diz o que entra;
 *  - 'rascunho': texto com fato do dono, ainda sem a revisão dele e do advogado;
 *  - 'revisado': só o dono marca, depois do advogado, e com `revisadoEm`. NENHUM campo está revisado nesta rodada.
 *    Decisão do dono (03/12/2026): a página e o resumo vão ao ar mesmo assim; a revisão do dono e o parecer jurídico são
 *    observação (publicavel() em src/scripts/publicacao.ts é só o indicador). Campo 'a-preencher' não é exibido em produção.
 *
 * Regras de conteúdo: sem promessa de resultado, sem nomes de clientes, sem "melhor", sem símbolos da OAB, sem frase
 * pessoal por pessoa. Número de ganho exige `fonte`: o "até 10x" é estimativa interna do escritório (`solucao.comparativo`).
 * `generico: true` marca trecho narrado sem caso real, para trocar se alguém trouxer um fato.
 */
export type Situacao = 'a-preencher' | 'rascunho' | 'revisado';

export type Campo = {
  texto: string;
  situacao: Situacao;
  revisadoEm?: string;
  fonte?: string;
  dica?: string;
  generico?: boolean;
  /** Item de `trajetoria` já coberto por `curriculo`: continua no dado, mas o pop-up não o repete em "Na Órbita". */
  repetido?: boolean;
};

export type Pessoa = {
  id: string;
  nome: Campo;
  /** Iniciais usadas como avatar enquanto não há foto autorizada. */
  iniciais: string;
  papel: Campo;
  /** Cargo formal, quando o dono confirmar (hoje só a Ana tem dúvida). */
  cargoFormal?: Campo;
  /** O que esta pessoa soma à Órbita (a sua área). */
  contribuicao: Campo;
  /** Currículo do pop-up "Ler currículo": uma linha por item (formação, depois experiência). Só fatos da entrevista. */
  curriculo: Campo[];
  trajetoria: Campo[];
  /** Desde quando está no escritório. */
  desde: Campo;
  /** Uma linha para a landing. */
  resumoLanding: Campo;
  /**
   * Retrato do cartão. Hoje é uma ilustração neutra em /equipe/<id>.svg (NÃO é foto de pessoa), por isso `autorizada: false`
   * e a trava de publicação continua exigindo a foto real. Para trocar pelo retrato real: coloque o arquivo em
   * public/equipe/ (ex.: /equipe/joao.jpg, proporção 4:5, 800x1000), troque `src`, ajuste o `alt` ("Foto de <nome>")
   * e marque `autorizada: true` SOMENTE com a autorização de uso da pessoa.
   */
  foto?: { src: string; alt: string; autorizada: boolean };
  fotoCampo: Campo;
};

const pend = (dica: string): Campo => ({ texto: 'a preencher', situacao: 'a-preencher', dica: `a preencher: ${dica}` });
const rasc = (texto: string, extra: Partial<Campo> = {}): Campo => ({ texto, situacao: 'rascunho', ...extra });

const foto = (id: string, nome: string) => ({ src: `/equipe/${id}.svg`, alt: `Foto de ${nome} em breve`, autorizada: false });

const joao: Pessoa = {
  id: 'joao',
  nome: rasc('João Galvão'),
  iniciais: 'JG',
  papel: rasc('Sócio Fundador'),
  contribuicao: rasc('o contencioso tributário'),
  curriculo: [
    rasc('Bacharel em Direito pela UFMG'),
    rasc('Especialista em Direito Tributário pelo IBET'),
    rasc('Especialista em Direito Público pela PUC Minas'),
    rasc('Mais de 17 anos em consultoria e contencioso tributário de alta complexidade'),
    rasc('Ex-conselheiro de conselhos administrativos estaduais e do CART-BH'),
    rasc('Ex-conselheiro do Conselho de Contribuintes de Minas Gerais'),
  ],
  trajetoria: [
    rasc(
      'Bacharel em Direito pela UFMG, especialista em Direito Tributário (IBET) e em Direito Público (PUC Minas). São mais de 17 anos em consultoria e contencioso tributário de alta complexidade, com tributos federais e municipais.',
      { repetido: true },
    ),
    rasc(
      'Foi conselheiro do Conselho de Recursos Tributários de Belo Horizonte (CART-BH), de conselhos administrativos estaduais e do Conselho de Contribuintes de Minas Gerais.',
      { repetido: true },
    ),
    rasc('Desde o começo do escritório, João enxergou que a IA seria o futuro e que precisava entrar na rotina o quanto antes.'),
    rasc(
      'Atrás de cada processo existe uma família, uma empresa, uma vida que depende de uma resposta.',
      { generico: true },
    ),
  ],
  desde: pend('há quanto tempo o João fundou o escritório (hoje só a estimativa de cerca de 5 anos)'),
  resumoLanding: rasc('Sócio Fundador, contencioso tributário'),
  foto: foto('joao', 'João Galvão'),
  fotoCampo: pend('foto do João, com autorização de uso'),
};

const mauro: Pessoa = {
  id: 'mauro',
  nome: rasc('Mauro Galvão'),
  iniciais: 'MG',
  papel: rasc('Sócio'),
  contribuicao: rasc('a visão contábil e financeira'),
  curriculo: [
    rasc('Bacharel em Direito pela UFMG'),
    rasc('Especialista em Direito Tributário pelo IBET'),
    rasc('Bacharel em Ciências Contábeis pelo IBMEC'),
    rasc('Advogado e contador, com quase 10 anos de experiência'),
    rasc('Integra as visões jurídica, contábil e financeira em consultoria tributária estratégica, com tributos federais, estaduais e municipais'),
  ],
  trajetoria: [
    rasc(
      'Bacharel em Direito pela UFMG e em Ciências Contábeis pelo IBMEC, especialista em Direito Tributário (IBET). Advogado e contador, com quase 10 anos de experiência, une as visões jurídica, contábil e financeira em consultoria tributária estratégica e em temas de alta complexidade, com tributos federais, estaduais e municipais.',
      { repetido: true },
    ),
    rasc('Como o João, enxergou desde o começo do escritório que a IA seria o futuro.'),
    rasc('Ser advogado e contador ao mesmo tempo muda o olhar: onde muitos veem só a lei, ele vê também os números e o caixa da empresa.', {
      generico: true,
    }),
  ],
  desde: pend('há quanto tempo o Mauro entrou no escritório (hoje só a estimativa de cerca de 5 anos, igual à do João)'),
  resumoLanding: rasc('Sócio, advogado e contador'),
  foto: foto('mauro', 'Mauro Galvão'),
  fotoCampo: pend('foto do Mauro, com autorização de uso'),
};

const ana: Pessoa = {
  id: 'ana',
  nome: rasc('Ana Flávia'),
  iniciais: 'AF',
  papel: rasc('Governança e implementação de IA'),
  cargoFormal: rasc('Engenheira de computação'),
  contribuicao: rasc('a tecnologia e a IA'),
  curriculo: [
    rasc('Engenheira de Computação pelo CEFET-MG'),
    rasc('Cerca de 2 anos em TI: desenvolvimento, automação e infraestrutura'),
    rasc('Primeiro emprego na área; foi no escritório que mergulhou na IA'),
    rasc('Responsável pela governança e implementação de IA no escritório: capacitação de equipes, curadoria de bases jurídico-tributárias e soluções de IA para o setor tributário'),
    rasc('Desenvolvimento web, integrações via API, automações no Microsoft 365 e análise de dados'),
  ],
  trajetoria: [
    rasc(
      'Engenheira de Computação pelo CEFET-MG, com cerca de 2 anos em TI: desenvolvimento de software, automação de processos e administração de infraestrutura. Esse é o primeiro emprego dela na área, e foi no escritório que ela mergulhou na IA.',
      { repetido: true },
    ),
    rasc(
      'Hoje capacita a equipe e cuida da curadoria das bases de conhecimento jurídico-tributário que o plugin consulta, além de integrações por API, automações no Microsoft 365 e análise de dados.',
      { repetido: true },
    ),
    rasc('Usa IA desde o início das IAs; no escritório, aprofundou o uso e se conectou ainda mais com o assunto.'),
    rasc('Começou criando sistemas que facilitam a vida dos colegas e hoje cuida de toda a base que a Órbita consulta.', { generico: true }),
  ],
  desde: rasc('Há 2 anos.'),
  resumoLanding: rasc('Engenheira de computação, governança e implementação de IA'),
  foto: foto('ana', 'Ana Flávia'),
  fotoCampo: pend('foto da Ana, com autorização de uso'),
};

export const dados = {
  abertura: {
    titulo: rasc('Nós usamos IA no direito tributário todos os dias. Por isso criamos a Órbita.'),
    subtitulo: rasc('Esta é a história de três pessoas que cansaram de ver a IA errar a lei e foram atrás de uma solução.'),
  },
  /** Landing: bloco curto "Quem faz a Órbita". */
  landing: {
    titulo: rasc('Quem está por trás da Órbita'),
    texto: rasc(
      'Somos advogados, contador e engenheira de computação. Há três anos o escritório inteiro usa IA no trabalho jurídico e tributário, e foi dessa rotina que nasceu a Órbita: a base de leis e julgados com a fonte, direto no Claude.',
    ),
  },
  quemCriou: rasc(
    'A Órbita nasceu dos três, cada um somando a sua área: o contencioso, com o João; a visão contábil e financeira, com o Mauro; a tecnologia e a IA, com a Ana.',
  ),
  fundadores: [joao, ana, mauro] as Pessoa[],
  equipe: [joao, mauro, ana] as Pessoa[],
  tresAnos: rasc(
    'Há três anos o escritório inteiro usa IA no trabalho jurídico e tributário. Fomos melhorando o uso, profissional por profissional: aprendendo a perguntar, a conferir e a organizar a base que a IA consulta. Essa prática, feita de erros e acertos, é o que nos ensinou o que faltava.',
  ),
  linhaDoTempo: [{ ano: pend('ano em que o escritório começou a usar IA'), marco: pend('o marco daquele ano, com um fato real da equipe') }] as {
    ano: Campo;
    marco: Campo;
  }[],
  aprendizados: [
    rasc(
      'Todo dia a mesma cena: uma pergunta tributária séria, uma IA bem treinada e uma resposta sem a lei certa. A IA gastava muita capacidade tentando achar a documentação na web e, muitas vezes, nem tinha acesso a ela. O resultado era uma resposta sem fonte, ou com a fonte errada. Para quem trabalha com tributo, isso não serve.',
    ),
    rasc(
      'A IA de uso geral não foi pensada para o jurídico. Ela escreve muito bem, mas o direito exige a lei certa, o julgado certo e a fonte para conferir.',
    ),
  ] as Campo[],
  solucao: {
    texto: rasc(
      'Em vez de esperar, criamos a solução: a Órbita, um plugin que entrega a base jurídica inteira, as leis e a base de cada estado, para o Claude buscar direto. Gasta bem menos capacidade e acerta mais.',
    ),
    /**
     * Frase de eficiência pedida pelo dono (03/12/2026): "até 10x", pelos benefícios e facilidades no dia a dia.
     * A base é uma estimativa interna, sem medição formal (campo `fonte` e `baseEficiencia`, ditos assim ao leitor).
     * Segue `rascunho`: a página só vai ao ar com a revisão do dono e do advogado (CDC art. 37 e regra de publicidade da OAB).
     */
    eficiencia: rasc(
      'Na prática do nosso escritório, com a Órbita a eficiência aumenta em até 10x, pelos imensos benefícios e facilidades que ela traz ao nosso dia a dia.',
      { fonte: 'estimativa interna do escritório, sem medição formal (informada pelo dono em 03/12/2026)' },
    ),
    /**
     * Comparativo interativo "sem x com a Órbita" (PLAN-009-REMEDIATION, R5b; decisões D-R3 e D-R4 do dono, 03/12/2026).
     * A única fonte é a estimativa interna do "até 10x" no total: NÃO há número por tarefa. As 4 tarefas mostram a mesma
     * escala (1x contra "até 10x") e a nota diz isso ao leitor. A fonte aparece sob o gráfico. Tudo em `rascunho`.
     */
    comparativo: {
      titulo: rasc('Onde a Órbita poupa tempo no dia a dia do escritório'),
      rotuloSem: rasc('Sem a Órbita'),
      rotuloCom: rasc('Com a Órbita: até 10x', {
        fonte: 'estimativa interna do escritório, sem medição formal (informada pelo dono em 03/12/2026)',
      }),
      escala: { sem: 1, com: 10 },
      fonte: rasc('Fonte: estimativa interna do nosso escritório, feita no uso diário da Órbita, sem medição formal. O resultado varia de caso para caso.'),
      nota: rasc('A estimativa é do trabalho como um todo, não medida por tarefa; a escala é a mesma em todas.'),
      tarefas: [
        {
          id: 'lei-vigente',
          rotulo: rasc('Achar a lei vigente'),
          descricao: rasc('Encontrar o texto atual da norma, com a data e a fonte para conferir.'),
        },
        {
          id: 'julgado',
          rotulo: rasc('Achar o julgado'),
          descricao: rasc('Localizar a decisão que trata do tema, com o tribunal e a fonte.'),
        },
        {
          id: 'conferir-fonte',
          rotulo: rasc('Conferir a fonte'),
          descricao: rasc('Abrir a fonte indicada e confirmar que o trecho citado existe.'),
        },
        {
          id: 'fundamentacao',
          rotulo: rasc('Montar a fundamentação'),
          descricao: rasc('Reunir a lei e os julgados conferidos em um texto para revisão.'),
        },
      ],
    },
  },
  convite: {
    titulo: rasc('Use a base que nós mesmos usamos.'),
  },
};

export type Dados = typeof dados;
