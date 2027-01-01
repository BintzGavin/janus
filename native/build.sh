#!/bin/sh
# Build the optional Linux C11 client from this source checkout; no network.
set -eu
[ "$#" = 1 ] || { echo 'usage: sh native/build.sh NEW_OUTPUT_DIRECTORY' >&2; exit 64; }
root=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
mkdir -m 700 -- "$1"
out=$(CDPATH='' cd -- "$1" && pwd)
cc=${CC:-gcc}; cxx=${CXX:-g++}
"$cc" -std=c11 -O2 -fPIC -c "$root/wire.c" -o "$out/wire.o"
"$cxx" -std=c++17 -O2 -fPIC -pthread -I"$root" -c "$root/client.cpp" -o "$out/client.o"
"$cxx" -pthread -shared -Wl,-soname,libjanus_local.so.1 -Wl,--version-script,"$root/api.map" "$out/client.o" "$out/wire.o" -o "$out/libjanus_local.so.1"
cp -- "$root/janus.h" "$root/janus.hpp" "$out/"
rm -- "$out/client.o" "$out/wire.o"
printf 'Built %s\n' "$out/libjanus_local.so.1"
