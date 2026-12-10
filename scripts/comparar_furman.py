"""Compara nuestras lecturas con los puntajes de Furman en los discursos que compartimos.

Agrega las N lecturas de cada discurso como Furman: si la mayoría dice NA, es NA; si no, la
mediana de las lecturas numéricas. Reporta acuerdo (r de Pearson y de Spearman, error medio
absoluto, % exacto y a ±0,5), acuerdo en NA, dispersión entre lecturas, tokens y costo real.

Correr: .venv/bin/python scripts/comparar_furman.py --modelo anthropic/claude-sonnet-5 [--razonamiento none] [--ids datos/piloto_ids.txt]
"""
import argparse
import csv
import json
import statistics as st
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CRUCE = RAIZ / "datos" / "cruce_furman.csv"
CACHE = RAIZ / "salidas" / "lecturas"


def rangos(xs):
    orden = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(orden):
        j = i
        while j + 1 < len(orden) and xs[orden[j + 1]] == xs[orden[i]]:
            j += 1
        for k in range(i, j + 1):
            r[orden[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelo", required=True)
    ap.add_argument("--razonamiento", default="none")
    ap.add_argument("--ids", type=Path)
    args = ap.parse_args()

    furman = {r["id"]: r for r in csv.DictReader(CRUCE.open())}
    ids = [l.strip() for l in args.ids.open() if l.strip()] if args.ids else list(furman)
    carpeta = CACHE / args.modelo.replace("/", "_") / args.razonamiento
    lecturas = defaultdict(list)
    costo, tok_in, tok_out, n_lect = 0.0, [], [], 0
    for p in carpeta.glob("*__r*.json"):
        x = json.loads(p.read_text())
        lecturas[x["id"]].append(x["resultado"]["score"])
        u = x.get("usage") or {}
        costo += u.get("cost") or 0
        # OpenRouter: prompt/completion_tokens · Anthropic directo (lotes): input + caché / output_tokens
        tok_in.append(u.get("prompt_tokens") or (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
                      + (u.get("cache_creation_input_tokens") or 0))
        tok_out.append(u.get("completion_tokens") or u.get("output_tokens") or 0)
        n_lect += 1

    pares, na_ok, na_tot, disp, faltan = [], 0, 0, [], 0
    for i in ids:
        if i not in lecturas or i not in furman:
            faltan += 1
            continue
        ls = lecturas[i]
        nums = [float(s) for s in ls if s != "NA"]
        nuestro_na = sum(s == "NA" for s in ls) > len(ls) / 2
        f_na = furman[i]["furman_na"] == "True"
        na_tot += 1
        na_ok += nuestro_na == f_na
        if nums:
            disp.append(max(nums) - min(nums))
        if not nuestro_na and not f_na and nums:
            pares.append((st.median(nums), float(furman[i]["furman_score"]), i))

    print(f"Modelo {args.modelo} · razonamiento {args.razonamiento} · {n_lect} lecturas en caché")
    print(f"Discursos comparables: {na_tot} (faltan {faltan})")
    print(f"Acuerdo en NA / numérico: {na_ok}/{na_tot} = {na_ok / max(na_tot, 1):.0%}")
    if len(pares) >= 3:
        a = [p[0] for p in pares]
        b = [p[1] for p in pares]
        dif = [abs(x - y) for x, y in zip(a, b)]
        print(f"Con número en ambos: {len(pares)}")
        print(f"  r Pearson  {st.correlation(a, b):.3f}")
        print(f"  r Spearman {st.correlation(rangos(a), rangos(b)):.3f}")
        print(f"  error medio absoluto {st.mean(dif):.2f} puntos · exacto {sum(d == 0 for d in dif) / len(dif):.0%} · a ±0,5 {sum(d <= 0.5 for d in dif) / len(dif):.0%} · a ±1 {sum(d <= 1 for d in dif) / len(dif):.0%}")
        print(f"  sesgo (nuestro − Furman) {st.mean(x - y for x, y in zip(a, b)):+.2f}")
        peores = sorted(pares, key=lambda p: -abs(p[0] - p[1]))[:5]
        print("  mayores diferencias:", [(i, f"nuestro {x:+g}", f"Furman {y:+g}") for x, y, i in peores])
    if disp:
        print(f"Dispersión entre lecturas: mediana {st.median(disp):g}, ≥1,5 en {sum(d >= 1.5 for d in disp)} de {len(disp)} discursos")
    if n_lect:
        print(f"Tokens por lectura: entrada mediana {st.median(tok_in):,.0f}, salida mediana {st.median(tok_out):,.0f}")
        print(f"Costo real acumulado (OpenRouter y lotes de Anthropic): US${costo:.4f} → US${costo / n_lect:.5f} por lectura")


if __name__ == "__main__":
    main()
