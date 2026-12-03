"""Cruza nuestro corpus con los documentos que puntuó Furman y elige la muestra del piloto.

- Cruce: mismo orador (`sp`) y misma fecha; si ese día hay más de un discurso, gana el
  título más parecido. Furman deriva sus títulos del enlace («Economic mixdown»), así que
  el parecido es aproximado: los cruces dudosos quedan marcados.
- Salidas:
    datos/cruce_furman.csv  — todos los pares (sirve para validar el corpus completo después)
    datos/piloto_ids.txt    — 50 ids: 40 que Furman puntuó con número, repartidos por orador
                              y por nivel, y 10 que marcó NA (para ver si acertamos el NA)

Correr: .venv/bin/python scripts/elegir_piloto.py
"""
import csv
import json
import random
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CORPUS = RAIZ / "datos" / "corpus" / "corpus_board.jsonl"
FURMAN = RAIZ / "datos" / "furman_fedspeak_2026-12-03" / "hd.json"
CRUCE = RAIZ / "datos" / "cruce_furman.csv"
PILOTO = RAIZ / "datos" / "piloto_ids.txt"
SEMILLA = 20261203


def parecido(a, b):
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def main():
    corpus = defaultdict(list)
    for d in map(json.loads, CORPUS.open()):
        corpus[(d["sp"], d["fecha"])].append(d)
    furman = json.loads(FURMAN.read_text())["docs"]

    pares, usados = [], set()
    for f in furman:
        candidatos = [d for d in corpus.get((f["sp"], f["date"]), []) if d["id"] not in usados]
        if not candidatos:
            continue
        mejor = max(candidatos, key=lambda d: parecido(d["titulo"], f["title"]))
        p = parecido(mejor["titulo"], f["title"])
        usados.add(mejor["id"])
        pares.append({
            "id": mejor["id"], "sp": f["sp"], "fecha": f["date"], "furman_id": f["id"], "furman_src": f["src"],
            "furman_score": "" if f["na"] or f["score"] is None else f["score"], "furman_na": f["na"],
            "furman_mp": f["mp"], "titulo": mejor["titulo"], "titulo_furman": f["title"],
            "parecido_titulo": round(p, 2), "dudoso": len(candidatos) > 1 and p < 0.5,
        })

    with CRUCE.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(pares[0]))
        w.writeheader()
        w.writerows(pares)
    print(f"Cruce: {len(pares)} discursos nuestros con puntaje de Furman "
          f"({sum(not p['furman_na'] for p in pares)} con número, {sum(p['furman_na'] for p in pares)} NA, "
          f"{sum(p['dudoso'] for p in pares)} dudosos) → {CRUCE.relative_to(RAIZ)}")

    rnd = random.Random(SEMILLA)
    buenos = [p for p in pares if not p["dudoso"]]
    numericos = [p for p in buenos if not p["furman_na"]]
    na = [p for p in buenos if p["furman_na"]]
    # Reparto: por orador primero (round-robin) y dentro de cada orador, extremos y centro.
    por_sp = defaultdict(list)
    for p in numericos:
        por_sp[p["sp"]].append(p)
    for lista in por_sp.values():
        rnd.shuffle(lista)
        lista.sort(key=lambda p: -abs(float(p["furman_score"])))  # alterna extremos primero
    elegidos = []
    while len(elegidos) < 40 and any(por_sp.values()):
        for sp in sorted(por_sp, key=lambda s: -len(por_sp[s])):
            if por_sp[sp] and len(elegidos) < 40:
                elegidos.append(por_sp[sp].pop(rnd.randrange(len(por_sp[sp]))))
    elegidos += rnd.sample(na, min(10, len(na)))
    PILOTO.write_text("\n".join(p["id"] for p in elegidos) + "\n")

    from collections import Counter
    print(f"Piloto: {len(elegidos)} → {PILOTO.relative_to(RAIZ)}")
    print("  por orador:", dict(Counter(p["sp"] for p in elegidos)))
    print("  puntajes de Furman:", sorted(float(p["furman_score"]) for p in elegidos if not p["furman_na"]))


if __name__ == "__main__":
    main()
