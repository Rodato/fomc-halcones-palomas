"""Puntúa todo el corpus con Claude Sonnet 5 por la API de lotes de Anthropic (50 % del precio).

Mismo prompt, mismo esquema y mismos parámetros que `puntuar.py` con Sonnet 5 en el piloto
(razonamiento apagado, 1.500 tokens de salida, solo título y texto), pero directo con Anthropic
y no por OpenRouter. Las lecturas van al mismo caché que el piloto:
salidas/lecturas/anthropic_claude-sonnet-5/none/<id>__r<n>.json, así que las 151 del piloto no
se vuelven a pedir y `comparar_furman.py` / `tabla_modelos.py` las leen igual.

Pasos (idempotente; se puede apagar el computador entre `enviar` y `bajar`):
  .venv/bin/python scripts/puntuar_lotes.py probar              # 1 lectura en vivo, para validar llave y formato
  .venv/bin/python scripts/puntuar_lotes.py enviar --lecturas 3 # manda lo que falte del corpus
  .venv/bin/python scripts/puntuar_lotes.py estado              # cómo van los lotes
  .venv/bin/python scripts/puntuar_lotes.py bajar               # guarda los resultados de los lotes terminados

La llave va en .env como ANTHROPIC_API_KEY=. Cada lote enviado queda registrado en
salidas/lotes/<batch_id>.json; `bajar` marca ahí cuándo se descargó.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import anthropic
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request

sys.path.insert(0, str(Path(__file__).resolve().parent))
from puntuar import CORPUS, ESQUEMA, FORMATO, NIVELES, PROMPT, RAIZ  # noqa: E402

MODELO_API = "claude-sonnet-5"
MODELO = "anthropic/claude-sonnet-5"  # nombre del caché, igual que en el piloto por OpenRouter
CACHE = RAIZ / "salidas" / "lecturas" / MODELO.replace("/", "_") / "none"
LOTES = RAIZ / "salidas" / "lotes"
# Precio de Sonnet 5 en lote (50 %), US$ por millón de tokens.
PRECIO = {"input": 1.0, "output": 5.0, "cache_write": 1.25, "cache_read": 0.10}
MAX_BYTES = 180 * 1024 * 1024  # el tope de un lote es 256 MB


def cliente():
    for linea in (RAIZ / ".env").read_text().splitlines():
        if "=" in linea and not linea.lstrip().startswith("#"):
            k, v = linea.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("Falta ANTHROPIC_API_KEY en investigacion/FOMC/.env")
    return anthropic.Anthropic()


def params(doc):
    return MessageCreateParamsNonStreaming(
        model=MODELO_API,
        max_tokens=1500,
        thinking={"type": "disabled"},  # como el piloto («reasoning: enabled false»)
        system=[{"type": "text", "text": PROMPT + FORMATO, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": f"Title: {doc['titulo']}\n\n{doc['text']}"}],
        output_config={"format": {"type": "json_schema", "schema": ESQUEMA}},
    )


def costo(u):
    return (u.get("input_tokens", 0) * PRECIO["input"] + u.get("output_tokens", 0) * PRECIO["output"]
            + (u.get("cache_creation_input_tokens") or 0) * PRECIO["cache_write"]
            + (u.get("cache_read_input_tokens") or 0) * PRECIO["cache_read"]) / 1e6


def guardar(custom_id, msg, via):
    """Valida y escribe una lectura en el caché. Devuelve None si quedó, o el motivo si no."""
    if msg.stop_reason != "end_turn":
        return f"stop_reason {msg.stop_reason}"
    texto = next((b.text for b in msg.content if b.type == "text"), "")
    try:
        parsed = json.loads(texto)
    except json.JSONDecodeError as e:
        return f"JSON inválido: {e}"
    if parsed.get("score") not in NIVELES + ["NA"]:
        return f"score inválido: {parsed.get('score')!r}"
    doc_id, n = custom_id.rsplit("__r", 1)
    u = msg.usage.model_dump(exclude_none=True)
    u["cost"] = round(costo(u), 6)
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / f"{custom_id}.json").write_text(json.dumps({
        "id": doc_id, "lectura": int(n), "modelo": MODELO, "modelo_servido": msg.model,
        "proveedor": via, "razonamiento": "none", "resultado": parsed, "usage": u,
        "fecha_lectura": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }, ensure_ascii=False, indent=1))
    return None


def corpus():
    return {d["id"]: d for d in map(json.loads, CORPUS.open())}


def pendientes_en_lotes():
    """custom_ids enviados en lotes que todavía no se han bajado (para no mandarlos dos veces)."""
    ids = set()
    for f in LOTES.glob("*.json"):
        reg = json.loads(f.read_text())
        if not reg.get("bajado"):
            ids.update(reg["custom_ids"])
    return ids


def cmd_probar(args):
    c = cliente()
    doc = corpus()[args.id]
    msg = c.messages.create(**params(doc))
    print("modelo:", msg.model, "· stop:", msg.stop_reason, "· usage:", msg.usage.model_dump(exclude_none=True))
    print(next((b.text for b in msg.content if b.type == "text"), ""))


def cmd_enviar(args):
    c = cliente()
    docs = corpus()
    ya_enviados = pendientes_en_lotes()
    tareas = [f"{i}__r{n}" for i in docs for n in range(1, args.lecturas + 1)]
    faltan = [t for t in tareas if not (CACHE / f"{t}.json").exists() and t not in ya_enviados]
    if args.limite:
        faltan = faltan[: args.limite]
    print(f"{len(tareas)} lecturas en total · en caché {sum((CACHE / f'{t}.json').exists() for t in tareas)}"
          f" · en lotes sin bajar {len(ya_enviados & set(tareas))} · por enviar {len(faltan)}")
    if not faltan:
        return
    if not args.si:
        raise SystemExit("Revisa la cuenta y vuelve a correr con --si para enviar.")

    grupos, actual, peso = [], [], 0
    for t in faltan:
        doc = docs[t.rsplit("__r", 1)[0]]
        b = len(doc["text"].encode()) + len(PROMPT) + 2000
        if actual and peso + b > MAX_BYTES:
            grupos.append(actual)
            actual, peso = [], 0
        actual.append(t)
        peso += b
    grupos.append(actual)

    LOTES.mkdir(parents=True, exist_ok=True)
    for g in grupos:
        lote = c.messages.batches.create(requests=[
            Request(custom_id=t, params=params(docs[t.rsplit("__r", 1)[0]])) for t in g])
        (LOTES / f"{lote.id}.json").write_text(json.dumps({
            "id": lote.id, "modelo": MODELO_API, "creado": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "n": len(g), "custom_ids": g, "bajado": None,
        }, indent=1))
        print(f"Lote {lote.id}: {len(g)} pedidos · {lote.processing_status}")


def cmd_estado(args):
    c = cliente()
    for f in sorted(LOTES.glob("*.json")):
        reg = json.loads(f.read_text())
        b = c.messages.batches.retrieve(reg["id"])
        rc = b.request_counts
        print(f"{reg['id']} · {reg['n']} pedidos · {b.processing_status} · en proceso {rc.processing}"
              f" · ok {rc.succeeded} · error {rc.errored} · vencidos {rc.expired}"
              f" · {'bajado ' + reg['bajado'] if reg.get('bajado') else 'sin bajar'}")


def cmd_bajar(args):
    c = cliente()
    for f in sorted(LOTES.glob("*.json")):
        reg = json.loads(f.read_text())
        if reg.get("bajado"):
            continue
        b = c.messages.batches.retrieve(reg["id"])
        if b.processing_status != "ended":
            print(f"{reg['id']}: todavía {b.processing_status} ({b.request_counts.processing} en proceso)")
            continue
        ok, fallas, total = 0, [], 0.0
        for r in c.messages.batches.results(reg["id"]):
            if r.result.type == "succeeded":
                motivo = guardar(r.custom_id, r.result.message, "Anthropic, lote " + reg["id"])
                if motivo:
                    fallas.append((r.custom_id, motivo))
                else:
                    ok += 1
                    total += costo(r.result.message.usage.model_dump(exclude_none=True))
            elif r.result.type == "errored":
                fallas.append((r.custom_id, f"error {r.result.error.error.type}: {r.result.error.error.message}"))
            else:
                fallas.append((r.custom_id, r.result.type))
        reg["bajado"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        reg.update(ok=ok, fallas=fallas, costo_usd=round(total, 4))
        f.write_text(json.dumps(reg, indent=1, ensure_ascii=False))
        print(f"{reg['id']}: {ok} lecturas guardadas · {len(fallas)} fallas · US${total:.2f}")
        for cid, m in fallas[:20]:
            print("  ", cid, m)
        if fallas:
            print("   (las fallas no quedan en caché: `enviar` las vuelve a mandar)")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("probar")
    p.add_argument("--id", default="powell20240625a")
    p = sub.add_parser("enviar")
    p.add_argument("--lecturas", type=int, default=3)
    p.add_argument("--limite", type=int)
    p.add_argument("--si", action="store_true", help="enviar de verdad (sin esto solo cuenta)")
    sub.add_parser("estado")
    sub.add_parser("bajar")
    args = ap.parse_args()
    {"probar": cmd_probar, "enviar": cmd_enviar, "estado": cmd_estado, "bajar": cmd_bajar}[args.cmd](args)


if __name__ == "__main__":
    main()
