"""Pruebas del arnés. Uso: rag\\.venv\\Scripts\\python -m pytest rag/tests -q"""
import hashlib
from pathlib import Path

import pytest

from rag import CORRIDAS
from rag.buscar import Buscador, consulta_fts
from rag.corpus import CorpusError, ultima_corrida, verificar
from rag.extras import ExtraError, a_markdown, actualizar_extras, leer_lista, paginas_extras, ruta_de
from rag.indexar import MAX_CARACTERES, conectar, frontmatter, indexar, trocear

ANTERIOR = CORRIDAS / "2026-12-16T01-31-08Z"
ACTUAL = CORRIDAS / "2026-12-16T12-46-56Z"


@pytest.fixture(scope="module")
def corridas_reales():
    """La documentación no viene en el repositorio: sin estas dos corridas, sus pruebas se omiten."""
    if not all((c / "manifest.tsv").is_file() for c in (ANTERIOR, ACTUAL)):
        pytest.skip("faltan las corridas de referencia en claude-docs/")


# ---------------------------------------------------------------- troceado
def test_frontmatter():
    meta, cuerpo = frontmatter('---\ntitle: "Pricing"\nurl: https://x/y\n---\n\n# Hola\ntexto')
    assert meta == {"title": "Pricing", "url": "https://x/y"}
    assert cuerpo.startswith("# Hola")


def test_frontmatter_ignora_claves_anidadas():
    meta, cuerpo = frontmatter("---\ntitle: Propia\nurl: https://x/propia\nfeatureMetadata:\n  topic:\n"
                               "    title: Tema\n    url: https://x/tema\n---\n\nHola")
    assert (meta["title"], meta["url"], cuerpo) == ("Propia", "https://x/propia", "Hola")


def test_cambio_de_formato_rehace_el_indice(tmp_path):
    corrida, db = _corrida_falsa(tmp_path), tmp_path / "i.sqlite"
    opciones = dict(db=db, vectores=False, log=lambda *_: None)
    indexar(corrida, **opciones)
    assert indexar(corrida, **opciones)["modificadas"] == 0
    con = conectar(db)
    con.execute("DELETE FROM meta WHERE k='formato'")      # como un índice anterior a la marca
    con.commit(); con.close()
    assert indexar(corrida, **opciones)["modificadas"] == 1
    assert indexar(corrida, **opciones)["modificadas"] == 0


def test_trocear_por_encabezados_y_codigo():
    texto = ("intro " * 20 + "\n\n## Uno\n" + "a " * 40 + "\n```python\n# no es encabezado\nx = 1\n```\n"
             "### Uno punto uno\n" + "b " * 40)
    trozos = trocear(texto, "Página")
    secciones = [t.seccion for t in trozos]
    assert secciones == ["Página", "Página > Uno", "Página > Uno > Uno punto uno"]
    assert "# no es encabezado" in trozos[1].texto


def test_trocear_respeta_maximo():
    texto = "## S\n" + "\n\n".join("palabra " * 120 for _ in range(10)) + "\n" + "x" * 5000
    assert all(len(t.texto) <= MAX_CARACTERES for t in trocear(texto, "T"))


def test_trocear_quita_nulos():
    assert all("\x00" not in t.texto for t in trocear("## A\n" + "texto\x00 " * 20, "T"))


# ---------------------------------------------------------------- corpus
def _corrida_falsa(tmp: Path, contenido=b"# Hola\n" + b"palabra " * 20, estado="OK", sha=None):
    d = tmp / "2030-01-01T00-00-00Z"
    (d / "en").mkdir(parents=True)
    (d / "en/a.md").write_bytes(contenido)
    sha = sha or hashlib.sha256(contenido).hexdigest()
    (d / "manifest.tsv").write_text(
        "url\tarchivo\tbytes\tsha256\testado\tdescargado_utc\n"
        f"https://x/a\ten/a.md\t{len(contenido)}\t{sha}\t{estado}\tx\n", encoding="utf-8")
    return d


def test_verificar_ok(tmp_path):
    assert len(verificar(_corrida_falsa(tmp_path))) == 1


def test_verificar_rechaza_error_de_descarga(tmp_path):
    with pytest.raises(CorpusError, match="estado ERROR"):
        verificar(_corrida_falsa(tmp_path, estado="ERROR"))


def test_verificar_rechaza_sha_alterado(tmp_path):
    with pytest.raises(CorpusError, match="sha256"):
        verificar(_corrida_falsa(tmp_path, sha="0" * 64))


def test_ultima_corrida_sin_descargas(tmp_path):
    with pytest.raises(CorpusError, match="actualizar"):
        ultima_corrida(tmp_path / "no-existe")


def test_verificar_corridas_reales(corridas_reales):
    assert len(verificar(ANTERIOR)) == 1156
    assert len(verificar(ACTUAL)) == 1166


