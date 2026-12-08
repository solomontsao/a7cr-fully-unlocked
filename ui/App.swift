import AppKit
import Foundation
import CryptoKit
import Darwin
import UniformTypeIdentifiers

private let appVersion = "1.1.0-rc3"
private let authorization = "A7CR_INTERNAL_SERVICE"

private func shellQuote(_ text: String) -> String {
    "'" + text.replacingOccurrences(of: "'", with: "'\\''") + "'"
}

private func writeExclusive(_ data: Data, to url: URL, mode: mode_t) throws {
    let fd = Darwin.open(url.path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, mode)
    guard fd >= 0 else { throw NSError(domain: NSPOSIXErrorDomain, code: Int(errno)) }
    let file = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
    try file.write(contentsOf: data)
    try file.synchronize()
    try file.close()
}

private func jsonData(_ value: Any) throws -> Data {
    try JSONSerialization.data(withJSONObject: value, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes])
}

private struct Job {
    let id: String
    let command: String
    let directory: URL
    let privileged: Bool
    var result: URL { directory.appendingPathComponent("result.json") }
    var log: URL { directory.appendingPathComponent("engine.log") }
    var exitCode: URL { directory.appendingPathComponent("exit-code.txt") }
}

private enum StudioError: LocalizedError {
    case message(String)
    var errorDescription: String? { if case .message(let text) = self { return text }; return nil }
}

