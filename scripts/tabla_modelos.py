"""Tabla del piloto: cada modelo contra Furman, y el consenso entre proveedores.

Para cada carpeta de salidas/lecturas/<modelo>/<razonamiento>/ agrega las lecturas de cada
discurso como Furman (mayoría NA → NA; si no, mediana) y compara con su puntaje.
El consenso toma la mediana de los modelos indicados en --consenso (un voto por modelo).

Salida: tabla en pantalla y salidas/piloto_modelos.csv (una fila por discurso y modelo).

Correr: .venv/bin/python scripts/tabla_modelos.py [--ids datos/piloto_ids.txt]
        [--consenso anthropic/claude-sonnet-5 openai/gpt-6.2-sol google/gemini-4-neon]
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
SALIDA = RAIZ / "salidas" / "piloto_modelos.csv"


def agregar(scores):
    if sum(s == "NA" for s in scores) > len(scores) / 2:
        return "NA"
    nums = [float(s) for s in scores if s != "NA"]
    return st.median(nums) if nums else "NA"


def rangos(xs):
    orden = sorted(range(len(xs)), key=lambda i: xs[i])
    r, i = [0.0] * len(xs), 0
    while i < len(orden):
        j = i
        while j + 1 < len(orden) and xs[orden[j + 1]] == xs[orden[i]]:
            j += 1
        for k in range(i, j + 1):
            r[orden[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def metricas(nuestro, furman, ids):
    na_ok = sum((nuestro[i] == "NA") == (furman[i] is None) for i in ids)
    pares = [(nuestro[i], furman[i]) for i in ids if nuestro[i] != "NA" and furman[i] is not None]
    if len(pares) < 3:
        return na_ok, len(pares), None, None, None, None
    a, b = [p[0] for p in pares], [p[1] for p in pares]
    dif = [abs(x - y) for x, y in pares]
    return (na_ok, len(pares), st.correlation(a, b), st.correlation(rangos(a), rangos(b)),
            st.mean(dif), sum(d <= 0.5 for d in dif) / len(dif))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", type=Path, default=RAIZ / "datos" / "piloto_ids.txt")
    ap.add_argument("--consenso", nargs="+",
                    default=["anthropic/claude-sonnet-5", "openai/gpt-6.2-sol", "google/gemini-4-neon"])
    args = ap.parse_args()
    ids = [l.strip() for l in args.ids.open() if l.strip()]
    furman = {r["id"]: (None if r["furman_na"] == "True" else float(r["furman_score"]))
              for r in csv.DictReader(CRUCE.open())}

    modelos = {}  # etiqueta -> {id: agregado}
    costos, dispersion = {}, {}
    filas = []
    for carpeta in sorted(CACHE.glob("*/*")):
        lect, costo, n = defaultdict(list), 0.0, 0
        for p in carpeta.glob("*__r*.json"):
            x = json.loads(p.read_text())
            lect[x["id"]].append(x["resultado"]["score"])
            costo += (x.get("usage") or {}).get("cost") or 0
            n += 1
        if not all(i in lect for i in ids):
            continue
        modelo = json.loads(next(carpeta.glob("*.json")).read_text())["modelo"]
        etiqueta = f"{modelo} ({carpeta.name})"
        modelos[etiqueta] = {i: agregar(lect[i]) for i in ids}
        costos[etiqueta] = costo / max(n, 1)
        disp = [max(map(float, v)) - min(map(float, v)) for i in ids
                if len(v := [s for s in lect[i] if s != "NA"]) > 1]
        dispersion[etiqueta] = sum(d >= 1.5 for d in disp)
        for i in ids:
            filas.append({"id": i, "modelo": etiqueta, "lecturas": "|".join(lect[i]),
                          "agregado": modelos[etiqueta][i], "furman": furman[i]})

    # Consenso entre proveedores: mediana de los agregados de cada modelo.
    elegidos = [e for e in modelos if e.split(" (")[0] in args.consenso]
    if len(elegidos) >= 2:
        cons = {}
        for i in ids:
            votos = [modelos[e][i] for e in elegidos]
            cons[i] = agregar([str(v) for v in votos])
        etiqueta = "CONSENSO " + " + ".join(e.split("/")[1].split(" (")[0] for e in elegidos)
        modelos[etiqueta] = cons
        costos[etiqueta] = sum(costos[e] for e in elegidos)
        dispersion[etiqueta] = sum(
            1 for i in ids
            if len(v := [float(modelos[e][i]) for e in elegidos if modelos[e][i] != "NA"]) > 1 and max(v) - min(v) >= 1.5)

    print(f"Piloto: {len(ids)} discursos · {sum(furman[i] is not None for i in ids)} con número en Furman\n")
    print(f"{'modelo':58s} {'NA ok':>6s} {'n':>3s} {'r':>6s} {'rho':>6s} {'error':>6s} {'±0,5':>5s} {'desac.≥1,5':>10s} {'US$/lect':>9s}")
    for e, nuestro in modelos.items():
        na_ok, n, r, rho, mae, dentro = metricas(nuestro, furman, ids)
        if r is None:
            print(f"{e:58s} {na_ok:>4d}/{len(ids)}  (pocos pares)")
            continue
        print(f"{e:58s} {na_ok:>3d}/{len(ids)} {n:>3d} {r:6.3f} {rho:6.3f} {mae:6.2f} {dentro:5.0%} {dispersion[e]:>10d} {costos[e]:9.4f}")
    with SALIDA.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    print(f"\nDetalle por discurso → {SALIDA.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
