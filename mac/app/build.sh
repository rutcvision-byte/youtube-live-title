#!/bin/bash
# 맥에서 실행하면 "Immanuel Studio.app"을 만들어 ~/Applications에 넣음
set -euo pipefail
cd "$(dirname "$0")"
T="$(mktemp -d)"; A="$T/Immanuel Studio.app"; DEST="$HOME/Applications/Immanuel Studio.app"
mkdir -p "$A/Contents/MacOS" "$A/Contents/Resources" "$T/i.iconset" "$HOME/Applications"
swiftc -O -swift-version 5 main.swift -o "$A/Contents/MacOS/ImmanuelStudio" -framework Cocoa -framework WebKit
for s in 16 32 128 256 512; do
  sips -z $s $s icon-onair.png --out "$T/i.iconset/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) icon-onair.png --out "$T/i.iconset/icon_${s}x${s}@2x.png" >/dev/null
done
cp icon-onair.png icon-play.png "$A/Contents/Resources/"
iconutil -c icns "$T/i.iconset" -o "$A/Contents/Resources/icon.icns"
cat > "$A/Contents/Info.plist" <<'P'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Immanuel Studio</string>
  <key>CFBundleDisplayName</key><string>Immanuel Studio</string>
  <key>CFBundleIdentifier</key><string>local.immanuel.studio</string>
  <key>CFBundleExecutable</key><string>ImmanuelStudio</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
P
codesign --force -s - "$A"
rm -rf "$DEST"; ditto "$A" "$DEST"
echo "만들었습니다: $DEST"
