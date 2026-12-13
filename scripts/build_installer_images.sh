#!/usr/bin/env bash
# 설치 프로그램(NSIS) 창에 보이는 그림을 금색 휘장으로 만든다(2026-12-06 사용자 요청).
# - 원본: apps/desktop/build/emblem.png (사용자가 준 금색 휘장, 512×512, 투명 바탕)
# - 결과(저장소에 커밋, 설치본 빌드는 이 파일들을 그대로 씀 — CI에는 ImageMagick이 필요 없다):
#     installerIcon.ico      창 제목 줄·설치 파일·제거 프로그램 아이콘(16~256)
#     installerHeader.bmp    안쪽 화면(설치 대상·폴더·진행) 머리 오른쪽 그림, 150×57
#     installerSidebar.bmp   완료 화면·제거 시작/완료 화면 왼쪽 그림, 164×314
#   BMP는 electron-builder 안내대로 24비트(알파 없음).
# - 프로그램 아이콘(바탕 화면·작업 표시줄, build/icon.ico)은 바꾸지 않는다.
# 필요: ImageMagick 7(magick, Windows는 기본 설치 위치에서도 찾음). 글꼴은 화면과 같은 강한육군체(apps/web/src/assets/fonts/roka).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# Windows(Git Bash)의 magick.exe는 '/c/...' 경로를 읽지 못하므로 'C:/...' 꼴로 바꾼다
command -v cygpath >/dev/null && ROOT="$(cygpath -m "$ROOT")"
OUT="$ROOT/apps/desktop/build"
SRC="$OUT/emblem.png"
FONT="$ROOT/apps/web/src/assets/fonts/roka/RokaB.ttf"
NAVY_TOP='#1F3064'
NAVY_BOTTOM='#111B3A'
GOLD='#C9A54B'
TMP="$(mktemp -d)"; command -v cygpath >/dev/null && TMP="$(cygpath -m "$TMP")"
trap 'rm -rf "$TMP"' EXIT
# ImageMagick 찾기: 'magick'(7) → 기본 설치 위치 → ImageMagick인 'convert'(6)만.
# Windows의 'convert'는 디스크 변환 도구(C:\Windows\System32\convert.exe)일 수 있어 버전 글로 ImageMagick인지 확인한다.
MAGICK="$(command -v magick || true)"
if [ -z "$MAGICK" ]; then
  for d in /c/Program\ Files/ImageMagick-*; do [ -x "$d/magick.exe" ] && MAGICK="$d/magick.exe"; done
fi
if [ -n "$MAGICK" ]; then convert() { "$MAGICK" "$@"; }; identify() { "$MAGICK" identify "$@"; }
elif ! convert -version 2>/dev/null | grep -q ImageMagick; then echo "ImageMagick(magick)이 필요합니다"; exit 1; fi
[ -f "$SRC" ] || { echo "원본 없음: $SRC"; exit 1; }

# 휘장만 남기고(투명 여백 제거) 정사각형으로 맞춘다.
convert "$SRC" -trim +repage "$TMP/trim.png"
SIDE="$(identify -format '%[fx:max(w,h)]' "$TMP/trim.png")"
convert "$TMP/trim.png" -background none -gravity center -extent "${SIDE}x${SIDE}" "$TMP/mark.png"

echo "[1/3] installerIcon.ico"
ICONS=()
for s in 16 24 32 48 64 128 256; do
  # 작은 크기는 줄인 뒤 조금 또렷하게(가장자리 4% 여백).
  if [ "$s" -le 48 ]; then SHARP=(-unsharp 0x0.7+0.9+0.02); else SHARP=(); fi
  convert "$TMP/mark.png" -bordercolor none -border 4% -filter Lanczos -resize "${s}x${s}" "${SHARP[@]}" \
    -define png:color-type=6 "$TMP/i$s.png"
  ICONS+=("$TMP/i$s.png")
done
convert "${ICONS[@]}" "$OUT/installerIcon.ico"

echo "[2/3] installerHeader.bmp (150x57, 흰 바탕 오른쪽에 휘장)"
convert -size 150x57 xc:white \
  \( "$TMP/mark.png" -filter Lanczos -resize 47x47 \) -gravity east -geometry +8+0 -composite \
  -alpha off -type TrueColor -define bmp:format=bmp3 "BMP3:$OUT/installerHeader.bmp"

echo "[3/3] installerSidebar.bmp (164x314, 남색 바탕에 휘장과 이름)"
convert -size 164x314 "gradient:$NAVY_TOP-$NAVY_BOTTOM" \
  \( "$TMP/mark.png" -filter Lanczos -resize 122x122 \) -gravity north -geometry +0+62 -composite \
  -fill "$GOLD" -draw 'rectangle 62,206 101,206' \
  -font "$FONT" -fill white -pointsize 15 -gravity north -annotate +0+220 '징계업무보조 AI' \
  -alpha off -type TrueColor -define bmp:format=bmp3 "BMP3:$OUT/installerSidebar.bmp"

identify "$OUT/installerIcon.ico" "$OUT/installerHeader.bmp" "$OUT/installerSidebar.bmp"
