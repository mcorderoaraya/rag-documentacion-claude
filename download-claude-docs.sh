#!/usr/bin/env bash
# Descarga la documentación oficial de Claude (versión en inglés) en Markdown.
# Fuente: https://platform.claude.com/llms.txt (índice oficial).
# Uso: bash download-claude-docs.sh [carpeta_salida]
set -euo pipefail

OUT="${1:-claude-docs}"
INDEX_URL="https://platform.claude.com/llms.txt"
PREFIX="https://platform.claude.com/docs/en/"
STAMP="$(date -u +%Y-%m-%dT%H-%M-%SZ)"
RUN_DIR="$OUT/$STAMP"

mkdir -p "$RUN_DIR/en"
INDEX="$RUN_DIR/llms.txt"
curl -fsSL "$INDEX_URL" -o "$INDEX"

# Solo páginas .md en inglés
grep -oE 'https://[^ )]+\.md' "$INDEX" | grep "^$PREFIX" | sort -u > "$RUN_DIR/urls.txt"
COUNT="$(wc -l < "$RUN_DIR/urls.txt" | tr -d ' ')"
echo "Páginas a descargar: $COUNT"

download_one() {
  url="$1"; base="$2"
  rel="${url#$PREFIX}"              # ej: agents-and-tools/agent-skills/overview.md
  dest="$base/en/$rel"
  mkdir -p "$(dirname "$dest")"
  if curl -fsSL --retry 3 --retry-delay 2 "$url" -o "$dest"; then
    printf '%s\t%s\tOK\n' "$url" "$rel"
  else
    rm -f "$dest"
    printf '%s\t%s\tERROR\n' "$url" "$rel"
  fi
}
export -f download_one
export PREFIX

xargs -P 8 -I{} bash -c 'download_one "$@"' _ {} "$RUN_DIR" < "$RUN_DIR/urls.txt" > "$RUN_DIR/resultados.tsv"

# Manifiesto: url, archivo, tamaño, sha256, estado
MANIFEST="$RUN_DIR/manifest.tsv"
printf 'url\tarchivo\tbytes\tsha256\testado\tdescargado_utc\n' > "$MANIFEST"
while IFS=$'\t' read -r url rel status; do
  f="$RUN_DIR/en/$rel"
  if [ -f "$f" ]; then
    bytes="$(wc -c < "$f" | tr -d ' ')"
    sha="$(sha256sum "$f" | cut -d' ' -f1)"
  else
    bytes=0; sha=""
  fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$url" "en/$rel" "$bytes" "$sha" "$status" "$STAMP" >> "$MANIFEST"
done < "$RUN_DIR/resultados.tsv"

OK="$(grep -c 'OK$' "$RUN_DIR/resultados.tsv" || true)"
ERR="$(grep -c 'ERROR$' "$RUN_DIR/resultados.tsv" || true)"
echo "Listo: $OK OK, $ERR con error. Carpeta: $RUN_DIR"
if [ "$ERR" -gt 0 ]; then
  echo "ATENCIÓN: la descarga quedó incompleta. Vuelve a ejecutar este script antes de actualizar NotebookLM." >&2
  echo "Revisar errores: grep ERROR \"$RUN_DIR/manifest.tsv\"" >&2
  exit 1
fi
