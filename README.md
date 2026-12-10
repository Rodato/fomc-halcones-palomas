# Halcones y palomas en el FOMC, 2006–2026

Réplica y extensión de **«Who Moved on the FOMC»** de Jason Furman
([jasonfurman.org](https://jasonfurman.org/projects/fomc-hawk-dove-shift/), julio de 2026), que mide con un modelo de
lenguaje qué tan halcón o paloma suena cada miembro del FOMC. Proyecto de Boris Salazar y Daniel Otero (Universidad del Valle).

Furman se apoya en el [Fedspeak Tracker](https://econvitals.org/tools/fedspeak/) de Econvitals: Claude Sonnet 5 lee cada
intervención tres veces, a ciegas y por separado, y la ubica en una escala de **−3 (paloma) a +3 (halcón)**, o **NA** si no
habla de política monetaria. Su base arranca en septiembre de 2022. Aquí se aplica el mismo prompt, literal, a todos los
discursos del Board desde 2006, para comparar Bernanke y la crisis de 2008, el primer gobierno de Trump, el de Biden y el segundo de Trump.

## Datos y resultados: en Drive, no en el repo

Este repo trae solo el código y el prompt. El corpus, el cruce con Furman, la copia de su `data.js` y todas las lecturas
de los modelos viven en el Drive del proyecto, en la carpeta «Metáforas Económicas / FOMC halcones y palomas», con la
misma estructura: `datos/` y `salidas/`. Para correr los scripts, copia esas dos carpetas en la raíz del repo (están en
`.gitignore`). Los commits anteriores al 2026-12-09 todavía los incluyen.

## Corpus

`datos/corpus/corpus_board.jsonl`: **1.357 discursos de 25 miembros del Board**, del 18-ene-2006 al 25-nov-2026, todos de
federalreserve.gov.

- 831 vienen de la base del artículo de metáforas económicas (discursos de feb-2012 a jun-2025, scrapeados en 2025).
- 147 se bajaron el 2026-12-03 con `scripts/scrapear_fed.py` (casi todos de jun-2025 a nov-2026), con la misma extracción.
- 379 de 2006–2011 se bajaron el 2026-12-07 con el mismo script (el índice de la Fed arranca en 2006). Se excluye un
  discurso de 2008 de Brian Madigan, que era funcionario de la Fed y no miembro del Board.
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
| Claude Sonnet 5 (el de Furman) | 0,97 | 0,16 | 100 % | 50/50 | 0,016 |
| Gemini 4 Neon | 0,96 | 0,26 | 95 % | 48/50 | 0,027 |
| Claude Sonnet 5.5 | 0,94 | 0,29 | 88 % | 50/50 | 0,016 |
| GPT-6.2 Sol | 0,94 | 0,31 | 88 % | 50/50 | 0,004 |
| Grok 4.3 | 0,91 | 0,45 | 79 % | 49/50 | 0,003 |
| Claude Haiku 5.5 | 0,56 | 0,70 | 68 % | 47/50 | 0,0008 |
| Consenso Sonnet 5 + GPT + Gemini (mediana) | 0,96 | 0,23 | 95 % | 50/50 | 0,047 |

- Los puntajes de Furman salen de Claude Sonnet 5, así que el acuerdo con él favorece a ese modelo: mide la réplica, no la
  validez. Que GPT, Gemini y Grok queden entre 0,91 y 0,96 es lo que dice que el resultado no depende de Claude.
- Sonnet 5.5, GPT-6.2 Sol y Gemini 4 Neon no dejan apagar el razonamiento: corren con `--razonamiento low`. Gemini razona unos
  1.000 tokens por lectura, por eso cuesta más.
- Con los modelos buenos, las tres lecturas de un mismo discurso casi nunca difieren en 1,5 puntos o más (0 de 40).
- Detalle por discurso y modelo: `salidas/piloto_modelos.csv` (lo arma `scripts/tabla_modelos.py`).

## Cómo correrlo

Python 3.11, venv con `requests`, `beautifulsoup4`, `anthropic` y `pymongo` (este último solo para leer el respaldo). Las llaves van
en `.env` como `OPENROUTER_API_KEY=` y `ANTHROPIC_API_KEY=` (no se sube).

```bash
.venv/bin/python scripts/scrapear_fed.py --refrescar-indice     # baja lo que falte de federalreserve.gov
.venv/bin/python scripts/armar_corpus.py                        # une respaldo + scraping → corpus_board.jsonl
.venv/bin/python scripts/elegir_piloto.py                       # cruce con Furman y muestra del piloto
.venv/bin/python scripts/puntuar.py --modelo anthropic/claude-sonnet-5 --lecturas 3 --ids datos/piloto_ids.txt
.venv/bin/python scripts/comparar_furman.py --modelo anthropic/claude-sonnet-5 --ids datos/piloto_ids.txt
.venv/bin/python scripts/tabla_modelos.py                       # todos los modelos y el consenso
.venv/bin/python scripts/puntuar_lotes.py enviar --lecturas 3 --si  # corpus completo con Sonnet 5, lotes de Anthropic (50 %)
.venv/bin/python scripts/puntuar_lotes.py estado                # cómo van los lotes
.venv/bin/python scripts/puntuar_lotes.py bajar                 # guarda los resultados en el mismo caché del piloto
```

`puntuar.py` guarda cada lectura en `salidas/lecturas/<modelo>/<razonamiento>/<id>__r<n>.json`, con el costo que reporta
OpenRouter. Es idempotente: lo que ya está no se vuelve a pedir ni a pagar.

## Datos de terceros

`datos/furman_fedspeak_2026-12-03/` es una copia del `data.js` público del Fedspeak Tracker (prompt, puntajes por documento y
validación), bajada el 2026-12-03. Los discursos son de la Reserva Federal (dominio público).
