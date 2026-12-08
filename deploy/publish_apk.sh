#!/usr/bin/env bash
# Kullanım: TPH_SSH=ubuntu@IP TPH_SSH_KEY=~/.ssh/anahtar deploy/publish_apk.sh <apk_yolu> <sürüm> "<notlar>"
# APK'yı sunucuda deploy/apk/ altına koyar, latest.json yazar, en fazla 3 eski sürüm tutar.
set -euo pipefail

: "${TPH_SSH:?TPH_SSH gerekli (örn. ubuntu@1.2.3.4)}"
[ $# -ge 2 ] || { echo "Kullanım: $0 <apk_yolu> <sürüm> \"<notlar>\"" >&2; exit 2; }
APK="$1"; VERSION="$2"; NOTES="${3:-}"
[ -f "$APK" ] || { echo "APK bulunamadı: $APK" >&2; exit 1; }
[[ "$VERSION" =~ ^[0-9A-Za-z._-]+$ ]] || { echo "Geçersiz sürüm: $VERSION" >&2; exit 1; }

KEY="${TPH_SSH_KEY:-}"
KEY="${KEY/#\~/$HOME}"
SSH_OPTS=()
[ -n "$KEY" ] && SSH_OPTS=(-i "$KEY")
SSH=(ssh "${SSH_OPTS[@]}")
NAME="techparkhunter-$VERSION.apk"

"${SSH[@]}" "$TPH_SSH" 'mkdir -p ~/techparkhunter/deploy/apk'
rsync -az -e "${SSH[*]}" "$APK" "$TPH_SSH:techparkhunter/deploy/apk/$NAME"

# latest.json'u JSON güvenli üret (notlar stdin'den geçer)
printf '%s' "$NOTES" | "${SSH[@]}" "$TPH_SSH" "cd ~/techparkhunter/deploy/apk && python3 -c '
import json, sys, datetime
v = sys.argv[1]
json.dump({\"version\": v, \"apk_url\": \"/indir/techparkhunter-\" + v + \".apk\", \"notes\": sys.stdin.read(),
           \"published_at\": datetime.datetime.now(datetime.timezone.utc).isoformat()},
          open(\"latest.json\", \"w\"), ensure_ascii=False)
' '$VERSION' && ln -sfn '$NAME' techparkhunter.apk && ls -1t techparkhunter-*.apk | tail -n +5 | xargs -r rm -f --"

echo "Yayınlandı: /indir/$NAME (sürüm $VERSION), sabit adres: /indir/techparkhunter.apk"
