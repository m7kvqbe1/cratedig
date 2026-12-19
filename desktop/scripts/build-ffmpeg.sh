#!/bin/sh
set -eu

ffmpeg_version=8.1.4
ffmpeg_sha256=8155bdaf6640bfcec206d543a152832d1737a225eb64edf7d9e4f912f0f04bac
lame_version=3.100
lame_sha256=ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e
macos=15.0

repo=$(cd "$(dirname "$0")/../.." && pwd)
out=${1:-$repo/desktop/build/ffmpeg}
key=$(shasum -a 256 "$0" | cut -c1-16)

if [ -x "$out/ffmpeg" ] && [ -x "$out/ffprobe" ] && [ "$(cat "$out/key" 2> /dev/null)" = "$key" ]; then
  exit 0
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
jobs=$(sysctl -n hw.ncpu)
export MACOSX_DEPLOYMENT_TARGET="$macos"

lame_source="lame-$lame_version.tar.gz"
ffmpeg_source="ffmpeg-$ffmpeg_version.tar.xz"

fetch() {
  curl --fail --silent --show-error --location --retry 3 --output "$work/$1" "$2"
  if ! echo "$3  $work/$1" | shasum -a 256 --check --status; then
    echo "$1 doesn't match its pinned checksum" >&2
    exit 1
  fi
  tar -xf "$work/$1" -C "$work"
}

fetch "$lame_source" "https://downloads.sourceforge.net/project/lame/lame/$lame_version/$lame_source" "$lame_sha256"
fetch "$ffmpeg_source" "https://ffmpeg.org/releases/$ffmpeg_source" "$ffmpeg_sha256"

cd "$work/lame-$lame_version"
sed -i '' -e '/lame_init_old/d' -e '/^hip_/d' -e '/^lame_decode/d' include/libmp3lame.sym
./configure --quiet --prefix="$work/lame" --enable-shared --enable-static --disable-frontend --disable-decoder \
  --disable-dependency-tracking --disable-gtktest
make --silent -j"$jobs" install
mv "$work/lame/lib/libmp3lame.0.dylib" "$work/"
rm -f "$work/lame/lib/libmp3lame.dylib"

cd "$work/ffmpeg-$ffmpeg_version"
./configure \
  --cc=clang \
  --extra-cflags="-I../lame/include -mmacosx-version-min=$macos" \
  --extra-ldflags="-L../lame/lib -mmacosx-version-min=$macos" \
  --disable-gpl \
  --disable-nonfree \
  --disable-version3 \
  --disable-shared \
  --enable-static \
  --disable-everything \
  --disable-autodetect \
  --disable-network \
  --disable-doc \
  --disable-debug \
  --disable-ffplay \
  --enable-libmp3lame \
  --enable-protocol=fd,file,pipe \
  --enable-indev=lavfi \
  --enable-demuxer=aac,aiff,caf,flac,image2,mov,mp3,ogg,pcm_f32le,wav \
  --enable-decoder=aac,alac,flac,mjpeg,mp3,mp3float,opus,vorbis,wrapped_avframe,'pcm_*' \
  --enable-parser=aac,flac,mjpeg,mpegaudio,opus,vorbis \
  --enable-encoder=aac,alac,flac,libmp3lame,mjpeg,'pcm_*' \
  --enable-muxer=aiff,flac,image2,ipod,mp3,null,pcm_f32le,pcm_s16le,wav \
  --enable-filter=aevalsrc,aformat,anull,anullsrc,aresample,atrim,color,format,null,scale,trim
make -j"$jobs"

rm -rf "$out"
mkdir -p "$out/licences/ffmpeg" "$out/licences/lame"
install -m 0755 ffmpeg ffprobe "$work/libmp3lame.0.dylib" "$out/"
install -m 0644 COPYING.LGPLv2.1 LICENSE.md "$out/licences/ffmpeg/"
install -m 0644 "$work/lame-$lame_version/COPYING" "$work/lame-$lame_version/LICENSE" "$out/licences/lame/"
install -m 0644 "$work/$ffmpeg_source" "$work/$lame_source" "$out/"
echo "$key" > "$out/key"
