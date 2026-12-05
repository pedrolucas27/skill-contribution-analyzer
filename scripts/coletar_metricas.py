#!/usr/bin/env python3
"""Coleta metricas quantitativas de um repositorio GitHub de equipe.

Clona o repositorio (todos os branches e tags), extrai metricas por identidade
Git, roda git-fame e git-quick-stats quando disponiveis, consulta a API do
GitHub quando ela estiver acessivel e grava tudo em JSON para as etapas
seguintes (analise qualitativa e geracao da planilha).

Uso:
    python3 coletar_metricas.py --repo URL --grupo "Grupo 01" --out DIR
                                [--integrantes "Ana;Bruno"] [--manter-clone]

Saidas em DIR:
    metricas.json              metricas agregadas por identidade + sinais do repo
    commits.jsonl              um commit por linha, com arquivos e +/-
    identidades_sugeridas.json agrupamento automatico de aliases (para revisao)
    gitfame.json               saida bruta do git-fame (se instalado)
    git-quick-stats.txt        saida bruta do git-quick-stats (se disponivel)
    clone/                     o clone, mantido com --manter-clone
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, date

# Arquivos que inflam o volume de codigo sem representar autoria real.
RUIDO_PATTERNS = [
    r"(^|/)node_modules/", r"(^|/)vendor/", r"(^|/)dist/", r"(^|/)build/",
    r"(^|/)target/", r"(^|/)\.gradle/", r"(^|/)\.idea/", r"(^|/)\.vscode/",
    r"(^|/)package-lock\.json$", r"(^|/)yarn\.lock$", r"(^|/)pnpm-lock\.yaml$",
    r"(^|/)poetry\.lock$", r"(^|/)Gemfile\.lock$", r"(^|/)go\.sum$",
    r"(^|/)composer\.lock$", r"(^|/)gradlew(\.bat)?$", r"(^|/)mvnw(\.cmd)?$",
    r"(^|/)gradle/wrapper/", r"\.min\.(js|css)$", r"\.(png|jpg|jpeg|gif|svg|ico|pdf|zip|jar|war|class|mp4|woff2?)$",
]
RUIDO_RE = re.compile("|".join(RUIDO_PATTERNS), re.IGNORECASE)

# Autores que nao sao integrantes: docentes, monitores e bots. Os commits deles
# continuam visiveis em metricas.json ("identidades_ignoradas"), mas ficam fora
# das contagens e dos percentuais por integrante, senao o professor que publica
# o enunciado aparece como o aluno mais produtivo da turma.
IGNORAR_PADRAO = [
    "gibeon@dimap.ufrn.br", "gibeonufrn",
    "[bot]", "dependabot", "github-actions",
]


def eh_ignorado(nome, email, padroes):
    alvo = f"{nome or ''} <{email or ''}>".lower()
    return any(p.lower() in alvo for p in padroes if p.strip())


TIPOS_COMMIT = [
    ("teste", r"\b(test|teste|spec|junit|pytest|jest)\b"),
    ("infra", r"\b(docker|compose|dockerfile|ci|workflow|deploy|pipeline|makefile|gradle|maven|pom)\b"),
    ("doc", r"\b(doc|docs|readme|documenta|coment)\b"),
    ("correcao", r"\b(fix|bug|corrig|hotfix|ajust)\b"),
    ("refatoracao", r"\b(refactor|refator|rename|renomea|clean|limpa|organiz)\b"),
    ("merge", r"^merge\b"),
    ("feature", r"\b(feat|add|adiciona|implementa|cria|criar|nova|novo)\b"),
]


def run(cmd, cwd=None, check=False, timeout=600):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="echo", LC_ALL="C")
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                       env=env, timeout=timeout, errors="replace")
    if check and p.returncode != 0:
        raise RuntimeError(f"falhou: {' '.join(cmd)}\n{p.stderr[:500]}")
    return p


def normalizar_url(url):
    url = (url or "").strip().strip('"').strip("'")
    url = re.sub(r"[?#].*$", "", url)
    url = re.sub(r"/(tree|blob)/.*$", "", url)
    url = re.sub(r"\.git$", "", url)
    url = re.sub(r"^git@github\.com:", "https://github.com/", url)
    url = url.rstrip("/")
    return url


def slug_repo(url):
    m = re.search(r"github\.com/([^/]+)/([^/]+)", url or "")
    return (m.group(1), m.group(2)) if m else (None, None)


def repo_acessivel(url):
    p = run(["git", "ls-remote", "--heads", url], timeout=120)
    if p.returncode == 0 and p.stdout.strip():
        return True, "ok"
    if p.returncode == 0:
        return False, "repositorio sem branches (vazio)"
    err = (p.stderr or "").lower()
    if "not found" in err or "could not read username" in err or "authentication" in err:
        return False, "inacessivel (404, privado ou link incorreto)"
    return False, f"erro no acesso: {(p.stderr or '').strip()[:200]}"


def clonar(url, destino):
    run(["git", "clone", "--no-single-branch", "--quiet", url, destino],
        check=True, timeout=900)
    run(["git", "fetch", "--all", "--tags", "--quiet"], cwd=destino, timeout=900)
    # refs de pull requests: existem no GitHub mesmo sem API
    run(["git", "fetch", "origin", "+refs/pull/*/head:refs/remotes/pr/*", "--quiet"],
        cwd=destino, timeout=900)


def identidade(nome, email):
    return f"{(nome or '?').strip()} <{(email or '?').strip().lower()}>"


def chave_pessoa(nome, email):
    """Chave heuristica para juntar aliases do mesmo aluno."""
    email = (email or "").strip().lower()
    m = re.match(r"^\d+\+(.+)@users\.noreply\.github\.com$", email)
    if m:
        return ("gh", m.group(1))
    m = re.match(r"^(.+)@users\.noreply\.github\.com$", email)
    if m:
        return ("gh", m.group(1))
    if email:
        return ("email", email)
    return ("nome", re.sub(r"\s+", " ", (nome or "").strip().lower()))


def classificar(msg):
    low = (msg or "").lower()
    for tipo, pat in TIPOS_COMMIT:
        if re.search(pat, low):
            return tipo
    return "outro"


SEP = "\x1e"
FIM = "\x1d"


def coletar_commits(clone, padroes_ignorar=()):
    # O marcador vai no inicio: com --numstat o git imprime o cabecalho e so
    # depois as linhas de estatistica, entao separar por um marcador final
    # colaria os numeros no commit seguinte.
    fmt = FIM + SEP.join(["%H", "%an", "%ae", "%aI", "%cn", "%ce", "%cI", "%P", "%s", "%b"])
    # So branches do proprio repositorio e tags. Usar --all traria tambem
    # refs/remotes/pr/*, e um repositorio popular com milhares de pull requests
    # de estranhos viraria uma lista de "integrantes" com milhares de nomes.
    p = run(["git", "log", "--glob=refs/remotes/origin/*", "--tags",
             f"--pretty=format:{fmt}", "--numstat", "--date=iso-strict"],
            cwd=clone, timeout=900)
    commits = []
    for bloco in p.stdout.split(FIM):
        bloco = bloco.strip("\n")
        if not bloco.strip():
            continue
        cabecalho, _, resto = bloco.partition("\n")
        campos = cabecalho.split(SEP)
        if len(campos) < 10:
            continue
        h, an, ae, ai, cn, ce, ci, parents, subject, body = campos[:10]
        arquivos, ins, dele, ins_cod, del_cod, arq_cod = [], 0, 0, 0, 0, 0
        for linha in resto.split("\n"):
            partes = linha.split("\t")
            if len(partes) != 3:
                continue
            a, d, caminho = partes
            a = 0 if a == "-" else int(a or 0)
            d = 0 if d == "-" else int(d or 0)
            ins += a
            dele += d
            arquivos.append(caminho)
            if not RUIDO_RE.search(caminho):
                ins_cod += a
                del_cod += d
                arq_cod += 1
        coautores = re.findall(r"co-authored-by:\s*(.+?)\s*<([^>]+)>", body or "", re.I)
        commits.append({
            "hash": h, "hash_curto": h[:8],
            "autor_nome": an, "autor_email": (ae or "").lower(),
            "data_autor": ai, "committer_nome": cn, "committer_email": (ce or "").lower(),
            "data_commit": ci, "pais": parents.split(), "merge": len(parents.split()) > 1,
            "assunto": subject, "corpo": (body or "").strip()[:2000],
            "tipo": "merge" if len(parents.split()) > 1 else classificar(subject),
            "arquivos": arquivos, "n_arquivos": len(arquivos),
            "insercoes": ins, "delecoes": dele,
            "insercoes_codigo": ins_cod, "delecoes_codigo": del_cod,
            "arquivos_codigo": arq_cod,
            "coautores": [{"nome": n, "email": e.lower()} for n, e in coautores],
            "ignorado": eh_ignorado(an, ae, padroes_ignorar),
        })
    commits.sort(key=lambda c: c["data_autor"])
    return commits


def analisar_branches(clone, commits_por_hash):
    p = run(["git", "symbolic-ref", "refs/remotes/origin/HEAD"], cwd=clone)
    padrao = p.stdout.strip().split("/")[-1] if p.returncode == 0 else ""
    if not padrao:
        for cand in ("main", "master"):
            if run(["git", "rev-parse", "--verify", f"origin/{cand}"], cwd=clone).returncode == 0:
                padrao = cand
                break
    refs = run(["git", "for-each-ref", "--format=%(refname:short)", "refs/remotes/origin"],
               cwd=clone).stdout.split()
    branches = []
    for ref in refs:
        nome = ref.split("/", 1)[1] if "/" in ref else ref
        if nome in ("HEAD", "origin") or ref.endswith("/HEAD"):
            continue
        if nome == padrao:
            exclusivos = []
        else:
            exclusivos = run(["git", "log", "--format=%H", f"origin/{padrao}..{ref}"],
                             cwd=clone).stdout.split() if padrao else []
        autores = [commits_por_hash[h]["autor_email"] for h in exclusivos if h in commits_por_hash]
        primeiro = exclusivos[-1] if exclusivos else None
        criador = commits_por_hash.get(primeiro, {}).get("autor_email") if primeiro else None
        mesclado = None
        if padrao and nome != padrao:
            mesclado = run(["git", "merge-base", "--is-ancestor", ref, f"origin/{padrao}"],
                           cwd=clone).returncode == 0
        branches.append({
            "nome": nome, "padrao": nome == padrao,
            "commits_exclusivos": len(exclusivos),
            "criador_email": criador,
            "autores_emails": sorted(set(a for a in autores if a)),
            "mesclado_no_padrao": mesclado,
            "ultimo_commit": commits_por_hash.get(exclusivos[0], {}).get("data_autor") if exclusivos else None,
        })
    # Branches ja mesclados nao tem commits exclusivos em relacao ao padrao:
    # o trabalho deles entrou na mainline. Recuperamos cada frente pelo commit
    # de merge, olhando o que o segundo pai trouxe.
    if padrao:
        merges = run(["git", "log", "--merges", "--first-parent",
                      f"origin/{padrao}", "--format=%H %P %s"], cwd=clone).stdout
        for linha in merges.strip().split("\n"):
            if not linha.strip():
                continue
            campos = linha.split(" ", 1)
            pais_e_msg = campos[1].split(" ", 2) if len(campos) > 1 else []
            if len(pais_e_msg) < 3:
                continue
            p1, p2, msg = pais_e_msg
            trazidos = run(["git", "rev-list", p2, f"^{p1}"], cwd=clone).stdout.split()
            if not trazidos:
                continue
            autores = [commits_por_hash[h]["autor_email"] for h in trazidos if h in commits_por_hash]
            criador = commits_por_hash.get(trazidos[-1], {}).get("autor_email")
            nome_branch = re.sub(r"^merge:?\s*|^Merge (branch|pull request) ", "", msg).strip(" '\"")
            branches.append({
                "nome": nome_branch or f"merge {p2[:8]}", "padrao": False,
                "commits_exclusivos": len(trazidos), "criador_email": criador,
                "autores_emails": sorted(set(a for a in autores if a)),
                "mesclado_no_padrao": True, "mesclado_via": "commit de merge",
                "ultimo_commit": commits_por_hash.get(trazidos[0], {}).get("data_autor"),
            })
    # Um branch mesclado aparece duas vezes: a ref (sem commits exclusivos) e a
    # frente recuperada pelo merge. Fica a que tem conteudo.
    com_conteudo = {b["nome"] for b in branches if b["commits_exclusivos"] > 0}
    vistos, unicos = set(), []
    for b in sorted(branches, key=lambda x: (not x["padrao"], -x["commits_exclusivos"])):
        if not b["padrao"] and b["commits_exclusivos"] == 0 and b["nome"] in com_conteudo:
            continue
        if b["nome"] in vistos and not b["padrao"]:
            continue
        vistos.add(b["nome"])
        unicos.append(b)
    branches = unicos
    prs = run(["git", "for-each-ref", "--format=%(refname:short)", "refs/remotes/pr"],
              cwd=clone).stdout.split()
    return padrao, branches, len(prs)


def autores_em_refs_pr(clone, emails_conhecidos):
    """Quantas identidades aparecem so em refs/pull/*. Em repositorio de turma
    sao os proprios integrantes; num repositorio publico popular sao estranhos,
    e o numero alto e o sinal de que o link esta errado."""
    saida = run(["git", "log", "--glob=refs/remotes/pr/*", "--not",
                 "--glob=refs/remotes/origin/*", "--pretty=format:%ae"], cwd=clone, timeout=600)
    emails = [e.strip().lower() for e in saida.stdout.split("\n") if e.strip()]
    externos = sorted({e for e in emails if e not in emails_conhecidos})
    return {"commits_em_refs_pr": len(emails), "identidades_externas": len(externos),
            "amostra": externos[:10]}


def coletar_tags(clone):
    p = run(["git", "for-each-ref", "--format=%(refname:short)%09%(creatordate:iso-strict)%09%(objectname)",
             "refs/tags"], cwd=clone)
    tags = []
    for linha in p.stdout.strip().split("\n"):
        if not linha.strip():
            continue
        partes = linha.split("\t")
        tags.append({"nome": partes[0], "data": partes[1] if len(partes) > 1 else None,
                     "objeto": partes[2] if len(partes) > 2 else None})
    return tags


def sinais_do_repo(clone):
    """Fatos verificaveis sobre o estado do repositorio (sem juizo de valor)."""
    arquivos = run(["git", "ls-files"], cwd=clone).stdout.split("\n")
    arquivos = [a for a in arquivos if a.strip()]
    def existe(pat):
        return [a for a in arquivos if re.search(pat, a, re.I)]

    EXCL_DOC = [":(exclude)*.md", ":(exclude)docs/", ":(exclude)*.txt"]

    def grep(padrao, extra=None, so_codigo=False):
        """Lista arquivos que casam com o padrao. so_codigo ignora documentacao,
        porque citar 'retry' no README nao e o mesmo que implementar retry."""
        cmd = ["git", "grep", "-ril"] + ([padrao] if extra is None else [padrao] + extra)
        cmd += ["--", "."] + (EXCL_DOC if so_codigo else [])
        p = run(cmd, cwd=clone, timeout=180)
        return [l for l in p.stdout.split("\n") if l.strip()][:20]

    readme = ""
    for a in arquivos:
        if re.fullmatch(r"README(\.md|\.MD|\.txt)?", os.path.basename(a), re.I) and "/" not in a:
            try:
                with open(os.path.join(clone, a), encoding="utf-8", errors="replace") as fh:
                    readme = fh.read()
            except OSError:
                pass
            break
    low = readme.lower()
    linguagens = Counter()
    for a in arquivos:
        ext = os.path.splitext(a)[1].lower()
        if ext in (".java", ".py", ".js", ".ts", ".go", ".rb", ".cs", ".kt", ".rs", ".php", ".ex"):
            linguagens[ext] += 1
    return {
        "total_arquivos_versionados": len(arquivos),
        "extensoes_predominantes": linguagens.most_common(5),
        "docker_compose": existe(r"docker-compose.*\.ya?ml$|compose\.ya?ml$"),
        "dockerfiles": existe(r"(^|/)Dockerfile"),
        "pasta_tests": sorted(set(a.split("/")[0] for a in arquivos if re.match(r"^(tests?|testes)/", a, re.I))),
        "arquivos_de_teste": len(existe(r"(^|/)(test|tests|testes|spec)/|[._-](test|spec)\.|Test[s]?\.(java|kt|cs)$")),
        "readme_encontrado": bool(readme),
        "readme_tamanho_linhas": readme.count("\n") + 1 if readme else 0,
        "readme_menciona_membros": bool(re.search(r"(membro|integrante|equipe|autor|aluno)", low)),
        "readme_menciona_rastreabilidade": bool(re.search(r"rastreab|P1|FAULT-TOLERANT", readme)),
        "readme_menciona_testes": bool(re.search(r"\btest", low)),
        "nomes_no_readme": re.findall(r"^\s*[-*|]\s*([A-ZÁÂÃÉÊÍÓÔÕÚÇ][\wÀ-ÿ'.]+(?:\s+[A-ZÁÂÃÉÊÍÓÔÕÚÇa-zà-ÿ'.]+){1,4})\s*$", readme, re.M)[:20],
        "mencoes_correlation_id": grep("-iE", ["-e", "X-Correlation-Id", "-e", "correlationId"], so_codigo=True)[:10],
        "mencoes_health": grep("/health", so_codigo=True)[:10],
        "mencoes_log_estruturado": grep("-iE", ["-e", "\"cid\"", "-e", "structured", "-e", "logstash",
                                                "-e", "json.*log"], so_codigo=True)[:10],
        "bibliotecas_resiliencia": grep("-iE", ["-e", "resilience4j", "-e", "polly", "-e", "opossum", "-e", "hystrix",
                                                "-e", "circuitbreaker", "-e", "circuit_breaker", "-e", "failsafe",
                                                "-e", "tenacity", "-e", "pybreaker"], so_codigo=True)[:15],
        "mencoes_retry_timeout": grep("-iE", ["-e", "retry", "-e", "timeout", "-e", "fallback", "-e", "bulkhead",
                                              "-e", "degrad"], so_codigo=True)[:15],
    }


EXT_CODIGO = (".java", ".kt", ".py", ".js", ".ts", ".go", ".rb", ".cs", ".rs", ".php", ".ex", ".scala")


def detectar_parte(tags, sinais):
    """Classifica a parte do projeto a partir de fatos: tags de entrega e
    presenca de codigo de tolerancia. Mencoes em docs nao contam, porque
    a especificacao das tres partes vive no proprio repositorio."""
    nomes_tags = {t["nome"].upper() for t in tags}
    tem_baseline = any("BASELINE" in n for n in nomes_tags)
    tem_ft = any("FAULT" in n for n in nomes_tags)
    em_codigo = [a for a in (sinais.get("bibliotecas_resiliencia") or []) + (sinais.get("mencoes_retry_timeout") or [])
                 if a.lower().endswith(EXT_CODIGO)]
    tem_resiliencia = bool(em_codigo)
    if tem_ft:
        parte = "Parte 2 ou 3 (tag FAULT-TOLERANT presente)"
    elif tem_baseline and tem_resiliencia:
        parte = "Parte 1 entregue; ha sinais de codigo de tolerancia (possivel Parte 2 em andamento)"
    elif tem_baseline:
        parte = "Parte 1 (tag BASELINE presente)"
    elif tem_resiliencia:
        parte = "Indefinida: sem tag BASELINE, mas com sinais de tolerancia a falhas"
    else:
        parte = "Indefinida: nenhuma tag de entrega encontrada"
    return {
        "parte_detectada": parte,
        "tag_baseline": tem_baseline,
        "tag_fault_tolerant": tem_ft,
        "tags": sorted(nomes_tags),
        "arquivos_com_tolerancia": em_codigo[:15],
    }


def agregar(commits, branches, mapa_chave_para_rotulo):
    por_id = defaultdict(lambda: {
        "commits": 0, "merges": 0, "insercoes": 0, "delecoes": 0,
        "insercoes_codigo": 0, "delecoes_codigo": 0, "arquivos_tocados": set(),
        "dias_ativos": set(), "semanas_ativas": set(), "tipos": Counter(),
        "primeiro_commit": None, "ultimo_commit": None, "maior_commit": 0,
        "commits_coautorados": 0, "coautorias_recebidas": 0, "branches_criados": [],
        "branches_participou": set(), "hashes": [],
    })
    for c in commits:
        if c.get("ignorado"):
            continue
        ident = identidade(c["autor_nome"], c["autor_email"])
        d = por_id[ident]
        d["commits"] += 1
        if c["merge"]:
            d["merges"] += 1
        d["insercoes"] += c["insercoes"]
        d["delecoes"] += c["delecoes"]
        d["insercoes_codigo"] += c["insercoes_codigo"]
        d["delecoes_codigo"] += c["delecoes_codigo"]
        d["arquivos_tocados"].update(c["arquivos"])
        dia = c["data_autor"][:10]
        d["dias_ativos"].add(dia)
        try:
            iso = date.fromisoformat(dia).isocalendar()
            d["semanas_ativas"].add(f"{iso[0]}-W{iso[1]:02d}")
        except ValueError:
            pass
        d["tipos"][c["tipo"]] += 1
        d["primeiro_commit"] = min(d["primeiro_commit"] or c["data_autor"], c["data_autor"])
        d["ultimo_commit"] = max(d["ultimo_commit"] or c["data_autor"], c["data_autor"])
        d["maior_commit"] = max(d["maior_commit"], c["insercoes_codigo"] + c["delecoes_codigo"])
        d["hashes"].append(c["hash_curto"])
        if c["coautores"]:
            d["commits_coautorados"] += 1
        for co in c["coautores"]:
            ident_co = identidade(co["nome"], co["email"])
            por_id[ident_co]["coautorias_recebidas"] += 1

    email_para_ident = {}
    for ident in por_id:
        m = re.search(r"<([^>]*)>", ident)
        if m:
            email_para_ident.setdefault(m.group(1), ident)
    for b in branches:
        if b["padrao"]:
            continue
        if b["criador_email"] and b["criador_email"] in email_para_ident:
            por_id[email_para_ident[b["criador_email"]]]["branches_criados"].append(b["nome"])
        for e in b["autores_emails"]:
            if e in email_para_ident:
                por_id[email_para_ident[e]]["branches_participou"].add(b["nome"])

    total_commits = sum(d["commits"] for d in por_id.values()) or 1
    total_linhas = sum(d["insercoes_codigo"] + d["delecoes_codigo"] for d in por_id.values()) or 1
    saida = {}
    for ident, d in por_id.items():
        linhas = d["insercoes_codigo"] + d["delecoes_codigo"]
        saida[ident] = {
            "identidade": ident,
            "chave_pessoa": "|".join(chave_pessoa(*(re.match(r"^(.*) <(.*)>$", ident).groups()
                                                      if re.match(r"^(.*) <(.*)>$", ident) else (ident, "")))),
            "commits": d["commits"],
            "pct_commits": round(100 * d["commits"] / total_commits, 1),
            "merges": d["merges"],
            "insercoes": d["insercoes"], "delecoes": d["delecoes"],
            "insercoes_codigo": d["insercoes_codigo"], "delecoes_codigo": d["delecoes_codigo"],
            "linhas_codigo_alteradas": linhas,
            "pct_linhas_codigo": round(100 * linhas / total_linhas, 1),
            "arquivos_distintos": len(d["arquivos_tocados"]),
            "dias_ativos": len(d["dias_ativos"]),
            "semanas_ativas": len(d["semanas_ativas"]),
            "lista_semanas": sorted(d["semanas_ativas"]),
            "primeiro_commit": d["primeiro_commit"], "ultimo_commit": d["ultimo_commit"],
            "media_linhas_por_commit": round(linhas / d["commits"], 1) if d["commits"] else 0,
            "maior_commit_linhas": d["maior_commit"],
            "tipos_de_commit": dict(d["tipos"]),
            "commits_coautorados": d["commits_coautorados"],
            "coautorias_recebidas": d["coautorias_recebidas"],
            "branches_criados": sorted(d["branches_criados"]),
            "n_branches_criados": len(d["branches_criados"]),
            "branches_participou": sorted(d["branches_participou"]),
            "amostra_hashes": d["hashes"][:200],
            "top_arquivos": [f for f, _ in Counter(
                a for a in d["arquivos_tocados"] if not RUIDO_RE.search(a)).most_common(15)],
        }
    return saida


def sugerir_identidades(agregado, integrantes_informados):
    grupos = defaultdict(list)
    for ident in agregado:
        m = re.match(r"^(.*) <(.*)>$", ident)
        nome, email = (m.group(1), m.group(2)) if m else (ident, "")
        grupos[chave_pessoa(nome, email)].append(ident)
    # junta tambem por nome normalizado identico
    por_nome = defaultdict(list)
    for chave, idents in grupos.items():
        nome = re.sub(r"\s+", " ", re.match(r"^(.*) <", idents[0]).group(1).strip().lower()) if re.match(r"^(.*) <", idents[0]) else ""
        por_nome[nome or str(chave)].append(chave)
    fundidos, vistos = [], set()
    for nome, chaves in por_nome.items():
        if nome in vistos:
            continue
        vistos.add(nome)
        idents = [i for ch in chaves for i in grupos[ch]]
        fundidos.append({
            "nome_sugerido": re.match(r"^(.*) <", idents[0]).group(1) if re.match(r"^(.*) <", idents[0]) else idents[0],
            "identidades": sorted(idents),
            "commits": sum(agregado[i]["commits"] for i in idents),
        })
    fundidos.sort(key=lambda x: -x["commits"])
    COMUNS = {"gmail", "hotmail", "outlook", "yahoo", "ufrn", "edu", "com", "users",
              "github", "noreply", "imd", "dimap", "estudante", "aluno", "mail"}

    def tokens(entrada):
        """Tokens do nome e da parte local do e-mail. O dominio sai fora: senao
        a turma inteira pareceria a mesma pessoa por compartilhar @ufrn."""
        saida = set()
        for ident in entrada:
            m = re.match(r"^(.*) <(.*)>$", ident)
            nome, email = (m.group(1), m.group(2)) if m else (ident, "")
            local = re.sub(r"^\d+\+", "", email.split("@")[0])
            saida.update(t for t in re.findall(r"[a-z]{4,}", f"{nome} {local}".lower())
                         if t not in COMUNS)
        return saida

    for a in fundidos:
        ta = tokens(a["identidades"] + [a["nome_sugerido"]])
        parecidos = []
        for b in fundidos:
            if b is a:
                continue
            tb = tokens(b["identidades"] + [b["nome_sugerido"]])
            if any(x == y or x in y or y in x for x in ta for y in tb):
                parecidos.append(b["nome_sugerido"])
        a["possivel_mesmo_aluno_que"] = sorted(set(parecidos))
    return {
        "instrucoes": ("Revise este arquivo, renomeie 'nome_sugerido' para o nome real do integrante "
                       "(use o README do repositorio e a planilha de entrada) e junte entradas que "
                       "pertencam a mesma pessoa. Salve como identidades.json e passe em --mapa "
                       "para gerar_planilha.py."),
        "integrantes_informados": integrantes_informados,
        "pessoas": fundidos,
    }


def rodar_gitfame(clone, destino):
    if not shutil.which("git-fame"):
        return None
    p = run(["git-fame", "--format=json", "-e", "--silent-progress"], cwd=clone, timeout=900)
    if p.returncode != 0 or not p.stdout.strip():
        return None
    try:
        dados = json.loads(p.stdout)
    except json.JSONDecodeError:
        return None
    with open(destino, "w", encoding="utf-8") as fh:
        json.dump(dados, fh, ensure_ascii=False, indent=2)
    return dados


def rodar_gqs(clone, destino, gqs_path):
    if not gqs_path or not os.path.exists(gqs_path):
        return None
    partes = []
    for flag, titulo in [("-T", "Contribuicao por autor"), ("-r", "Commits por autor por mes"),
                         ("-d", "Commits por dia da semana"), ("-o", "Commits por hora")]:
        p = run(["bash", gqs_path, flag], cwd=clone, timeout=300)
        if p.returncode == 0 and p.stdout.strip():
            partes.append(f"===== {titulo} ({flag}) =====\n{p.stdout}")
    if not partes:
        return None
    texto = "\n\n".join(partes)
    with open(destino, "w", encoding="utf-8") as fh:
        fh.write(texto)
    return destino


def _achatar(saida):
    """gh api --paginate --slurp devolve lista de paginas; achata em uma lista."""
    try:
        dados = json.loads(saida)
    except (json.JSONDecodeError, TypeError):
        return []
    itens = []
    for bloco in dados if isinstance(dados, list) else [dados]:
        if isinstance(bloco, list):
            itens.extend(bloco)
        elif isinstance(bloco, dict):
            itens.append(bloco)
    return itens


def coletar_github_api(owner, repo):
    """Dados que so existem na API: PRs, revisoes e issues.

    Em muitas sessoes a API exige anexar o repositorio antes (add_repo com
    access="push"). Quando ela nao responde, devolvemos o motivo para a
    planilha registrar a limitacao em vez de omiti-la em silencio.
    """
    if not shutil.which("gh"):
        return {"disponivel": False, "motivo": "gh nao instalado"}
    teste = run(["gh", "api", f"repos/{owner}/{repo}"], timeout=120)
    if teste.returncode != 0:
        return {"disponivel": False,
                "motivo": "API do GitHub indisponivel nesta sessao (anexe o repo com add_repo access=push)",
                "detalhe": (teste.stderr or teste.stdout)[:300]}
    dados = {"disponivel": True, "prs": [], "issues": [], "reviews_por_login": {}}
    p = run(["gh", "api", "--paginate", "--slurp",
             f"repos/{owner}/{repo}/pulls?state=all&per_page=100"], timeout=300)
    for pr in (_achatar(p.stdout) if p.returncode == 0 else []):
        dados["prs"].append({
            "numero": pr.get("number"), "titulo": pr.get("title"),
            "autor": (pr.get("user") or {}).get("login"),
            "estado": pr.get("state"), "mesclado": bool(pr.get("merged_at")),
            "criado_em": pr.get("created_at"), "mesclado_em": pr.get("merged_at"),
            "base": (pr.get("base") or {}).get("ref"),
            "head": (pr.get("head") or {}).get("ref"),
        })
    for pr in dados["prs"][:200]:
        rp = run(["gh", "api", f"repos/{owner}/{repo}/pulls/{pr['numero']}/reviews"], timeout=120)
        if rp.returncode != 0:
            continue
        for rev in _achatar(rp.stdout):
            login = (rev.get("user") or {}).get("login")
            if login:
                dados["reviews_por_login"][login] = dados["reviews_por_login"].get(login, 0) + 1
    pi = run(["gh", "api", "--paginate", "--slurp",
              f"repos/{owner}/{repo}/issues?state=all&per_page=100"], timeout=300)
    for it in (_achatar(pi.stdout) if pi.returncode == 0 else []):
        if it.get("pull_request"):
            continue
        dados["issues"].append({"numero": it.get("number"), "titulo": it.get("title"),
                                "autor": (it.get("user") or {}).get("login"),
                                "estado": it.get("state"), "criada_em": it.get("created_at")})
    return dados


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--grupo", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--integrantes", default="")
    ap.add_argument("--manter-clone", action="store_true")
    ap.add_argument("--gqs", default=os.environ.get("GQS_PATH", ""))
    ap.add_argument("--sem-api", action="store_true")
    ap.add_argument("--ignorar", default="",
                    help="autores a desconsiderar (nome, e-mail ou trecho), separados por ponto e virgula")
    ap.add_argument("--sem-ignorar-padrao", action="store_true",
                    help="nao aplica a lista padrao de docentes e bots")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    url = normalizar_url(args.repo)
    owner, repo = slug_repo(url)
    integrantes = [i.strip() for i in re.split(r"[;,/\n]", args.integrantes) if i.strip()]

    base = {"grupo": args.grupo, "repositorio": url, "owner": owner, "repo": repo,
            "coletado_em": datetime.now().astimezone().isoformat(),
            "integrantes_informados": integrantes}

    ok, motivo = repo_acessivel(url)
    if not ok:
        base.update({"status": "ignorado", "motivo": motivo})
        with open(os.path.join(args.out, "metricas.json"), "w", encoding="utf-8") as fh:
            json.dump(base, fh, ensure_ascii=False, indent=2)
        print(json.dumps({"status": "ignorado", "grupo": args.grupo, "motivo": motivo}, ensure_ascii=False))
        return 0

    clone = os.path.join(args.out, "clone") if args.manter_clone else tempfile.mkdtemp(prefix="repo_")
    if os.path.exists(clone) and args.manter_clone:
        shutil.rmtree(clone)
    try:
        clonar(url, clone)
        padroes = [] if args.sem_ignorar_padrao else list(IGNORAR_PADRAO)
        padroes += [i.strip() for i in re.split(r"[;,\n]", args.ignorar) if i.strip()]
        commits = coletar_commits(clone, padroes)
        ignorados = defaultdict(lambda: {"commits": 0, "linhas": 0})
        for c in commits:
            if c.get("ignorado"):
                d = ignorados[identidade(c["autor_nome"], c["autor_email"])]
                d["commits"] += 1
                d["linhas"] += c["insercoes_codigo"] + c["delecoes_codigo"]
        por_hash = {c["hash"]: c for c in commits}
        padrao, branches, n_pr_refs = analisar_branches(clone, por_hash)
        tags = coletar_tags(clone)
        sinais = sinais_do_repo(clone)
        agregado = agregar(commits, branches, {})
        pr_info = autores_em_refs_pr(clone, {c["autor_email"] for c in commits})
        gitfame = rodar_gitfame(clone, os.path.join(args.out, "gitfame.json"))
        gqs = rodar_gqs(clone, os.path.join(args.out, "git-quick-stats.txt"), args.gqs)
        api = {"disponivel": False, "motivo": "coleta via API desativada (--sem-api)"} if args.sem_api \
            else coletar_github_api(owner, repo)

        with open(os.path.join(args.out, "commits.jsonl"), "w", encoding="utf-8") as fh:
            for c in commits:
                fh.write(json.dumps(c, ensure_ascii=False) + "\n")

        sug = sugerir_identidades(agregado, integrantes)
        with open(os.path.join(args.out, "identidades_sugeridas.json"), "w", encoding="utf-8") as fh:
            json.dump(sug, fh, ensure_ascii=False, indent=2)

        considerados = [c for c in commits if not c.get("ignorado")]
        semanas = sorted({s for d in agregado.values() for s in d["lista_semanas"]})
        base.update({
            "status": "analisado",
            "branch_padrao": padrao,
            "total_commits": len([c for c in commits if not c.get("ignorado")]),
            "total_commits_brutos": len(commits),
            "total_merges": sum(1 for c in commits if c["merge"] and not c.get("ignorado")),
            "periodo": {"inicio": considerados[0]["data_autor"] if considerados else None,
                        "fim": considerados[-1]["data_autor"] if considerados else None,
                        "semanas": semanas},
            "branches": branches,
            "n_branches": len(branches),
            "n_refs_pull_request": n_pr_refs,
            "autores_so_em_refs_pr": pr_info,
            "tags": tags,
            "deteccao_parte": detectar_parte(tags, sinais),
            "sinais_repositorio": sinais,
            "por_identidade": agregado,
            "padroes_ignorados": padroes,
            "identidades_ignoradas": [{"identidade": k, **v} for k, v in sorted(ignorados.items())],
            "git_fame": gitfame,
            "git_quick_stats_arquivo": os.path.basename(gqs) if gqs else None,
            "github_api": api,
            "ferramentas": {
                "git_fame": bool(gitfame), "git_quick_stats": bool(gqs),
                "github_api": bool(api.get("disponivel")),
            },
        })
        with open(os.path.join(args.out, "metricas.json"), "w", encoding="utf-8") as fh:
            json.dump(base, fh, ensure_ascii=False, indent=2)
        print(json.dumps({"status": "analisado", "grupo": args.grupo,
                          "commits": len([c for c in commits if not c.get("ignorado")]),
                          "commits_ignorados": sum(v["commits"] for v in ignorados.values()),
                          "identidades": len(agregado), "branches": len(branches),
                          "api_github": bool(api.get("disponivel")),
                          "clone": clone if args.manter_clone else None}, ensure_ascii=False))
    finally:
        if not args.manter_clone and os.path.isdir(clone):
            shutil.rmtree(clone, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
