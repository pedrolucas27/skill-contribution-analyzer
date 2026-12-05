---
name: "skill-contribution-analyzer"
description: Analisa repositórios GitHub de grupos de uma disciplina e produz UMA planilha .xlsx com uma aba por grupo, trazendo a análise quantitativa (commits, branches, volume de código, arquivos tocados) e qualitativa (bullets do que cada integrante implementou, com evidências) lado a lado. Use sempre que receber uma planilha com colunas de grupo e link de repositório, ou quando pedirem para avaliar/analisar a contribuição individual dos integrantes, medir participação em repositório de equipe, verificar quem fez o quê no projeto, analisar commits por aluno, ou avaliar a implementação do projeto da disciplina (inclusive o projeto de Tolerância a Falhas / IMDTravel). Use também para um único repositório de equipe, mesmo sem planilha de entrada.
---

# Avaliação de contribuição por integrante em projetos de grupo

Esta skill transforma repositórios de equipe em evidência organizada sobre **quem fez
o quê**. Ela não atribui notas nem classifica ninguém como bom ou ruim: produz dados
descritivos e verificáveis, e deixa o juízo com quem avalia.

Essa fronteira é o ponto mais importante da skill. Números de commit medem atividade,
não mérito: quem escreve o `docker-compose.yml` mexe em 40 linhas e destrava o grupo
inteiro, enquanto quem comita um `package-lock.json` soma 3.000 linhas sem ter escrito
nenhuma. Por isso a saída é sempre "o que aconteceu no repositório", com o contexto
necessário para que o professor leia os números com desconfiança saudável.

## Fluxo

Os passos abaixo valem para uma planilha com vários grupos. Para um repositório só,
pule o passo 1 e trate-o como um grupo.

### 1. Ler a planilha de entrada

```bash
python3 scripts/ler_planilha.py --arquivo turma.xlsx > grupos.json
```

O script acha as colunas por aproximação (`Grupo`, `Link Github`, `Integrantes`),
mesmo que o cabeçalho não esteja na primeira linha, e extrai o link de células que
misturam texto e URL. Se ele responder `erro`, abra a planilha e identifique as
colunas manualmente antes de seguir.

Confirme com a pessoa a lista de grupos lidos **antes** de analisar a turma inteira
quando houver mais de ~10 grupos: cada repositório leva alguns minutos e refazer tudo
por causa de uma coluna errada é caro.

### 2. Preparar as ferramentas (uma vez por sessão)

```bash
bash scripts/setup_ferramentas.sh
export PATH="$HOME/.cache/avaliacao-contribuicao/bin:$PATH"
export GQS_PATH="$HOME/.cache/avaliacao-contribuicao/bin/git-quick-stats"
```

Instala `git-fame`, baixa `git-quick-stats` e cria um substituto do `column` (o
`git-quick-stats` depende dele e ele falta em imagens enxutas). Se algo falhar, a
coleta segue sem aquela ferramenta e registra a ausência na aba Metodologia — nunca
invente números para preencher um buraco.

### 3. Coletar as métricas de cada repositório

Um repositório por vez, sempre gravando em `saida/<pasta-do-grupo>/` — é essa pasta
que o passo 6 vai varrer:

```bash
python3 scripts/coletar_metricas.py \
  --repo "https://github.com/org/repo" \
  --grupo "Grupo 01" \
  --out "saida/grupo-01" \
  --integrantes "Ana Souza; Bruno Lima" \
  --ignorar "nome.do.monitor@ufrn.edu.br" \
  --sem-api \
  --manter-clone
```

**Quem não é integrante fica fora da conta.** Commits de docente, monitor ou bot não
entram em nenhuma contagem nem nos percentuais — senão quem publica o enunciado ou o
template aparece como o aluno mais produtivo da turma. O script já desconsidera por
padrão o professor da disciplina (`gibeon@dimap.ufrn.br`, `gibeonufrn`) e os bots
comuns; use `--ignorar` para acrescentar monitores ou outras contas, e
`--sem-ignorar-padrao` se quiser a contagem bruta. Os excluídos continuam visíveis em
`metricas.json` (`identidades_ignoradas`) e a nota de rodapé da aba do grupo diz quem
foram e com quantos commits, para que a exclusão seja auditável e não invisível.

O script clona com todos os branches e tags, agrega por identidade Git, roda
`git-fame` e `git-quick-stats`, e grava em
`saida/grupo-01/`: `metricas.json`, `commits.jsonl`, `identidades_sugeridas.json`,
`gitfame.json`, `git-quick-stats.txt` e o `clone/`.

**A skill não usa a API do GitHub.** Contagem de PRs abertos, mesclados ou revisados
não entra na planilha: ritmo de abertura de PR e volume de revisão dizem pouco sobre
quem fez o quê, e dependem de uma credencial que muitas sessões não têm. O que importa
do fluxo de trabalho — branches criados por integrante e merges — sai do próprio clone.
Por isso o comando acima passa `--sem-api`; sem essa opção o script ainda tenta a API,
mas a planilha ignora o que vier de lá.