# ---------------------------------------------------------------- reindexado incremental
@pytest.fixture(scope="module")
def db_incremental(tmp_path_factory, corridas_reales):
    db = tmp_path_factory.mktemp("idx") / "i.sqlite"
    primero = indexar(ANTERIOR, db=db, vectores=False, log=lambda *_: None)
    segundo = indexar(ACTUAL, db=db, vectores=False, log=lambda *_: None)
    tercero = indexar(ACTUAL, db=db, vectores=False, log=lambda *_: None)
    return db, primero, segundo, tercero


def test_incremental_cuenta_cambios(db_incremental):
    _, primero, segundo, tercero = db_incremental
    assert primero["nuevas"] == 1156
    assert (segundo["nuevas"], segundo["modificadas"], segundo["eliminadas"]) == (10, 62, 0)
    assert (tercero["nuevas"], tercero["modificadas"], tercero["eliminadas"]) == (0, 0, 0)


def test_incremental_igual_a_indexar_desde_cero(db_incremental, tmp_path):
    db, *_ = db_incremental
    limpio = tmp_path / "limpio.sqlite"
    indexar(ACTUAL, db=limpio, vectores=False, log=lambda *_: None)
    consulta = "SELECT ruta, orden, hash FROM trozos ORDER BY ruta, orden"
    assert conectar(db).execute(consulta).fetchall() == conectar(limpio).execute(consulta).fetchall()
    fts = "SELECT count(*) FROM trozos_fts WHERE trozos_fts MATCH 'caching'"
    assert conectar(db).execute(fts).fetchone() == conectar(limpio).execute(fts).fetchone()


def test_cambio_de_variante_recalcula_vectores(tmp_path):
    corrida = _corrida_falsa(tmp_path)
    db = tmp_path / "v.sqlite"
    silencio = lambda *_: None
    assert indexar(corrida, db=db, log=silencio, variante="fp32")["vectores_nuevos"] == 1
    assert indexar(corrida, db=db, log=silencio, variante="fp32")["vectores_nuevos"] == 0
    r = indexar(corrida, db=db, log=silencio, variante="q8")
    assert (r["vectores_borrados"], r["vectores_nuevos"]) == (1, 1)
    b = Buscador(db=db)
    assert b.estado()["modelo_vectores"] == "q8" and b.buscar("palabra")[0]["ruta"] == "en/a.md"


# ---------------------------------------------------------------- búsqueda
# ---------------------------------------------------------------- artículos adicionales
URL_EXTRA = "https://x.com/es/articulo"
HTML_EXTRA = ("<html><head><title>T | Sitio</title></head><body><nav>Menú</nav><main><article><h1>Guía SDLC</h1>"
              "<div class='w-richtext'><style>.a{}</style><h2>Etapas</h2><p>Usa <code>intent.md</code> y "
              "<a href='/doc'>la guía</a><a href='javascript:alert(1)'>mala</a></p><ul><li>Plan</li><li>Build</li></ul>"
              "<table><thead><tr><th>A</th><th>B</th></tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table>"
              "<pre># no es título\n  sangría</pre><p>" + "relleno " * 120 + "</p></div></article></main></body></html>")
SILENCIO = lambda *_: None


def _extras(tmp: Path, bajar=lambda _: HTML_EXTRA, urls=(URL_EXTRA,)):
    lista = tmp / "lista.txt"
    lista.write_text("# comentario\n\n" + "\n".join(urls), encoding="utf-8")
    return actualizar_extras(lista, tmp / "extras", bajar=bajar, log=SILENCIO)


def test_articulo_a_markdown():
    titulo, md = a_markdown(HTML_EXTRA, URL_EXTRA)
    assert titulo == "Guía SDLC"
    for esperado in ("## Etapas", "`intent.md`", "[la guía](https://x.com/doc)", "- Plan\n- Build",
                     "| A | B |\n| --- | --- |\n| 1 | 2 |", "```\n# no es título\n  sangría\n```"):
        assert esperado in md
    assert "Menú" not in md and ".a{}" not in md and "javascript" not in md


def test_articulo_sin_texto_se_rechaza():
    with pytest.raises(ExtraError, match="texto suficiente"):
        a_markdown("<html><body><div id='app'></div></body></html>", URL_EXTRA)


def test_lista_rechaza_enlaces_sin_https(tmp_path):
    for malo in ("file:///c:/secreto.txt", "http://x.com/a", "https://"):
        (tmp_path / "l.txt").write_text(malo, encoding="utf-8")
        with pytest.raises(ExtraError, match="no válido"):
            leer_lista(tmp_path / "l.txt")
    assert ".." not in ruta_de("https://x.com/../../etc/passwd")


def test_extras_conserva_la_copia_si_falla_y_borra_lo_quitado(tmp_path):
    def falla(_):
        raise OSError("sin red")
    assert _extras(tmp_path) == []
    assert _extras(tmp_path, bajar=falla) == [URL_EXTRA]
    assert [p.url for p in paginas_extras(tmp_path / "extras")] == [URL_EXTRA]
    _extras(tmp_path, urls=())
    assert paginas_extras(tmp_path / "extras") == [] and not list((tmp_path / "extras").rglob("*.md"))


