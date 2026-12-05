#!/usr/bin/env python3
"""Gera UMA planilha (.xlsx) para a turma inteira, com uma aba por grupo.

Cada aba de grupo traz, no topo, os fatos do repositorio e, abaixo, uma linha
por integrante com as metricas quantitativas e a descricao qualitativa lado a
lado — para ler a contribuicao de uma pessoa sem pular de aba.

Uso:
    python3 gerar_planilha.py --out "avaliacao-turma.xlsx" \
        --grupo-dir saida/grupo-01 --grupo-dir saida/grupo-02 ...

    # ou, equivalente, apontando a pasta que contem as pastas dos grupos:
    python3 gerar_planilha.py --out "avaliacao-turma.xlsx" --raiz saida

Cada pasta de grupo precisa ter metricas.json; identidades.json (mapa de
aliases) e qualitativo.json sao opcionais mas sao o que torna a aba util.
"""
import argparse
import glob
import json
import os
import re
from collections import Counter

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

AZUL = "1F4E78"
AZUL_CLARO = "DDEBF7"
CINZA = "F2F2F2"
VERMELHO = "C00000"
BORDA = Border(*[Side(style="thin", color="D9D9D9")] * 4)

COLUNAS = [
    ("Integrante", 26), ("Identidades Git", 32), ("Commits", 9), ("% commits", 10),
    ("Merges", 8), ("Linhas de codigo (+/-)", 13), ("% linhas", 9),
    ("Insercoes", 10), ("Delecoes", 10), ("Arquivos distintos", 11),
    ("Media linhas/commit", 12), ("Branches criados", 24),
    ("Commits por tipo", 28), ("Arquivos mais tocados", 36),
    ("Contribuicoes (bullets)", 80), ("Evidencias", 40), ("Ressalvas", 34),
]
WRAP = {2, 12, 13, 14, 15, 16, 17}


def estilo_cabecalho(cel):
    cel.font = Font(bold=True, color="FFFFFF", size=11)
    cel.fill = PatternFill("solid", fgColor=AZUL)
    cel.alignment = Alignment(vertical="center", horizontal="center", wrap_text=True)
    cel.border = BORDA


def titulo(ws, linha, texto, cor=AZUL, tamanho=12):
    c = ws.cell(row=linha, column=1, value=texto)
    c.font = Font(bold=True, size=tamanho, color=cor)
    return linha + 1


def nome_aba(nome, usados):
    limpo = re.sub(r"[\\/*?:\[\]]", "-", str(nome or "Grupo")).strip() or "Grupo"
    limpo = limpo[:31]
    base, i = limpo, 2
    while limpo.lower() in usados:
        sufixo = f" ({i})"
        limpo = base[:31 - len(sufixo)] + sufixo
        i += 1
    usados.add(limpo.lower())
    return limpo


def montar_pessoas(metricas, mapa):
    """Junta as identidades Git em pessoas, somando as metricas de cada alias."""
    por_id = metricas.get("por_identidade", {})
    pessoas, usados = [], set()
    if mapa:
        for p in mapa.get("pessoas", []):
            idents = [i for i in p.get("identidades", []) if i in por_id]
            usados.update(idents)
            pessoas.append({"nome": p.get("nome") or p.get("nome_sugerido") or "(sem nome)",
                            "github": p.get("github", ""), "observacao": p.get("observacao", ""),
                            "identidades": idents})
    for ident in por_id:
        if ident not in usados:
            pessoas.append({"nome": re.sub(r" <.*", "", ident), "github": "",
                            "observacao": "identidade Git nao mapeada para um integrante",
                            "identidades": [ident]})
    for p in pessoas:
        ms = [por_id[i] for i in p["identidades"]]
        soma = lambda k: sum(m.get(k, 0) for m in ms)
        tipos = Counter()
        for m in ms:
            tipos.update(m.get("tipos_de_commit", {}))
        p["m"] = {
            "commits": soma("commits"), "merges": soma("merges"),
            "insercoes_codigo": soma("insercoes_codigo"), "delecoes_codigo": soma("delecoes_codigo"),
            "linhas_codigo": soma("linhas_codigo_alteradas"),
            "arquivos": soma("arquivos_distintos"),
            "tipos": dict(tipos),
            "branches_criados": sorted({b for m in ms for b in m.get("branches_criados", [])}),
            "top_arquivos": sorted({a for m in ms for a in m.get("top_arquivos", [])})[:12],
        }
    tot_c = sum(p["m"]["commits"] for p in pessoas) or 1
    tot_l = sum(p["m"]["linhas_codigo"] for p in pessoas) or 1
    for p in pessoas:
        m = p["m"]
        m["pct_commits"] = round(100 * m["commits"] / tot_c, 1)
        m["pct_linhas"] = round(100 * m["linhas_codigo"] / tot_l, 1)
        m["media"] = round(m["linhas_codigo"] / m["commits"], 1) if m["commits"] else 0
    pessoas.sort(key=lambda p: -p["m"]["commits"])
    return pessoas


