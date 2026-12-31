#!/bin/bash
# Compiles the GTK 3 and GTK 4 themes (needs sassc and rsvg-convert).
set -euo pipefail
cd "$(dirname "$0")"
out=../../theme/Orion
sassc -t expanded 3/orion.scss $out/gtk-3.0/gtk.css
cp $out/gtk-3.0/gtk.css $out/gtk-3.0/gtk-dark.css
sassc -t expanded 4/orion.scss $out/gtk-4.0/gtk.css
cp $out/gtk-4.0/gtk.css $out/gtk-4.0/gtk-dark.css

# the drops that hold a text selection on a touch screen
handle() {
  local path
  case $1 in
    start*) path='M19 1V13.500A8.500 8.500 0 1 1 10.500 5H15A4 4 0 0 0 19 1Z' ;;
    end*) path='M1 1V13.500A8.500 8.500 0 1 0 9.500 5H5A4 4 0 0 1 1 1Z' ;;
    cursor*) path='M10 1.200L15.800 8.200A7.600 7.600 0 1 1 4.200 8.200Z' ;;
  esac
  printf '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="24" viewBox="0 0 20 24"><path d="%s" fill="%s" stroke="#0c0c0f" stroke-width="1"/></svg>' "$path" "$2" > "$tmp/$1.svg"
  local d
  for d in 3 4; do
    rsvg-convert -w 20 -h 24 "$tmp/$1.svg" -o "$out/gtk-$d.0/assets/text-select-$1.png"
    rsvg-convert -w 40 -h 48 "$tmp/$1.svg" -o "$out/gtk-$d.0/assets/text-select-$1@2.png"
  done
}
tmp=$(mktemp -d)
for side in start end cursor; do
  handle $side-dark '#a8ccd8'; handle $side-hover-dark '#c4dee7'; handle $side-active-dark '#f4f4f5'
done
rm -f "$tmp"/*.svg; rmdir "$tmp"
for css in "$out"/gtk-?.0/gtk.css; do echo "$(wc -l < "$css") lines  $css"; done
