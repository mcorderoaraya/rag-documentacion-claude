#!/usr/bin/env bash
# Arma paquetes .md para subir a NotebookLM a partir de una descarga de download-claude-docs.sh.
# NotebookLM rechaza fuentes con 500.000 palabras o más, así que el límite por paquete es en palabras.
# Un archivo que supera el límite se parte en partes (cortes en encabezados ## cuando se puede).
#
# Uso: bash preparar-notebooklm.sh <carpeta_run> [max_palabras_por_paquete=400000] [regex_excluir_ruta]
# Ej.:  bash preparar-notebooklm.sh claude-docs/2026-12-16T01-31-08Z 400000 '^en/api/'
#
# Salida en <carpeta_run>/: paquetes/*.md, indice-paquetes.md y cambios.tsv (si hay corrida anterior)
set -euo pipefail
export LC_ALL=C

uso() {
  echo "Uso: bash preparar-notebooklm.sh <carpeta_run> [max_palabras_por_paquete=400000] [regex_excluir_ruta]" >&2
  echo "Ej.: bash preparar-notebooklm.sh claude-docs/2026-12-16T01-31-08Z" >&2
  exit 2
}
[ $# -ge 1 ] && [ -n "$1" ] || uso
RUN="$1"
MAX="${2:-400000}"
EXCLUDE="${3:-}"
# Palabras reservadas para los encabezados que agrega este script (título del paquete y separador de archivo)
RESERVA=50
if [ ! -f "$RUN/manifest.tsv" ]; then
  echo "ERROR: no encuentro $RUN/manifest.tsv. Indica la carpeta de una corrida de download-claude-docs.sh." >&2
  uso
fi
if ! [[ "$MAX" =~ ^[1-9][0-9]{0,8}$ ]] || [ "$MAX" -le $((RESERVA * 2)) ]; then
  echo "ERROR: el máximo de palabras debe ser un número entero mayor que $((RESERVA * 2)): '$MAX'" >&2
  uso
fi
TROZO=$((MAX - RESERVA))   # máximo de palabras de un trozo, sin encabezados
PKG="$RUN/paquetes"
PARTS="$RUN/_partes"
rm -rf "$PKG" "$PARTS"; mkdir -p "$PKG" "$PARTS"

# Archivos a incluir (sección y ruta ordenadas)
awk -F'\t' 'NR>1 && $5=="OK"{print $2}' "$RUN/manifest.tsv" | sort > "$RUN/incluidos.tsv"
if [ -n "$EXCLUDE" ]; then
  grep -v -E "$EXCLUDE" "$RUN/incluidos.tsv" > "$RUN/tmp" || true
  mv "$RUN/tmp" "$RUN/incluidos.tsv"
fi

# Lista de trozos: etiqueta<TAB>ruta<TAB>palabras
CHUNKS="$RUN/_chunks.tsv"
: > "$CHUNKS"
while IFS= read -r rel; do
  f="$RUN/$rel"
  words=$(wc -w < "$f" | tr -d ' ')
  if [ "$words" -le "$TROZO" ]; then
    printf '%s\t%s\t%s\n' "$rel" "$f" "$words" >> "$CHUNKS"
    continue
  fi
  # Archivo demasiado grande: partir por líneas, cortando antes de un ## cuando ya hay ~80% del límite
  safe=$(echo "$rel" | tr '/' '__')
  awk -v max="$TROZO" -v prefix="$PARTS/$safe.part" '
    function flush() { if (cur != "") close(cur); }
    # Ceros a la izquierda: así el comodín .part*.md ordena bien con 10 o más partes
    function nombre(n) { return sprintf("%s%04d.md", prefix, n) }
    BEGIN { part = 1; acc = 0; cur = nombre(part) }
    {
      w = NF
      if (acc > 0 && acc + w > max) { part++; acc = 0; cur = nombre(part) }
      else if (acc > max * 0.8 && $0 ~ /^## /) { part++; acc = 0; cur = nombre(part) }
      print $0 >> cur
      acc += w
    }
    END { flush() }
  ' "$f"
  n=0
  for p in "$PARTS/$safe".part*.md; do
    n=$((n+1))
    pw=$(wc -w < "$p" | tr -d ' ')
    printf '%s (parte %d)\t%s\t%s\n' "$rel" "$n" "$p" "$pw" >> "$CHUNKS"
  done
done < "$RUN/incluidos.tsv"

# Agrupa trozos en paquetes sin superar MAX palabras, contando los encabezados agregados
{
  echo "# Índice de paquetes"
  echo
  echo "| Paquete | Fuente (parte) | Palabras |"
  echo "|---|---|---|"
} > "$RUN/indice-paquetes.md"

pkg_n=0; pkg_words=0; cur=""
new_pkg() {
  pkg_n=$((pkg_n+1))
  cur="$PKG/$(printf 'claude-docs-%02d.md' "$pkg_n")"
  printf '# Documentación oficial de Claude (paquete %02d)\n\nFuente: https://platform.claude.com/docs/en/\nGenerado (UTC): %s\n\n' "$pkg_n" "$(date -u +%F)" > "$cur"
  pkg_words=$(wc -w < "$cur" | tr -d ' ')
  pkg_files=0
}
new_pkg
while IFS=$'\t' read -r label path words; do
  read -ra lw <<< "$label"
  total=$((words + 3 + ${#lw[@]}))   # 3 = "---", "##" y "ARCHIVO:"
  if [ $((pkg_words + total)) -gt "$MAX" ] && [ "$pkg_files" -gt 0 ]; then
    new_pkg
  fi
  {
    printf '\n\n---\n## ARCHIVO: %s\n\n' "$label"
    cat "$path"
  } >> "$cur"
  printf '| %s | %s | %s |\n' "$(basename "$cur")" "$label" "$words" >> "$RUN/indice-paquetes.md"
  pkg_words=$((pkg_words + total))
  pkg_files=$((pkg_files + 1))
done < "$CHUNKS"

# Comprobación: ningún paquete puede pasar 500.000 palabras
for p in "$PKG"/*.md; do
  w=$(wc -w < "$p" | tr -d ' ')
  if [ "$w" -ge 500000 ]; then echo "ERROR: $(basename "$p") tiene $w palabras (>=500000)"; exit 1; fi
done

# Cambios contra la corrida anterior (si existe), por sha256
# "Anterior" = la corrida con fecha inmediatamente menor (el nombre de la carpeta es la fecha UTC)
CURRENT="$(basename "$RUN")"
PREV=""
for d in "$(dirname "$RUN")"/*/; do
  n="$(basename "$d")"
  if [[ "$n" < "$CURRENT" && -f "${d}manifest.tsv" ]]; then PREV="$d"; fi
done
rm -f "$RUN/cambios.tsv"
if [ -n "$PREV" ]; then
  # Una página con descarga fallida no tiene sha256: se marca ERROR para no confundirla con una eliminada
  awk -F'\t' 'NR>1{print $2"\t"($5=="OK"?$4:"ERROR")}' "${PREV}manifest.tsv" | sort > "$RUN/_prev.tsv"
  awk -F'\t' 'NR>1{print $2"\t"($5=="OK"?$4:"ERROR")}' "$RUN/manifest.tsv" | sort > "$RUN/_now.tsv"
  {
    printf 'estado\tarchivo\n'
    join -t $'\t' -a1 -a2 -e MISSING -o 0,1.2,2.2 "$RUN/_prev.tsv" "$RUN/_now.tsv" | awk -F'\t' '
      $3=="ERROR" {print "ERROR_DESCARGA\t"$1; next}
      $2=="MISSING" || $2=="ERROR" {print "NUEVO\t"$1; next}
      $3=="MISSING" {print "ELIMINADO\t"$1; next}
      $2!=$3 {print "MODIFICADO\t"$1}'
  } > "$RUN/cambios.tsv"
  rm -f "$RUN/_prev.tsv" "$RUN/_now.tsv"
  echo "Cambios vs $(basename "$PREV"): $(($(wc -l < "$RUN/cambios.tsv")-1)) (ver cambios.tsv)"
else
  echo "Sin corrida anterior: no hay cambios que comparar."
fi

rm -rf "$PARTS"

# Guía de la corrida con el prompt de auditoría. No se sobrescribe si ya existe.
if [ ! -f "$RUN/LEEME.md" ]; then
  sed -e "s/__CORRIDA__/$(basename "$RUN")/g" -e "s/__HOY__/$(date +%d\/%m\/%Y | sed 's|/|\\/|g')/g" > "$RUN/LEEME.md" <<'EOF'
# Documentación oficial de Claude para NotebookLM

Corrida: __CORRIDA__ (UTC). Fuente: https://platform.claude.com/llms.txt

## Archivos de esta carpeta

| Archivo | Qué es |
|---|---|
| `paquetes/claude-docs-NN.md` | Paquetes listos para subir a NotebookLM |
| `indice-paquetes.md` | Qué archivo fuente quedó en qué paquete |
| `manifest.tsv` | URL, archivo, bytes, sha256 y estado de cada página |
| `cambios.tsv` | (solo si hay corrida anterior) NUEVO / MODIFICADO / ELIMINADO / ERROR_DESCARGA |

`ERROR_DESCARGA` significa que la página no se pudo bajar: no está en los paquetes, pero tampoco fue eliminada. Vuelve a descargar antes de borrar fuentes en NotebookLM.

## Subir a NotebookLM

1. Abre tu cuaderno (o crea uno: "Claude docs").
2. Sube todos los archivos de `paquetes/` como fuentes de texto/Markdown.
3. Pega el prompt de auditoría en el chat del cuaderno.

## Prompt de auditoría

```text
Eres mi asistente de documentación. Usa solo las fuentes cargadas en este cuaderno. Hoy es __HOY__.

1. Clasifica cada fuente en: (a) oficial de Claude/Anthropic y vigente, (b) oficial pero obsoleta, (c) no oficial o duplicada.
2. Para cada fuente obsoleta, indica título, motivo concreto (modelos, endpoints, SDK, precios o funciones deprecadas o reemplazadas) y la fecha si aparece. Cita el fragmento que lo demuestra.
3. Indica qué temas no están cubiertos por ninguna fuente vigente.
4. Haz un resumen de lo vigente por tema (modelos, API, herramientas, SDK, límites y precios), indicando de qué fuente sale cada dato.
5. No inventes contenido. Si algo no está en las fuentes, dilo.
6. Termina con dos listas: "Fuentes a borrar" y "Fuentes a agregar o actualizar". No borres ni modifiques nada: solo propón.
```

## Borrar las versiones viejas

Hazlo a mano en NotebookLM, después de revisar la lista del prompt. Antes guarda una copia de los paquetes viejos (NotebookLM no tiene deshacer).
EOF
fi

echo "Paquetes: $pkg_n en $PKG (límite $MAX palabras por paquete)"
ERRORES="$(awk -F'\t' 'NR>1 && $5!="OK"{print "  " $2}' "$RUN/manifest.tsv")"
if [ -n "$ERRORES" ]; then
  {
    echo "ATENCIÓN: estas páginas fallaron al descargar y NO están en los paquetes:"
    echo "$ERRORES"
    echo "No borres fuentes antiguas en NotebookLM: vuelve a ejecutar download-claude-docs.sh primero."
  } >&2
fi