def aba_do_grupo(wb, grupo, usados):
    metricas, mapa, qual = grupo["metricas"], grupo["mapa"], grupo["qualitativo"]
    ws = wb.create_sheet(nome_aba(metricas.get("grupo") or grupo["pasta"], usados))
    for i, (_, larg) in enumerate(COLUNAS, start=1):
        ws.column_dimensions[get_column_letter(i)].width = larg

    det = metricas.get("deteccao_parte", {})
    per = metricas.get("periodo", {})
    pessoas = montar_pessoas(metricas, mapa)

    r = titulo(ws, 1, f"{metricas.get('grupo')} — {metricas.get('repositorio')}", tamanho=14)
    fatos = [
        ("Tags no repositorio", ", ".join(det.get("tags", [])) or "nenhuma"),
        ("Periodo de atividade", f"{(per.get('inicio') or '')[:10]} a {(per.get('fim') or '')[:10]}"
                                 f"  ({len(per.get('semanas', []))} semanas com commit)"),
        ("Commits considerados", metricas.get("total_commits")),
        ("Branches / merges", f"{metricas.get('n_branches')} branches, {metricas.get('total_merges')} merges"),
    ]
    externos = (metricas.get("autores_so_em_refs_pr") or {}).get("identidades_externas")
    if externos:
        fatos.append(("Autores so em refs de PR", f"{externos} (fora dos branches do repositorio)"))
    for k, v in fatos:
        c1 = ws.cell(row=r, column=1, value=k)
        c1.font = Font(bold=True, size=10)
        c2 = ws.cell(row=r, column=2, value=v)
        c2.alignment = Alignment(wrap_text=True, vertical="top")
        for c in (c1, c2):
            c.fill = PatternFill("solid", fgColor=AZUL_CLARO)
            c.border = BORDA
        r += 1

    r += 1
    if qual.get("resumo_grupo"):
        r = titulo(ws, r, "Sintese do trabalho do grupo", tamanho=11)
        c = ws.cell(row=r, column=1, value=qual["resumo_grupo"])
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=r, start_column=1, end_row=r + 3, end_column=8)
        r += 5

    r = titulo(ws, r, "Contribuicao por integrante", tamanho=11)
    linha_cab = r
    for i, (nome, _) in enumerate(COLUNAS, start=1):
        estilo_cabecalho(ws.cell(row=linha_cab, column=i, value=nome))
    ws.row_dimensions[linha_cab].height = 30
    ws.freeze_panes = ws.cell(row=linha_cab + 1, column=2)

    por_nome = {i.get("nome", "").strip().lower(): i for i in qual.get("integrantes", [])}
    r = linha_cab + 1
    for idx, p in enumerate(pessoas):
        m, info = p["m"], por_nome.get(p["nome"].strip().lower(), {})
        bullets = info.get("bullets", [])
        valores = [
            p["nome"], "\n".join(p["identidades"]) or "nenhuma identidade Git associada",
            m["commits"], m["pct_commits"], m["merges"], m["linhas_codigo"], m["pct_linhas"],
            m["insercoes_codigo"], m["delecoes_codigo"], m["arquivos"], m["media"],
            "\n".join(m["branches_criados"]) or "-",
            ", ".join(f"{k}: {v}" for k, v in sorted(m["tipos"].items(), key=lambda x: -x[1])) or "-",
            "\n".join(m["top_arquivos"]) or "-",
            "\n".join(f"- {b}" for b in bullets) if bullets else "(sem contribuicao registrada em commits)",
            "\n".join(info.get("evidencias", [])) or "-",
            info.get("ressalvas") or p.get("observacao", "") or "-",
        ]
        for i, v in enumerate(valores, start=1):
            cel = ws.cell(row=r, column=i, value=v)
            cel.border = BORDA
            cel.alignment = Alignment(vertical="top", wrap_text=i in WRAP)
            if idx % 2:
                cel.fill = PatternFill("solid", fgColor=CINZA)
        alturas = [str(v).count("\n") + 1 for i, v in enumerate(valores, start=1) if i in WRAP]
        ws.row_dimensions[r].height = min(15 * max([3] + alturas) + 6, 420)
        r += 1
    ws.auto_filter.ref = f"A{linha_cab}:{get_column_letter(len(COLUNAS))}{r - 1}"

    r += 1
    notas = [
        "Linhas de codigo excluem lock files, binarios e pastas de build, dist, vendor e node_modules.",
        "Branches criados: autor do commit mais antigo exclusivo do branch em relacao ao branch padrao.",
        "Autores desconsiderados (docentes, monitores, bots) nao entram em nenhuma contagem nem nos percentuais."
        + (" Neste repositorio: "
           + "; ".join(f"{i['identidade']} ({i['commits']} commits)"
                       for i in metricas.get("identidades_ignoradas", [])) + "."
           if metricas.get("identidades_ignoradas") else " Neste repositorio nao houve nenhum."),
    ]
    if qual.get("observacoes_metodologicas"):
        notas.append(qual["observacoes_metodologicas"])
    r = titulo(ws, r, "Notas desta analise", tamanho=11)
    for n in notas:
        c = ws.cell(row=r, column=1, value=n)
        c.font = Font(italic=True, size=9)
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=10)
        r += 1
    return ws


