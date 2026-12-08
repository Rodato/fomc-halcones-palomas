"""Une el respaldo del paper de metáforas y lo bajado de federalreserve.gov en un solo corpus.

Entrada:
- datos/backup_atlas_2026-04-10/discursos_economia/discursos.bson.gz (841 docs, 2012 → jun-2025)
- datos/corpus/fed_scrapeados.jsonl (lo que bajó scripts/scrapear_fed.py)
- datos/fed_ne-speeches_2026-12-03.json (índice de la Fed: orador, cargo y lugar normalizados)

Salida: datos/corpus/corpus_board.jsonl, una línea por discurso, sin duplicados, con:
  id (raíz del enlace, p. ej. bowman20240926a), sp (apellido en minúscula, como en Furman),
  nombre, cargo, fecha (ISO), titulo, lugar, link, fuente, n_chars, text.

Correr: .venv/bin/python scripts/armar_corpus.py
"""
import gzip
import html
import json
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

import bson

RAIZ = Path(__file__).resolve().parent.parent
RESPALDO = RAIZ / "datos" / "backup_atlas_2026-04-10" / "discursos_economia" / "discursos.bson.gz"
SCRAPE = RAIZ / "datos" / "corpus" / "fed_scrapeados.jsonl"
INDICE = RAIZ / "datos" / "fed_ne-speeches_2026-12-03.json"
SALIDA = RAIZ / "datos" / "corpus" / "corpus_board.jsonl"

# Cargos tal como los escribe el índice de la Fed, del más largo al más corto.
CARGOS = sorted([
    "Vice Chairman for Supervision and Chair of the Financial Stability Board",
    "Vice Chair for Supervision and Chair of the Financial Stability Board",
    "Vice Chairman for Supervision", "Vice Chair for Supervision",
    "Vice Chairman", "Vice Chair", "Chair Pro Tempore", "Chairman", "Chair", "Governor",
], key=len, reverse=True)


def ruta(link: str) -> str:
    return link.replace("https://www.federalreserve.gov", "").replace("http://www.federalreserve.gov", "").strip()


def separar_orador(s: str):
    """«Vice Chair for Supervision Michelle W. Bowman» → («Vice Chair for Supervision», «Michelle W. Bowman»)."""
    s = " ".join(html.unescape(s).split())
    for c in CARGOS:
        if s.startswith(c + " "):
            return c, s[len(c) + 1:].strip()
    if "," in s:  # «Brian F. Madigan, Director, Division of Monetary Affairs»
        nombre, cargo = s.split(",", 1)
        return cargo.strip(), nombre.strip()
    return "", s


def apellido(nombre: str) -> str:
    partes = nombre.replace(", Jr.", "").replace(" Jr.", "").split()
    ap = partes[-1] if partes else "desconocido"
    return unicodedata.normalize("NFKD", ap).encode("ascii", "ignore").decode().lower()


def main():
    indice = {}
    for x in json.loads(INDICE.read_bytes().decode("utf-8-sig")):
        if "l" in x:
            indice[ruta(x["l"])] = x

    filas, vistos, sin_indice = [], set(), 0

    def agregar(link, fecha, orador_idx, titulo, lugar, texto, fuente):
        nonlocal sin_indice
        if link in vistos or not texto:
            return
        vistos.add(link)
        cargo, nombre = separar_orador(orador_idx)
        if cargo and cargo not in CARGOS:  # personal de la Fed (p. ej. Madigan, 2008), no miembros del Board
            return
        filas.append({
            "id": Path(link).stem, "sp": apellido(nombre), "nombre": nombre, "cargo": cargo,
            "fecha": fecha, "titulo": titulo, "lugar": lugar, "link": "https://www.federalreserve.gov" + link,
            "fuente": fuente, "n_chars": len(texto), "text": texto,
        })

    for d in bson.decode_all(gzip.open(RESPALDO).read()):
        link = ruta(d["Link"])
        x = indice.get(link)
        if x is None:
            sin_indice += 1
            orador = f"{d.get('Rol', '')} {d.get('Nombre', '')}"
            lugar = ""
        else:
            orador, lugar = x.get("s", ""), html.unescape(x.get("lo", ""))
        fecha = datetime.strptime(d["Fecha"].strip(), "%B %d, %Y").date().isoformat()
        agregar(link, fecha, orador, d.get("Titulo", ""), lugar, d.get("text"), "respaldo_metaforas")

    if SCRAPE.exists():
        for l in SCRAPE.open():
            x = json.loads(l)
            agregar(x["link"], x["fecha"], x["orador"], x["titulo"], x["lugar"], x["text"], "scrape_2026-12")

    filas.sort(key=lambda f: (f["fecha"], f["id"]))
    with SALIDA.open("w") as out:
        for f in filas:
            out.write(json.dumps(f, ensure_ascii=False) + "\n")

    print(f"{len(filas)} discursos → {SALIDA.relative_to(RAIZ)}  (respaldo sin entrada en el índice: {sin_indice})")
    print("rango:", filas[0]["fecha"], "→", filas[-1]["fecha"])
    print("por fuente:", dict(Counter(f["fuente"] for f in filas)))
    print("por año:", dict(sorted(Counter(f["fecha"][:4] for f in filas).items())))
    print("oradores:", Counter(f["sp"] for f in filas).most_common())


if __name__ == "__main__":
    main()
