"""Exploración de solo lectura de la base `centralbanksSpeeches` (MongoDB Atlas).

No escribe nada: solo lista colecciones, cuenta documentos y resume campos.
La cadena de conexión se lee de `.env` (MONGODB_URI) y nunca se imprime.

Correr: .venv/bin/python scripts/explorar_mongo.py
"""
from collections import Counter
from pathlib import Path

from pymongo import MongoClient
from pymongo.server_api import ServerApi


def leer_uri() -> str:
    for linea in (Path(__file__).resolve().parent.parent / ".env").read_text().splitlines():
        if linea.startswith("MONGODB_URI="):
            return linea.split("=", 1)[1].strip()
    raise SystemExit("Falta MONGODB_URI en .env")


def resumen_campos(col, n=2000):
    """Tipos y cobertura de cada campo en una muestra."""
    tipos, presencia = {}, Counter()
    total = 0
    for doc in col.find({}, limit=n):
        total += 1
        for k, v in doc.items():
            presencia[k] += 1
            tipos.setdefault(k, Counter())[type(v).__name__] += 1
    return total, presencia, tipos


def main():
    client = MongoClient(leer_uri(), server_api=ServerApi("1"), serverSelectionTimeoutMS=20000)
    client.admin.command("ping")
    print("Conexión OK\n")
    print("Bases:", client.list_database_names())
    db = client["centralbanksSpeeches"]
    for nombre in sorted(db.list_collection_names()):
        col = db[nombre]
        n = col.count_documents({})
        print(f"\n=== {nombre}: {n} documentos")
        total, presencia, tipos = resumen_campos(col)
        for k in presencia:
            print(f"  {k:22s} {presencia[k]:5d}/{total}  {dict(tipos[k])}")
        # Años
        if "year" in presencia:
            anios = Counter(d.get("year") for d in col.find({}, {"year": 1}))
            print("  años:", dict(sorted(anios.items(), key=lambda x: str(x[0]))))
        # Campos de texto cortos: valores de ejemplo (sin los textos largos)
        ej = col.find_one({}, {"text": 0, "processed_text": 0, "embedding": 0})
        print("  ejemplo (sin textos):", {k: (str(v)[:120]) for k, v in (ej or {}).items()})
        # Largo del texto y comienzo (para ver si trae orador/fecha)
        if "text" in presencia:
            largos = [len(d.get("text") or "") for d in col.find({}, {"text": 1})]
            largos.sort()
            print(f"  largo de text (caracteres): mín {largos[0]}, mediana {largos[len(largos)//2]}, máx {largos[-1]}")
            for d in col.find({}, {"text": 1, "year": 1}, limit=3):
                print("  comienzo:", repr((d.get("text") or "")[:300]))


if __name__ == "__main__":
    main()
