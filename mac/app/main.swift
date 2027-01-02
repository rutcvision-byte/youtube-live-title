// 임마누엘교회 유튜브 앱을 담는 맥 전용 창. 크기 고정, 열 때마다 모니터 한가운데.
import Cocoa
import WebKit
import ScreenCaptureKit

let home = URL(string: "https://rutcvision-byte.github.io/youtube-live-title/")!
let frameSize = NSSize(width: 2097, height: 1191)  // 정해 둔 창 크기

// 창 맨 위 12픽셀: 끌어서 옮기기(전체 화면에서는 움직이지 않음). 보이는 단추(위 32픽셀, 왼쪽 80픽셀)를 벗어나면 다시 숨김
final class Strip: NSView {
    var show: ((Bool) -> Void)?
    private var timer: Timer?
    override var mouseDownCanMoveWindow: Bool { true }
    override func mouseDown(with e: NSEvent) { window?.performDrag(with: e) }
    override func updateTrackingAreas() {
        super.updateTrackingAreas(); trackingAreas.forEach(removeTrackingArea)
        addTrackingArea(NSTrackingArea(rect: bounds, options: [.mouseEnteredAndExited, .activeAlways], owner: self))
    }
    override func mouseEntered(with e: NSEvent) {
        show?(true); timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 0.4, repeats: true) { [weak self] t in
            guard let self = self, let w = self.window else { t.invalidate(); return }
            let m = NSEvent.mouseLocation, f = w.frame, top = f.maxY - m.y
            let inside = m.x >= f.minX && m.x <= f.maxX && top >= 0 && (top <= 12 || (top <= 32 && m.x - f.minX <= 80))
            if !inside { self.show?(false); t.invalidate() }
        }
    }
}

// 마우스를 누른 순간을 기억해 두었다가, 화면이 "여기는 카본"이라고 알리면 창을 옮김
final class Web: WKWebView {
    var down: NSEvent?
    override func mouseDown(with e: NSEvent) { down = e; super.mouseDown(with: e) }
}

// 좌우 소리 크기 재기: 화면의 "Weea Live"에서 소리를 켠 동안만 맥에서 나는 소리를 받아 크기만 계산함. 녹음하거나 저장하지 않음
final class Meter: NSObject, SCStreamOutput, SCStreamDelegate {
    var level: ((Float, Float) -> Void)?
    var failed: (() -> Void)?
    private var stream: SCStream?
    private var want = false, starting = false, asked = false
    private var last = 0.0, peak: [Float] = [0, 0]  // peak: 지난번에 알린 뒤로 가장 컸던 값. queue에서만 씀
    private let queue = DispatchQueue(label: "local.immanuel.studio.meter")

    func start() {
        want = true
        guard stream == nil, !starting else { return }
        // 권한이 없으면 맥에 허용 창을 한 번 띄워 달라고 함(이때 설정의 목록에도 올라감). 허용한 뒤에는 앱을 다시 열어야 함
        guard CGPreflightScreenCaptureAccess() else {
            if !asked { asked = true; CGRequestScreenCaptureAccess() }
            failed?(); return
        }
        starting = true
        Task { @MainActor in
            defer { starting = false }
            do {
                let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
                guard let display = content.displays.first else { return }
                let c = SCStreamConfiguration()
                c.capturesAudio = true; c.excludesCurrentProcessAudio = false; c.sampleRate = 48000; c.channelCount = 2
                c.width = 2; c.height = 2; c.minimumFrameInterval = CMTime(value: 1, timescale: 1)  // 화면 그림은 쓰지 않으므로 가장 작게
                let s = SCStream(filter: SCContentFilter(display: display, excludingWindows: []), configuration: c, delegate: self)
                try s.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
                try s.addStreamOutput(self, type: .audio, sampleHandlerQueue: queue)
                try await s.startCapture()
                if want { stream = s } else { try? await s.stopCapture() }
            } catch { NSLog("meter: %@", error.localizedDescription); failed?() }
        }
    }
    func stop() {
        want = false
        guard let s = stream else { return }
        stream = nil
        s.stopCapture { _ in }
    }
    func stream(_ s: SCStream, didStopWithError error: Error) { DispatchQueue.main.async { self.stream = nil } }
    func stream(_ s: SCStream, didOutputSampleBuffer b: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .audio, b.isValid else { return }
        try? b.withAudioBufferList { list, _ in
            for (ch, buf) in list.enumerated() where ch < 2 {
                guard let d = buf.mData else { continue }
                let n = Int(buf.mDataByteSize) / MemoryLayout<Float>.size, p = d.bindMemory(to: Float.self, capacity: n)
                for i in 0..<n { peak[ch] = max(peak[ch], abs(p[i])) }
            }
            if list.count == 1 { peak[1] = peak[0] }
        }
        let now = CACurrentMediaTime()
        guard now - last > 0.06 else { return }
        last = now; defer { peak = [0, 0] }
        // -60dB에서 0dB까지를 0에서 1로
        let v = peak.map { $0 > 0 ? max(0, min(1, (20 * log10($0) + 60) / 60)) : 0 }
        DispatchQueue.main.async { self.level?(v[0], v[1]) }
    }
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    var window: NSWindow!
    var web: Web!
    let meter = Meter()
    var full: Bool { window.styleMask.contains(.fullScreen) }

