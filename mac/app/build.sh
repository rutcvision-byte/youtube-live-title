#!/bin/bash
# 맥에서 실행하면 "Immanuel Studio.app"을 만들어 ~/Applications에 넣음
set -euo pipefail
cd "$(dirname "$0")"
T="$(mktemp -d)"; A="$T/Immanuel Studio.app"; DEST="${DEST:-$HOME/Applications/Immanuel Studio.app}"
mkdir -p "$A/Contents/MacOS" "$A/Contents/Resources" "$T/i.iconset" "$(dirname "$DEST")"
swiftc -O -swift-version 5 main.swift -o "$A/Contents/MacOS/ImmanuelStudio" -framework Cocoa -framework WebKit -framework ScreenCaptureKit -framework AVFoundation
# 아이콘: 애플 Icon Composer 형식(.icon)으로 만들어 Xcode의 actool로 묶음. 크기, 둥근 모서리, 그림자, 빛 반사는 맥이 그림
icon() {  # 이름, 빛 반사(true/false), 층(위에서 아래로 "그림:유리")
  local n="$1" sp="$2" g="" l; shift 2
  mkdir -p "$T/$n.icon/Assets"
  for l in "$@"; do
    cp "icon-src/${l%%:*}.png" "$T/$n.icon/Assets/"
    g="$g${g:+,}{\"layers\":[{\"image-name\":\"${l%%:*}.png\",\"name\":\"${l%%:*}\",\"glass\":${l##*:}}],\"shadow\":{\"kind\":\"$([ "${l##*:}" = true ] && echo neutral || echo none)\",\"opacity\":0.5},\"specular\":$sp,\"translucency\":{\"enabled\":false,\"value\":0.5}}"
  done
  echo "{\"fill\":\"automatic\",\"groups\":[$g],\"supported-platforms\":{\"squares\":[\"macOS\"]}}" > "$T/$n.icon/icon.json"
}
pack() {  # 이름, 넣을 폴더
  xcrun actool "$T/$1.icon" --compile "$2" --app-icon "$1" --platform macosx --minimum-deployment-target 13.0 \
    --output-partial-info-plist "$T/$1.plist" --errors --warnings >"$T/$1.log" || { cat "$T/$1.log"; return 1; }
  [ -f "$2/Assets.car" ] && [ -f "$2/$1.icns" ] || { cat "$T/$1.log"; return 1; }
}
icon onair false onair:false
icon play true play-front:true play-back:false
pack onair "$A/Contents/Resources"
# 재생 아이콘은 임시 앱에 넣고, 맥이 그려 준 그림을 크기별로 뽑아 icns로 넣음 (맥에는 앱 안의 아이콘을 바꿔 고르는 기능이 없음)
H="$T/play.app"; mkdir -p "$H/Contents/MacOS" "$H/Contents/Resources"
pack play "$H/Contents/Resources"
cp /usr/bin/true "$H/Contents/MacOS/x"
cat > "$H/Contents/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>local.immanuel.studio.icon$RANDOM</string>
  <key>CFBundleExecutable</key><string>x</string><key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleIconFile</key><string>play</string><key>CFBundleIconName</key><string>play</string>
</dict></plist>
P
cat > "$T/draw.swift" <<'W'
import Cocoa
let a = CommandLine.arguments, g = NSWorkspace.shared.icon(forFile: a[1])
for pt in [16, 32, 128, 256, 512] { for k in [1, 2] {
    let r = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pt * k, pixelsHigh: pt * k, bitsPerSample: 8, samplesPerPixel: 4,
                             hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    r.size = NSSize(width: pt, height: pt)
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: r)
    g.draw(in: NSRect(x: 0, y: 0, width: pt, height: pt))
    try! r.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "\(a[2])/icon_\(pt)x\(pt)\(k == 2 ? "@2x" : "").png"))
} }
W
swiftc "$T/draw.swift" -o "$T/draw" -framework Cocoa
"$T/draw" "$H" "$T/i.iconset"
iconutil -c icns "$T/i.iconset" -o "$A/Contents/Resources/icon-play.icns"
cat > "$A/Contents/Info.plist" <<'P'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Immanuel Studio</string>
  <key>CFBundleDisplayName</key><string>Immanuel Studio</string>
  <key>CFBundleIdentifier</key><string>local.immanuel.studio</string>
  <key>CFBundleExecutable</key><string>ImmanuelStudio</string>
  <key>CFBundleIconFile</key><string>onair</string>
  <key>CFBundleIconName</key><string>onair</string>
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
