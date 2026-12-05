#!/usr/bin/env python3
"""Le a planilha de entrada (xlsx/xlsm/csv) e devolve, em JSON, a lista de
grupos com seus links de repositorio.

Encontra as colunas por aproximacao ("Grupo", "Link Github", "Integrantes"),
porque o cabecalho real varia de turma para turma, e aceita que o cabecalho
nao esteja na primeira linha.

Uso:
    python3 ler_planilha.py --arquivo turma.xlsx [--aba "Sheet1"] > grupos.json
"""
import argparse
import json
import re
import sys

import openpyxl


def norm(txt):
    txt = str(txt or "").strip().lower()
    for a, b in [("á", "a"), ("ã", "a"), ("â", "a"), ("é", "e"), ("ê", "e"),
                 ("í", "i"), ("ó", "o"), ("ô", "o"), ("õ", "o"), ("ú", "u"), ("ç", "c")]:
        txt = txt.replace(a, b)
    return re.sub(r"\s+", " ", txt)


def achar_colunas(linha):
    col = {}
    for i, v in enumerate(linha):
        n = norm(v)
        if not n:
            continue
        if "grupo" in n or "equipe" in n or n in ("time", "team"):
            col.setdefault("grupo", i)
        if "github" in n or "repositorio" in n or "repo" in n or ("link" in n and "grupo" not in n):
            col.setdefault("link", i)
        if "integrante" in n or "membro" in n or "aluno" in n or "nome" in n:
            col.setdefault("integrantes", i)
    return col


def linhas_da_planilha(arquivo, aba=None):
    if arquivo.lower().endswith((".csv", ".tsv", ".txt")):
        import csv
        delim = "\t" if arquivo.lower().endswith(".tsv") else ","
        with open(arquivo, newline="", encoding="utf-8-sig", errors="replace") as fh:
            return [list(r) for r in csv.reader(fh, delimiter=delim)]
    wb = openpyxl.load_workbook(arquivo, data_only=True)
    ws = wb[aba] if aba and aba in wb.sheetnames else wb[wb.sheetnames[0]]
    return [list(r) for r in ws.iter_rows(values_only=True)]


def extrair_links(celula):
    """Aceita URL http(s), endereco SSH do GitHub e caminho local de repositorio.

    A coluna costuma trazer URL, mas tambem aparece caminho local (repositorios
    baixados pelo professor) e 'github.com/org/repo' sem o esquema.
    """
    texto = str(celula or "").strip()
    achados = re.findall(r"https?://[^\s,;|]+", texto)
    achados += re.findall(r"git@[\w.-]+:[\w./-]+", texto)
    if not achados and "github.com" in texto:
        achados = ["https://" + texto.lstrip("/")]
    if not achados:
        # caminho local: absoluto, relativo explicito, ~ ou terminado em .git
        for parte in re.split(r"[,;|\n]", texto):
            parte = parte.strip().strip('"').strip("'")
            if not parte:
                continue
            if parte.startswith(("/", "~", "./", "../")) or parte.endswith(".git"):
                achados.append(parte)
    return [a.rstrip(").,;") for a in achados]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arquivo", required=True)
    ap.add_argument("--aba", default="")
    args = ap.parse_args()

    linhas = linhas_da_planilha(args.arquivo, args.aba or None)
    cab_idx, col = None, {}
    for i, linha in enumerate(linhas[:15]):
        achadas = achar_colunas(linha)
        if "grupo" in achadas and "link" in achadas:
            cab_idx, col = i, achadas
            break
    if cab_idx is None:
        print(json.dumps({"erro": "nao encontrei colunas de grupo e link",
                          "primeiras_linhas": [[str(c)[:40] for c in l] for l in linhas[:5]]},
                         ensure_ascii=False, indent=2))
        return 1

    grupos, vistos = [], set()
    for linha in linhas[cab_idx + 1:]:
        if not any(str(c or "").strip() for c in linha):
            continue
        grupo = str(linha[col["grupo"]] or "").strip() if col["grupo"] < len(linha) else ""
        links = extrair_links(linha[col["link"]]) if col["link"] < len(linha) else []
        integrantes = ""
        if "integrantes" in col and col["integrantes"] < len(linha):
            integrantes = str(linha[col["integrantes"]] or "").strip()
        if not grupo and not links:
            continue
        chave = (grupo, tuple(links))
        if chave in vistos:
            continue
        vistos.add(chave)
        grupos.append({"grupo": grupo or f"(sem nome, linha {linhas.index(linha) + 1})",
                       "links": links, "integrantes": integrantes,
                       "sem_link": not links})
    print(json.dumps({"arquivo": args.arquivo, "colunas": col, "total": len(grupos),
                      "grupos": grupos}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
