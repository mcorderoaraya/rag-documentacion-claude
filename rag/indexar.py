"""Troceado e indexación incremental en SQLite (FTS5 para texto, BLOB float32 para vectores)."""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import DB, DATOS, MODELOS
from .corpus import Pagina, verificar
from .extras import paginas_extras

MAX_CARACTERES = 1600          # ~400 tokens en inglés
MIN_CARACTERES = 40           # trozos más cortos se descartan (solo encabezados, separadores)
MODELO = "intfloat/multilingual-e5-small"
DIM = 384
# Variantes del mismo modelo. q8: pesos int8 (118 MB en vez de 470 MB), menos RAM.
# El índice guarda en meta qué variante calculó sus vectores; la búsqueda usa la misma.
VARIANTES = {
    "fp32": ("intfloat/multilingual-e5-small", "onnx/model.onnx"),
    "q8": ("almadesign/multilingual-e5-small-q8", "onnx/model_qint8_avx512_vnni.onnx"),
}
VARIANTE = os.environ.get("RAG_VECTORES", "q8")
VARIANTE_HEREDADA = "fp32"     # índices creados antes de existir la marca en meta
# Súbela al cambiar cómo se leen o trocean las páginas: el índice se rehace aunque no cambie su sha256.
# Los vectores de trozos idénticos se conservan.
FORMATO = "2"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS paginas (ruta TEXT PRIMARY KEY, url TEXT, titulo TEXT, sha256 TEXT);
CREATE TABLE IF NOT EXISTS trozos (
  id INTEGER PRIMARY KEY, ruta TEXT NOT NULL, orden INTEGER, titulo TEXT, seccion TEXT,
  texto TEXT, hash TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS trozos_ruta ON trozos(ruta);
CREATE INDEX IF NOT EXISTS trozos_hash ON trozos(hash);
CREATE VIRTUAL TABLE IF NOT EXISTS trozos_fts USING fts5(
  titulo, seccion, texto, content='trozos', content_rowid='id',
  tokenize='porter unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS vectores (hash TEXT PRIMARY KEY, vec BLOB NOT NULL);
"""


# ---------------------------------------------------------------- troceado

@dataclass
class Trozo:
    orden: int
    seccion: str
    texto: str

    @property
    def hash(self) -> str:
        return hashlib.sha1(f"{self.seccion}\n{self.texto}".encode()).hexdigest()


RE_ENCABEZADO = re.compile(r"^(#{1,4})\s+(.+?)\s*#*\s*$")


def frontmatter(texto: str) -> tuple[dict, str]:
    """Separa el bloque --- clave: valor --- del cuerpo. Ignora claves anidadas (p. ej. la url de `topic`)."""
    meta: dict[str, str] = {}
    if texto.startswith("---\n"):
        fin = texto.find("\n---", 4)
        if fin != -1:
            for linea in texto[4:fin].splitlines():
                if ":" in linea and not linea[0].isspace():
                    k, v = linea.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"')
            texto = texto[fin + 4:].lstrip("\n")
    return meta, texto


def _partir_largo(texto: str) -> list[str]:
    """Parte un bloque largo por párrafos y, si hace falta, por líneas y caracteres."""
    if len(texto) <= MAX_CARACTERES:
        return [texto]
    piezas: list[str] = []
    actual = ""
    for parrafo in re.split(r"\n\s*\n", texto):
        unidades = [parrafo] if len(parrafo) <= MAX_CARACTERES else parrafo.splitlines()
        for u in unidades:
            while len(u) > MAX_CARACTERES:          # línea gigante (tablas, JSON minificado)
                piezas.append(u[:MAX_CARACTERES]); u = u[MAX_CARACTERES:]
            if actual and len(actual) + len(u) + 2 > MAX_CARACTERES:
                piezas.append(actual); actual = ""
            actual = f"{actual}\n\n{u}" if actual else u
    if actual:
        piezas.append(actual)
    return piezas


def trocear(texto: str, titulo: str) -> list[Trozo]:
    """Divide por encabezados (#..####) fuera de bloques de código; conserva la ruta de títulos."""
    texto = texto.replace("\x00", "")
    ruta_titulos: list[str] = []
    secciones: list[tuple[str, list[str]]] = [(titulo, [])]
    en_codigo = False
    for linea in texto.splitlines():
        if linea.lstrip().startswith(("```", "~~~")):
            en_codigo = not en_codigo
        m = None if en_codigo else RE_ENCABEZADO.match(linea)
        if m:
            nivel = len(m.group(1))
            ruta_titulos = ruta_titulos[: nivel - 1] + [m.group(2)]
            seccion = " > ".join([titulo] + [t for t in ruta_titulos if t != titulo])
            secciones.append((seccion, []))
        else:
            secciones[-1][1].append(linea)
    trozos: list[Trozo] = []
    for seccion, lineas in secciones:
        cuerpo = "\n".join(lineas).strip()
        for pieza in _partir_largo(cuerpo):
            if len(pieza.strip()) >= MIN_CARACTERES:
                trozos.append(Trozo(len(trozos), seccion, pieza.strip()))
    return trozos


# ---------------------------------------------------------------- embeddings

def modelo_embeddings(variante: str = VARIANTE):
    """Carga multilingual-e5-small (fp32 o q8) en fastembed; se descarga la primera vez a rag/data/modelos."""
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    if variante not in VARIANTES:
        raise ValueError(f"Variante de vectores desconocida: {variante!r} (usa {', '.join(VARIANTES)})")
    nombre, archivo = VARIANTES[variante]
    if not any(m["model"] == nombre for m in TextEmbedding.list_supported_models()):
        TextEmbedding.add_custom_model(
            model=nombre, pooling=PoolingType.MEAN, normalization=True,
            sources=ModelSource(hf=MODELO), dim=DIM, model_file=archivo)
    return TextEmbedding(nombre, cache_dir=str(MODELOS))


def variante_del_indice(con: sqlite3.Connection) -> str:
    fila = con.execute("SELECT v FROM meta WHERE k='modelo_vectores'").fetchone()
    return fila[0] if fila else VARIANTE_HEREDADA


def texto_pasaje(seccion: str, texto: str) -> str:
    return f"passage: {seccion}\n{texto}"


def texto_consulta(consulta: str) -> str:
    return f"query: {consulta}"


# ---------------------------------------------------------------- base de datos

def conectar(db: Path = DB) -> sqlite3.Connection:
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(ESQUEMA)
    return con


def _borrar_pagina(con: sqlite3.Connection, ruta: str) -> None:
    filas = con.execute("SELECT id, titulo, seccion, texto FROM trozos WHERE ruta=?", (ruta,)).fetchall()
    con.executemany(
        "INSERT INTO trozos_fts(trozos_fts, rowid, titulo, seccion, texto) VALUES('delete', ?, ?, ?, ?)", filas)
    con.execute("DELETE FROM trozos WHERE ruta=?", (ruta,))
    con.execute("DELETE FROM paginas WHERE ruta=?", (ruta,))


def _insertar_pagina(con: sqlite3.Connection, carpeta: Path, p: Pagina) -> int:
    crudo = (carpeta / p.ruta).read_text(encoding="utf-8", errors="replace")
    meta, cuerpo = frontmatter(crudo)
    titulo = meta.get("title") or Path(p.ruta).stem
    url = meta.get("url") or p.url.removesuffix(".md")      # página HTML oficial, no el .md crudo
    con.execute("INSERT INTO paginas VALUES (?,?,?,?)", (p.ruta, url, titulo, p.sha256))
    trozos = trocear(cuerpo, titulo)
    for t in trozos:
        cur = con.execute(
            "INSERT INTO trozos(ruta, orden, titulo, seccion, texto, hash) VALUES (?,?,?,?,?,?)",
            (p.ruta, t.orden, titulo, t.seccion, t.texto, t.hash))
        con.execute("INSERT INTO trozos_fts(rowid, titulo, seccion, texto) VALUES (?,?,?,?)",
                    (cur.lastrowid, titulo, t.seccion, t.texto))
    return len(trozos)


def indexar(corrida: Path, db: Path = DB, vectores: bool = True, log=print, variante: str = VARIANTE,
            extras: Path | None = None) -> dict:
    """Verifica la corrida (y los artículos de `extras`) e indexa solo lo que cambió (por sha256)."""
    paginas = {p.ruta: p for p in verificar(corrida)}
    adicionales = {p.ruta: p for p in paginas_extras(extras)} if extras else {}
    paginas |= adicionales
    con = conectar(db)
    previas = dict(con.execute("SELECT ruta, sha256 FROM paginas"))
    formato = con.execute("SELECT v FROM meta WHERE k='formato'").fetchone()
    if previas and (formato[0] if formato else "1") != FORMATO:
        log("Cambió el formato del índice: se vuelven a trocear todas las páginas.")
        previas = dict.fromkeys(previas, "")
    nuevas = [r for r in paginas if r not in previas]
    modificadas = [r for r in paginas if r in previas and previas[r] != paginas[r].sha256]
    eliminadas = [r for r in previas if r not in paginas]
    log(f"Corrida {corrida.name}: {len(paginas) - len(adicionales)} páginas verificadas y {len(adicionales)} artículos adicionales. "
        f"Nuevas {len(nuevas)}, modificadas {len(modificadas)}, eliminadas {len(eliminadas)}.")

    with con:
        for r in modificadas + eliminadas:
            _borrar_pagina(con, r)
        n = 0
        for i, r in enumerate(nuevas + modificadas, 1):
            n += _insertar_pagina(con, extras if r in adicionales else corrida, paginas[r])
            if i % 200 == 0:
                log(f"  troceadas {i}/{len(nuevas) + len(modificadas)} páginas")
        con.execute("INSERT OR REPLACE INTO meta VALUES ('corrida', ?)", (corrida.name,))
        con.execute("INSERT OR REPLACE INTO meta VALUES ('formato', ?)", (FORMATO,))
    log(f"Trozos agregados: {n}. Total en índice: {con.execute('SELECT count(*) FROM trozos').fetchone()[0]}.")

    borrados = con.execute(
        "DELETE FROM vectores WHERE hash NOT IN (SELECT hash FROM trozos)").rowcount
    if vectores and variante_del_indice(con) != variante:
        # vectores de otra variante no son comparables con las consultas de esta: se recalculan todos
        log(f"Cambio de modelo de vectores {variante_del_indice(con)} -> {variante}: se recalculan todos.")
        borrados += con.execute("DELETE FROM vectores").rowcount
    if vectores:
        con.execute("INSERT OR REPLACE INTO meta VALUES ('modelo_vectores', ?)", (variante,))
    con.commit()
    calculados = calcular_vectores(con, log, variante=variante) if vectores else 0
    con.execute("INSERT OR REPLACE INTO meta VALUES ('actualizado', ?)",
                (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),))
    con.commit()
    con.close()
    return {"paginas": len(paginas) - len(adicionales), "adicionales": len(adicionales), "nuevas": len(nuevas), "modificadas": len(modificadas),
            "eliminadas": len(eliminadas), "vectores_nuevos": calculados, "vectores_borrados": borrados}


def calcular_vectores(con: sqlite3.Connection, log=print, lote: int = 256, variante: str = VARIANTE) -> int:
    """Calcula embeddings solo para hashes sin vector. Reanudable: guarda cada lote."""
    pendientes = con.execute(
        "SELECT hash, min(seccion), min(texto) FROM trozos "
        "WHERE hash NOT IN (SELECT hash FROM vectores) GROUP BY hash "
        "ORDER BY min(ruta LIKE 'en/api/%')").fetchall()       # guías primero, referencia API al final
    if not pendientes:
        log("Vectores al día.")
        return 0
    log(f"Calculando {len(pendientes)} vectores (modelo {MODELO}, variante {variante})...")
    modelo = modelo_embeddings(variante)
    t0 = time.time()
    hechos = 0
    for i in range(0, len(pendientes), lote):
        bloque = pendientes[i:i + lote]
        vecs = list(modelo.embed([texto_pasaje(s, t) for _, s, t in bloque], batch_size=64))
        con.executemany("INSERT INTO vectores VALUES (?, ?)",
                        [(h, np.asarray(v, dtype=np.float32).tobytes()) for (h, _, _), v in zip(bloque, vecs)])
        con.commit()
        hechos += len(bloque)
        vel = hechos / (time.time() - t0)
        log(f"  {hechos}/{len(pendientes)} vectores ({vel:.0f}/s, faltan ~{(len(pendientes) - hechos) / vel / 60:.0f} min)")
    return hechos
