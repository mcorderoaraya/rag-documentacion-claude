# RAG de la documentación de Claude

Descarga la documentación oficial de Claude, la verifica y te deja consultarla en español desde un chat local que cita la página de cada dato. También arma paquetes para NotebookLM.

Proyecto independiente: no está afiliado a Anthropic ni respaldado por ella. La documentación no viene incluida en el repositorio; la descargas tú desde `platform.claude.com`.

## Requisitos

- Windows con Python 3.12 y Git para Windows (Git Bash)
- Claude Code con sesión iniciada. Cada pregunta consume cupo de tu cuenta. El uso con suscripción es personal; para ofrecerlo a otras personas, usa una API key.
- 8 GB de RAM y unos 2 GB libres en disco

## Instalación

Desde la carpeta del repositorio, en PowerShell:

```powershell
python -m venv rag\.venv
rag\.venv\Scripts\python -m pip install -r rag\requirements.txt
rag\.venv\Scripts\python -m rag actualizar
rag\.venv\Scripts\python -m rag servir
```

`actualizar` descarga la documentación, la verifica y crea el índice. La primera vez tarda unos 30 a 40 minutos. Después abre http://127.0.0.1:8770; el servidor solo escucha en tu equipo.

Para que se encienda solo al entrar a tu sesión de Windows y se recupere si se cae:

```powershell
powershell -ExecutionPolicy Bypass -File rag\inicio-automatico.ps1
```

## Agregar artículos

El chat también puede consultar artículos web. Escribe sus enlaces en `fuentes-adicionales.txt`, uno por línea, y ejecuta:

```powershell
rag\.venv\Scripts\python -m rag extras
```

La lista trae un artículo de ejemplo, sobre el ciclo de desarrollo de software con IA. Si no lo quieres, borra su línea.

## Más información

- [Cómo funciona el RAG](rag/README.md): diseño, consumo, límites, solución de problemas y pruebas
- [Guía para NotebookLM](GUIA-PASO-A-PASO.md): descargar, empaquetar y subir

## Licencia

[MIT](LICENSE) © 2026 Mauricio Cordero Araya. Las bibliotecas, las fuentes y la marca AlmaDesign tienen condiciones propias: ver [avisos de terceros](AVISOS-DE-TERCEROS.md).
