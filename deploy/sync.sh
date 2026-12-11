#!/usr/bin/env bash
# Kullanım: TPH_SSH=ubuntu@IP TPH_SSH_KEY=~/.ssh/anahtar deploy/sync.sh
# Commit'lenmiş HEAD'i + derlenmiş arayüzü sunucuya gönderir ve compose'u günceller.
set -euo pipefail

: "${TPH_SSH:?TPH_SSH gerekli (örn. ubuntu@1.2.3.4)}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
KEY="${TPH_SSH_KEY:-}"
KEY="${KEY/#\~/$HOME}"
SSH_OPTS=()
[ -n "$KEY" ] && SSH_OPTS=(-i "$KEY")
SSH=(ssh "${SSH_OPTS[@]}")

if [ -n "$(git status --porcelain)" ]; then
  echo "UYARI: çalışma ağacı kirli. Yalnızca commit'lenmiş HEAD gönderilir; commit edilmemiş değişiklikler gitmez." >&2
fi

echo "==> Web arayüzü derleniyor (mobile/, Expo web)"
# Çalışma ağacından değil HEAD'den derlenir (commit'siz değişiklikler yayına girmez).
[ -d mobile/node_modules ] || (cd mobile && npm ci)
BUILD_TMP="$(mktemp -d)"
trap 'rm -rf "$BUILD_TMP"' EXIT
git archive --format=tar HEAD mobile | tar -x -C "$BUILD_TMP"
ln -s "$ROOT/mobile/node_modules" "$BUILD_TMP/mobile/node_modules"
(
  cd "$BUILD_TMP/mobile"
  # --clear: Metro önbelleği eski geçici dizinin yolunu tutarsa paket rotasız çıkar ("No routes found").
  npx expo export -p web --output-dir dist --clear
  grep -lqF '"./_layout.tsx"' dist/_expo/static/js/web/entry-*.js || { echo "Web paketinde rotalar yok, yayın durduruldu." >&2; exit 1; }
)
DIST="$BUILD_TMP/mobile/dist"

echo "==> Kaynak gönderiliyor (git archive HEAD)"
git archive --format=tar HEAD | "${SSH[@]}" "$TPH_SSH" 'mkdir -p ~/techparkhunter && tar -x -C ~/techparkhunter'

echo "==> PWA gönderiliyor (rsync)"
"${SSH[@]}" "$TPH_SSH" 'mkdir -p ~/techparkhunter/deploy/pwa'
rsync -az --delete -e "${SSH[*]}" "$DIST/" "$TPH_SSH:techparkhunter/deploy/pwa/"

echo "==> docker compose up -d --build"
"${SSH[@]}" "$TPH_SSH" 'cd ~/techparkhunter/deploy && docker compose up -d --build && docker compose ps'

echo "==> Sağlık kontrolü"
DOMAIN="$("${SSH[@]}" "$TPH_SSH" "grep -E '^DOMAIN=' ~/techparkhunter/deploy/.env | head -1 | cut -d= -f2-" | tr -d '\r"' || true)"
if [ -n "$DOMAIN" ]; then
  for i in 1 2 3 4 5 6; do
    if curl -fsS "https://$DOMAIN/health"; then echo; echo "Tamam: https://$DOMAIN"; exit 0; fi
    sleep 10
  done
  echo "Sağlık kontrolü başarısız: sunucuda 'docker compose logs caddy api' bak." >&2
  exit 1
else
  echo "deploy/.env içinde DOMAIN bulunamadı; docker compose ps çıktısına bak." >&2
fi
