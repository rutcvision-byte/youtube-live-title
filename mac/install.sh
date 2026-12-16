#!/bin/bash
# 사용법: 터미널에서
#   curl -fsSL https://rutcvision-byte.github.io/youtube-live-title/mac/install.sh | bash -s -- "내 아이메시지 주소"
set -e
TO="$1"
[ -n "$TO" ] || { echo '받을 주소(전화번호나 Apple 계정 이메일)를 뒤에 붙여 주세요.'; exit 1; }
DIR="$HOME/Library/Application Support/JochanNotify"
LABEL=com.immanuel.jochan-notify
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
mkdir -p "$DIR" "$HOME/Library/LaunchAgents"
curl -fsSL "https://rutcvision-byte.github.io/youtube-live-title/mac/send-jochan.sh?t=$(date +%s)" -o "$DIR/send-jochan.sh"
chmod +x "$DIR/send-jochan.sh"
printf '%s\n' "$TO" > "$DIR/.notify_to"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$DIR/send-jochan.sh</string></array>
  <key>StartCalendarInterval</key><array>
    <dict><key>Weekday</key><integer>6</integer><key>Hour</key><integer>22</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Weekday</key><integer>6</integer><key>Hour</key><integer>23</integer><key>Minute</key><integer>30</integer></dict>
  </array>
  <key>StandardOutPath</key><string>$DIR/log.txt</string>
  <key>StandardErrorPath</key><string>$DIR/log.txt</string>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
touch "$DIR/.test"
launchctl kickstart -k "gui/$(id -u)/$LABEL"
echo '설치 완료. "메시지를 제어하려고 합니다" 창이 뜨면 [허용]을 눌러 주세요. 시험 메시지가 오면 끝이에요.'
