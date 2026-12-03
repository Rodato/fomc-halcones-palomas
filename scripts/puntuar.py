"""Puntúa discursos en la escala halcón–paloma de Furman (−3 a +3, NA) vía OpenRouter.

Réplica del Fedspeak Tracker (Econvitals), que usa Jason Furman en «Who Moved on the FOMC»:
el prompt es el suyo, literal (prompts/furman_fedspeak.txt, sacado del data.js público,
commit a191bf3), y cada discurso se lee N veces a ciegas, en pedidos independientes.

- Entrada: datos/corpus/corpus_board.jsonl (scripts/armar_corpus.py).
- Caché: salidas/lecturas/<modelo>/<razonamiento>/<id>__r<n>.json — idempotente y reanudable:
  una lectura que ya está no se vuelve a pagar.
- Cada archivo guarda el JSON parseado, el uso de tokens y el costo que reporta OpenRouter.

Al modelo le llega solo el título y el texto (ni orador ni fecha), en línea con la regla 5
del prompt («Base your judgment solely on the text in front of you»).

Correr (piloto):
  .venv/bin/python scripts/puntuar.py --modelo anthropic/claude-sonnet-5 --lecturas 3 --ids datos/piloto_ids.txt
Opciones: --razonamiento none|low|medium · --workers 4 · --todo (todo el corpus) · --limite N
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CORPUS = RAIZ / "datos" / "corpus" / "corpus_board.jsonl"
PROMPT = (RAIZ / "prompts" / "furman_fedspeak.txt").read_text()
CACHE = RAIZ / "salidas" / "lecturas"
API = "https://openrouter.ai/api/v1/chat/completions"

NIVELES = [f"{x / 2:g}" for x in range(-6, 7)]  # "-3", "-2.5", ..., "3"
ESQUEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "string", "enum": NIVELES + ["NA"],
                  "description": "Hawk–dove score in half-point steps, or NA if not scoreable."},
        "mp_share": {"type": "integer", "description": "0–100: share of the document about the monetary-policy stance and outlook."},
        "rationale": {"type": "string", "description": "One sentence explaining the score."},
        "quote": {"type": "string", "description": "One short supporting quotation from the document."},
        "low_confidence": {"type": "boolean"},
    },
    "required": ["score", "mp_share", "rationale", "quote", "low_confidence"],
    "additionalProperties": False,
}
FORMATO = ("\n\nReturn only a JSON object with the fields score (one of "
           + ", ".join(NIVELES) + ", or NA), mp_share, rationale, quote and low_confidence.")


def leer_env():
    env = RAIZ / ".env"
    for linea in env.read_text().splitlines():
        if "=" in linea and not linea.startswith("#"):
            k, v = linea.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("Falta OPENROUTER_API_KEY en investigacion/FOMC/.env")
    return key


def pedir(doc, modelo, razonamiento, key):
    payload = {
        "model": modelo,
        "messages": [
            {"role": "system", "content": PROMPT + FORMATO},
            {"role": "user", "content": f"Title: {doc['titulo']}\n\n{doc['text']}"},
        ],
        "max_tokens": 1500 if razonamiento == "none" else 8000,
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "hawk_dove", "strict": True, "schema": ESQUEMA}},
        "reasoning": {"enabled": False} if razonamiento == "none" else {"effort": razonamiento},
        "usage": {"include": True},
    }
    req = urllib.request.Request(API, data=json.dumps(payload).encode(), method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/Rodato/complejidad", "X-Title": "FOMC halcones y palomas",
    })
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read().decode())


def leer(doc, n, modelo, razonamiento, key, intentos=5):
    destino = CACHE / modelo.replace("/", "_") / razonamiento / f"{doc['id']}__r{n}.json"
    if destino.exists():
        return "cache", destino
    ultimo = ""
    for i in range(intentos):
        try:
            body = pedir(doc, modelo, razonamiento, key)
            contenido = body["choices"][0]["message"]["content"]
            parsed = json.loads(contenido)
            if parsed.get("score") not in NIVELES + ["NA"]:
                raise ValueError(f"score inválido: {parsed.get('score')!r}")
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(json.dumps({
                "id": doc["id"], "lectura": n, "modelo": modelo, "modelo_servido": body.get("model"),
                "proveedor": body.get("provider"), "razonamiento": razonamiento,
                "resultado": parsed, "usage": body.get("usage"),
                "fecha_lectura": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }, ensure_ascii=False, indent=1))
            return "ok", destino
        except urllib.error.HTTPError as e:
            ultimo = f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}"
            if e.code in (408, 429, 500, 502, 503, 504, 529):
                time.sleep(2 ** i)
                continue
            break
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, json.JSONDecodeError) as e:
            ultimo = f"{type(e).__name__}: {e}"
            time.sleep(2 ** i)
    return "error", ultimo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modelo", required=True)
    ap.add_argument("--lecturas", type=int, default=3)
    ap.add_argument("--razonamiento", default="none", choices=["none", "low", "medium", "high"])
    ap.add_argument("--ids", type=Path, help="archivo con un id por línea")
    ap.add_argument("--todo", action="store_true")
    ap.add_argument("--limite", type=int)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    if not (args.ids or args.todo):
        raise SystemExit("Indica --ids <archivo> o --todo")

    key = leer_env()
    corpus = {d["id"]: d for d in map(json.loads, CORPUS.open())}
    ids = list(corpus) if args.todo else [l.strip() for l in args.ids.open() if l.strip()]
    faltan = [i for i in ids if i not in corpus]
    if faltan:
        raise SystemExit(f"{len(faltan)} ids no están en el corpus, p. ej. {faltan[:3]}")
    if args.limite:
        ids = ids[: args.limite]
    tareas = [(corpus[i], n) for i in ids for n in range(1, args.lecturas + 1)]
    print(f"{args.modelo} · razonamiento {args.razonamiento} · {len(ids)} discursos × {args.lecturas} = {len(tareas)} lecturas")

    cuenta = {"ok": 0, "cache": 0, "error": 0}
    costo = 0.0
    with ThreadPoolExecutor(args.workers) as pool:
        futuros = {pool.submit(leer, d, n, args.modelo, args.razonamiento, key): (d["id"], n) for d, n in tareas}
        for f in as_completed(futuros):
            estado, info = f.result()
            cuenta[estado] += 1
            if estado == "ok":
                costo += (json.loads(info.read_text()).get("usage") or {}).get("cost") or 0
            elif estado == "error":
                print("  ERROR", futuros[f], info)
            hechos = sum(cuenta.values())
            if hechos % 25 == 0 or hechos == len(tareas):
                print(f"  {hechos}/{len(tareas)}  nuevas {cuenta['ok']} · caché {cuenta['cache']} · errores {cuenta['error']} · US${costo:.3f}")
    print(f"Listo. Costo de esta corrida según OpenRouter: US${costo:.4f}")


if __name__ == "__main__":
    main()
