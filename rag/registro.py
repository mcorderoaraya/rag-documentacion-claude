"""Registro en disco del servidor: arranques, cierres, peticiones y errores, en data/logs/servidor.log.

No guarda el texto de las preguntas ni de las respuestas.
"""
from __future__ import annotations

import faulthandler
import logging
import os
import subprocess
import sys
import threading
import time
from logging.handlers import RotatingFileHandler

from . import DATOS

LOGS = DATOS / "logs"
LATIDO_SEGUNDOS = 30
log = logging.getLogger("rag")


def sin_consola() -> None:
    """Con pythonw no hay consola: evita fallas al escribir en ella y ventanas al lanzar a Claude."""
    if sys.stdout is not None:
        return
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
    if sys.platform == "win32":
        original = subprocess.Popen.__init__

        def sin_ventana(self, *args, **kwargs):
            kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
            original(self, *args, **kwargs)

        subprocess.Popen.__init__ = sin_ventana


def configurar() -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    formato = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    archivo = RotatingFileHandler(LOGS / "servidor.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    raiz = logging.getLogger()
    raiz.setLevel(logging.INFO)
    for manejador in (archivo, logging.StreamHandler()):
        manejador.setFormatter(formato)
        raiz.addHandler(manejador)
    logging.captureWarnings(True)
    # fallas del intérprete (violación de memoria, etc.), que logging no alcanza a escribir
    faulthandler.enable(open(LOGS / "fallas.log", "a", encoding="utf-8"))


def servir(puerto: int) -> None:
    """Levanta el servidor y deja registro. Si el proceso muere sin avisar, el arranque siguiente lo anota."""
    import uvicorn

    sin_consola()
    configurar()
    latido = LOGS / f"latido-{puerto}"
    fin = threading.Event()

    def latir() -> None:
        while True:
            try:
                latido.write_text(f"{os.getpid()}", encoding="utf-8")
            except OSError as e:
                log.warning("No se pudo escribir el latido: %s", e)
            if fin.wait(LATIDO_SEGUNDOS):
                return

    class Servidor(uvicorn.Server):
        async def startup(self, sockets=None) -> None:
            await super().startup(sockets)
            if self.started:                       # recién aquí el puerto es nuestro
                if latido.is_file():
                    hora = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(latido.stat().st_mtime))
                    log.warning("El proceso anterior (%s) terminó sin cierre normal. Última señal: %s.",
                                latido.read_text(encoding="utf-8"), hora)
                log.info("ARRANQUE pid=%s, lanzado por pid=%s, puerto=%s", os.getpid(), os.getppid(), puerto)
                hilo.start()

    from .servidor import app

    hilo = threading.Thread(target=latir, daemon=True)
    servidor = Servidor(uvicorn.Config(app, host="127.0.0.1", port=puerto, log_config=None))
    try:
        servidor.run()
    except SystemExit:
        log.error("No arrancó: el puerto %s está ocupado o no está disponible.", puerto)
        raise
    except KeyboardInterrupt:
        pass
    except BaseException:
        log.exception("El servidor terminó por un error")
        raise
    finally:
        fin.set()
        if hilo.is_alive():
            hilo.join(5)
            latido.unlink(missing_ok=True)
            log.info("CIERRE normal pid=%s", os.getpid())
