# ADR-0019 — Constituições do Brasil, de 1824 a 1988

**Data:** 27/12/2026
**Status:** Aprovado
**Revisão em 27/12/2026:** a página ganhou item próprio no menu e cartão ilustrado na capa.

## Contexto

O site trata da Constituição de 1988 e da jurisprudência do STF. Boni pediu uma seção exclusiva para as constituições
históricas, com 1988 em tom cinematográfico e sem repetir o detalhe dos artigos. O escopo não admitia textos de cartas
anteriores nem citação doutrinária, e a ADR-0018 reservou a exceção visual aos julgados históricos.

## Decisão

1. A página `/constituicoes-do-brasil` apresenta, em lista fechada, as cartas de 1824, 1891, 1934, 1937, 1946 e 1967, a
   Emenda Constitucional nº 1/1969 e a Constituição de 1988. Os textos anteriores entram como história e comparação: não
   são ingeridos no banco nem recebem linha do tempo, slug ou julgados.
2. As fontes são os textos publicados pelo Planalto e pela Câmara dos Deputados, com cada artigo citado. Páginas do
   Senado e da Câmara sustentam os dados históricos.
3. A contagem padrão é de **sete** constituições, pela forma do ato de 1969 e pela contagem do Senado. A leitura de que
   houve oito aparece com o mesmo destaque, e o leitor alterna entre elas. A menção a José Afonso da Silva nesse ponto é a
   única citação doutrinária admitida: curta, em paráfrase e com autoria.
4. Os textos ficam em `editorial/constituicoes.json`. O servidor escreve todo o conteúdo; o script só monta o filme, a
   troca de contagem, o comparador e o treino. Sem banco novo e sem IA.
5. A página é uma segunda exceção visual, com template, folha, ilustrações e letras de época próprios. As demais páginas
   não reutilizam esses elementos, salvo a ilustração de 1988 no cartão de entrada da capa. As letras são recortes de fontes com licença OFL, hospedados no site.
6. O filme de 1988 usa quatro trechos da gravação da sessão de promulgação, do Arquivo da Câmara dos Deputados, sob
   licença Creative Commons BY. O crédito e o aviso de recorte ficam na página. A legenda segue o Diário e a revisão da
   Câmara, que diferem da fala em palavras isoladas.
7. O som só começa quando a pessoa abre o filme e pode ser cortado nele. Com redução de movimento, o filme abre parado.

## Alternativas descartadas

- **Ingerir as cartas anteriores no banco:** exigiria mudança de schema e daria a textos revogados a mesma apresentação da
  Constituição vigente.
- **Vídeo ou áudio da TV Senado:** a política de uso proíbe a exploração comercial, e o site terá assinatura.
- **Escolher uma só contagem, sem mostrar a outra:** esconderia do aluno uma divergência que a prova pode explorar.

## Consequências

Outra citação doutrinária, outra carta ou outra gravação exige nova decisão. O Planalto transcreve alguns trechos com
erro; mudança de texto pede conferência nas duas fontes. A Carta de 1937 foi conferida só no Planalto.
