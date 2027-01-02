#!/bin/sh
# Assemble a local, relocatable SDK prefix; no global install or downloads.
set -eu
[ "$#" = 1 ] || { echo 'usage: sh native/sdk-build.sh NEW_PREFIX_DIRECTORY' >&2; exit 64; }
root=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
mkdir -m 700 -- "$1"
prefix=$(CDPATH='' cd -- "$1" && pwd)
sh "$root/build.sh" "$prefix/.build"
mkdir -p "$prefix/include/janus" "$prefix/lib/pkgconfig" "$prefix/share/doc/janus"
mv -- "$prefix/.build/libjanus_local.so.1" "$prefix/lib/"
ln -s libjanus_local.so.1 "$prefix/lib/libjanus_local.so"
mv -- "$prefix/.build/janus.h" "$prefix/.build/janus.hpp" "$prefix/include/janus/"
cp -- "$root/storage_handler.hpp" "$root/value.hpp" "$prefix/include/janus/"
cp -- "$root/../LICENSE" "$root/../NOTICE" "$prefix/share/doc/janus/"
rmdir -- "$prefix/.build"
cat > "$prefix/lib/pkgconfig/janus-local.pc" <<'PC'
prefix=${pcfiledir}/../..
libdir=${prefix}/lib
includedir=${prefix}/include/janus

Name: janus-local
Description: Janus local C11 and C++17 client ABI
Version: 1
Libs: -L${libdir} -ljanus_local
Cflags: -I${includedir}
PC
cat > "$prefix/lib/pkgconfig/janus-storage.pc" <<'PC'
prefix=${pcfiledir}/../..
includedir=${prefix}/include/janus

Name: janus-storage
Description: Janus C++17 header-only application storage wire
Version: 1
Cflags: -I${includedir}
PC
printf 'Local SDK prefix: %s\n' "$prefix"
