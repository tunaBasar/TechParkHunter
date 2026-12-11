#!/usr/bin/env bash
# Kullanım: TPH_SSH=ubuntu@IP TPH_SSH_KEY=~/.ssh/anahtar deploy/publish_apk.sh <apk_yolu> <sürüm> "<notlar>"
# Tek APK: deploy/apk/ altına koyar, latest.json yazar, techparkhunter.apk ve eski bağlantılar için
# bildirimli.apk aynı dosyaya işaret eder. En fazla 3 eski sürüm tutar.
set -euo pipefail

[ "${1:-}" != "--notify-only" ] || { echo "--notify-only kalktı, artık tek APK var." >&2; exit 2; }
: "${TPH_SSH:?TPH_SSH gerekli (örn. ubuntu@1.2.3.4)}"
[ $# -ge 2 ] || { echo "Kullanım: $0 <apk_yolu> <sürüm> \"<notlar>\"" >&2; exit 2; }
[ $# -le 3 ] || { echo "4. argüman kalktı, artık tek APK var." >&2; exit 2; }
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

printf '%s' "$NOTES" | "${SSH[@]}" "$TPH_SSH" "cd ~/techparkhunter/deploy/apk && python3 -c '
import json, sys, datetime
v = sys.argv[1]
d = {\"version\": v, \"apk_url\": \"/indir/techparkhunter-\" + v + \".apk\", \"notes\": sys.stdin.read(),
     \"published_at\": datetime.datetime.now(datetime.timezone.utc).isoformat()}
json.dump(d, open(\"latest.json\", \"w\"), ensure_ascii=False)
' '$VERSION' && ln -sfn '$NAME' techparkhunter.apk && ln -sfn '$NAME' bildirimli.apk && ls -1t techparkhunter-*.apk | tail -n +5 | xargs -r rm -f --"

echo "Yayınlandı: /indir/$NAME (sürüm $VERSION), sabit adres: /indir/techparkhunter.apk"
