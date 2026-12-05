#!/usr/bin/env python3
"""Monta um resumo de diffs por identidade Git, para a leitura qualitativa.

Em vez de abrir o repositorio commit a commit, a skill le este arquivo: para
cada autor, os commits mais substantivos com o diff truncado. O objetivo e
ver o que a pessoa escreveu, nao so a mensagem que ela digitou.

Uso:
    python3 extrair_diffs.py --clone DIR --out DIR/diffs.md
                             [--por-autor 10] [--linhas-por-commit 120]
"""
import argparse
import json
import os
import re
import subprocess
from collections import defaultdict

RUIDO = re.compile(r"(node_modules|vendor|dist|build|target)/|\.(lock|min\.js|min\.css|png|jpg|jpeg|gif|svg|ico|pdf|zip|jar|class)$|"
                   r"(package-lock\.json|yarn\.lock|go\.sum|gradlew)$", re.I)


def run(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                          errors="replace", env=dict(os.environ, LC_ALL="C")).stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clone", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--por-autor", type=int, default=10)
    ap.add_argument("--linhas-por-commit", type=int, default=120)
    ap.add_argument("--commits", default="", help="commits.jsonl ja coletado (opcional)")
    ap.add_argument("--max-autores", type=int, default=8,
                    help="limita os autores incluidos, do mais ativo ao menos ativo")
    args = ap.parse_args()

    commits = []
    if args.commits and os.path.exists(args.commits):
        with open(args.commits, encoding="utf-8") as fh:
            commits = [json.loads(l) for l in fh if l.strip()]
    else:
        saida = run(["git", "log", "--all", "--pretty=format:%H\x1e%an\x1e%ae\x1e%aI\x1e%s"], args.clone)
        for linha in saida.split("\n"):
            partes = linha.split("\x1e")
            if len(partes) == 5:
                commits.append({"hash": partes[0], "autor_nome": partes[1], "autor_email": partes[2],
                                "data_autor": partes[3], "assunto": partes[4], "merge": False,
                                "insercoes_codigo": 0, "delecoes_codigo": 0, "arquivos": []})

    por_autor = defaultdict(list)
    for c in commits:
        if c.get("merge"):
            continue
        por_autor[f"{c['autor_nome']} <{c['autor_email']}>"].append(c)

    partes = ["# Amostra de diffs por autor\n",
              "Commits escolhidos pelo volume de codigo alterado; diffs truncados.\n"]
    ordenados = sorted(por_autor.items(), key=lambda x: -len(x[1]))[:args.max_autores]
    for ident, lista in ordenados:
        lista.sort(key=lambda c: -(c.get("insercoes_codigo", 0) + c.get("delecoes_codigo", 0)))
        escolhidos = lista[:args.por_autor]
        # garante cobertura temporal: inclui o primeiro e o ultimo commit do autor
        por_data = sorted(lista, key=lambda c: c["data_autor"])
        for extra in (por_data[0], por_data[-1]):
            if extra not in escolhidos:
                escolhidos.append(extra)
        partes.append(f"\n## {ident} — {len(lista)} commits\n")
        for c in escolhidos:
            diff = run(["git", "show", "--no-color", "--format=", "--unified=2", c["hash"],
                        "--", "."], args.clone)
            linhas, mantidas, pular = diff.split("\n"), [], False
            for l in linhas:
                if l.startswith("diff --git"):
                    pular = bool(RUIDO.search(l))
                if not pular:
                    mantidas.append(l)
                if len(mantidas) >= args.linhas_por_commit:
                    mantidas.append(f"... (diff truncado em {args.linhas_por_commit} linhas)")
                    break
            partes.append(f"\n### {c['hash'][:8]} — {c['data_autor'][:10]} — {c['assunto']}\n"
                          f"```diff\n{os.linesep.join(mantidas).strip()}\n```\n")
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(partes))
    print(json.dumps({"arquivo": args.out, "autores": len(ordenados), "autores_no_repo": len(por_autor),
                      "tamanho_kb": round(os.path.getsize(args.out) / 1024, 1)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
