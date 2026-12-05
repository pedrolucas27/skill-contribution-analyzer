# Como ler os diffs e escrever o qualitativo

O objetivo dos bullets é responder, para cada integrante: **o que essa pessoa
construiu, onde isso está, e como eu confiro?** Tudo o que não responde a isso é
enfeite.

## O roteiro de leitura

1. **Comece pelo mapa, não pelo diff.** Em `metricas.json`, veja `top_arquivos` e
   `tipos_de_commit` de cada identidade. Isso já sugere papéis: quem só toca
   `docker-compose.yml` e `Dockerfile` cuidou da infra; quem vive em `tests/` escreveu
   os testes.
2. **Leia os diffs de `diffs.md`.** Eles vêm ordenados por volume, com o primeiro e o
   último commit de cada autor incluídos — o primeiro mostra por onde a pessoa entrou,
   o último, onde ela parou.
3. **Confira o que o diff não conta.** Para um arquivo central, veja a história dele:
   `git log --follow -p -- caminho/arquivo` no `clone/`. Quem escreveu a primeira
   versão de um módulo fez um trabalho diferente de quem renomeou variáveis depois.
4. **Olhe os branches.** Em `metricas.json → branches`, um branch com 15 commits
   exclusivos de uma pessoa, mesclado na `main`, é uma frente de trabalho inteira.
5. **Procure co-autoria.** `commits_coautorados` e `coautorias_recebidas` revelam pair
   programming, que o `git log` sozinho esconde.

## O formato dos bullets

Cada bullet tem três partes, nesta ordem: o verbo do que foi feito, o objeto concreto,
e onde está. Três a seis bullets por integrante costumam bastar; dez bullets genéricos
valem menos que três específicos.

**Bom:**

- Implementou o orquestrador do `POST /buyTicket` com as quatro chamadas na ordem exigida, em `src/orchestrator/buy.js`
- Escreveu o `docker-compose.yml` com `healthcheck` nos quatro serviços e `depends_on: service_healthy`
- Adicionou o cache da taxa do Exchange com validade de 30 s (`EXCHANGE_CACHE_TTL_S`), em `src/clients/exchange.js`
- Criou os testes de concorrência do último assento em `tests/test_sell_concurrency.py`

**Ruim, e por quê:**

- "Trabalhou no backend" — não dá para conferir nem para distinguir de qualquer outro integrante.
- "Fez 42 commits e 1.200 linhas" — isso é a aba Quantitativo; repetir aqui gasta espaço sem acrescentar.
- "Contribuiu pouco com o projeto" — juízo de valor; a skill não faz isso.
- "Implementou tolerância a falhas" — qual mecanismo, contra qual falha, em que arquivo?
- "Corrigiu bugs" — qual comportamento estava errado e o que mudou?

## Evidências

Cada integrante leva de dois a seis itens em `evidencias`, no formato
`hash curto — assunto do commit`, escolhendo os commits que sustentam os bullets (não
os maiores). Se a contribuição estiver num branch próprio, cite também:
`branch feat/circuit-breaker — 9 commits`.

## Ressalvas

O campo `ressalvas` é onde entra o que você viu e não cabe num bullet, sempre como
observação factual:

- "Os 400 commits de 12/11 são a importação inicial do template; o conteúdo não é autoral."
- "Metade dos commits de Bruno são merges de PRs; o código mesclado é de Ana."
- "Oito commits trazem `Co-authored-by: Carla`, o que sugere programação em par."
- "O histórico foi reescrito com squash em 28/11; a autoria anterior a essa data não é recuperável."
- "Nenhum commit encontrado para Pedro com as identidades conhecidas; o nome dele aparece como coautor em 4 commits de Ana."

Essas frases são o que impede o número de ser lido como veredito — e o que torna a
planilha defensável se o aluno discordar.

## Quando os dados não bastam

Prefira dizer "não é possível determinar a partir do histórico" a preencher com
suposição. Casos comuns: repositório com um único autor e README que lista três
integrantes; commits todos feitos pela conta de quem apresentou; histórico que começa
na véspera da entrega. Descreva o que o repositório mostra e registre em
`observacoes_metodologicas` o que isso impede de concluir.

## O resumo do grupo

Duas a quatro frases: o que o sistema faz hoje, qual parte do projeto está entregue
(tags, instrumentação, testes) e como o trabalho se dividiu entre as pessoas — "três
frentes paralelas, uma por integrante" ou "um integrante concentrou o código e os
outros dois atuaram em documentação e testes" são descrições, não notas.
