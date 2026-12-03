# Halcones y palomas en el FOMC, 2012–2026

Réplica y extensión de **«Who Moved on the FOMC»** de Jason Furman
([jasonfurman.org](https://jasonfurman.org/projects/fomc-hawk-dove-shift/), julio de 2026), que mide con un modelo de
lenguaje qué tan halcón o paloma suena cada miembro del FOMC. Proyecto de Boris Salazar y Daniel Otero (Universidad del Valle).

Furman se apoya en el [Fedspeak Tracker](https://econvitals.org/tools/fedspeak/) de Econvitals: Claude Sonnet 5 lee cada
intervención tres veces, a ciegas y por separado, y la ubica en una escala de **−3 (paloma) a +3 (halcón)**, o **NA** si no
habla de política monetaria. Su base arranca en septiembre de 2022. Aquí se aplica el mismo prompt, literal, a todos los
discursos del Board desde 2012, para comparar el primer gobierno de Trump, el de Biden y el segundo de Trump.

## Corpus

`datos/corpus/corpus_board.jsonl`: **978 discursos de 19 miembros del Board**, del 6-ene-2012 al 25-nov-2026, todos de
federalreserve.gov.

- 831 vienen de la base del artículo de metáforas económicas (discursos de feb-2012 a jun-2025, scrapeados en 2025).
- 147 se bajaron el 2026-12-03 con `scripts/scrapear_fed.py` (casi todos de jun-2025 a nov-2026), con la misma extracción.
- Faltan cuatro textos de Bowman que la página publica en otro formato.
- No están los presidentes de los bancos regionales ni las entrevistas, que Furman sí incluye.

## Método

- Prompt: `prompts/furman_fedspeak.txt`, tal cual lo publica el tracker (commit `a191bf3`). Al modelo le llega solo el título y
  el texto del discurso, sin orador ni fecha.
- Salida por lectura: puntaje (−3 a +3 en medios puntos, o NA), porcentaje del texto sobre política monetaria, una razón y una
  cita.
- Varias lecturas por discurso; se agregan como Furman: mayoría NA → NA, si no, la mediana.
- Validación: `datos/cruce_furman.csv` cruza 396 de nuestros discursos con los que Furman puntuó (207 con número, 189 NA).

## Piloto (50 discursos que Furman también puntuó, 3 lecturas por modelo)

| Modelo | r con Furman | Error medio | A ±0,5 de Furman | Acuerdo en NA | US$ por lectura |
|---|---|---|---|---|---|
| Claude Sonnet 5 (el de Furman) | 0,97 | 0,16 | 100 % | 100 % | 0,016 |
| Claude Sonnet 5.5 | 0,94 | 0,29 | 88 % | 100 % | 0,016 |
| Claude Haiku 5.5 | 0,56 | 0,70 | 68 % | 94 % | 0,0008 |

GPT-6.2 Sol, Gemini 4 Neon y Grok 4.3 están en curso; `scripts/tabla_modelos.py` arma la tabla completa y el consenso entre
proveedores.

## Cómo correrlo

Python 3.11, venv con `requests`, `beautifulsoup4` y `pymongo` (este último solo para leer el respaldo). La llave de OpenRouter va
en `.env` como `OPENROUTER_API_KEY=` (no se sube).

```bash
.venv/bin/python scripts/scrapear_fed.py --refrescar-indice     # baja lo que falte de federalreserve.gov
.venv/bin/python scripts/armar_corpus.py                        # une respaldo + scraping → corpus_board.jsonl
.venv/bin/python scripts/elegir_piloto.py                       # cruce con Furman y muestra del piloto
.venv/bin/python scripts/puntuar.py --modelo anthropic/claude-sonnet-5 --lecturas 3 --ids datos/piloto_ids.txt
.venv/bin/python scripts/comparar_furman.py --modelo anthropic/claude-sonnet-5 --ids datos/piloto_ids.txt
.venv/bin/python scripts/tabla_modelos.py                       # todos los modelos y el consenso
```

`puntuar.py` guarda cada lectura en `salidas/lecturas/<modelo>/<razonamiento>/<id>__r<n>.json`, con el costo que reporta
OpenRouter. Es idempotente: lo que ya está no se vuelve a pedir ni a pagar.

## Datos de terceros

`datos/furman_fedspeak_2026-12-03/` es una copia del `data.js` público del Fedspeak Tracker (prompt, puntajes por documento y
validación), bajada el 2026-12-03. Los discursos son de la Reserva Federal (dominio público).