**Link quebrado**: se o repositório não existir, for privado ou o link estiver
malformado, o script devolve `{"status": "ignorado", ...}`. Pule o grupo, não gere
planilha para ele e anote o motivo para o relato final. O mesmo vale para linhas da
planilha sem link.

Use `--manter-clone`: o passo qualitativo precisa do clone. Apague os clones no fim.

### 4. Resolver as identidades

Quase todo grupo tem alguém com dois ou três aliases: `ana <ana@gmail.com>`,
`Ana Souza <ana@ufrn.br>` e `anasouza <12345+anasouza@users.noreply.github.com>` são a
mesma pessoa, e contá-los como três integrantes distorce tudo o que vem depois.

Leia `identidades_sugeridas.json` (o campo `possivel_mesmo_aluno_que` dá as pistas) e
cruze com três fontes: a coluna de integrantes da planilha, os nomes no README (a
especificação exige que estejam lá) e os e-mails/logins dos commits. Grave o resultado
em `saida/grupo-01/identidades.json`:

```json
{"pessoas": [
  {"nome": "Ana Souza", "github": "anasouza",
   "identidades": ["ana <ana@gmail.com>", "Ana Souza <ana@ufrn.br>"],
   "observacao": "dois aliases; commits do notebook e do laboratório"}
]}
```

Quando a amarração for incerta, mantenha as identidades separadas e escreva a dúvida
em `observacao`. Identidade não mapeada vira uma linha própria na planilha, marcada
como tal — nada é descartado em silêncio.

Um integrante listado na planilha **sem nenhum commit** também vira linha, com zeros e
a observação "nenhum commit encontrado com as identidades conhecidas". Esse é um
resultado relevante, não um erro de coleta.

### 5. Ler o código e escrever o qualitativo

Esta é a parte que só você faz. Gere a amostra de diffs e leia:

```bash
python3 scripts/extrair_diffs.py \
  --clone saida/grupo-01/clone \
  --commits saida/grupo-01/commits.jsonl \
  --out saida/grupo-01/diffs.md --por-autor 12
```

Leia `diffs.md` junto com `commits.jsonl` (mensagens, arquivos, branches) e, quando
precisar de contexto, abra arquivos no `clone/`. Mensagem de commit é a versão que o
aluno conta de si mesmo; o diff é o que ele fez. Quando as duas divergirem, descreva o
diff e registre a divergência.

Antes de escrever, leia `references/analise-qualitativa.md` (como transformar diffs em
bullets úteis, com exemplos e os erros comuns) e, para nomear corretamente o que foi
implementado no projeto de Tolerância a Falhas,
`references/especificacao-projeto.md`.

Grave em `saida/grupo-01/qualitativo.json`:

```json
{"resumo_grupo": "2 a 4 frases sobre o que o grupo construiu e como dividiu o trabalho.",
 "observacoes_metodologicas": "O que limitou esta análise neste repositório.",
 "integrantes": [
   {"nome": "Ana Souza",
    "bullets": ["Implementou o cliente HTTP do AirlinesHub (GET /flight e POST /sell) em src/client/airlines.py",
                "Escreveu o docker-compose.yml com healthcheck e depends_on condition: service_healthy"],
    "evidencias": ["a1b2c3d — feat: cliente airlines", "f4e5d6c — infra: compose com healthcheck"],
    "ressalvas": "Os 3 commits finais são merges de PRs do Bruno; o código ali não é dela."}
 ]}
```

Cada bullet nomeia **o que** foi feito e **onde** está. "Trabalhou no backend" não
ajuda ninguém; "implementou a propagação do X-Correlation-Id nas quatro chamadas, em
`middleware/correlation.js`" permite conferir em dez segundos.

### 6. Gerar a planilha — uma só, com uma aba por grupo

Rode **uma vez, no fim**, depois que todos os grupos tiverem `metricas.json`,
`identidades.json` e `qualitativo.json` na pasta:

```bash
python3 scripts/gerar_planilha.py --raiz saida --out "avaliacao-turma.xlsx"
# ou, escolhendo as pastas: --grupo-dir saida/grupo-01 --grupo-dir saida/grupo-02
```

Sai **um único arquivo**: uma aba **Resumo da Turma** (uma linha por grupo, incluindo
os pulados e o motivo), **uma aba por grupo** e uma aba **Metodologia**.

Na aba de cada grupo: os fatos do repositório no topo (tags de entrega, período de
atividade, commits considerados, branches e merges), a síntese do grupo, e
então uma linha por integrante com as métricas quantitativas e os bullets qualitativos
nas colunas finais — quantitativo e qualitativo na mesma linha, para ler uma pessoa sem
pular de aba. Abaixo da tabela, as notas da análise.