    func userContentController(_ u: WKUserContentController, didReceive m: WKScriptMessage) {
        guard m.frameInfo.isMainFrame, m.frameInfo.securityOrigin.host == home.host else { return }
        if m.name == "meter" { if m.body as? String == "on" { meter.start() } else { meter.stop() }; return }
        if m.name == "icon" { if let i = m.body as? String, icons.contains(i) { UserDefaults.standard.set(i, forKey: "icon"); showIcon(changed: true) }; return }
        guard NSEvent.pressedMouseButtons & 1 == 1, !full, let e = web.down else { return }
        window.performDrag(with: e)
    }

    // 설정의 "앱 아이콘"에서 고른 그림. ON AIR는 앱에 든 기본 아이콘이라 맥이 직접 그리고, 나머지는 build.sh가 맥에서 뽑아 둔 icns를 씀.
    // setIcon은 꺼져 있을 때의 Dock과 Finder용. 다시 설치하면 지워지므로, 바꿨을 때와 지워졌을 때만 다시 넣음
    let icons = ["onair", "play"]
    func showIcon(changed: Bool = false) {
        let i = UserDefaults.standard.string(forKey: "icon") ?? icons[0], path = Bundle.main.bundlePath
        let has = FileManager.default.fileExists(atPath: path + "/Icon\r")
        let g = i == icons[0] ? nil : Bundle.main.url(forResource: "icon-" + i, withExtension: "icns").flatMap { NSImage(contentsOf: $0) }
        if changed || has != (g != nil) { NSWorkspace.shared.setIcon(g, forFile: path, options: []) }
        if changed || g != nil { NSApp.applicationIconImage = g }
    }

