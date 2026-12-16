"""Arnés RAG local sobre la documentación oficial de Claude descargada en claude-docs/."""
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent          # documentacion_claude/
CORRIDAS = RAIZ / "claude-docs"
DATOS = Path(__file__).resolve().parent / "data"
DB = Path(os.environ.get("RAG_DB") or DATOS / "index.sqlite")   # RAG_DB permite evaluar otro índice
MODELOS = DATOS / "modelos"
EXTRAS = DATOS / "extras"                               # artículos adicionales convertidos a Markdown
LISTA_EXTRAS = RAIZ / "fuentes-adicionales.txt"