final class StudioDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    var smokeMode = false
    private var window: NSWindow!
    private var tabs: NSTabView!
    private var status: NSTextField!
    private var subtitle: NSTextField!
    private var rootLabel: NSTextField!
    private var firmwareLabel: NSTextField!
    private var volumeLabel: NSTextField!
    private var deviceLabel: NSTextField!
    private var taskLabel: NSTextField!
    private var logView: NSTextView!
    private var spinner: NSProgressIndicator!
    private var sessionButton: NSButton!
    private var identity: [String: Any]?
    private var cameraPresent = false
    private var selectedFirmware: URL?
    private var selectedVolume: URL?
    private var activeJob: Job?
    private var activeProcess: Process?
    private var completion: (([String: Any]?, Int32) -> Void)?
    private var timer: Timer?
    private var lastLogSize: UInt64 = 0
    private var normalButtons: [NSButton] = []
    private var deviceButtons: [NSButton] = []
    private var firmwareButtons: [NSButton] = []
    private var stageButton: NSButton!
    private var allButtonTitles: [String] = []
    private var rootDirectory: URL {
        get {
            if let value = UserDefaults.standard.string(forKey: "StudioWorkDirectory") {
                return URL(fileURLWithPath: value, isDirectory: true)
            }
            return FileManager.default.homeDirectoryForCurrentUser
                .appendingPathComponent("Library/Application Support/A7CR Firmware Studio", isDirectory: true)
        }
        set { UserDefaults.standard.set(newValue.path, forKey: "StudioWorkDirectory") }
    }
    private var engine: URL {
        Bundle.main.resourceURL!.appendingPathComponent("engine/a7cr-engine")
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenu()
        buildUI()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        if smokeMode {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
                let report: [String: Any] = [
                    "ok": true, "schema": "a7cr-studio/ui-smoke/1", "version": appVersion,
                    "tabs": self.tabs.tabViewItems.map { $0.label },
                    "buttons": self.allButtonTitles, "button_count": self.allButtonTitles.count,
                    "device_buttons_disabled_without_camera": self.deviceButtons.allSatisfy { !$0.isEnabled },
                    "camera_io": false, "privilege_requested": false,
                    "window_width": self.window.contentView!.bounds.width,
                    "window_height": self.window.contentView!.bounds.height
                ]
                if let data = try? jsonData(report), let text = String(data: data, encoding: .utf8) { print(text) }
                if ProcessInfo.processInfo.environment["A7CR_UI_SMOKE_HOLD"] != "1" { NSApp.terminate(nil) }
            }
            return
        }
        appendLog("A7CR Firmware Studio \(appVersion) 已启动。设备操作需先识别相机。")
        if !FileManager.default.isExecutableFile(atPath: engine.path) {
            setStatus("引擎不可执行，请重新安装完整应用。", error: true)
        }
        recoverPendingJob()
        timer = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in self?.pollJob() }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard activeJob != nil, !smokeMode else { return .terminateNow }
        let alert = NSAlert()
        alert.messageText = "当前任务尚未结束"
        alert.informativeText = "退出应用不会中止 Terminal 中的相机任务。保留 Terminal 和相机连接；重新打开应用后可读取该任务的已有结果。"
        alert.addButton(withTitle: "继续等待")
        alert.addButton(withTitle: "退出应用")
        return alert.runModal() == .alertSecondButtonReturn ? .terminateNow : .terminateCancel
    }

    private func buildMenu() {
        let menu = NSMenu()
        let appItem = NSMenuItem()
        menu.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "关于 A7CR Firmware Studio", action: #selector(showAbout), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "退出 A7CR Firmware Studio", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        let editItem = NSMenuItem()
        editItem.title = "编辑"
        menu.addItem(editItem)
        let editMenu = NSMenu(title: "编辑")
        editMenu.addItem(withTitle: "复制", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu
        NSApp.mainMenu = menu
    }

    private func text(_ value: String, size: CGFloat = 13, bold: Bool = false, secondary: Bool = false) -> NSTextField {
        let field = NSTextField(wrappingLabelWithString: value)
        field.font = bold ? .systemFont(ofSize: size, weight: .semibold) : .systemFont(ofSize: size)
        field.textColor = secondary ? .secondaryLabelColor : .labelColor
        field.lineBreakMode = .byWordWrapping
        field.maximumNumberOfLines = 0
        field.isSelectable = true
        field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        return field
    }

    private func column(_ views: [NSView], spacing: CGFloat = 12) -> NSStackView {
        let stack = NSStackView(views: views)
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = spacing
        stack.translatesAutoresizingMaskIntoConstraints = false
        for view in views { view.widthAnchor.constraint(equalTo: stack.widthAnchor).isActive = true }
        return stack
    }

    private func row(_ views: [NSView]) -> NSStackView {
        let stack = NSStackView(views: views)
        stack.orientation = .horizontal
        stack.alignment = .centerY
        stack.spacing = 10
        return stack
    }

    private func button(_ title: String, _ action: Selector, kind: String = "normal") -> NSButton {
        let item = NSButton(title: title, target: self, action: action)
        item.bezelStyle = .rounded
        item.controlSize = .large
        allButtonTitles.append(title)
        switch kind {
        case "device": deviceButtons.append(item)
        case "firmware": firmwareButtons.append(item)
        case "always": break
        default: normalButtons.append(item)
        }
        return item
    }

    private func divider() -> NSBox { let box = NSBox(); box.boxType = .separator; return box }

    private func makePage(_ title: String, views: [NSView]) {
        let page = NSView()
        let content = column(views, spacing: 15)
        page.addSubview(content)
        NSLayoutConstraint.activate([
            content.leadingAnchor.constraint(equalTo: page.leadingAnchor, constant: 22),
            content.trailingAnchor.constraint(equalTo: page.trailingAnchor, constant: -22),
            content.topAnchor.constraint(equalTo: page.topAnchor, constant: 22),
            content.bottomAnchor.constraint(lessThanOrEqualTo: page.bottomAnchor, constant: -18)
        ])
        let item = NSTabViewItem(identifier: title)
        item.label = title
        item.view = page
        tabs.addTabViewItem(item)
    }

    private func buildUI() {
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1080, height: 780),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "A7CR Firmware Studio"
        window.minSize = NSSize(width: 980, height: 740)
        window.center()
        window.delegate = self
        let root = window.contentView!
        let title = text("A7CR Firmware Studio", size: 25, bold: true)
        subtitle = text("ILCE-7CR · macOS 内部测试版 \(appVersion)", secondary: true)
        rootLabel = text(rootDirectory.path, size: 11, secondary: true)
        rootLabel.maximumNumberOfLines = 1
        rootLabel.lineBreakMode = .byTruncatingMiddle
        let rootControls = row([text("操作记录目录", size: 12, bold: true),
                                button("选择目录…", #selector(chooseRoot)),
                                button("打开目录", #selector(openRoot), kind: "always")])
        tabs = NSTabView()
        tabs.translatesAutoresizingMaskIntoConstraints = false
        tabs.tabViewType = .topTabsBezelBorder

        deviceLabel = text("尚未识别相机。请通过 USB 连接 ILCE-7CR，并选择大容量存储（MSC）模式。", size: 15)
        let identifyRow = row([button("识别相机", #selector(identify)), button("软件自检", #selector(selfcheck))])
        makePage("设备与 updater", views: [
            text("先识别，再保存设备基线", size: 20, bold: true),
            deviceLabel, identifyRow, divider(),
            text("1  保存当前状态", size: 15, bold: true),
            text("备份当前 updater，并保存可用于后续核对的设备资料。每次操作都会建立独立记录。", secondary: true),
            row([button("备份设备", #selector(backup), kind: "device"),
                 button("重新读取并核验", #selector(verifyDevice), kind: "device")]),
            divider(), text("2  安装或修正 updater", size: 15, bold: true),
            text("安装研究 updater 前，请在“固件与升级卡”选择准备安装的研究固件。修正 updater 只处理 updater 分区。", secondary: true),
            row([button("安装研究 updater", #selector(pin), kind: "device"),
                 button("修正研究 updater", #selector(repairPin), kind: "device")]),
            text("设备任务会打开可见 Terminal，由 macOS 的 sudo 提示请求管理员授权。密码不会交给应用。任务运行期间保留连接和 Terminal。", size: 12, secondary: true)
        ])

        firmwareLabel = text("尚未选择 BODYDATA.DAT", secondary: true)
        firmwareLabel.maximumNumberOfLines = 2
        volumeLabel = text("尚未选择升级卡", secondary: true)
        stageButton = button("校验并复制到升级卡", #selector(stageCard), kind: "firmware")
        makePage("固件与升级卡", views: [
            text("准备相机卡升级文件", size: 20, bold: true),
            text("选择自定义研究固件，或用于恢复的 Sony 原厂 2.01 固件。应用将检查文件格式、机型和签名，并显示实际可确认的内容。", secondary: true),
            firmwareLabel,
            row([button("选择固件 DAT…", #selector(chooseFirmware)),
                 button("使用内置原厂 2.01", #selector(useFactoryFirmware)),
                 button("校验所选固件", #selector(inspectFirmware), kind: "firmware")]),
            divider(), text("升级卡", size: 15, bold: true), volumeLabel,
            row([button("选择已挂载的存储卡…", #selector(chooseVolume)), stageButton]),
            text("复制完成后，请按应用返回的步骤在相机菜单中启动升级。复制到卡仅表示文件准备完成；相机安装是否成功需在重启后另行核验。", secondary: true),
            divider(), text("固件校验与复制卡无需连接相机。现有文件发生冲突时，应用会保留结果并给出处理说明。", size: 12, secondary: true)
        ])

        makePage("升级与原厂恢复", views: [
            text("自定义升级与原厂 2.01 恢复", size: 20, bold: true),
            text("自定义升级", size: 15, bold: true),
            text("① 识别并备份相机 → ② 选择并校验研究 DAT → ③ 安装研究 updater → ④ 准备升级卡 → ⑤ 在相机端完成安装 → ⑥ 冷启动后重新读取并核验。", secondary: true),
            divider(), text("恢复原厂 2.01", size: 15, bold: true),
            text("① 恢复原厂 updater → ② 选择“使用内置原厂 2.01”并校验 → ③ 准备恢复（将更新版本标记降至 2.00）→ ④ 将原厂 DAT 复制到卡 → ⑤ 相机菜单执行更新 → ⑥ 冷启动后重新读取并核验。", secondary: true),
            row([button("恢复原厂 updater", #selector(restoreUpdater), kind: "device"),
                 button("准备原厂 2.01 恢复", #selector(prepareRestore), kind: "device")]),
            text("“恢复原厂 updater”仅恢复 updater 分区，不代表 AP、CP、设置和机身功能已经全部恢复。完整恢复结论需要原厂固件安装完成、冷启动后的设备读回以及机身功能检查。", secondary: true),
            row([button("核验原厂程序文件", #selector(verifyFactory), kind: "device")]),
            text("原厂升级并冷启动后，可按官方清单读取和核对程序文件，过程可能需要数分钟。拍摄、对焦、视频等实际功能仍需人工检查。", size: 12, secondary: true),
            divider(), text("结果与验证范围", size: 15, bold: true),
            text("软件自检、文件哈希、设备写后读回、冷启动读回和实机功能表现是不同证据。应用按实际完成的步骤显示结果，不会把离线通过当成整机验收。", size: 12, secondary: true)
        ])

        logView = NSTextView()
        logView.isEditable = false
        logView.isSelectable = true
        logView.font = .monospacedSystemFont(ofSize: 12, weight: .regular)
        logView.textContainerInset = NSSize(width: 10, height: 10)
        logView.isHorizontallyResizable = false
        logView.isVerticallyResizable = true
        logView.autoresizingMask = [.width]
        logView.textContainer?.widthTracksTextView = true
        let scroll = NSScrollView()
        scroll.documentView = logView
        scroll.hasVerticalScroller = true
        scroll.borderType = .bezelBorder
        scroll.heightAnchor.constraint(greaterThanOrEqualToConstant: 260).isActive = true
        makePage("运行日志", views: [text("每次操作都有独立记录", size: 20, bold: true),
            text("完整的请求、引擎日志、结果和退出码保存在操作记录目录。重新打开应用只会读取已有任务，不会重新执行它。", secondary: true),
            row([button("打开最近任务", #selector(openLatestJob), kind: "always"),
                 button("复制显示日志", #selector(copyLog), kind: "always")]), scroll])

        spinner = NSProgressIndicator()
        spinner.style = .spinning
        spinner.controlSize = .small
        spinner.isDisplayedWhenStopped = false
        spinner.widthAnchor.constraint(equalToConstant: 18).isActive = true
        spinner.heightAnchor.constraint(equalToConstant: 18).isActive = true
        status = text("就绪 · 尚未访问相机", size: 13, bold: true)
        status.maximumNumberOfLines = 2
        taskLabel = text("", size: 11, secondary: true)
        taskLabel.maximumNumberOfLines = 1
        taskLabel.lineBreakMode = .byTruncatingMiddle
        sessionButton = button("检查已有任务 / 开始新会话", #selector(releaseSession), kind: "always")
        sessionButton.isHidden = true
        let statusRow = row([spinner, status, sessionButton])
        status.setContentHuggingPriority(.defaultLow, for: .horizontal)
        let top = column([title, subtitle, rootControls, rootLabel], spacing: 6)
        let bottom = column([statusRow, taskLabel], spacing: 4)
        root.addSubview(top)
        root.addSubview(tabs)
        root.addSubview(bottom)
        NSLayoutConstraint.activate([
            top.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 24),
            top.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -24),
            top.topAnchor.constraint(equalTo: root.topAnchor, constant: 20),
            tabs.leadingAnchor.constraint(equalTo: top.leadingAnchor),
            tabs.trailingAnchor.constraint(equalTo: top.trailingAnchor),
            tabs.topAnchor.constraint(equalTo: top.bottomAnchor, constant: 18),
            tabs.bottomAnchor.constraint(equalTo: bottom.topAnchor, constant: -12),
            bottom.leadingAnchor.constraint(equalTo: top.leadingAnchor),
            bottom.trailingAnchor.constraint(equalTo: top.trailingAnchor),
            bottom.bottomAnchor.constraint(equalTo: root.bottomAnchor, constant: -16)
        ])
        refreshButtons()
    }

    private func setStatus(_ message: String, error: Bool = false) {
        status.stringValue = message
        status.textColor = error ? .systemOrange : .labelColor
    }

    private func appendLog(_ message: String) {
        guard Thread.isMainThread else { DispatchQueue.main.async { self.appendLog(message) }; return }
        let line = "[\(DateFormatter.localizedString(from: Date(), dateStyle: .none, timeStyle: .medium))] \(message)\n"
        logView.textStorage?.append(NSAttributedString(string: line, attributes: [
            .font: NSFont.monospacedSystemFont(ofSize: 12, weight: .regular), .foregroundColor: NSColor.labelColor
        ]))
        if (logView.textStorage?.length ?? 0) > 150_000 {
            logView.textStorage?.deleteCharacters(in: NSRange(location: 0, length: 50_000))
        }
        logView.scrollToEndOfDocument(nil)
    }

    private func refreshButtons() {
        let busy = activeJob != nil
        normalButtons.forEach { $0.isEnabled = !busy }
        firmwareButtons.forEach { $0.isEnabled = !busy && selectedFirmware != nil }
        stageButton?.isEnabled = !busy && selectedFirmware != nil && selectedVolume != nil
        deviceButtons.forEach { $0.isEnabled = !busy && cameraPresent }
        sessionButton?.isHidden = !busy || activeProcess != nil
        if busy { spinner?.startAnimation(nil) } else { spinner?.stopAnimation(nil) }
    }

    private func makeJob(command: String, arguments: [String], privileged: Bool) throws -> Job {
        guard FileManager.default.isExecutableFile(atPath: engine.path) else {
            throw StudioError.message("包内引擎不存在或没有执行权限，请重新安装完整应用。")
        }
        let jobs = rootDirectory.appendingPathComponent("jobs", isDirectory: true)
        try FileManager.default.createDirectory(at: jobs, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyyMMdd-HHmmss"
        let id = formatter.string(from: Date()) + "-" + UUID().uuidString.lowercased()
        let directory = jobs.appendingPathComponent(id, isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        let job = Job(id: id, command: command, directory: directory, privileged: privileged)
        let argv = [command] + arguments + (privileged || command == "stage-card" ? ["--workdir", directory.path] : [])
        let digest = SHA256.hash(data: try Data(contentsOf: engine)).map { String(format: "%02x", $0) }.joined()
        let request: [String: Any] = ["schema": "a7cr-studio/ui-job/1", "id": id,
            "app_version": appVersion, "command": command, "argv": argv, "engine": engine.path,
            "engine_sha256": digest, "privileged": privileged, "created": ISO8601DateFormatter().string(from: Date())]
        try writeExclusive(jsonData(request), to: directory.appendingPathComponent("request.json"), mode: 0o600)
        return job
    }

    private func requestArguments(_ job: Job) throws -> [String] {
        let raw = try Data(contentsOf: job.directory.appendingPathComponent("request.json"))
        guard let object = try JSONSerialization.jsonObject(with: raw) as? [String: Any],
              let argv = object["argv"] as? [String] else { throw StudioError.message("任务请求不完整。") }
        return argv
    }

    private func runLocal(_ command: String, arguments: [String] = [], then: (([String: Any]?, Int32) -> Void)? = nil) {
        guard activeJob == nil else { return }
        do {
            let job = try makeJob(command: command, arguments: arguments, privileged: false)
            let stdoutURL = job.directory.appendingPathComponent("result.tmp")
            try writeExclusive(Data(), to: stdoutURL, mode: 0o600)
            try writeExclusive(Data(), to: job.log, mode: 0o600)
            let output = try FileHandle(forWritingTo: stdoutURL)
            let errors = try FileHandle(forWritingTo: job.log)
            let process = Process()
            process.executableURL = engine
            process.arguments = try requestArguments(job)
            process.standardOutput = output
            process.standardError = errors
            process.standardInput = FileHandle.nullDevice
            process.terminationHandler = { [weak self] process in
                try? output.synchronize(); try? output.close()
                try? errors.synchronize(); try? errors.close()
                do {
                    try FileManager.default.moveItem(at: stdoutURL, to: job.result)
                    try writeExclusive(Data("\(process.terminationStatus)\n".utf8), to: job.exitCode, mode: 0o600)
                } catch { self?.appendLog("保存任务完成记录失败：\(error.localizedDescription)") }
                DispatchQueue.main.async { self?.activeProcess = nil; self?.pollJob() }
            }
            activeJob = job
            activeProcess = process
            completion = then
            lastLogSize = 0
            taskLabel.stringValue = job.directory.path
            appendLog("开始 \(command) · \(job.id)")
            setStatus("正在执行：\(displayName(command))")
            refreshButtons()
            do { try process.run() } catch {
                activeJob = nil; activeProcess = nil; completion = nil
                try? output.close(); try? errors.close()
                try? FileManager.default.removeItem(at: stdoutURL)
                try? writeExclusive(jsonData(["ok": false, "message": error.localizedDescription]), to: job.result, mode: 0o600)
                try? writeExclusive(Data("127\n".utf8), to: job.exitCode, mode: 0o600)
                refreshButtons()
                throw error
            }
        } catch { fail(error.localizedDescription) }
    }

    private func runTerminal(_ command: String, arguments: [String]) {
        guard activeJob == nil else { return }
        do {
            let job = try makeJob(command: command, arguments: arguments, privileged: true)
            let argv = try requestArguments(job)
            let commandLine = (["/usr/bin/sudo", "-n", "/usr/bin/caffeinate", "-i", engine.path] + argv).map(shellQuote).joined(separator: " ")
            let path = { (name: String) in shellQuote(job.directory.appendingPathComponent(name).path) }
            let script = """
            #!/bin/zsh
            umask 077
            if ! /bin/mkdir \(path("claimed")) 2>/dev/null; then
                /usr/bin/printf '%s\\n' '此任务已经启动过，不能再次执行。请返回应用查看已有结果。'
                exit 64
            fi
            /usr/bin/printf '%s\\n' "$$" > \(path("launcher.pid"))
            /usr/bin/printf '%s\\n' \(shellQuote("A7CR Firmware Studio · " + displayName(command)))
            /usr/bin/printf '%s\\n' '请保留相机连接。下面由 macOS sudo 请求管理员授权；输入密码时不显示字符。'
            /usr/bin/sudo -v
            task_rc=$?
            if [ "$task_rc" -eq 0 ]; then
                \(commandLine) > \(path("result.tmp")) 2> \(path("engine.log"))
                task_rc=$?
            else
                /usr/bin/printf '%s\\n' '{"ok":false,"message":"管理员授权已取消或未通过","details":{}}' > \(path("result.tmp"))
            fi
            /bin/mv -n \(path("result.tmp")) \(path("result.json"))
            /usr/bin/printf '%s\\n' "$task_rc" > \(path("exit-code.tmp"))
            /bin/mv -n \(path("exit-code.tmp")) \(path("exit-code.txt"))
            /usr/bin/printf '%s\\n' '任务已结束。请返回 A7CR Firmware Studio 查看实际结果和后续步骤。'
            exit "$task_rc"
            """ + "\n"
            let launcher = job.directory.appendingPathComponent("launch.command")
            try writeExclusive(Data(script.utf8), to: launcher, mode: 0o700)
            activeJob = job
            lastLogSize = 0
            taskLabel.stringValue = job.directory.path
            appendLog("准备前台授权任务 \(command) · \(job.id)。只执行一次。")
            setStatus("等待 Terminal 中的管理员授权：\(displayName(command))")
            refreshButtons()
            let configuration = NSWorkspace.OpenConfiguration()
            configuration.activates = true
            NSWorkspace.shared.open([launcher], withApplicationAt: URL(fileURLWithPath: "/System/Applications/Utilities/Terminal.app"), configuration: configuration) { [weak self] _, error in
                if let error { DispatchQueue.main.async { self?.fail("Terminal 未能打开：\(error.localizedDescription)。该任务不会自动重试。") } }
            }
        } catch { fail(error.localizedDescription) }
    }

    private func pollJob() {
        guard let job = activeJob else { return }
        if let handle = try? FileHandle(forReadingFrom: job.log) {
            defer { try? handle.close() }
            if let size = try? handle.seekToEnd(), size > lastLogSize {
                try? handle.seek(toOffset: lastLogSize)
                if let data = try? handle.readToEnd(), let value = String(data: data, encoding: .utf8), !value.isEmpty {
                    appendLog(value.trimmingCharacters(in: .newlines))
                }
                lastLogSize = size
            }
        }
        guard let codeText = try? String(contentsOf: job.exitCode, encoding: .utf8),
              let code = Int32(codeText.trimmingCharacters(in: .whitespacesAndNewlines)) else {
            if job.privileged, FileManager.default.fileExists(atPath: job.directory.appendingPathComponent("claimed").path) {
                setStatus("任务已启动，等待结果：\(displayName(job.command))")
            }
            return
        }
        let result: [String: Any]? = (try? Data(contentsOf: job.result)).flatMap { (try? JSONSerialization.jsonObject(with: $0)) as? [String: Any] }
        let ok = code == 0 && result?["ok"] as? Bool == true
        let message = result?["message"] as? String ?? "未取得可解析的结果；请检查完整任务日志。"
        let finished = completion
        activeJob = nil
        activeProcess = nil
        completion = nil
        appendLog("\(displayName(job.command))：\(ok ? "完成" : "未成功")（退出码 \(code)）\n\(message)")
        if let result, let raw = try? jsonData(result), let json = String(data: raw, encoding: .utf8) { appendLog(json) }
        setStatus(message, error: !ok)
        if job.command == "identify" { updateIdentity(result) }
        if job.privileged {
            cameraPresent = false
            identity = nil
            deviceLabel.stringValue = "设备任务已结束。请确认相机已返回 MSC 模式，然后重新识别。"
        }
        refreshButtons()
        finished?(result, code)
    }

    private func updateIdentity(_ object: [String: Any]?) {
        let details = object?["details"] as? [String: Any] ?? [:]
        let candidate = details["identity"] as? [String: Any] ?? object?["identity"] as? [String: Any] ?? details
        let model = candidate["model"] as? String ?? ""
        let present = details["camera_present"] as? Bool ?? object?["camera_present"] as? Bool ?? (model == "ILCE-7CR")
        cameraPresent = present && model == "ILCE-7CR" && object?["ok"] as? Bool == true
        identity = cameraPresent ? candidate : nil
        if cameraPresent {
            let serial = candidate["serial"] as? String ?? candidate["usb_serial_sha256"] as? String ?? "待设备读回确认"
            let version = candidate["version"] as? String ?? candidate["firmware_version"] as? String ?? "待设备读回确认"
            let usb = candidate["usb"] as? String ?? candidate["normal_usb"] as? String ?? "—"
            deviceLabel.stringValue = "机型：\(model)\n序列标识：\(serial)\n固件版本：\(version)    USB：\(usb)"
            subtitle.stringValue = "已识别 ILCE-7CR · \(appVersion) 内部测试版"
        } else {
            deviceLabel.stringValue = object?["message"] as? String ?? "未检测到恰好一台 ILCE-7CR。请连接相机并选择大容量存储模式。"
            subtitle.stringValue = "ILCE-7CR · macOS 内部测试版 \(appVersion)"
        }
        refreshButtons()
    }

    private func recoverPendingJob() {
        let jobs = rootDirectory.appendingPathComponent("jobs")
        guard let paths = try? FileManager.default.contentsOfDirectory(at: jobs, includingPropertiesForKeys: nil) else { return }
        for directory in paths.sorted(by: { $0.lastPathComponent > $1.lastPathComponent }) {
            guard !FileManager.default.fileExists(atPath: directory.appendingPathComponent("exit-code.txt").path),
                  !FileManager.default.fileExists(atPath: directory.appendingPathComponent("session-acknowledged.json").path),
                  let raw = try? Data(contentsOf: directory.appendingPathComponent("request.json")),
                  let request = (try? JSONSerialization.jsonObject(with: raw)) as? [String: Any],
                  let command = request["command"] as? String else { continue }
            activeJob = Job(id: directory.lastPathComponent, command: command, directory: directory, privileged: request["privileged"] as? Bool == true)
            taskLabel.stringValue = directory.path
            appendLog("发现没有完成记录的已有任务：\(directory.lastPathComponent)。只读取状态，不会重新执行。")
            setStatus("已有任务结果尚未确定，请检查 Terminal 和任务记录。", error: true)
            refreshButtons()
            return
        }
    }

    private func deviceAction(_ command: String, requiresFile: Bool = false, explanation: String) {
        guard activeJob == nil, cameraPresent else { return }
        guard !requiresFile || selectedFirmware != nil else { fail("请先在“固件与升级卡”选择对应的 DAT 文件。"); return }
        let expectedIdentity = identity
        let firmware = selectedFirmware
        let alert = NSAlert()
        alert.messageText = displayName(command)
        alert.informativeText = explanation + "\n\n确认电池电量充足（建议至少 75%），相机通过 USB 直连并处于 MSC 模式。保留连接和电源，等待任务结束。"
        alert.addButton(withTitle: "继续")
        alert.addButton(withTitle: "取消")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        // Re-identify immediately before making a privileged job; never reuse only a GUI snapshot.
        cameraPresent = false
        refreshButtons()
        runLocal("identify") { [weak self] _, code in
            guard let self else { return }
            guard code == 0, self.cameraPresent, self.sameCamera(expectedIdentity, self.identity) else {
                self.fail("操作前识别未通过，或相机身份已经变化。请重新确认连接。")
                return
            }
            guard let serialHash = self.identity?["usb_serial_sha256"] as? String,
                  serialHash.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil else {
                self.fail("没有取得可绑定的机身序列标识，已停止设备操作。")
                return
            }
            var args: [String] = ["--expected-serial-sha", serialHash]
            if ["pin", "repair-pin", "restore-updater", "prepare-restore"].contains(command) {
                args += ["--authorize", authorization]
            }
            if requiresFile, let firmware { args += ["--file", firmware.path] }
            self.runTerminal(command, arguments: args)
        }
    }

    private func sameCamera(_ left: [String: Any]?, _ right: [String: Any]?) -> Bool {
        guard let left, let right, left["model"] as? String == "ILCE-7CR", right["model"] as? String == "ILCE-7CR",
              let serialHash = left["usb_serial_sha256"] as? String,
              serialHash.range(of: "^[0-9a-f]{64}$", options: .regularExpression) != nil,
              serialHash == right["usb_serial_sha256"] as? String else { return false }
        for key in ["serial", "usb_serial_sha256", "normal_usb", "usb"] {
            if let value = left[key] as? String, !value.isEmpty, value != right[key] as? String { return false }
        }
        return true
    }

    private func displayName(_ command: String) -> String {
        ["identify": "识别相机", "selfcheck": "软件自检", "inspect-dat": "校验固件", "stage-card": "准备升级卡",
         "backup": "备份设备", "pin": "安装研究 updater", "repair-pin": "修正研究 updater",
         "restore-updater": "恢复原厂 updater", "prepare-restore": "准备原厂 2.01 恢复", "verify-device": "重新读取并核验",
         "verify-factory": "核验原厂程序文件"][command] ?? command
    }

    private func fail(_ message: String) { setStatus(message, error: true); appendLog(message) }

    @objc private func identify() {
        cameraPresent = false; identity = nil; refreshButtons()
        runLocal("identify")
    }
    @objc private func selfcheck() { runLocal("selfcheck") }
    @objc private func backup() { deviceAction("backup", explanation: "读取并保存设备基线。该动作不会修改 updater 内容。") }
    @objc private func verifyDevice() { deviceAction("verify-device", explanation: "重新读取 updater 和可核验的设备内容。若用于冷启动验收，请先完成相机断电重启。") }
    @objc private func verifyFactory() { deviceAction("verify-factory", explanation: "按原厂清单读取并核对程序文件，可能需要数分钟。该结果证明已读文件是否匹配，不代替拍摄、对焦和视频功能检查。") }
    @objc private func pin() { deviceAction("pin", requiresFile: true, explanation: "备份并安装与所选研究固件配套的 updater。固件安装仍需在相机端完成。") }
    @objc private func repairPin() { deviceAction("repair-pin", explanation: "检查并修正已知的 updater 构建。仅处理原厂、研究 pin 和已知旧 stub；未知构建会拒绝。该动作只处理 updater 分区。") }
    @objc private func restoreUpdater() { deviceAction("restore-updater", explanation: "将 updater 恢复为原厂状态。该动作不等同于恢复整个 2.01 固件。") }
    @objc private func prepareRestore() { deviceAction("prepare-restore", requiresFile: true, explanation: "核验所选原厂 2.01 DAT 和原厂 updater，然后将相机的更新版本标记降至 2.00，以便安装原厂 2.01。此动作不会代替后续卡升级。") }
    @objc private func inspectFirmware() { if let file = selectedFirmware { runLocal("inspect-dat", arguments: ["--file", file.path]) } }

    @objc private func chooseFirmware() {
        let panel = NSOpenPanel()
        panel.title = "选择 A7CR 固件 DAT"
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        panel.allowedContentTypes = [UTType(filenameExtension: "dat") ?? .data]
        guard panel.runModal() == .OK, let url = panel.url else { return }
        selectedFirmware = url
        firmwareLabel.stringValue = url.path
        firmwareLabel.toolTip = url.path
        refreshButtons()
        runLocal("inspect-dat", arguments: ["--file", url.path])
    }

    @objc private func useFactoryFirmware() {
        let url = Bundle.main.resourceURL!.appendingPathComponent("firmware/BODYDATA-2.01.DAT")
        guard FileManager.default.isReadableFile(atPath: url.path) else { fail("内置原厂 2.01 文件缺失，请重新安装完整应用。"); return }
        selectedFirmware = url
        firmwareLabel.stringValue = "内置 Sony 原厂 2.01 · " + url.path
        firmwareLabel.toolTip = url.path
        refreshButtons()
        runLocal("inspect-dat", arguments: ["--file", url.path])
    }

    @objc private func chooseVolume() {
        let panel = NSOpenPanel()
        panel.title = "选择升级卡的根目录"
        panel.prompt = "选择升级卡"
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.directoryURL = URL(fileURLWithPath: "/Volumes", isDirectory: true)
        guard panel.runModal() == .OK, let url = panel.url else { return }
        selectedVolume = url
        volumeLabel.stringValue = url.path
        refreshButtons()
    }

    @objc private func stageCard() {
        guard let file = selectedFirmware, let volume = selectedVolume else { return }
        let alert = NSAlert()
        alert.messageText = "准备升级卡"
        alert.informativeText = "固件：\(file.lastPathComponent)\n目标：\(volume.path)\n\n将先校验文件，再复制并核对卡上的 BODYDATA.DAT。"
        alert.addButton(withTitle: "开始准备")
        alert.addButton(withTitle: "取消")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        runLocal("stage-card", arguments: ["--file", file.path, "--volume", volume.path])
    }

    @objc private func chooseRoot() {
        let panel = NSOpenPanel()
        panel.title = "选择操作记录目录"
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.directoryURL = rootDirectory
        guard panel.runModal() == .OK, let url = panel.url else { return }
        rootDirectory = url
        rootLabel.stringValue = url.path
        recoverPendingJob()
    }
    @objc private func openRoot() {
        do {
            try FileManager.default.createDirectory(at: rootDirectory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            NSWorkspace.shared.open(rootDirectory)
        } catch { fail(error.localizedDescription) }
    }
    @objc private func openLatestJob() {
        if let job = activeJob { NSWorkspace.shared.open(job.directory); return }
        let jobs = rootDirectory.appendingPathComponent("jobs")
        if let last = (try? FileManager.default.contentsOfDirectory(at: jobs, includingPropertiesForKeys: nil))?.sorted(by: { $0.lastPathComponent > $1.lastPathComponent }).first {
            NSWorkspace.shared.open(last)
        } else { openRoot() }
    }
    @objc private func copyLog() { NSPasteboard.general.clearContents(); NSPasteboard.general.setString(logView.string, forType: .string) }
    @objc private func showAbout() {
        let alert = NSAlert()
        alert.messageText = "A7CR Firmware Studio \(appVersion)"
        alert.informativeText = "ILCE-7CR · Apple Silicon · macOS 14 及以上\n内部测试候选版本。验收范围以随附验证记录为准。"
        alert.runModal()
    }

    @objc private func releaseSession() {
        pollJob()
        guard let job = activeJob, activeProcess == nil else { return }
        let alert = NSAlert()
        alert.messageText = "检查已有任务"
        alert.informativeText = "任务尚无完整的退出记录。先检查 Terminal 和相机状态；仍在运行时继续等待。\n\n只有确认原任务已停止后，才能开始新会话。旧任务、日志和备份会保留，应用不会重放原命令。"
        alert.addButton(withTitle: "继续等待")
        alert.addButton(withTitle: "打开任务目录")
        alert.addButton(withTitle: "已确认停止，开始新会话")
        let answer = alert.runModal()
        if answer == .alertSecondButtonReturn { NSWorkspace.shared.open(job.directory); return }
        guard answer == .alertThirdButtonReturn else { return }
        let record: [String: Any] = ["schema": "a7cr-studio/session-acknowledged/1", "job": job.id,
                                   "time": ISO8601DateFormatter().string(from: Date()), "previous_result": "unknown", "replayed": false]
        do { try writeExclusive(jsonData(record), to: job.directory.appendingPathComponent("session-acknowledged.json"), mode: 0o600) }
        catch { fail("无法保存会话确认：\(error.localizedDescription)"); return }
        activeJob = nil; completion = nil; identity = nil; cameraPresent = false
        appendLog("用户确认旧任务停止，已结束等待；保留未知结果，不重放。新会话需重新识别相机。")
        setStatus("新会话已就绪，请重新识别相机。")
        refreshButtons()
    }
}

@main
struct StudioMain {
    static func main() {
        let application = NSApplication.shared
        let delegate = StudioDelegate()
        delegate.smokeMode = CommandLine.arguments.contains("--ui-smoke-test")
        application.delegate = delegate
        application.setActivationPolicy(.regular)
        application.run()
        withExtendedLifetime(delegate) {}
    }
}