    func applicationDidFinishLaunching(_ n: Notification) {
        makeMenu()
        showIcon()
        let c = WKWebViewConfiguration()
        c.websiteDataStore = .default()  // 로그인 연결과 글꼴을 다음에 열 때도 기억
        c.mediaTypesRequiringUserActionForPlayback = []  // 방송 화면 자동 재생
        c.preferences.isElementFullscreenEnabled = true
        c.userContentController.add(self, name: "drag")
        c.userContentController.add(self, name: "icon")
        c.userContentController.add(self, name: "meter")
        meter.level = { [weak self] l, r in self?.web.evaluateJavaScript("window.weeaMeter && weeaMeter(\(l), \(r))") }
        meter.failed = { [weak self] in self?.web.evaluateJavaScript("window.weeaMeterFail && weeaMeterFail()") }
        web = Web(frame: .zero, configuration: c)
        web.navigationDelegate = self
        web.uiDelegate = self
        let bg = NSColor(srgbRed: 0x22 / 255, green: 0x25 / 255, blue: 0x29 / 255, alpha: 1)
        web.underPageBackgroundColor = bg

        // .resizable이 없으므로 끌어서 크기를 바꿀 수 없음
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 800, height: 600),
                          styleMask: [.titled, .closable, .miniaturizable, .fullSizeContentView], backing: .buffered, defer: false)
        window.title = "Immanuel Studio"
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.appearance = NSAppearance(named: .darkAqua)
        window.backgroundColor = bg
        window.isReleasedWhenClosed = false
        window.isRestorable = false
        window.delegate = self
        window.collectionBehavior.insert(.fullScreenPrimary)
        // 타이틀바 없이 화면을 맨 위까지 채움. 맨 위 얇은 띠를 끌면 창이 움직이고, 마우스를 올리면 닫기·최소화 단추가 보임
        let root = NSView(), strip = Strip()
        window.contentView = root
        for v in [web!, strip] as [NSView] {
            v.translatesAutoresizingMaskIntoConstraints = false; root.addSubview(v)
            v.leadingAnchor.constraint(equalTo: root.leadingAnchor).isActive = true
            v.trailingAnchor.constraint(equalTo: root.trailingAnchor).isActive = true
            v.topAnchor.constraint(equalTo: root.topAnchor).isActive = true
        }
        web.bottomAnchor.constraint(equalTo: root.bottomAnchor).isActive = true
        strip.heightAnchor.constraint(equalToConstant: 12).isActive = true
        strip.show = { [weak self] on in self?.buttons(on) }
        buttons(false)
        place()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        load()
    }

    func buttons(_ on: Bool) {
        for b in [NSWindow.ButtonType.closeButton, .miniaturizeButton, .zoomButton] { window.standardWindowButton(b)?.isHidden = !(on || full) }
        if let z = window.standardWindowButton(.zoomButton) { z.isEnabled = true; z.target = self; z.action = #selector(toggleFull) }
    }

    // 전체 화면. 평소에는 크기를 고정해 두므로, 들어갈 때만 크기 바꾸기를 허용하고 나오면 원래 크기와 자리로 되돌림
    @objc func toggleFull() {
        if !full { window.styleMask.insert(.resizable) }
        window.toggleFullScreen(nil)
    }
    func windowDidEnterFullScreen(_ n: Notification) { buttons(true) }
    func windowDidExitFullScreen(_ n: Notification) { window.styleMask.remove(.resizable); place(); buttons(false) }
    func windowDidFailToEnterFullScreen(_ w: NSWindow) { window.styleMask.remove(.resizable); place(); buttons(false) }

    // 주 모니터의 쓸 수 있는 영역(메뉴 막대와 Dock 제외) 한가운데. 모니터가 작으면 그 안에 맞게 줄임
    func place() {
        if full { return }
        guard let v = (NSScreen.screens.first ?? NSScreen.main)?.visibleFrame else { return }
        let w = min(frameSize.width, v.width), h = min(frameSize.height, v.height)
        window.setFrame(NSRect(x: (v.midX - w / 2).rounded(), y: (v.midY - h / 2).rounded(), width: w, height: h), display: true)
    }

    func load() { web.load(URLRequest(url: home, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 30)) }

    func applicationShouldTerminateAfterLastWindowClosed(_ a: NSApplication) -> Bool { true }
    func applicationSupportsSecureRestorableState(_ a: NSApplication) -> Bool { true }

    @objc func reload() { load() }
    @objc func recenter() { place() }

    // 유튜브 스튜디오는 교회 채널에 로그인된 크롬 프로필로, 나머지 링크는 평소 쓰는 브라우저로
    func openOut(_ u: URL) {
        guard u.host == "studio.youtube.com" else { NSWorkspace.shared.open(u); return }
        if let dir = savedProfile() ?? churchProfile() { openChrome(u, dir) } else { askProfile(u) }
    }
    func openChrome(_ u: URL, _ dir: String) {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/open")
        p.arguments = ["-na", "Google Chrome", "--args", "--profile-directory=" + dir, u.absoluteString]
        do { try p.run() } catch { tell("크롬을 열지 못했습니다", error.localizedDescription) }
    }
    func tell(_ m: String, _ i: String) {
        let a = NSAlert(); a.messageText = m; a.informativeText = i; a.addButton(withTitle: "확인"); a.beginSheetModal(for: window)
    }
    // 맥이 크롬 설정 읽기를 막으면 이름으로 찾을 수 없으므로, 프로필 경로를 한 번 받아 폴더 이름만 기억함
    let chromeDir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Google/Chrome")
    func savedProfile() -> String? { UserDefaults.standard.string(forKey: "chromeProfile").flatMap(validProfile) }
    func validProfile(_ s: String) -> String? {
        let d = (s.trimmingCharacters(in: .whitespacesAndNewlines) as NSString).lastPathComponent
        guard d.range(of: "^(Default|Profile [0-9]+)$", options: .regularExpression) != nil,
              FileManager.default.fileExists(atPath: chromeDir.appendingPathComponent(d).path) else { return nil }
        return d
    }
    func askProfile(_ u: URL?) {
        let a = NSAlert(), t = NSTextField(frame: NSRect(x: 0, y: 0, width: 420, height: 24))
        a.messageText = "크롬 프로필을 한 번만 알려 주시기 바랍니다"
        a.informativeText = "크롬의 임마누엘교회 창 주소칸에 chrome://version 을 넣고, \"프로필 경로\"를 복사해 아래에 붙여넣습니다."
        t.placeholderString = "/Users/.../Google/Chrome/Profile 1"
        t.stringValue = savedProfile() ?? ""
        a.accessoryView = t; a.addButton(withTitle: "저장"); a.addButton(withTitle: "취소")
        a.window.initialFirstResponder = t
        a.beginSheetModal(for: window) { r in
            guard r == .alertFirstButtonReturn else { return }
            guard let d = self.validProfile(t.stringValue) else {
                DispatchQueue.main.async { self.tell("프로필 경로가 맞지 않습니다", "Default 또는 Profile 숫자로 끝나는 경로를 넣어야 합니다.") }
                return
            }
            UserDefaults.standard.set(d, forKey: "chromeProfile")
            if let u = u { self.openChrome(u, d) }
        }
    }
    @objc func setProfile() { askProfile(nil) }
    // 크롬 설정 파일에서 이름이 "임마누엘교회"인 프로필의 폴더 이름을 찾음 (이름 목록만 읽음)
    func churchProfile() -> String? {
        let f = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Google/Chrome/Local State")
        guard let d = try? Data(contentsOf: f), let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
              let all = (j["profile"] as? [String: Any])?["info_cache"] as? [String: [String: Any]] else { return nil }
        let names = all.mapValues { (($0["name"] as? String) ?? "").precomposedStringWithCanonicalMapping.replacingOccurrences(of: " ", with: "") }
        return names.first { $0.value == "임마누엘교회" }?.key ?? names.first { $0.value.contains("임마누엘") }?.key
    }
    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures f: WKWindowFeatures) -> WKWebView? {
        if let u = a.request.url, u.scheme == "https" || u.scheme == "http" { openOut(u) }  // http는 공유기 관리 화면
        return nil
    }
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler done: @escaping (WKNavigationActionPolicy) -> Void) {
        if a.targetFrame?.isMainFrame == true, let u = a.request.url, u.host != home.host {
            if u.scheme == "https" { openOut(u) }
            return done(.cancel)
        }
        done(.allow)
    }
    func webViewWebContentProcessDidTerminate(_ w: WKWebView) { load() }
    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) {
        if (e as NSError).code == NSURLErrorCancelled { return }
        let a = NSAlert(); a.messageText = "화면을 불러오지 못했습니다"; a.informativeText = "인터넷 연결을 확인하시기 바랍니다."
        a.addButton(withTitle: "다시 불러오기"); a.addButton(withTitle: "닫기")
        a.beginSheetModal(for: window) { if $0 == .alertFirstButtonReturn { self.load() } }
    }

    // 확인 창과 사진 고르기
    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping () -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "확인")
        a.beginSheetModal(for: window) { _ in done() }
    }
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping (Bool) -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "확인"); a.addButton(withTitle: "취소")
        a.beginSheetModal(for: window) { done($0 == .alertFirstButtonReturn) }
    }
    func webView(_ w: WKWebView, runOpenPanelWith p: WKOpenPanelParameters, initiatedByFrame f: WKFrameInfo, completionHandler done: @escaping ([URL]?) -> Void) {
        let o = NSOpenPanel(); o.allowsMultipleSelection = p.allowsMultipleSelection; o.canChooseDirectories = p.allowsDirectories; o.canChooseFiles = true
        o.beginSheetModal(for: window) { done($0 == .OK ? o.urls : nil) }
    }

    // ⌘, : 웹 화면의 "설정" 메뉴를 누른 것과 같음
    @objc func openSettings() {
        window.makeKeyAndOrderFront(nil)
        web.evaluateJavaScript("document.querySelector('#tabs [data-tab=\"set\"]')?.click()", completionHandler: nil)
    }

    // 복사, 붙여넣기 단축키는 메뉴가 있어야 동작함
    func makeMenu() {
        let bar = NSMenu()
        func add(_ title: String, _ items: [(String, Selector?, String)?]) {
            let top = NSMenuItem(), m = NSMenu(title: title)
            for i in items { if let i = i { m.addItem(withTitle: i.0, action: i.1, keyEquivalent: i.2) } else { m.addItem(.separator()) } }
            top.submenu = m; bar.addItem(top)
        }
        add("Immanuel Studio", [("설정", #selector(openSettings), ","), ("크롬 프로필 정하기", #selector(setProfile), ""), nil, ("가리기", #selector(NSApplication.hide(_:)), "h"), nil, ("종료", #selector(NSApplication.terminate(_:)), "q")])
        add("편집", [("실행 취소", Selector(("undo:")), "z"), ("다시 실행", Selector(("redo:")), "Z"), nil,
                    ("오려두기", #selector(NSText.cut(_:)), "x"), ("복사", #selector(NSText.copy(_:)), "c"),
                    ("붙여넣기", #selector(NSText.paste(_:)), "v"), ("전체 선택", #selector(NSText.selectAll(_:)), "a")])
        add("윈도우", [("다시 불러오기", #selector(reload), "r"), ("가운데로", #selector(recenter), "0"), ("전체 화면", #selector(toggleFull), "f"), nil,
                     ("최소화", #selector(NSWindow.performMiniaturize(_:)), "m"), ("닫기", #selector(NSWindow.performClose(_:)), "w")])
        for i in bar.items { for x in i.submenu?.items ?? [] where x.action == #selector(toggleFull) { x.keyEquivalentModifierMask = [.control, .command] } }
        NSApp.mainMenu = bar
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
