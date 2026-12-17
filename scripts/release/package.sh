#!/usr/bin/env bash
# Sürüm paketleri: dist-release/TechParkHunter-<sürüm>-linux.tar.gz ve -windows.zip
# Kullanım: scripts/release/package.sh <sürüm>   (web/dist önceden derlenmiş olmalı)
# Paket: arka uç (testler hariç), hazır web arayüzü, kurulum/başlatıcı betikleri, belgeler.
# Kişisel veri, .env, veri dizini ve geliştirme notları pakete girmez.
set -euo pipefail
VERSION="${1:?sürüm gerekli, ör. 1.0.0}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT="$ROOT/dist-release"
NAME="TechParkHunter-$VERSION"
cd "$ROOT"
[ -f web/dist/index.html ] || { echo "web/dist yok: önce 'cd web && npx expo export -p web'" >&2; exit 1; }
grep -q '"./_layout.tsx"' web/dist/_expo/static/js/web/entry-*.js || { echo "web/dist eksik derlenmiş" >&2; exit 1; }

STAGE="$(mktemp -d)"
trap 'rm -rf -- "$STAGE"' EXIT
mkdir -p "$STAGE/$NAME" "$OUT"
# Yalnız git'te izlenen dosyalar (gitignore'daki veri ve sırlar zaten dışarıda).
git archive --format=tar HEAD backend scripts/local web/assets README.md AGENTS.md Makefile \
    docs/api_contract.md docs/gelistirme.md | tar -x -C "$STAGE/$NAME"
rm -rf "$STAGE/$NAME/backend/tests"
mkdir -p "$STAGE/$NAME/web"
cp -r web/dist "$STAGE/$NAME/web/dist"
printf '%s\n' "$VERSION" > "$STAGE/$NAME/VERSION"

# Linux: çift tıklanabilir/terminalden kurulum
cat > "$STAGE/$NAME/kur.sh" <<'EOF'
#!/usr/bin/env bash
# TechParkHunter kurulumu (Linux): uv gerekir (https://docs.astral.sh/uv/).
exec bash "$(dirname "$(readlink -f "$0")")/scripts/local/install.sh" "$@"
EOF
chmod +x "$STAGE/$NAME/kur.sh" "$STAGE/$NAME/scripts/local/install.sh" "$STAGE/$NAME/scripts/local/techparkhunter"
tar -C "$STAGE" -czf "$OUT/$NAME-linux.tar.gz" "$NAME"
rm -f "$STAGE/$NAME/kur.sh"

# Windows: Kur.cmd çift tıkla
printf '@echo off\r\nchcp 65001 >nul\r\npowershell -NoProfile -ExecutionPolicy Bypass -File "%%~dp0scripts\\local\\install.ps1" %%*\r\necho.\r\npause\r\n' \
    > "$STAGE/$NAME/Kur.cmd"
(cd "$STAGE" && zip -qr "$OUT/$NAME-windows.zip" "$NAME")

(cd "$OUT" && sha256sum "$NAME-linux.tar.gz" "$NAME-windows.zip" > "$NAME-SHA256SUMS.txt")
ls -la "$OUT"