As colunas por integrante são: identidades Git, commits e percentual, merges, linhas de
código com percentual, inserções, deleções, arquivos distintos, média de linhas por
commit, branches criados, commits por tipo, arquivos mais tocados, contribuições em
bullets, evidências e ressalvas. **Não há coluna de data nem de ritmo** — dias ativos,
semanas ativas e data do primeiro e do último commit ficam de fora de propósito: commitar
em muitos dias não é contribuir mais. O período de atividade do grupo continua no bloco
de fatos, como contexto do repositório, não como medida de ninguém.

O bloco de fatos é curto de propósito: tags, período, total de commits, branches e
merges. O que o repositório contém — parte entregue, docker-compose, pasta de testes,
README, instrumentação, arquivos com tolerância a falhas — sai de `metricas.json`
(`deteccao_parte` e `sinais_repositorio`) e serve para **você** escrever a síntese e os
bullets, não para virar linha na planilha: a leitura em prosa diz mais do que uma lista
de caminhos de arquivo. Os autores desconsiderados aparecem na nota de rodapé da aba.

A aba Metodologia declara as ferramentas usadas, o que ficou fora da contagem de linhas
e os limites da leitura — mantenha-a, é ela que torna a planilha defensável diante de
um aluno que discorde.

### 7. Entregar

Envie o arquivo único com a ferramenta de envio de arquivos disponível na sessão. No
texto final, em poucas linhas: quantos grupos foram analisados, quais foram pulados e
por quê, quem foi desconsiderado por não ser integrante, e onde a análise ficou
limitada (histórico reescrito por squash, identidades ambíguas, repositório vazio). Não
repita na conversa o conteúdo da planilha.

## O que a skill não faz

- **Não dá nota nem classifica.** Nada de "contribuição alta/baixa", "integrante mais
  forte", "participação insuficiente". Descreva o que aconteceu no repositório:
  "4 commits, 112 linhas, todos em `app/clients.py`". A leitura é de quem avalia.
- **Não infere intenção.** "Commitou pouco" não vira "não participou": pode ter havido
  pair programming, commits em nome de um só autor, ou revisão que não deixa rastro no
  `git log`. Quando os dados sugerirem isso (muitos commits co-autorados, mensagens
  que citam outra pessoa), registre em `ressalvas`.
- **Não compara grupos.** Cada planilha é de um grupo.
- **Não altera os repositórios.** Tudo é leitura; clones são temporários.

## Armadilhas conhecidas

| Situação | O que fazer |
|---|---|
| Histórico com `squash` ou `rebase` na `main` | A autoria original some. Diga isso na aba Metodologia e dê mais peso à leitura dos branches e dos diffs. |
| Um único autor com 100% dos commits | Verifique co-autoria (`Co-authored-by`) e se os outros aparecem como autores em algum branch antes de concluir qualquer coisa. |
| Commits enormes de importação inicial | O script já ignora lock files, binários e `build/`, `dist/`, `vendor/`, `node_modules/`. Confira `maior_commit_linhas` antes de ler o volume como esforço. |
| Repositório forkado do template da disciplina | Commits do professor aparecem no histórico; identifique-os pelo e-mail e exclua-os da leitura dos integrantes. |
| Vários links na mesma célula | Analise todos e gere uma aba por repositório, nomeando a aba com grupo + repositório. |
| Commits do professor ou do monitor no repositório do grupo | Já saem da conta pela lista de exclusão; se aparecer outra conta que não é de aluno (template, bot de CI, conta da disciplina), acrescente-a em `--ignorar` e registre na aba do grupo. |
| Muitos autores que só aparecem em `refs/pull/*` | O campo `autores_so_em_refs_pr` denuncia link errado: dezenas ou milhares de pessoas de fora abrindo PR não são a equipe. As métricas por integrante já ignoram essas refs; confira o link antes de seguir. |
| Turma grande (20+ grupos) | Processe em lotes, mostre o progresso e salve cada planilha assim que ficar pronta, em vez de deixar tudo para o fim. |

## Arquivos da skill

- `scripts/ler_planilha.py` — lê a planilha de entrada (xlsx/csv) e devolve os grupos.
- `scripts/setup_ferramentas.sh` — instala git-fame, git-quick-stats e dependências.
- `scripts/coletar_metricas.py` — clone + métricas por identidade + git-fame.
- `scripts/extrair_diffs.py` — amostra de diffs por autor para a leitura qualitativa.
- `scripts/gerar_planilha.py` — monta a planilha única, com uma aba por grupo.
- `references/especificacao-projeto.md` — o projeto de Tolerância a Falhas (Partes 1, 2
  e 3) e os sinais que identificam cada parte no repositório.
- `references/analise-qualitativa.md` — como ler diffs e escrever os bullets.
- `evals/fixtures/criar_repos_teste.py` — gera um repositório de equipe sintético para
  testar a skill sem depender de um repositório real.
