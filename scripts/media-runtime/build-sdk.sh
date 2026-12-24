#!/usr/bin/env bash
# Run from the fresh directory produced by windows_media.py prepare.
set -euo pipefail
root="$PWD"
# Upstream version scripts must not pick up the parent application's Git ID.
export GIT_CEILING_DIRECTORIES="$root"
jobs="${JOBS:-4}"
target="x86_64-w64-mingw32-"
libs="$root/deps"
sdk="$root/sdk"
test -f ffmpeg-8.1.4/configure
test ! -e "$sdk"
mkdir -p "$libs/lib/pkgconfig" "$libs/include" "$sdk"
export PKG_CONFIG_LIBDIR="$libs/lib/pkgconfig"
export PKG_CONFIG_PATH="$PKG_CONFIG_LIBDIR"
# MinGW's POSIX driver can append -lpthread after our explicit static flags.
# Give both spellings the same static archive first in the search path.
pthread=$("${target}gcc" -print-file-name=libwinpthread.a)
test -f "$pthread"
cp "$pthread" "$libs/lib/libwinpthread.a"
cp "$pthread" "$libs/lib/libpthread.a"
cp "$("${target}g++" -print-file-name=libstdc++.a)" "$libs/lib/libstdc++.a"
(
  cd zlib-1.3.2
  make -j"$jobs" -f win32/Makefile.gcc PREFIX="$target" libz.a
  cp libz.a "$libs/lib/"
  cp zlib.h zconf.h "$libs/include/"
)
(
  cd openh264-2.7.0
  make -j"$jobs" OS=mingw_nt ARCH=x86_64 CC="${target}gcc" CXX="${target}g++" AR="${target}ar" ASM=nasm PREFIX="$libs" install-static
  # OpenH264 uses C++. Resolve the toolchain runtime statically so no second
  # copy of the compiler DLLs is required on a learner's machine.
  sed -i -e 's/^Libs: .*/Libs: -L${libdir} -lopenh264 -Wl,-Bstatic -lstdc++ -lwinpthread -Wl,-Bdynamic/' "$libs/lib/pkgconfig/openh264.pc"
)
meson setup davbuild dav1d-1.5.5 --prefix="$libs" --libdir=lib --buildtype=release --default-library=static \
  --cross-file=dav1d-1.5.5/package/crossfiles/x86_64-w64-mingw32.meson \
  -Denable_tools=false -Denable_tests=false -Denable_examples=false
meson compile -C davbuild -j "$jobs"
meson install -C davbuild --no-rebuild
meson setup xmlbuild libxml2-2.15.4 --prefix="$libs" --libdir=lib --buildtype=release --default-library=static \
  --cross-file=dav1d-1.5.5/package/crossfiles/x86_64-w64-mingw32.meson \
  -Diconv=disabled -Dpython=disabled -Dmodules=disabled -Dzlib=disabled -Ddocs=disabled
meson compile -C xmlbuild -j "$jobs"
meson install -C xmlbuild --no-rebuild
(
  cd ffmpeg-8.1.4
  ./configure --prefix="$sdk" --target-os=mingw32 --arch=x86_64 --enable-cross-compile \
    --cross-prefix="$target" --pkg-config=pkg-config --pkg-config-flags=--static \
    --enable-shared --disable-static --disable-autodetect --disable-debug --disable-doc \
    --disable-ffplay --disable-gpl --disable-nonfree --disable-version3 \
    --enable-w32threads --enable-schannel --enable-zlib --enable-libopenh264 --enable-libdav1d --enable-libxml2 \
    --extra-cflags="-DLIBXML_STATIC -I$libs/include" --extra-ldflags="-L$libs/lib -static-libgcc -static-libstdc++" \
    --extra-libs="-Wl,-Bstatic -lstdc++ -lwinpthread -Wl,-Bdynamic -lws2_32"
  make -j"$jobs"
  make install
)
cp "$sdk"/bin/*.lib "$sdk/lib/"
mkdir -p toolchain
for package in gcc-mingw-w64-x86-64-posix g++-mingw-w64-x86-64-posix mingw-w64-x86-64-dev mingw-w64-common binutils-mingw-w64-x86-64 nasm meson ninja-build; do
  dpkg-query -W "$package" >>toolchain/versions.txt
  cp -L "/usr/share/doc/$package/copyright" "toolchain/$package-copyright.txt"
done
for file in "$sdk"/bin/*.{dll,exe}; do
  dependencies=$("${target}objdump" -p "$file")
  if grep -Ei 'DLL Name: .*lib(std[c+]+|gcc|winpthread)' <<< "$dependencies"; then
    echo "Unexpected runtime dependency in $file" >&2
    exit 1
  fi
done
