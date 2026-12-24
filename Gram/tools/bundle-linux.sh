#!/bin/bash
# Собирает папку «программа + Qt + tdjson + нужные библиотеки» для Linux: ничего ставить в систему не нужно.
# Запуск: bundle-linux.sh <GhostShellGram> <libtdjson.so> <каталог-результата>
set -euo pipefail
EXE="$1"; TD="$2"; OUT="$3"
QTPLUG="${QT_PLUGIN_DIR:-$(qmake6 -query QT_INSTALL_PLUGINS 2>/dev/null || echo /usr/lib/x86_64-linux-gnu/qt6/plugins)}"
rm -rf "$OUT"; mkdir -p "$OUT/lib" "$OUT/plugins/platforms" "$OUT/plugins/imageformats" "$OUT/plugins/platforminputcontexts" "$OUT/plugins/xcbglintegrations" "$OUT/plugins/platformthemes"
cp "$EXE" "$OUT/GhostShellGram.bin"
cp "$TD" "$OUT/lib/libtdjson.so"
for p in platforms/libqxcb.so platforms/libqoffscreen.so imageformats/libqjpeg.so imageformats/libqwebp.so imageformats/libqgif.so imageformats/libqico.so \
         platforminputcontexts/libcomposeplatforminputcontextplugin.so platforminputcontexts/libibusplatforminputcontextplugin.so \
         xcbglintegrations/libqxcb-glx-integration.so xcbglintegrations/libqxcb-egl-integration.so; do
  [ -f "$QTPLUG/$p" ] && cp "$QTPLUG/$p" "$OUT/plugins/$p" || echo "нет плагина $p (пропускаю)"
done
# библиотеки, от которых зависят программа и плагины (кроме системных: glibc, видеодрайверы, шрифты, стандартная библиотека C++)
SKIP='/(ld-linux|libc|libm|libdl|librt|libpthread|libresolv|libutil|libGL|libGLX|libOpenGL|libEGL|libgbm|libdrm|libstdc\+\+|libgcc_s|libfontconfig|libfreetype|libnss|libnsl)[.-]'
collect() {
  ldd "$1" 2>/dev/null | awk '/=> \//{print $3}' | while read -r lib; do
    [[ "$lib" =~ $SKIP ]] && continue
    b=$(basename "$lib")
    if [ ! -f "$OUT/lib/$b" ]; then cp -L "$lib" "$OUT/lib/$b"; collect "$lib"; fi
  done
}
collect "$OUT/GhostShellGram.bin"
collect "$OUT/lib/libtdjson.so"
find "$OUT/plugins" -name '*.so' | while read -r so; do collect "$so"; done
cat > "$OUT/GhostShellGram" <<'WRAP'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
export LD_LIBRARY_PATH="$HERE/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export QT_PLUGIN_PATH="$HERE/plugins"
export QT_QPA_PLATFORM_PLUGIN_PATH="$HERE/plugins/platforms"
[ -z "$QT_QPA_PLATFORM" ] && [ -z "$DISPLAY" ] && [ -n "$WAYLAND_DISPLAY" ] && export QT_QPA_PLATFORM=xcb
exec "$HERE/GhostShellGram.bin" "$@"
WRAP
chmod +x "$OUT/GhostShellGram"
strip --strip-unneeded "$OUT/GhostShellGram.bin" "$OUT"/lib/*.so* 2>/dev/null || true
du -sh "$OUT"
