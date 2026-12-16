# Guía paso a paso: documentación oficial de Claude en NotebookLM

Este proyecto baja la documentación oficial de Claude, la prepara en paquetes Markdown y te deja listo el prompt para auditar tu cuaderno de NotebookLM. Los scripts no tocan NotebookLM: subir y borrar fuentes lo haces tú.

## Requisitos

1. **Git Bash** instalado (los scripts son `.sh`). Lo tienes si instalaste Git para Windows.
2. **curl** y **sha256sum** disponibles en Git Bash (vienen con Git para Windows).
3. Una cuenta de Google con acceso a **NotebookLM**.
4. Conexión a internet (la descarga tarda unos 3 minutos).

Archivos del proyecto (todos en la carpeta de este proyecto):

| Archivo | Para qué sirve |
|---|---|
| `download-claude-docs.sh` | Descarga las páginas oficiales en Markdown |
| `preparar-notebooklm.sh` | Arma los paquetes para subir y compara con la corrida anterior |
| `claude-docs/` | Carpeta donde queda cada corrida, con fecha y hora en UTC |
| `claude-docs/<corrida>/LEEME.md` | Guía de la corrida, con el prompt de auditoría |

## Paso 1: abrir una terminal en la carpeta del proyecto

1. Abre la carpeta del proyecto en el Explorador de archivos.
2. Haz clic derecho en un espacio vacío y elige **Open in Terminal** o **Git Bash Here**.

Si prefieres, abre Git Bash y escribe `cd` seguido de la ruta de la carpeta.

## Paso 2: descargar la documentación oficial

```bash
bash download-claude-docs.sh claude-docs
```

Qué hace:
- Lee el índice oficial `platform.claude.com/llms.txt`.
- Descarga todas las páginas en inglés, una por archivo (1.166 en la corrida del 16-12-2026).
- Crea una carpeta nueva `claude-docs/<fecha-hora UTC>/`.

Resultado esperado al final:

```text
Listo: 1166 OK, 0 con error.
```

Si aparecen errores, revisa `manifest.tsv` de esa carpeta (columna `estado`) y vuelve a ejecutar el paso. Las páginas que fallen quedan con estado `ERROR`.

## Paso 3: preparar los paquetes para NotebookLM

```bash
bash preparar-notebooklm.sh claude-docs/<nombre-de-la-carpeta>
```

Reemplaza `<nombre-de-la-carpeta>` por la carpeta que creó el paso 2, por ejemplo `2026-12-16T01-31-08Z`.

Qué hace:
- Junta las páginas en paquetes `claude-docs-NN.md` de hasta 400.000 palabras cada uno (NotebookLM rechaza fuentes de 500.000 palabras o más). Un archivo que supera ese límite se parte en partes, indicadas en `indice-paquetes.md`.
- Genera `indice-paquetes.md`: qué página quedó en qué paquete.
- Si hay una corrida anterior, genera `cambios.tsv` con los estados `NUEVO`, `MODIFICADO`, `ELIMINADO` o `ERROR_DESCARGA` (la página no se pudo bajar; no significa que se haya eliminado).

Los paquetes quedan en `claude-docs/<corrida>/paquetes/`.

## Paso 4: revisar la corrida

Antes de subir nada, revisa:

1. Que existan los paquetes: `claude-docs/<corrida>/paquetes/`.
2. Que `indice-paquetes.md` tenga una fila por página.
3. Que `LEEME.md` esté en la carpeta de la corrida (tiene el prompt de auditoría).
4. Si es una corrida nueva, `cambios.tsv`: solo esas páginas cambiaron respecto de la anterior.

## Paso 5: subir a NotebookLM

1. Entra a NotebookLM y abre tu cuaderno (o crea uno llamado "Claude docs").
2. Agrega fuentes: sube todos los archivos de `paquetes/` como texto o Markdown.
3. Si NotebookLM rechaza algún archivo por tamaño, vuelve al paso 6.

El límite por fuente es de 500.000 palabras; los paquetes quedan por debajo de 400.000. La cantidad máxima de fuentes depende de tu cuenta: verifícalo en NotebookLM.

## Paso 6 (solo si hay rechazos): regenerar sin la referencia API

```bash
bash preparar-notebooklm.sh claude-docs/<nombre-de-la-carpeta> 400000 '^en/api/'
```

Esto deja fuera `en/api/` (unos 56 MB) y conserva guías, modelos, herramientas y notas de versión.

Atención: sobrescribe la carpeta `paquetes/` de esa corrida. Si necesitas la versión completa, cópiala antes.

## Paso 7: auditar el cuaderno

1. En el chat del cuaderno, pega el prompt de auditoría. Está en `claude-docs/<corrida>/LEEME.md`, sección "Prompt de auditoría".
2. Lee las respuestas en este orden:
   - Clasificación de fuentes (vigente, obsoleta, duplicada).
   - Motivo de cada fuente obsoleta, con el fragmento citado.
   - Temas sin cobertura vigente.
   - Resumen de lo vigente, con la fuente de cada dato.
   - Listas finales: "Fuentes a borrar" y "Fuentes a agregar o actualizar".

El prompt no borra nada. Solo propone.

## Paso 8: borrar las fuentes viejas

Antes de borrar:
1. Guarda una copia de los paquetes de la corrida anterior. NotebookLM no tiene deshacer.
2. Revisa la lista "Fuentes a borrar" del paso 7.

Después:
1. En NotebookLM, borra de la lista de fuentes los paquetes de la corrida anterior.
2. Sube los paquetes nuevos de la corrida actual.
3. Vuelve a ejecutar el prompt de auditoría y confirma que no quedan fuentes obsoletas.

Para saber qué páginas cambiaron, usa `cambios.tsv`. Si solo cambiaron algunas, puedes reemplazar solo los paquetes que las contienen (ver `indice-paquetes.md`).

## Paso 9: repetir la actualización cada vez que haga falta

Repite los pasos 2 a 8 cuando quieras una versión nueva. Cada corrida queda en su propia carpeta, así que la anterior sigue disponible para comparar.

## Problemas frecuentes

| Problema | Qué hacer |
|---|---|
| `command not found: bash` | Ejecuta los comandos desde Git Bash, no desde PowerShell o CMD. |
| La descarga tiene errores `ERROR` | Ejecuta el paso 2 de nuevo. Las páginas se vuelven a bajar. |
| NotebookLM rechaza un paquete | Paso 6: regenerar sin `en/api/`. |
| No aparece `cambios.tsv` | Es la primera corrida, no hay nada que comparar. |
| Aparecen bytes nulos en un paquete | Viene del original de la documentación. No afecta el texto. |
