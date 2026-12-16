"""Artículos adicionales: baja los enlaces de fuentes-adicionales.txt y los guarda como Markdown.

Quedan en data/extras/ con un manifest.tsv igual al de las corridas, así que `verificar` los comprueba
de la misma forma. Si un enlace falla, se conserva su copia anterior y se avisa.
"""
from __future__ import annotations

import csv
import hashlib
import re
import time
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlsplit

from . import EXTRAS, LISTA_EXTRAS
from .corpus import Pagina, verificar

MAX_BYTES = 10_000_000
MIN_PALABRAS = 100            # menos que esto: la página no trae el texto en su HTML
CAMPOS = ["url", "archivo", "bytes", "sha256", "estado", "descargado_utc"]
VACIOS = {"br", "img", "hr", "input", "meta", "link", "source", "wbr", "area", "base", "col", "embed", "track"}
OMITIR = {"script", "style", "svg", "video", "audio", "button", "noscript", "template", "nav", "footer",
          "form", "iframe", "head"}
BLOQUES = {"p", "div", "section", "article", "main", "ul", "ol", "table", "blockquote", "figure",
           "figcaption", "header", "aside", "dl", "dt", "dd"}


class ExtraError(Exception):
    """No se pudo obtener el texto de un artículo."""


class _AMarkdown(HTMLParser):
    """HTML a Markdown simple: encabezados, párrafos, listas, tablas, código y enlaces."""

    def __init__(self, base: str, dentro_de):
        super().__init__(convert_charrefs=True)
        self.base, self.dentro_de = base, dentro_de
        self.pila: list[tuple[str, bool]] = []     # (etiqueta, es raíz del contenido)
        self.raices = self.omitidos = self.pre = 0
        self.salida: list[str] = []
        self.enlaces: list[str] = []
        self.celdas = 0
        self.titulo = self.h1 = ""
        self._captura = ""

    def _activo(self) -> bool:
        return self.raices > 0 and not self.omitidos

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag in ("title", "h1") and not self.omitidos or tag == "title":
            self._captura = tag
        if tag in VACIOS:
            if tag == "br" and self._activo():
                self.salida.append("\n")
            return
        raiz = self.dentro_de(tag, a)
        self.pila.append((tag, raiz))
        self.raices += raiz
        self.omitidos += tag in OMITIR
        if not self._activo():
            return
        if tag == "pre":
            self.pre += 1
            self.salida.append("\n\n```\n")
        elif self.pre:
            return
        elif re.fullmatch(r"h[1-6]", tag):
            self.salida.append(f"\n\n{'#' * int(tag[1])} ")
        elif tag == "li":
            self.salida.append("\n- ")
        elif tag == "tr":
            self.celdas = 0
            self.salida.append("\n| ")
        elif tag in BLOQUES:
            if not any(t in ("li", "td", "th") for t, _ in self.pila[:-1]):
                self.salida.append("\n\n")
        elif tag in ("strong", "b", "small"):
            self.salida.append(" **")
        elif tag == "code":
            self.salida.append("`")
        elif tag == "a":
            self.enlaces.append(urljoin(self.base, a.get("href", "")))
            self.salida.append("[")

    def handle_endtag(self, tag):
        if tag == self._captura:
            self._captura = ""
        if tag in VACIOS or not any(t == tag for t, _ in self.pila):
            return
        while True:                                # cierra también lo que el HTML dejó abierto
            t, raiz = self.pila.pop()
            if self._activo():
                self._cerrar(t)
            self.raices -= raiz
            self.omitidos -= t in OMITIR
            if t == tag:
                return

    def _cerrar(self, tag):
        if tag == "pre":
            self.pre -= 1
            self.salida.append("\n```\n\n")
        elif self.pre:
            return
        elif re.fullmatch(r"h[1-6]", tag) or tag in ("ul", "ol", "table"):
            self.salida.append("\n\n")
        elif tag in ("td", "th"):
            self.celdas += 1
            self.salida.append(" | ")
        elif tag == "thead":
            self.salida.append("\n|" + " --- |" * self.celdas)
        elif tag in ("strong", "b", "small"):
            self.salida.append("** ")
        elif tag == "code":
            self.salida.append("`")
        elif tag == "a" and self.enlaces:
            url = self.enlaces.pop()
            self.salida.append(f"]({url})" if url.startswith("https://") else "]")

    def handle_data(self, data):
        if self._captura == "title":
            self.titulo += data
        elif self._captura == "h1":
            self.h1 += data
        if self._activo():
            self.salida.append(data if self.pre else re.sub(r"\s+", " ", data))

    def markdown(self) -> str:
        partes = re.split(r"(```\n.*?\n```)", "".join(self.salida), flags=re.S)
        for i in range(0, len(partes), 2):         # fuera de los bloques de código
            t = re.sub(r"\*\*\s*\*\*", " ", partes[i])
            t = re.sub(r"\[\s*\](\([^)]*\))?", "", t)
            t = re.sub(r"\*\*[ ]*([^*\n]+?)[ ]*\*\*", r"**\1**", t)
            t = re.sub(r"[ \t]+", " ", t)
            t = re.sub(r" +([.,;:)])", r"\1", t)
            partes[i] = re.sub(r" *\n *", "\n", t)
        return re.sub(r"\n{3,}", "\n\n", "".join(partes)).strip() + "\n"