def aba_indice(wb, grupos, ignorados, usados):
    ws = wb.create_sheet("Resumo da Turma", 0)
    usados.add("resumo da turma")
    cols = [("Grupo", 26), ("Repositorio", 54), ("Status", 14), ("Integrantes", 34),
            ("Commits", 10), ("Branches", 10), ("Parte detectada", 40), ("Observacao", 52)]
    r = titulo(ws, 1, "Avaliacao de contribuicao por integrante", tamanho=14)
    r = titulo(ws, r, "Uma aba por grupo. Esta planilha descreve o que o repositorio mostra; "
                      "nao atribui nota nem classifica desempenho.", cor="595959", tamanho=10)
    r += 1
    for i, (nome, larg) in enumerate(cols, start=1):
        ws.column_dimensions[get_column_letter(i)].width = larg
        estilo_cabecalho(ws.cell(row=r, column=i, value=nome))
    ws.freeze_panes = ws.cell(row=r + 1, column=1)
    r += 1
    for g in grupos:
        m = g["metricas"]
        pessoas = montar_pessoas(m, g["mapa"])
        det = m.get("deteccao_parte") or {}
        valores = [m.get("grupo"), m.get("repositorio"), "analisado",
                   ", ".join(p["nome"] for p in pessoas), m.get("total_commits"),
                   m.get("n_branches"), ", ".join(det.get("tags") or []) or "nenhuma",
                   (g["qualitativo"].get("resumo_grupo") or "")[:300]]
        for i, v in enumerate(valores, start=1):
            c = ws.cell(row=r, column=i, value=v)
            c.border = BORDA
            c.alignment = Alignment(vertical="top", wrap_text=i in (2, 4, 7, 8))
        r += 1
    for ig in ignorados:
        valores = [ig.get("grupo"), ig.get("repositorio"), "ignorado", ig.get("integrantes", ""),
                   "-", "-", "-", ig.get("motivo", "")]
        for i, v in enumerate(valores, start=1):
            c = ws.cell(row=r, column=i, value=v)
            c.border = BORDA
            c.alignment = Alignment(vertical="top", wrap_text=i in (2, 4, 7, 8))
            if i in (3, 8):
                c.font = Font(color=VERMELHO, bold=i == 3)
        r += 1
    return ws


