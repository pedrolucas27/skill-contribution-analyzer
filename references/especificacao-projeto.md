# O projeto de Tolerância a Falhas (IMDTravel) — resumo para a avaliação

Fonte: <https://github.com/gibeonufrn/projeto-tolerancia> (`docs/parte1|2|3-especificacao.md`).
Este resumo existe para você **nomear corretamente** o que cada integrante implementou.
Ele não é uma rubrica de nota: a skill descreve, não pontua.

Se o repositório do grupo trouxer a especificação atualizada em `docs/`, ela manda —
leia-a antes de usar este resumo.

## O sistema

Venda de passagens com quatro serviços em containers, orquestrados por Docker Compose.
A equipe implementa **apenas o IMDTravel**; AirlinesHub, Exchange e Fidelity são
caixas-pretas fornecidas.

`POST /buyTicket` dispara quatro chamadas síncronas, nesta ordem obrigatória:

1. `GET /flight` → AirlinesHub (voo, dia, preço em USD, assentos)
2. `GET /convert` → Exchange (taxa e `asOf`)
3. `POST /sell` → AirlinesHub (consome um assento; 409 quando esgotado; leva 300–900 ms)
4. `POST /bonus` → Fidelity (pontos do usuário)

Valor em BRL = preço USD × taxa. Bônus = parte inteira do preço em USD. Toda compra
concluída é gravada em registro local, exposto por `GET /sales`.

## As três partes e o que as identifica no repositório

| Parte | Entrega | Sinais no repositório |
|---|---|---|
| **1 — Baseline** | Tag `BASELINE` | IMDTravel sem nenhuma proteção; instrumentação presente; `/tests` com evidências |
| **2 — Tolerância** | Tag `FAULT-TOLERANT` | Código de retry/timeout/circuit breaker/fallback; campos `degraded` e `degradations`; tabela de rastreabilidade no README |
| **3 — Demonstração** | Relatório, scripts e vídeo (~20 min) | Script que executa as duas tags com as falhas ligadas; saídas das execuções; slides/documento comparando |

O `coletar_metricas.py` já faz essa detecção em `deteccao_parte` (tags + arquivos de
código com sinais de tolerância, ignorando menções em documentação). Confira o
resultado olhando as tags e o README antes de escrevê-lo na planilha.

## Instrumentação obrigatória (vem da Parte 1 e vale em todas)

- **Correlação**: `X-Correlation-Id` gerado na requisição 0 e propagado nas quatro chamadas, em toda linha de log.
- **Log estruturado**: um JSON por linha na saída padrão, com ao menos `ts`, `svc`, `cid`, `event`, `ms`.
- **Sinal de vida**: `GET /health` nos quatro serviços, devolvendo `{status, uptimeS}` e verificando algo de verdade.

## Parte 1 — o que caracteriza a baseline

A ausência de proteção é requisito, não descuido. Na Parte 1 **não** deve haver
timeout configurado, retry, caminho alternativo, cache, fila, limite de concorrência
nem `try/catch` que transforme falha em sucesso. Falha de dependência vira 500.

Infra: quatro serviços em uma rede interna, só a porta do IMDTravel exposta,
`healthcheck` em todos, `depends_on` com `condition: service_healthy`, volume nomeado
para o registro de vendas, catálogo e taxa inicial por variável de ambiente, e
`docker compose up` bastando sozinho.

README da Parte 1: linguagem e framework, **nomes dos membros**, descrição dos testes
e catálogo de voos. A pasta `/tests` guarda as evidências. A especificação pede
explicitamente "todos os membros com commits distribuídos ao longo do período" — é o
que a aba Linha do Tempo mostra, sem veredito.

## Parte 2 — o que procurar no código

Falhas injetadas nas dependências: **Tempo** em `GET /flight`, **Resposta** (taxa
inválida) em `GET /convert`, **Omissão** em `POST /sell`, **Crash** em `POST /bonus`.

Propriedades que o IMDTravel precisa garantir — úteis como vocabulário dos bullets:

| Nº | Propriedade |
|---|---|
| P1 | Nenhuma compra responde depois de 5000 ms |
| P2 | Nenhuma venda gravada com taxa fora de [5,0 ; 6,0] ou não numérica |
| P3 | No máximo um assento consumido por compra |
| P4 | Resposta honesta: 201 só com venda confirmada; 200 quando não dá para saber; degradação declarada |
| P5 | Fidelity não é essencial; todo bônus devido é creditado exatamente uma vez depois que ele volta |
| P6 | Compra continua possível sob falha de Tempo e de Resposta, com idade máxima declarada do dado |
| P7 | Falha rápida sob falha persistente, sem sobrecarregar a dependência, e volta sozinha |

Mecanismos que costumam aparecer: timeout por chamada e orçamento total, retry com
backoff, circuit breaker, cache com validade (taxa do Exchange), fila ou outbox para o
bônus do Fidelity, resposta degradada com `degraded`/`degradations`, idempotência na
confirmação da venda. Frameworks prontos (Resilience4j, Polly, opossum, Hystrix) são
permitidos — descreva a configuração e onde ela está, não só o nome da biblioteca.

Restrições: nada de replicação, Kubernetes, balanceador ou segunda instância; no
máximo um container extra de infraestrutura; configuração por variável de ambiente
com valor padrão no compose.

## Parte 3 — o que procurar

Script versionado que roda as duas tags com todas as falhas ligadas, mesmos
parâmetros, estado limpo, ao menos 100 compras por execução e mais de uma simultânea;
saídas das execuções; relatório explicando cada mecanismo (padrão, falha tratada, como
funciona, onde está no código, parâmetros e justificativa, limitações); vídeo.

## Como usar isto nos bullets

Prefira o vocabulário da especificação ao vocabulário genérico. Em vez de "melhorou o
tratamento de erro", escreva "implementou o circuit breaker na chamada ao Fidelity
(P7), em `resilience/breaker.ts`, com janela de 10 s configurável por
`BREAKER_WINDOW_S`". Quem corrigir a prova confere em segundos e o aluno reconhece o
próprio trabalho.