def test_extras_se_indexan_se_leen_y_se_quitan(tmp_path, monkeypatch):
    corrida, db, extras = _corrida_falsa(tmp_path), tmp_path / "i.sqlite", tmp_path / "extras"
    _extras(tmp_path)
    r = indexar(corrida, db=db, vectores=False, log=SILENCIO, extras=extras)
    assert (r["paginas"], r["adicionales"], r["nuevas"]) == (1, 1, 2)
    monkeypatch.setattr("rag.buscar.EXTRAS", extras)
    b = Buscador(db=db)
    assert (b.estado()["paginas"], b.estado()["adicionales"]) == (1, 1)
    hallado = b.buscar("SDLC")[0]
    assert (hallado["url"], hallado["titulo"]) == (URL_EXTRA, "Guía SDLC")
    assert "## Etapas" in b.leer_pagina(hallado["ruta"])["texto"]
    b.recargar(forzar=True)
    una = next(iter(b.de_extras.values()))
    b.de_extras = {f"h{i}": una for i in range(50)}        # un artículo no copa los candidatos
    assert b._limitar_extras([f"h{i}" for i in range(50)] + ["doc"]) == ["h0", "h1", "doc"]
    _extras(tmp_path, urls=())
    assert indexar(corrida, db=db, vectores=False, log=SILENCIO, extras=extras)["eliminadas"] == 1


def test_consulta_fts_saneada():
    q = consulta_fts('¿Cómo uso "prompt caching"? DROP TABLE x; NEAR(a b) *')
    assert '"' + 'caching' + '"' in q and ";" not in q and "(" not in q and "*" not in q


def test_leer_pagina_solo_rutas_del_indice(db_incremental):
    db, *_ = db_incremental
    b = Buscador(db=db, modelo=object())
    with pytest.raises(ValueError):
        b.leer_pagina("../../manifest.tsv")
    p = b.leer_pagina("en/about-claude/pricing.md")
    assert p["titulo"] == "Pricing" and p["partes"] >= 1
    assert p["url"] == "https://platform.claude.com/docs/en/about-claude/pricing"   # HTML oficial, no .md


def test_leer_pagina_partes_cortas_y_seccion(db_incremental):
    from rag.buscar import CARACTERES_PARTE
    db, *_ = db_incremental
    b = Buscador(db=db, modelo=object())
    ruta = "en/build-with-claude/prompt-caching.md"
    p1 = b.leer_pagina(ruta)
    assert len(p1["texto"]) <= CARACTERES_PARTE <= 6000 and p1["partes"] > 1
    assert any("Pricing" in e for e in p1["encabezados"])
    s = b.leer_pagina(ruta, seccion="Prompt caching > Pricing")
    assert s["texto"].startswith("## Pricing") or s["texto"].lstrip("#").strip().lower().startswith("pricing")
    assert b.leer_pagina(ruta, parte=2, seccion="no existe esta sección")["parte"] == 2   # sin match: usa parte


def test_busqueda_texto_sin_vectores(db_incremental):
    db, *_ = db_incremental
    b = Buscador(db=db, modelo=object())        # sin vectores: solo BM25
    rutas = [r["ruta"] for r in b.buscar("batch processing discount", k=5)]
    assert "en/build-with-claude/batch-processing.md" in rutas


# ---------------------------------------------------------------- servidor
@pytest.fixture()
def cliente(monkeypatch, db_incremental):
    from fastapi.testclient import TestClient

    import rag.servidor as s

    class AgenteFalso:
        buscador = Buscador(db=db_incremental[0], modelo=object())

        async def responder(self, pregunta, sesion=None):
            yield {"tipo": "texto", "delta": "<script>alert(1)</script> ok"}
            yield {"tipo": "fin", "turnos": 1, "error": False, "duracion_ms": 1}

    monkeypatch.setattr(s, "_agente", AgenteFalso())
    return TestClient(s.app, base_url="http://127.0.0.1:8770")


def test_servidor_entrega_landing_con_csp(cliente):
    r = cliente.get("/")
    assert r.status_code == 200 and "script-src 'self'" in r.headers["content-security-policy"]


def test_servidor_rechaza_host_ajeno(cliente):
    assert cliente.get("/", headers={"host": "evil.example"}).status_code == 400


def test_servidor_rechaza_origen_ajeno(cliente):
    r = cliente.post("/api/chat", json={"pregunta": "hola"},
                     headers={"x-rag": "1", "origin": "https://evil.example"})
    assert r.status_code == 403


def test_servidor_exige_cabecera_propia(cliente):
    assert cliente.post("/api/chat", json={"pregunta": "hola"}).status_code == 403


def test_servidor_stream(cliente):
    r = cliente.post("/api/chat", json={"pregunta": "hola"},
                     headers={"x-rag": "1", "origin": "http://127.0.0.1:8770"})
    assert r.status_code == 200 and '"tipo": "fin"' in r.text


def test_servidor_valida_sesion(cliente):
    r = cliente.post("/api/chat", json={"pregunta": "hola", "sesion": "../../x"}, headers={"x-rag": "1"})
    assert r.status_code == 422