def a_markdown(html: str, url: str) -> tuple[str, str]:
    """(título, texto). Usa el cuerpo enriquecido del artículo; si no hay, <article>, <main> o <body>."""
    candidatos = (
        lambda t, a: "w-richtext" in a.get("class", "").split(),
        lambda t, a: t == "article",
        lambda t, a: t == "main",
        lambda t, a: t == "body",
    )
    for dentro_de in candidatos:
        p = _AMarkdown(url, dentro_de)
        p.feed(html)
        p.close()
        texto = p.markdown()
        if len(texto.split()) >= MIN_PALABRAS:
            titulo = re.sub(r"\s+", " ", p.h1 or p.titulo).strip().replace('"', "'")
            return titulo or url, texto
    raise ExtraError("la página no trae texto suficiente en su HTML")


def _bajar(url: str) -> str:
    pedido = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; rag-local)"})
    with urllib.request.urlopen(pedido, timeout=40) as r:
        if not r.geturl().startswith("https://"):
            raise ExtraError("redirige a una dirección sin https")
        if "html" not in r.headers.get("Content-Type", ""):
            raise ExtraError(f"no es una página HTML ({r.headers.get('Content-Type')})")
        datos = r.read(MAX_BYTES + 1)
        if len(datos) > MAX_BYTES:
            raise ExtraError("la página supera los 10 MB")
        return datos.decode(r.headers.get_content_charset() or "utf-8", errors="replace")


def leer_lista(lista: Path = LISTA_EXTRAS) -> list[str]:
    if not lista.is_file():
        return []
    urls = []
    for linea in lista.read_text(encoding="utf-8-sig").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        url = urldefrag(linea)[0]
        if not url.startswith("https://") or not urlsplit(url).hostname:
            raise ExtraError(f"Enlace no válido en {lista.name}: {linea}")
        urls.append(url)
    return list(dict.fromkeys(urls))


def ruta_de(url: str) -> str:
    """extra/claude.com/es-resources-articles-x-1a2b3c.md; el hash evita choques entre enlaces parecidos."""
    u = urlsplit(url)
    nombre = re.sub(r"[^a-z0-9]+", "-", u.path.lower()).strip("-")[-80:].strip("-") or "inicio"
    host = re.sub(r"[^a-z0-9.-]", "-", u.hostname.lower())
    return f"extra/{host}/{nombre}-{hashlib.sha1(url.encode()).hexdigest()[:6]}.md"


def paginas_extras(carpeta: Path = EXTRAS) -> list[Pagina]:
    """Artículos ya bajados y verificados; lista vacía si no hay ninguno."""
    manifest = carpeta / "manifest.tsv"
    if not manifest.is_file() or len(manifest.read_text(encoding="utf-8").splitlines()) < 2:
        return []
    return verificar(carpeta)


def actualizar_extras(lista: Path = LISTA_EXTRAS, carpeta: Path = EXTRAS, bajar=_bajar, log=print) -> list[str]:
    """Baja los artículos de la lista. Devuelve los enlaces que fallaron."""
    urls = leer_lista(lista)
    manifest = carpeta / "manifest.tsv"
    previas: dict[str, dict] = {}
    if manifest.is_file():
        with manifest.open(encoding="utf-8", newline="") as f:
            previas = {fila["url"]: fila for fila in csv.DictReader(f, delimiter="\t")}
    filas, fallas = [], []
    for url in urls:
        ruta = ruta_de(url)
        try:
            titulo, texto = a_markdown(bajar(url), url)
        except (ExtraError, OSError, ValueError) as e:
            fallas.append(url)
            conserva = url in previas
            log(f"AVISO: no se pudo actualizar {url}: {e}." + (" Se conserva la copia anterior." if conserva else ""))
            if conserva:
                filas.append(previas[url])
            continue
        datos = f'---\ntitle: "{titulo}"\nurl: {url}\n---\n\n{texto}'.encode("utf-8")
        archivo = carpeta / ruta
        archivo.parent.mkdir(parents=True, exist_ok=True)
        archivo.write_bytes(datos)
        filas.append({"url": url, "archivo": ruta, "bytes": len(datos), "sha256": hashlib.sha256(datos).hexdigest(),
                      "estado": "OK", "descargado_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    if filas or manifest.is_file():
        carpeta.mkdir(parents=True, exist_ok=True)
        with manifest.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, CAMPOS, delimiter="\t", lineterminator="\n")
            w.writeheader()
            w.writerows(filas)
        vigentes = {fila["archivo"] for fila in filas}
        for url, fila in previas.items():          # enlaces quitados de la lista
            if fila["archivo"] not in vigentes:
                (carpeta / fila["archivo"]).unlink(missing_ok=True)
                log(f"Quitado: {url}")
    log(f"Artículos adicionales: {len(filas)} disponibles, {len(fallas)} con error.")
    return fallas
