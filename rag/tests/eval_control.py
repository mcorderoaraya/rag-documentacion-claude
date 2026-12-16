"""Set de control: 10 preguntas que NO se usaron para ajustar el glosario ni la búsqueda.

Uso: rag\\.venv\\Scripts\\python -m rag.tests.eval_control
"""
import sys

from rag.buscar import Buscador

CASOS = [
    ("¿Cómo recibo la respuesta en tiempo real a medida que se genera?", ["en/build-with-claude/streaming.md"]),
    ("¿Puedo enviarle imágenes a Claude para que las describa?", ["en/build-with-claude/vision.md"]),
    ("¿Cómo le doy memoria persistente a un agente entre sesiones?", ["en/agents-and-tools/tool-use/memory-tool.md"]),
    ("¿Qué hace la herramienta de ejecución de código?", ["en/agents-and-tools/tool-use/code-execution-tool.md"]),
    ("¿Cómo controla Claude el computador con capturas de pantalla?", ["en/agents-and-tools/tool-use/computer-use-tool.md"]),
    ("¿Qué tamaño tiene la ventana de contexto?", ["en/build-with-claude/context-windows.md"]),
    ("¿Qué errores HTTP devuelve la API y qué significan?", ["en/api/errors.md", "en/api/handle-errors.md"]),
    ("¿Cómo llamo varias herramientas en paralelo?", ["en/agents-and-tools/tool-use/parallel-tool-use.md"]),
    ("¿Qué son las Agent Skills y cómo empiezo?", ["en/agents-and-tools/agent-skills/overview.md",
                                                   "en/agents-and-tools/agent-skills/quickstart.md"]),
    ("¿Cómo reduzco las alucinaciones en las respuestas?", ["en/test-and-evaluate/strengthen-guardrails/reduce-hallucinations.md"]),
]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    b = Buscador()
    aciertos = 0
    for pregunta, esperadas in CASOS:
        rutas = [r["ruta"] for r in b.buscar(pregunta, k=5)]
        pos = next((i + 1 for i, r in enumerate(rutas) if r in esperadas), None)
        aciertos += pos is not None
        print(f"{'OK ' if pos else 'NO '} pos={pos or '-'}  {pregunta}\n      {rutas[:3]}")
    print(f"\nAciertos top-5 (control): {aciertos}/{len(CASOS)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
