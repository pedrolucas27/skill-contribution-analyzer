# skill-contribution-analyzer

Skill que transforma repositórios de equipe em evidência organizada sobre **quem fez o quê**.

A partir de uma planilha com grupos e links de repositórios, produz uma planilha `.xlsx` com
uma aba por grupo: métricas quantitativas (commits, branches, volume de código) e a descrição
qualitativa do que cada integrante implementou, com evidências, na mesma linha.

## O que ela não faz

Não atribui nota, não classifica desempenho, não compara grupos e não infere intenção —
"commitou pouco" não vira "não participou". Ela descreve o que o repositório mostra e deixa o
juízo com quem avalia.

A razão: commit mede atividade, não mérito. Quem escreve o `docker-compose.yml` mexe em 40
linhas e destrava o grupo inteiro; quem comita um arquivo de lock soma 3.000 linhas sem ter
escrito nenhuma.

## Uso

```bash
# 1. ferramentas (uma vez por sessão)
bash scripts/setup_ferramentas.sh
export PATH="$HOME/.cache/avaliacao-contribuicao/bin:$PATH"
export GQS_PATH="$HOME/.cache/avaliacao-contribuicao/bin/git-quick-stats"

# 2. ler a planilha de entrada
python3 scripts/ler_planilha.py --arquivo turma.xlsx > grupos.json

# 3. coletar métricas, um repositório por vez
python3 scripts/coletar_metricas.py --repo "<url>" --grupo "Grupo 01" \
  --out "saida/grupo-01" --integrantes "Fulano; Beltrano" --sem-api --manter-clone

# 4. amostra de diffs para a leitura qualitativa
python3 scripts/extrair_diffs.py --clone saida/grupo-01/clone \
  --commits saida/grupo-01/commits.jsonl --out saida/grupo-01/diffs.md --por-autor 12

# 5. gerar a planilha, uma vez, no fim
python3 scripts/gerar_planilha.py --raiz saida --out "avaliacao-turma.xlsx"
```

Entre os passos 3 e 4 você grava `identidades.json`; entre o 4 e o 5, `qualitativo.json`.
O `SKILL.md` traz o formato dos dois. Link quebrado ou repositório privado devolve
`{"status": "ignorado"}`: o grupo é pulado e o motivo entra na aba de resumo.

## Parte quantitativa

Tudo sai do próprio Git, de um clone completo — nada vem da API do GitHub. A base é
`git log --numstat` agregado por identidade, conferido com `git-fame` e `git-quick-stats`.

| Métrica | O que ela não diz |
| --- | --- |
| Commits e % | Quanto trabalho cada commit continha |
| Merges | Nada sobre a autoria do código mesclado |
| Linhas (+/-), sem lock files, binários e pastas de build | Dificuldade: apagar 1.000 linhas conta como alterar 1.000 |
| Arquivos distintos | Se as mudanças foram centrais ou cosméticas |
| Branches criados | Quem de fato trabalhou neles depois |
| Commits por tipo (pela mensagem) | Se a mensagem corresponde ao diff |

Duas ausências são deliberadas: **nenhuma métrica de data ou ritmo**, porque commitar em
muitos dias não é contribuir mais; e **nenhuma contagem de pull requests**, que diz pouco
sobre quem fez o quê. Branches e merges saem do próprio clone.

**Quem não é integrante fica fora de todas as contagens**: docentes, monitores e bots. Sem
isso, quem publica o template aparece como o mais produtivo da turma. Os excluídos ficam na
nota de rodapé da aba, com nome e número de commits, para a exclusão ser auditável.

## Identidades

Quase todo grupo tem alguém com dois ou três aliases — tipicamente o e-mail pessoal nos
commits de código e o `noreply` do GitHub nos merges feitos pela interface web, daí um alias
com muitos commits e zero linhas. Contá-los como pessoas distintas distorce todo o resto.

A amarração cruza três fontes: a planilha da turma, os nomes no README do repositório e os
e-mails dos commits. Incerta, as identidades ficam **separadas** e a dúvida é escrita na
planilha. Integrante sem nenhum commit também vira linha, com zeros — é um resultado, não um
erro de coleta.

## Parte qualitativa

A mensagem de commit é a versão que o autor conta de si mesmo; o diff é o que ele escreveu.
Quando divergem, vale o diff. A leitura vai do mapa (arquivos mais tocados, tipos de commit)
para os diffs por autor, depois para a história dos arquivos centrais com
`git log --follow -p`, e por fim para os branches e a coautoria.

Cada bullet nomeia o verbo, o objeto concreto e onde está — "implementou o cache do câmbio com
validade de 30 s (`CACHE_TTL_S`), em `src/clients/exchange.ts`", não "trabalhou no backend".
Três a seis por integrante bastam, cada um sustentado por um commit nas **evidências**.

As **ressalvas** são o que não cabe num bullet, sempre factual: "o maior commit em linhas é
uma remoção de arquivos", "metade dos commits são merges de PRs de outra pessoa", "o histórico
foi reescrito com squash". São elas que impedem o número de ser lido como veredito. Quando os
dados não bastam, escreva "não é possível determinar a partir do histórico".

## Por que o número engana

- **Superestima** quem comita logs, evidências de teste e material de referência: alguém pode
  ter 88% das linhas do repositório e, contando só o código-fonte, estar empatado com o colega.
- **Superestima** remoções: o maior commit costuma ser a exclusão de uma pasta inteira.
- **Conta duas vezes** commits duplicados por rebase entre um branch abandonado e o principal.
- **Subestima** quem escreve pouco código, mas central — configuração, orquestração, correções
  de uma linha que destravam o grupo.

Outras armadilhas: `squash` e `rebase` apagam a autoria original, e aí os branches e os diffs
pesam mais que o `git log`; refs `refs/pull/*` trazem pessoas de fora que não são a equipe; um
autor com 100% dos commits pede conferir `Co-authored-by` antes de concluir qualquer coisa.

## Saída

Um `.xlsx` com **Resumo da Turma** (uma linha por grupo, incluindo os pulados e o motivo),
**uma aba por grupo** (fatos do repositório, síntese, e uma linha por integrante com
quantitativo e qualitativo lado a lado) e **Metodologia** — esta última é o que torna a
planilha defensável diante de alguém que discorde do que está escrito sobre si.

## Estrutura

```
SKILL.md                            instruções da skill
scripts/
  setup_ferramentas.sh              instala git-fame e git-quick-stats
  ler_planilha.py                   lê a planilha de entrada (xlsx/csv)
  coletar_metricas.py               clone + métricas por identidade
  extrair_diffs.py                  amostra de diffs por autor
  gerar_planilha.py                 monta a planilha final
references/
  especificacao-projeto.md          resumo da especificação do projeto avaliado
  analise-qualitativa.md            como ler diffs e escrever os bullets
evals/fixtures/criar_repos_teste.py repositório sintético para testar a skill
```

`references/especificacao-projeto.md` é o único arquivo acoplado a uma disciplina: troque-o
pelo resumo do seu projeto. O resto do método não depende de linguagem nem de enunciado.
