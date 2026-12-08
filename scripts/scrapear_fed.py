"""Baja de federalreserve.gov los discursos del Board que no están en el respaldo.

Misma extracción que el notebook «4. Discourses_Scrapping» del paper de metáforas
(div `col-xs-12 col-sm-8 col-md-8`), para que el texto nuevo sea comparable con el viejo.

- Índice: https://www.federalreserve.gov/json/ne-speeches.json (todos los discursos desde 2006).
- Respaldo: datos/backup_atlas_2026-04-10/discursos_economia/discursos.bson.gz (841 docs, 2012 → jun-2025).
- Salida: datos/corpus/fed_scrapeados.jsonl, una línea por discurso. Es idempotente:
  lo que ya está en la salida no se vuelve a bajar.

Correr:  .venv/bin/python scripts/scrapear_fed.py [--refrescar-indice] [--desde 2006-01-01] [--limite N]
"""
import argparse
import gzip
import html
import json
import time
from datetime import datetime
from pathlib import Path

import bson
import requests
from bs4 import BeautifulSoup

RAIZ = Path(__file__).resolve().parent.parent
INDICE = RAIZ / "datos" / "fed_ne-speeches_2026-12-03.json"
INDICE_URL = "https://www.federalreserve.gov/json/ne-speeches.json"
RESPALDO = RAIZ / "datos" / "backup_atlas_2026-04-10" / "discursos_economia" / "discursos.bson.gz"
SALIDA = RAIZ / "datos" / "corpus" / "fed_scrapeados.jsonl"
BASE = "https://www.federalreserve.gov"
UA = {"User-Agent": "Mozilla/5.0 (investigacion academica; discursos FOMC)"}


def ruta(link: str) -> str:
    """Normaliza un enlace a la ruta /newsevents/speech/xxx.htm."""
    return link.replace("https://www.federalreserve.gov", "").replace("http://www.federalreserve.gov", "").strip()


def leer_indice(refrescar: bool):
    if refrescar:
        r = requests.get(INDICE_URL, headers=UA, timeout=30)
        r.raise_for_status()
        INDICE.write_bytes(r.content)
    datos = json.loads(INDICE.read_bytes().decode("utf-8-sig"))
    return [x for x in datos if "l" in x and "d" in x]


def fecha_indice(s: str) -> datetime:
    # El índice mezcla «11/25/2026 7:25:00 AM» y «11/28/2006»: basta la fecha.
    return datetime.strptime(s.split(" ")[0], "%m/%d/%Y")


def extraer_texto(html_txt: str):
    soup = BeautifulSoup(html_txt, "html.parser")
    div = soup.find("div", {"class": "col-xs-12 col-sm-8 col-md-8"})
    if div is None:
        return None
    texto = div.get_text(separator="\n", strip=True)
    return texto if len(texto) > 100 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refrescar-indice", action="store_true")
    ap.add_argument("--desde", default="2006-01-01")  # el índice de la Fed arranca en 2006
    ap.add_argument("--limite", type=int, default=None)
    ap.add_argument("--pausa", type=float, default=2.5, help="segundos entre pedidos (como el notebook)")
    args = ap.parse_args()

    indice = leer_indice(args.refrescar_indice)
    respaldo = {ruta(d["Link"]) for d in bson.decode_all(gzip.open(RESPALDO).read())}
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    ya = set()
    if SALIDA.exists():
        ya = {json.loads(l)["link"] for l in SALIDA.open() if l.strip()}

    desde = datetime.fromisoformat(args.desde)
    pendientes = [x for x in indice
                  if fecha_indice(x["d"]) >= desde and ruta(x["l"]) not in respaldo and ruta(x["l"]) not in ya]
    pendientes.sort(key=lambda x: fecha_indice(x["d"]))
    if args.limite:
        pendientes = pendientes[: args.limite]
    print(f"Índice: {len(indice)} · respaldo: {len(respaldo)} · ya bajados: {len(ya)} · pendientes: {len(pendientes)}")

    ok = fallas = 0
    with SALIDA.open("a") as out:
        for i, x in enumerate(pendientes, 1):
            link = ruta(x["l"])
            try:
                r = requests.get(BASE + link, headers=UA, timeout=30)
                texto = extraer_texto(r.text) if r.status_code == 200 else None
                error = None if texto else (f"HTTP {r.status_code}" if r.status_code != 200 else "sin texto")
            except requests.RequestException as e:
                texto, error = None, str(e)
            fila = {
                "link": link,
                "fecha": fecha_indice(x["d"]).date().isoformat(),
                "orador": html.unescape(x.get("s", "")),
                "titulo": html.unescape(x.get("t", "")),
                "lugar": html.unescape(x.get("lo", "")),
                "text": texto,
                "error": error,
                "bajado": datetime.now().isoformat(timespec="seconds"),
            }
            if texto:
                out.write(json.dumps(fila, ensure_ascii=False) + "\n")
                out.flush()
                ok += 1
            else:
                fallas += 1
            print(f"[{i}/{len(pendientes)}] {fila['fecha']} {fila['orador'][-28:]:28s} "
                  f"{'OK ' + str(len(texto)) if texto else 'FALLA ' + str(error)}")
            time.sleep(args.pausa)
    print(f"\nListo: {ok} bajados, {fallas} fallas (las fallas no se guardan: se reintentan en la próxima corrida).")


if __name__ == "__main__":
    main()
