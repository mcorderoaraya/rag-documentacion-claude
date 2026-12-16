"""Búsqueda híbrida: BM25 (SQLite FTS5) + coseno (numpy), fusionados con Reciprocal Rank Fusion."""
from __future__ import annotations

import re
import sqlite3
import threading
from pathlib import Path

import numpy as np

from . import CORRIDAS, DB, EXTRAS
from .indexar import DIM, conectar, frontmatter, modelo_embeddings, texto_consulta, variante_del_indice

RRF_K = 60
CANDIDATOS = 80
PESO_API = 0.5            # la referencia API pesa la mitad salvo que la pregunta sea sobre la API
MAX_POR_PAGINA = 2
MAX_EXTRAS = 2            # fragmentos de artículos que se suman a los k de la documentación
CARACTERES_PARTE = 6000   # tamaño de cada parte que devuelve leer_pagina (~1.500 tokens)

PALABRAS_API = re.compile(
    r"\b(api|endpoint|endpoints|par[aá]metro|par[aá]metros|parameter|parameters|header|headers|"
    r"cabecera|request|response|respuesta http|campo|field|fields|schema|esquema|sdk|método|method|"
    r"get|post|put|delete|patch|status code|c[oó]digo de estado|/v1/)\b", re.I)

VACIAS = set("""a al algo como con cual cuales cuando de del donde el en es esta este hay la las lo los
me mi mas más o para pero por que qué se si sin sobre su sus un una uno y ya the of to and in is it for on
be with as by at an or are this that how what which do does can i my""".split())


# Glosario técnico español -> inglés: la documentación está en inglés y el modelo de vectores
# pequeño no siempre cruza idiomas. Solo agrega términos; no reemplaza la consulta original.
GLOSARIO = {
    "lote": "batch", "lotes": "batch", "descuento": "discount", "archivo": "file", "archivos": "files",
    "subir": "upload", "subo": "upload", "reutilizar": "reuse", "reutilizo": "reuse",
    "límite": "limit", "límites": "limits", "tasa": "rate", "cuota": "quota", "precio": "pricing price",
    "precios": "pricing", "cuesta": "pricing price cost", "costo": "cost pricing", "millón": "MTok million",
    "caché": "cache caching", "cache": "cache caching", "esquema": "schema", "herramienta": "tool",
    "herramientas": "tools", "búsqueda": "search", "web": "web", "esfuerzo": "effort", "razonamiento": "thinking",
    "pensamiento": "thinking", "cita": "citations", "citas": "citations", "citar": "citations", "fuentes": "sources",
    "contar": "count", "cuento": "count counting", "compactación": "compaction", "contexto": "context",
    "ventana": "window", "deprecado": "deprecated", "deprecados": "deprecations deprecated", "retiran": "retirement",
    "retiro": "retirement", "modelo": "model", "modelos": "models", "identificador": "model ID", "rechazo": "refusal",
    "transmisión": "streaming", "streaming": "streaming", "imagen": "image vision", "imágenes": "images vision",
    "visión": "vision", "memoria": "memory", "agente": "agent", "agentes": "agents", "habilidades": "skills",
    "error": "error", "errores": "errors", "clave": "key", "autenticación": "authentication", "región": "region",
    "regiones": "regions", "datos": "data", "retención": "retention", "salida": "output", "entrada": "input",
    "estructurada": "structured", "estructuradas": "structured", "respuesta": "response", "respuestas": "responses",
    "solicitud": "request", "solicitudes": "requests", "mensaje": "message", "mensajes": "messages",
    "conversación": "conversation", "largas": "long", "ejecución": "execution", "código": "code",
    "computador": "computer use", "pantalla": "computer use screenshot", "tokens": "tokens", "pdf": "PDF",
    "edición": "editing", "editor": "text editor", "versión": "version versioning", "paralelo": "parallel",
}


def expandir(texto: str) -> str:
    """Agrega al final las traducciones de los términos del glosario que aparezcan en la consulta."""
    extra = [GLOSARIO[p] for p in re.findall(r"\w+", texto.lower()) if p in GLOSARIO]
    return f"{texto} {' '.join(dict.fromkeys(extra))}" if extra else texto


