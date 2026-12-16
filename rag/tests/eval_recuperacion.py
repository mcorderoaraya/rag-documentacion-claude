"""Evaluación de recuperación: preguntas en español con las páginas que deberían salir.

Uso: rag\\.venv\\Scripts\\python -m rag.tests.eval_recuperacion
Meta del plan: la página esperada entre las 5 primeras en al menos 13 de 15.
"""
import sys

from rag.buscar import Buscador

CASOS = [
    ("¿Cómo proceso muchas solicitudes en lote con descuento?", ["en/build-with-claude/batch-processing.md"]),
    ("¿Cómo activo el caché de prompts y cuánto dura?", ["en/build-with-claude/prompt-caching.md"]),
    ("¿Qué niveles de esfuerzo existen y cuál es el valor por defecto?", ["en/build-with-claude/effort.md"]),
    ("¿Cómo obtengo respuestas en JSON que cumplan un esquema?", ["en/build-with-claude/structured-outputs.md"]),
    ("¿Cuánto cuesta Claude Haiku 5.5 por millón de tokens?", ["en/about-claude/pricing.md"]),
    ("¿Cuál es el identificador del modelo Sonnet 5.5?", ["en/models/sonnet-5-5/overview.md",
                                                          "en/about-claude/models/choosing-a-model.md",
                                                          "en/about-claude/models/model-ids-and-versions.md"]),
    ("¿Cómo funciona la herramienta de búsqueda web del servidor?", ["en/agents-and-tools/tool-use/web-search-tool.md"]),
    ("¿Qué pasa cuando la respuesta termina con stop_reason refusal?", ["en/build-with-claude/handling-stop-reasons.md",
                                                                         "en/build-with-claude/refusals-and-fallback.md"]),
    ("¿Cómo subo un archivo una vez y lo reutilizo en varias solicitudes?", ["en/build-with-claude/files.md",
                                                                             "en/api/files.md"]),
    ("¿Cómo cuento los tokens de un mensaje antes de enviarlo?", ["en/build-with-claude/token-counting.md"]),
    ("¿Cuáles son los límites de tasa de la API?", ["en/api/rate-limits.md"]),
    ("¿Qué modelos están deprecados y cuándo se retiran?", ["en/about-claude/model-deprecations.md"]),
    ("¿Cómo envío un PDF para que Claude lo analice?", ["en/build-with-claude/pdf-support.md"]),
    ("¿Cómo hago que Claude cite las fuentes de un documento?", ["en/build-with-claude/citations.md"]),
    ("¿Qué es la compactación de contexto en conversaciones largas?", ["en/build-with-claude/compaction.md",
                                                                       "en/build-with-claude/compaction-threshold.md"]),
]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    b = Buscador()
    print(b.estado())
    aciertos = 0
    for pregunta, esperadas in CASOS:
        rutas = [r["ruta"] for r in b.buscar(pregunta, k=5)]
        pos = next((i + 1 for i, r in enumerate(rutas) if r in esperadas), None)
        aciertos += pos is not None
        print(f"{'OK ' if pos else 'NO '} pos={pos or '-'}  {pregunta}\n      {rutas[:3]}")
    print(f"\nAciertos top-5: {aciertos}/{len(CASOS)} (meta 13)")
    return 0 if aciertos >= 13 else 1


if __name__ == "__main__":
    sys.exit(main())