def aba_metodologia(wb, grupos, usados):
    ws = wb.create_sheet("Metodologia")
    usados.add("metodologia")
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 110
    ferr = {}
    for g in grupos:
        ferr.update(g["metricas"].get("ferramentas", {}))
    itens = [
        ("Fonte dos dados", "Clone completo de cada repositorio, com os branches do proprio repositorio e as tags."),
        ("Metricas de commit", "git log --numstat agregado por identidade Git, com os aliases do mesmo aluno unidos."),
        ("git-fame", "executado" if ferr.get("git_fame") else "nao executado"),
        ("git-quick-stats", "executado" if ferr.get("git_quick_stats") else "nao executado"),
        ("Linhas de codigo", "insercoes + delecoes, sem lock files, binarios e pastas de build, dist, vendor e node_modules."),
        ("Autores desconsiderados", "docentes, monitores e bots ficam fora das contagens; cada aba lista quais foram."),
        ("Refs de pull request", "as refs refs/pull/* nao entram nas metricas por integrante, para que autores externos "
                                 "nao sejam contados como membros da equipe."),
        ("Analise qualitativa", "leitura das mensagens de commit e dos diffs; os bullets citam os commits que os sustentam."),
        ("Metricas de tempo", "a planilha nao traz dias ativos, semanas ativas nem data do primeiro e do ultimo "
                              "commit por integrante: ritmo de commit nao mede contribuicao."),
        ("Pull requests", "a planilha nao traz contagem de PRs abertos, mesclados ou revisados. Os branches e os "
                          "merges vem do proprio git e aparecem na coluna de branches criados."),
        ("Limites conhecidos", "Volume de codigo nao mede dificuldade nem merito. Programacao em par e commits feitos em "
                               "nome de uma pessoa so aparecem concentrados. Rebase e squash reescrevem a autoria. "
                               "Ausencia de commits nao prova ausencia de trabalho."),
        ("O que esta planilha nao faz", "Nao atribui nota, nao classifica desempenho e nao compara grupos entre si."),
    ]
    r = 1
    for i, nome in enumerate(["Item", "Descricao"], start=1):
        estilo_cabecalho(ws.cell(row=r, column=i, value=nome))
    r += 1
    for k, v in itens:
        ws.cell(row=r, column=1, value=k).font = Font(bold=True, size=10)
        c = ws.cell(row=r, column=2, value=v)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        r += 1
    return ws


def carregar(pasta):
    cam = os.path.join(pasta, "metricas.json")
    if not os.path.exists(cam):
        return None
    def ler(nome):
        p = os.path.join(pasta, nome)
        return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None
    return {"pasta": os.path.basename(pasta.rstrip("/")),
            "metricas": json.load(open(cam, encoding="utf-8")),
            "mapa": ler("identidades.json"), "qualitativo": ler("qualitativo.json") or {}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--grupo-dir", action="append", default=[])
    ap.add_argument("--raiz", default="")
    args = ap.parse_args()

    pastas = list(args.grupo_dir)
    if args.raiz:
        pastas += sorted(os.path.dirname(p) for p in glob.glob(os.path.join(args.raiz, "*", "metricas.json")))
    pastas = list(dict.fromkeys(pastas))
    if not pastas:
        print(json.dumps({"erro": "nenhuma pasta de grupo com metricas.json"}, ensure_ascii=False))
        return 1

    grupos, ignorados = [], []
    for pasta in pastas:
        g = carregar(pasta)
        if not g:
            continue
        if g["metricas"].get("status") == "ignorado":
            ignorados.append({"grupo": g["metricas"].get("grupo"),
                              "repositorio": g["metricas"].get("repositorio"),
                              "integrantes": ", ".join(g["metricas"].get("integrantes_informados", [])),
                              "motivo": g["metricas"].get("motivo")})
        else:
            grupos.append(g)

    wb = Workbook()
    wb.remove(wb.active)
    usados = set()
    for g in grupos:
        aba_do_grupo(wb, g, usados)
    aba_indice(wb, grupos, ignorados, usados)
    aba_metodologia(wb, grupos, usados)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    wb.save(args.out)
    print(json.dumps({"status": "ok", "arquivo": args.out, "abas": wb.sheetnames,
                      "grupos_analisados": len(grupos), "grupos_ignorados": len(ignorados)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