def consulta_fts(texto: str) -> str:
    """Convierte texto libre en una consulta FTS5 segura: términos entre comillas unidos con OR."""
    terminos = [t for t in re.findall(r"[\w\-\.]+", texto.lower()) if t not in VACIAS and len(t) > 1]
    terminos = list(dict.fromkeys(t.strip(".-") for t in terminos if t.strip(".-")))[:24]
    return " OR ".join('"' + t.replace('"', "") + '"' for t in terminos)


class Buscador:
    def __init__(self, db: Path = DB, modelo=None):
        self.db = db
        self.con = conectar(db)
        self.con.close()
        self.con = sqlite3.connect(db, check_same_thread=False)
        self._lock = threading.Lock()
        self._modelo = modelo
        self._version = None
        self.recargar()

    # ------------------------------------------------------------ estado
    def _meta(self, k: str) -> str | None:
        fila = self.con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return fila[0] if fila else None

    def recargar(self, forzar: bool = False) -> None:
        """Carga los vectores en memoria si el índice cambió desde la última carga."""
        version = (self._meta("corrida"), self._meta("actualizado"),
                   self.con.execute("SELECT count(*) FROM vectores").fetchone()[0])
        if version == self._version and not forzar:
            return
        with self._lock:
            filas = self.con.execute("SELECT hash, vec FROM vectores").fetchall()
            self.hashes = [h for h, _ in filas]
            self.matriz = (np.frombuffer(b"".join(v for _, v in filas), dtype=np.float32).reshape(-1, DIM)
                           if filas else np.zeros((0, DIM), dtype=np.float32))
            # trozos de artículos adicionales -> su ruta (ver _limitar_extras)
            self.de_extras = dict(self.con.execute("SELECT hash, ruta FROM trozos WHERE ruta LIKE 'extra/%'"))
            self._version = version

    @property
    def modelo(self):
        """Modelo de consultas: la misma variante con que se calcularon los vectores del índice."""
        variante = variante_del_indice(self.con)
        if self._modelo is None or getattr(self, "_variante", variante) != variante:
            self._modelo = modelo_embeddings(variante)
            self._variante = variante
        return self._modelo

    def estado(self) -> dict:
        c = self.con
        return {
            "corrida": self._meta("corrida"),
            "actualizado": self._meta("actualizado"),
            "paginas": c.execute("SELECT count(*) FROM paginas WHERE ruta NOT LIKE 'extra/%'").fetchone()[0],
            "adicionales": c.execute("SELECT count(*) FROM paginas WHERE ruta LIKE 'extra/%'").fetchone()[0],
            "trozos": c.execute("SELECT count(*) FROM trozos").fetchone()[0],
            "vectores": len(self.hashes),
            "modelo_vectores": variante_del_indice(c),
        }

    # ------------------------------------------------------------ búsqueda
    def _limitar_extras(self, hashes) -> list[str]:
        """Deja pocos trozos por artículo: uno en español coparía los candidatos de toda pregunta en español."""
        cuenta: dict[str, int] = {}
        salida = []
        for h in hashes:
            ruta = self.de_extras.get(h)
            if ruta:
                cuenta[ruta] = cuenta.get(ruta, 0) + 1
                if cuenta[ruta] > MAX_POR_PAGINA:
                    continue
            salida.append(h)
        return salida[:CANDIDATOS]

    def _por_texto(self, consulta: str) -> list[str]:
        q = consulta_fts(consulta)
        if not q:
            return []
        filas = self.con.execute(
            "SELECT t.hash FROM trozos_fts f JOIN trozos t ON t.id = f.rowid "
            "WHERE trozos_fts MATCH ? ORDER BY bm25(trozos_fts, 3.0, 2.0, 1.0) LIMIT ?",
            (q, CANDIDATOS * 3 + len(self.de_extras))).fetchall()
        return self._limitar_extras(dict.fromkeys(h for (h,) in filas))

    def _por_vector(self, consulta: str) -> list[str]:
        if not len(self.hashes):
            return []
        v = np.asarray(next(iter(self.modelo.embed([texto_consulta(consulta)]))), dtype=np.float32)
        sims = self.matriz @ v
        n = CANDIDATOS + len(self.de_extras)
        top = np.argpartition(-sims, min(n, len(sims) - 1))[:n]
        return self._limitar_extras(self.hashes[i] for i in top[np.argsort(-sims[top])])

    def _representante(self, h: str) -> sqlite3.Row | tuple:
        """Entre trozos idénticos, prefiere la guía sobre la referencia API y la versión no-Bedrock."""
        filas = self.con.execute(
            "SELECT t.id, t.ruta, t.titulo, t.seccion, t.texto, p.url FROM trozos t "
            "JOIN paginas p ON p.ruta = t.ruta WHERE t.hash=?", (h,)).fetchall()
        return min(filas, key=lambda f: (f[1].startswith("en/api/"), "/bedrock/" in f[1], len(f[1])))

    def buscar(self, consulta: str, k: int = 8) -> list[dict]:
        """Los k mejores fragmentos de la documentación, más hasta MAX_EXTRAS de artículos adicionales."""
        self.recargar()
        consulta = consulta.strip()[:500]
        if not consulta:
            return []
        ampliada = expandir(consulta)
        puntajes: dict[str, float] = {}
        for lista in (self._por_texto(ampliada), self._por_vector(ampliada)):
            rango = 0                              # los artículos no corren el puesto de la documentación
            for h in lista:
                puntajes[h] = puntajes.get(h, 0.0) + 1.0 / (RRF_K + rango + 1)
                rango += h not in self.de_extras
        sobre_api = bool(PALABRAS_API.search(consulta))
        resultados, por_pagina, docs, extras = [], {}, 0, 0
        candidatos = []
        for h, s in puntajes.items():
            id_, ruta, titulo, seccion, texto, url = self._representante(h)
            if ruta.startswith("en/api/") and not sobre_api:
                s *= PESO_API
            candidatos.append((s, ruta, titulo, seccion, texto, url))
        for s, ruta, titulo, seccion, texto, url in sorted(candidatos, key=lambda c: -c[0]):
            es_extra = ruta.startswith("extra/")
            if por_pagina.get(ruta, 0) >= MAX_POR_PAGINA or (es_extra and extras >= MAX_EXTRAS):
                continue
            docs, extras = docs + (not es_extra), extras + es_extra
            por_pagina[ruta] = por_pagina.get(ruta, 0) + 1
            resultados.append({"ruta": ruta, "url": url, "titulo": titulo, "seccion": seccion,
                               "texto": texto[:1400], "puntaje": round(s, 5)})
            if docs >= k:
                break
        return resultados

    # ------------------------------------------------------------ páginas
    def leer_pagina(self, ruta: str, parte: int = 1, seccion: str = "") -> dict:
        """Texto de una página indexada, en partes de CARACTERES_PARTE. Solo rutas del índice.

        Con `seccion` (texto de un encabezado), la lectura empieza en ese encabezado y se ignora `parte`.
        Devuelve también los encabezados ## y ### de la página, para que el agente salte directo a lo útil.
        """
        fila = self.con.execute("SELECT url, titulo FROM paginas WHERE ruta=?", (ruta,)).fetchone()
        if not fila:
            raise ValueError(f"La ruta {ruta!r} no está en el índice. Usa una ruta devuelta por buscar.")
        carpeta = EXTRAS if ruta.startswith("extra/") else CORRIDAS / self._meta("corrida")
        _, cuerpo = frontmatter((carpeta / ruta).read_text(encoding="utf-8", errors="replace"))
        cuerpo = cuerpo.replace("\x00", "")
        total = max(1, -(-len(cuerpo) // CARACTERES_PARTE))
        encabezados = re.findall(r"^#{2,3} .+$", cuerpo, re.M)
        ini = None
        if seccion.strip():
            # último tramo de la sección pedida ("Pricing > Batch" -> "Batch")
            buscado = seccion.split(">")[-1].strip().lstrip("#").strip().lower()
            m = next((m for m in re.finditer(r"^#{1,6} (.+)$", cuerpo, re.M)
                      if buscado and buscado in m.group(1).lower()), None)
            if m:
                ini = m.start()
        if ini is None:
            parte = min(max(1, parte), total)
            ini = (parte - 1) * CARACTERES_PARTE
        else:
            parte = ini // CARACTERES_PARTE + 1
        return {"ruta": ruta, "url": fila[0], "titulo": fila[1], "parte": parte, "partes": total,
                "texto": cuerpo[ini:ini + CARACTERES_PARTE],
                "encabezados": encabezados[:60] if total > 1 else []}
