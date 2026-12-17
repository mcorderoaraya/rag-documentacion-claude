# RAG local sobre la documentación oficial de Claude

Chat en tu PC que responde preguntas sobre la documentación de `platform.claude.com/docs/en`, usando solo la copia descargada y verificada en `claude-docs/` y los [artículos adicionales](#artículos-adicionales) que tú agregues. Un agente Claude Sonnet 5.5 (esfuerzo medio) busca, lee y responde en Markdown, con enlace a la fuente de cada dato.

Usa el login de tu suscripción de Claude Code: no necesita API key. Cada pregunta consume cupo de tu suscripción. Es para uso personal; si otras personas lo van a usar, hay que pasar a una API key.

## Uso diario

Desde la carpeta del repositorio:

```powershell
rag\.venv\Scripts\python -m rag servir
```

Abre http://127.0.0.1:8770. Solo escucha en tu equipo.

### Dejarlo siempre encendido

```powershell
powershell -ExecutionPolicy Bypass -File rag\inicio-automatico.ps1
```

Crea la tarea de Windows `AlmaDesign_RAG`, que inicia el servidor al entrar a tu sesión y, si el proceso termina, lo levanta de nuevo en un máximo de 2 minutos. No detecta un proceso que sigue vivo pero no responde: en ese caso, reinícialo.

| Para | Comando |
|---|---|
| Reiniciarlo | `Stop-ScheduledTask AlmaDesign_RAG; Start-ScheduledTask AlmaDesign_RAG` |
| Apagarlo | `Disable-ScheduledTask AlmaDesign_RAG; Stop-ScheduledTask AlmaDesign_RAG` |
| Volver a encenderlo | `Enable-ScheduledTask AlmaDesign_RAG; Start-ScheduledTask AlmaDesign_RAG` |

Después de cambiar el código hay que reiniciarlo; después de actualizar la documentación, no.

### Registro

`data/logs/servidor.log` guarda arranques, cierres, peticiones y errores (hasta 6 archivos de 1 MB), sin el texto de preguntas ni respuestas. Si el proceso murió sin aviso, el arranque siguiente anota la hora de su última señal, con un margen de 30 segundos.

## Actualizar la documentación

```powershell
rag\.venv\Scripts\python -m rag actualizar
```

Hace en cadena:
1. **descargar**: ejecuta `download-claude-docs.sh` con Git Bash y crea una corrida nueva. Si alguna página falla, se detiene y no indexa.
2. **extras**: baja de nuevo los artículos de `fuentes-adicionales.txt`. Si un enlace falla, avisa y sigue.
3. **verificar**: comprueba estado `OK`, tamaño y sha256 de cada página contra `manifest.tsv`.
4. **indexar**: reindexa solo las páginas nuevas, modificadas o eliminadas, y calcula vectores solo para los fragmentos nuevos.

También se pueden correr por separado: `descargar`, `extras`, `verificar`, `indexar`. Con el servidor abierto no hace falta reiniciarlo: recarga el índice en la siguiente pregunta.

## Artículos adicionales

`fuentes-adicionales.txt`, en la raíz del proyecto, lista artículos que no son parte de la documentación (por ejemplo, las guías de `claude.com/resources`). Escribe un enlace `https` por línea y ejecuta:

```powershell
rag\.venv\Scripts\python -m rag extras
```

Baja cada artículo, lo convierte a Markdown en `data/extras/`, lo verifica y lo indexa. `actualizar` también los refresca. Si un enlace falla, avisa y conserva la copia anterior; si lo quitas de la lista, sale del índice. Solo sirve para páginas que traen el texto en su HTML, no para PDF ni sitios con inicio de sesión. El chat aclara cuándo una respuesta viene de un artículo y no de la documentación.

Cada búsqueda suma como máximo 2 fragmentos de artículos a los 5 de la documentación, que conserva su orden.

## Si algo falla

| Qué ves | Qué hacer |
|---|---|
| La página no abre | El servidor está apagado. Ejecuta `python -m rag servir` o, si creaste la tarea, reiníciala con el comando de arriba. Revisa `data/logs/servidor.log`: guarda los errores o, si el proceso murió sin aviso, la hora de su última señal |
| `No arrancó: el puerto 8770 está ocupado` | Ya hay un servidor encendido: abre http://127.0.0.1:8770 |
| `Failed to authenticate` | Cambió o venció tu login de Claude Code. Ejecuta `claude auth login` |
| `No está en la documentación descargada` | No es una falla: el chat solo responde con lo indexado. Reformula la pregunta o agrega un artículo que trate el tema |
| `No hay corridas con manifest.tsv` | Falta descargar la documentación. Ejecuta `python -m rag actualizar` |

## Actualizar el programa

```powershell
git pull
rag\.venv\Scripts\python -m pip install -r rag\requirements.txt
rag\.venv\Scripts\python -m rag extras
```

Después reinicia el servidor. `extras` también reindexa: si la versión nueva cambió la forma de leer las páginas, rehace el índice solo y conserva los vectores que siguen sirviendo.

## Cómo funciona

| Archivo | Qué hace |
|---|---|
| `corpus.py` | Elige la última corrida y la verifica contra `manifest.tsv` |
| `extras.py` | Baja los enlaces de `fuentes-adicionales.txt` y los convierte a Markdown |
| `indexar.py` | Trocea por encabezados (máx. ~400 tokens) y guarda en `data/index.sqlite`: texto en SQLite FTS5 y vectores `multilingual-e5-small` |
| `buscar.py` | Búsqueda híbrida: BM25 + similitud de vectores, fusionadas por RRF. La referencia `en/api/` pesa la mitad salvo que la pregunta trate de la API. Limita los fragmentos de artículos |
| `agente.py` | Claude Agent SDK, `claude-sonnet-5-5`, esfuerzo `medium`. Solo dos herramientas: `buscar` y `leer_pagina`. Sin acceso a disco, comandos ni web; no hereda tus `CLAUDE.md`, hooks ni MCP |
| `registro.py` | Levanta el servidor y guarda el registro en `data/logs/` |
| `servidor.py` | FastAPI en 127.0.0.1, respuestas en streaming. Rechaza otros hosts y otros orígenes |
| `web/` | Landing y chat (Norma Gráfica v005). Markdown saneado con DOMPurify; dibuja los bloques ```mermaid (Mermaid 12.4.1 local, modo `strict`), con botón para ver el código y descargar el SVG; exporta la conversación a `.md` con el código Mermaid, que Obsidian y GitHub también dibujan |

Fragmentos idénticos (frecuentes en la referencia API y en sus versiones para Bedrock) comparten un solo vector.

## Requisitos de hardware

Medidos el 16 y 17 de diciembre de 2026 en un Ryzen 7 8745HX (8 núcleos) con el índice completo:

| Recurso | Uso medido | Mínimo recomendado |
|---|---|---|
| RAM del servidor | ~0,6 GB (624 MB tras responder una pregunta) con el modelo cuantizado q8 (antes 0,9 GB con fp32) | 8 GB en el equipo (4 GB funciona con poco más abierto) |
| Disco | ~1,5 GB: entorno 0,56 GB, modelos 0,58 GB, índice 0,27 GB, cada corrida 74 MB | 2 GB libres, más 74 MB por corrida que conserves |
| CPU | Búsqueda 67 ms de mediana (p90 94 ms). Primera indexación ~35 min | x86-64 de 4 núcleos o más; en equipos más lentos solo tarda más la indexación |
| GPU | No usa | — |
| Red | El agente necesita internet (el modelo corre en Anthropic); la búsqueda es local | Conexión estable |
| Software | Windows con Python 3.12, Git para Windows (Git Bash) y Claude Code con sesión iniciada | — |

## Modelo de vectores cuantizado

Desde el 2026-12-16 el índice usa la variante int8 de `multilingual-e5-small` (`onnx/model_qint8_avx512_vnni.onnx`, 118 MB en vez de 470 MB). Comparación medida con el índice completo:

| | fp32 (antes) | q8 (ahora) |
|---|---|---|
| RAM del servidor | 915 MB | 582 MB (591 MB en uso real) |
| Cálculo de vectores | 22 por segundo | 34 por segundo |
| Búsqueda, mediana | 46 ms | 46 ms |
| Evaluación / control (top-5) | 14/15 · 9/10 | 14/15 · 9/10 |

Los vectores de ambas variantes son casi iguales (coseno mediano 0,995). El índice guarda qué variante usó y la búsqueda carga la misma. Para volver a fp32: `$env:RAG_VECTORES="fp32"` y luego `python -m rag indexar`, que recalcula todos los vectores (~40 min).

El archivo q8 está optimizado para procesadores con AVX-512 VNNI (Ryzen 7000 en adelante, Intel Xeon recientes). En otros procesadores x86-64 también debería correr, más lento; no está probado.

## Latencia y consumo por pregunta

Medido con tres preguntas de prueba (Sonnet 5.5, esfuerzo medio), una corrida de cada una:

| Pregunta | Tiempo total | Turnos | Tokens antes | Tokens ahora | Equivalente API antes → ahora |
|---|---|---|---|---|---|
| ID del modelo Sonnet 5.5 | 5,1 s | 2 | 7.816 | 7.560 | US$ 0,022 → 0,017 |
| Caché de prompts | 13,8 s | 6 | 47.706 | 31.023 | US$ 0,090 → 0,082 |
| Enviar un PDF | 17,2 s | 6 | 63.163 | 39.146 | US$ 0,148 → 0,068 |

"Antes" es la versión con partes de 15.000 caracteres y búsquedas de 8 fragmentos de hasta 1.400. Ahora:
- `leer_pagina` lee partes de 6.000 caracteres, entrega la lista de encabezados de la página y acepta `seccion` para empezar en el encabezado útil.
- `buscar` devuelve 5 fragmentos recortados a 900 caracteres; el agente lee la sección si el fragmento termina en […].

Las búsquedas pesaban más que las páginas: cada una devolvía ~10.000 caracteres y una pregunta hace hasta tres. Casi todos los tokens siguen siendo de caché (cada turno relee la conversación); la salida ronda 500 a 2.000. Las cifras varían entre corridas porque el agente decide cuántas búsquedas hacer. La interfaz muestra los tokens y el equivalente en API bajo cada respuesta, y los incluye al exportar. Con login de suscripción no se cobra por token: se descuenta del cupo.

## Límites

- "Verificada" significa íntegra (coincide con lo descargado), no vigente: hay páginas de modelos y funciones deprecadas. El agente debe señalarlo cuando la página lo dice.
- La documentación está en inglés; el agente busca en inglés y responde en español.
- La primera indexación calcula unos 53.500 vectores en CPU (unos 30 a 40 minutos). Las siguientes, solo lo que cambió.

## Pruebas

```powershell
rag\.venv\Scripts\python -m pytest rag/tests -q
rag\.venv\Scripts\python -m rag.tests.eval_recuperacion
```

La documentación no viene en el repositorio. Las pruebas que usan las dos corridas de referencia del autor se omiten si no están en `claude-docs/`.

`eval_recuperacion` mide si 15 preguntas en español encuentran la página correcta entre los 5 primeros resultados (meta: 13; resultado 2026-12-16: 14/15). Esas preguntas se usaron para ajustar el glosario español-inglés de `buscar.py`, así que el dato honesto es el del set de control, que no se usó para ajustar:

```powershell
rag\.venv\Scripts\python -m rag.tests.eval_control
```

Resultado 2026-12-16: 9/10. Antes del glosario, el set de evaluación daba 11/15.

## Instalación desde cero

```powershell
python -m venv rag\.venv
rag\.venv\Scripts\python -m pip install -r rag\requirements.txt
rag\.venv\Scripts\python -m rag actualizar
```

El modelo de vectores se descarga a `rag/data/modelos` la primera vez. Probado el 2026-12-16 desde una copia nueva del repositorio: 38,6 minutos para 1.204 páginas, en el equipo de la tabla de hardware y con otra indexación en paralelo parte del tiempo. Ese equipo ya tenía Python, Git y Claude Code con sesión iniciada.

Para usarlo, sigue en [Uso diario](#uso-diario).
