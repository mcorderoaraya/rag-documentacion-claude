"""Arnés RAG de la documentación de Claude.

Uso (desde la carpeta documentacion_claude):
  rag\\.venv\\Scripts\\python -m rag verificar    # comprueba la última corrida
  rag\\.venv\\Scripts\\python -m rag indexar      # verifica y reindexa solo lo que cambió
  rag\\.venv\\Scripts\\python -m rag descargar    # nueva corrida con download-claude-docs.sh
  rag\\.venv\\Scripts\\python -m rag extras       # baja los artículos de fuentes-adicionales.txt e indexa
  rag\\.venv\\Scripts\\python -m rag actualizar   # descargar + extras + verificar + indexar
  rag\\.venv\\Scripts\\python -m rag servir       # landing con chat en http://127.0.0.1:8770
  rag\\.venv\\Scripts\\python -m rag buscar "texto"   # prueba la búsqueda sin el agente
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import CORRIDAS, EXTRAS, RAIZ
from .corpus import CorpusError, ultima_corrida, verificar
from .extras import ExtraError, actualizar_extras


def _bash() -> str:
    """Git Bash; en Windows `bash` del PATH puede ser el de WSL, que no ve las rutas igual."""
    candidatos = [os.environ.get("RAG_BASH", ""), r"C:\Program Files\Git\bin\bash.exe",
                  r"C:\Program Files (x86)\Git\bin\bash.exe"]
    for c in candidatos:
        if c and Path(c).is_file():
            return c
    encontrado = shutil.which("bash")
    if not encontrado or "system32" in encontrado.lower():
        sys.exit("No encuentro Git Bash. Instala Git para Windows o define RAG_BASH con la ruta a bash.exe.")
    return encontrado


def descargar() -> None:
    r = subprocess.run([_bash(), "download-claude-docs.sh", "claude-docs"], cwd=RAIZ)
    if r.returncode != 0:
        sys.exit("La descarga terminó con errores: no se indexa. Vuelve a ejecutar `descargar`.")


def main() -> None:
    if sys.stdout is not None:                     # con pythonw no hay consola
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="python -m rag", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comando", choices=["verificar", "indexar", "descargar", "extras", "actualizar", "servir", "buscar"])
    ap.add_argument("texto", nargs="?", help="consulta para `buscar`")
    ap.add_argument("--corrida", help="carpeta de corrida (por defecto la más reciente)")
    ap.add_argument("--puerto", type=int, default=8770)
    a = ap.parse_args()

    try:
        if a.comando in ("descargar", "actualizar"):
            descargar()
        if a.comando in ("extras", "actualizar"):
            actualizar_extras()                    # un enlace caído avisa, pero no detiene la actualización
        corrida = Path(a.corrida) if a.corrida else ultima_corrida(CORRIDAS)
        if a.comando in ("verificar", "descargar"):
            print(f"{corrida.name}: {len(verificar(corrida))} páginas íntegras.")
        elif a.comando in ("indexar", "extras", "actualizar"):
            from .indexar import indexar
            print(indexar(corrida, extras=EXTRAS))
        elif a.comando == "buscar":
            from .buscar import Buscador
            for r in Buscador().buscar(a.texto or "", k=8):
                print(f"{r['puntaje']:.4f}  {r['ruta']}  §{r['seccion']}")
        elif a.comando == "servir":
            from .registro import servir
            servir(a.puerto)
    except CorpusError as e:
        sys.exit(f"ERROR de corpus: {e}")
    except ExtraError as e:
        sys.exit(f"ERROR en fuentes adicionales: {e}")


if __name__ == "__main__":
    main()
