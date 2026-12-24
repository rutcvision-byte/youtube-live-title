#!/bin/bash
# 사용법: 터미널에서
#   curl -fsSL https://rutcvision-byte.github.io/youtube-live-title/mac/install.sh | bash
set -e
DIR="$HOME/Library/Application Support/JochanNotify"
LABEL=com.immanuel.jochan-notify
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
mkdir -p "$DIR" "$HOME/Library/LaunchAgents"
rm -f "$DIR/send-jochan.sh" "$DIR/.notify_to"   # 이전 iMessage 방식 정리
curl -fsSL "https://rutcvision-byte.github.io/youtube-live-title/mac/notify.sh?t=$(date +%s)" -o "$DIR/notify.sh"
chmod +x "$DIR/notify.sh"
[ -s "$DIR/key" ] || (umask 077; openssl rand -hex 32 > "$DIR/key")   # 조찬당회 링크를 잠그는 암호. 이 맥과 GitHub 비밀값에만 둠
chmod 600 "$DIR/key"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$DIR/notify.sh</string></array>
  <key>StartInterval</key><integer>600</integer>
  <key>StandardOutPath</key><string>$DIR/log.txt</string>
  <key>StandardErrorPath</key><string>$DIR/log.txt</string>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
touch "$DIR/.test"
launchctl kickstart -k "gui/$(id -u)/$LABEL"
echo '설치 완료. "미리 알림을 제어하려고 합니다" 창이 뜨면 [허용]을 눌러 주세요. 1분 뒤 시험 알림이 울리면 끝이에요.'
if tr -d '\n' < "$DIR/key" | pbcopy 2>/dev/null; then
  echo '조찬당회 링크 암호를 복사해 두었어요 (화면에는 보이지 않아요). GitHub 비밀값 JOCHAN_KEY에 붙여 넣으세요:'
  echo 'https://github.com/rutcvision-byte/youtube-live-title/settings/secrets/actions/new'
fi
