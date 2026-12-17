"""Servidor local de la landing y el chat. Escucha solo en 127.0.0.1 (ver __main__)."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .agente import ESFUERZO, MODELO, Agente
from .buscar import Buscador

WEB = Path(__file__).resolve().parent / "web"
HOSTS = ["127.0.0.1", "localhost"]
# style-src admite estilos en línea porque Mermaid los escribe dentro de cada SVG. Los scripts siguen solo 'self'.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")

log = logging.getLogger("rag.chat")

app = FastAPI(title="RAG documentación Claude", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)   # bloquea DNS rebinding

_buscador: Buscador | None = None
_agente: Agente | None = None


def agente() -> Agente:
    global _buscador, _agente
    if _agente is None:
        _buscador = Buscador()
        _agente = Agente(_buscador)
    return _agente


@app.middleware("http")
async def cabeceras_seguridad(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


def _validar_origen(request: Request) -> None:
    """Evita que otra página abierta en tu navegador use el chat (y tu cupo) por detrás."""
    origen = request.headers.get("origin")
    if origen and not any(origen in (f"http://{h}:{request.url.port}", f"http://{h}") for h in HOSTS):
        raise HTTPException(403, "Origen no permitido")
    if request.headers.get("x-rag") != "1":            # cabecera propia: fuerza preflight CORS
        raise HTTPException(403, "Falta cabecera X-RAG")


class Pregunta(BaseModel):
    pregunta: str = Field(min_length=1, max_length=4000)
    sesion: str | None = Field(default=None, max_length=64, pattern=r"^[0-9a-fA-F-]+$")


@app.get("/")
def inicio():
    return FileResponse(WEB / "index.html")


@app.get("/api/estado")
def estado():
    a = agente()
    return {**a.buscador.estado(), "modelo": MODELO, "esfuerzo": ESFUERZO}


@app.post("/api/chat")
async def chat(p: Pregunta, request: Request):
    _validar_origen(request)
    a = agente()

    async def eventos():
        async for ev in a.responder(p.pregunta, p.sesion):
            if ev["tipo"] == "error":
                log.error("Error en el chat: %s", ev["texto"])
            elif ev["tipo"] == "fin":
                log.info("Respuesta en %.1f s, %s turnos%s", ev["duracion_ms"] / 1000, ev["turnos"],
                         ", terminó con error" if ev["error"] else "")
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

    return StreamingResponse(eventos(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.exception_handler(HTTPException)
async def error_http(_, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


app.mount("/static", StaticFiles(directory=WEB), name="static")
