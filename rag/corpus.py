"""Selección y verificación de una corrida descargada por download-claude-docs.sh."""
from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from pathlib import Path

from . import CORRIDAS


class CorpusError(Exception):
    """La corrida no está completa o no coincide con su manifest."""


@dataclass(frozen=True)
class Pagina:
    ruta: str        # en/agents-and-tools/tool-use/overview.md
    url: str
    sha256: str
    bytes: int


def ultima_corrida(base: Path = CORRIDAS) -> Path:
    """Corrida más reciente (el nombre de la carpeta es la fecha UTC) que tenga manifest."""
    corridas = sorted(m.parent for m in base.glob("*/manifest.tsv"))   # vacío si la carpeta no existe
    if not corridas:
        raise CorpusError(f"No hay corridas con manifest.tsv en {base}. Ejecuta `python -m rag actualizar`.")
    return corridas[-1]


def verificar(corrida: Path) -> list[Pagina]:
    """Comprueba estado OK, existencia, tamaño y sha256 de cada página.

    Lanza CorpusError con el detalle si algo falla: no se indexa una corrida incompleta,
    porque las páginas faltantes se tomarían como eliminadas.
    """
    manifest = corrida / "manifest.tsv"
    if not manifest.is_file():
        raise CorpusError(f"Falta {manifest}")
    paginas: list[Pagina] = []
    errores: list[str] = []
    with manifest.open(encoding="utf-8", newline="") as f:
        for fila in csv.DictReader(f, delimiter="\t"):
            ruta = fila["archivo"]
            if fila["estado"] != "OK":
                errores.append(f"{ruta}: estado {fila['estado']}")
                continue
            archivo = corrida / ruta
            if not archivo.is_file():
                errores.append(f"{ruta}: no existe")
                continue
            datos = archivo.read_bytes()
            if len(datos) != int(fila["bytes"]):
                errores.append(f"{ruta}: {len(datos)} bytes, manifest dice {fila['bytes']}")
            elif hashlib.sha256(datos).hexdigest() != fila["sha256"]:
                errores.append(f"{ruta}: sha256 distinto al del manifest")
            else:
                paginas.append(Pagina(ruta, fila["url"], fila["sha256"], len(datos)))
    if errores:
        muestra = "\n  ".join(errores[:20])
        raise CorpusError(f"{len(errores)} problemas en {corrida.name}:\n  {muestra}")
    if not paginas:
        raise CorpusError(f"{corrida.name} no tiene páginas")
    return paginas
