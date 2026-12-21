// Local diagnostic only. Record fixed stage labels, never account information or credentials.
enum AyGraamStartupTrace {
    private static let lock = NSLock()
    nonisolated(unsafe) private static var finished = false

    private static func fileURL() -> URL? {
        return FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first?.appendingPathComponent("AyGraam-startup.log")
    }

    static func mark(_ stage: String) {
        lock.lock()
        defer { lock.unlock() }
        guard !finished else { return }
        NSLog("AyGraam startup: %@", stage)
        guard let url = fileURL() else { return }
        let now = String(format: "%.3f", ProcessInfo.processInfo.systemUptime)
        let line = "\(now)  \(stage)\n"
        var data = (try? Data(contentsOf: url)) ?? Data()
        if data.count > 48000 { return }
        data.append(Data(line.utf8))
        try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true, attributes: nil)
        try? data.write(to: url, options: .atomic)
    }

    static func finish(_ stage: String) {
        mark(stage)
        lock.lock()
        finished = true
        lock.unlock()
    }

    static func read() -> String {
        lock.lock()
        defer { lock.unlock() }
        guard let url = fileURL(), let text = try? String(contentsOf: url, encoding: .utf8) else {
            return "Startup log unavailable. Check device console."
        }
        return text
    }
}

@MainActor
private final class AyGraamStartupPanel: UIView {
    private let logView = UITextView()
    private var timer: Foundation.Timer?

    override init(frame: CGRect) {
        super.init(frame: frame)
        self.backgroundColor = UIColor(red: 0.08, green: 0.10, blue: 0.14, alpha: 1.0)
        self.layer.zPosition = 10000
        let title = UILabel()
        title.text = "AyGraam · Диагностика запуска"
        title.textColor = .white
        title.font = .systemFont(ofSize: 24, weight: .semibold)
        title.numberOfLines = 0
        let help = UILabel()
        help.text = "Если загрузка остановилась, отправь последние строки. Лог также доступен в приложении «Файлы»."
        help.font = .systemFont(ofSize: 15)
        help.textColor = UIColor(white: 0.8, alpha: 1.0)
        help.numberOfLines = 0
        self.logView.backgroundColor = UIColor(white: 0.13, alpha: 1)
        self.logView.textColor = .white
        self.logView.font = .monospacedSystemFont(ofSize: 12, weight: .regular)
        self.logView.isEditable = false
        self.logView.layer.cornerRadius = 10
        let copy = UIButton(type: .system)
        copy.setTitle("Скопировать лог", for: .normal)
        copy.addTarget(self, action: #selector(copyLog), for: .touchUpInside)
        let hide = UIButton(type: .system)
        hide.setTitle("Скрыть диагностику", for: .normal)
        hide.addTarget(self, action: #selector(hidePanel), for: .touchUpInside)
        let stack = UIStackView(arrangedSubviews: [title, help, self.logView, copy, hide])
        stack.axis = .vertical
        stack.spacing = 12
        stack.translatesAutoresizingMaskIntoConstraints = false
        self.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: self.safeAreaLayoutGuide.leadingAnchor, constant: 20),
            stack.trailingAnchor.constraint(equalTo: self.safeAreaLayoutGuide.trailingAnchor, constant: -20),
            stack.topAnchor.constraint(equalTo: self.safeAreaLayoutGuide.topAnchor, constant: 24),
            stack.bottomAnchor.constraint(equalTo: self.safeAreaLayoutGuide.bottomAnchor, constant: -20)
        ])
        self.refresh()
        // Timer is installed on the main run loop; selector avoids cross-actor closure capture.
        self.timer = Foundation.Timer.scheduledTimer(timeInterval: 1, target: self, selector: #selector(refreshTimer(_:)), userInfo: nil, repeats: true)
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) has not been implemented") }

    @objc private func refreshTimer(_ timer: Foundation.Timer) {
        self.refresh()
    }

    private func refresh() {
        let text = AyGraamStartupTrace.read()
        if self.logView.text != text {
            self.logView.text = text
            self.logView.scrollRangeToVisible(NSRange(location: (text as NSString).length, length: 0))
        }
    }

    @objc private func copyLog() {
        UIPasteboard.general.string = AyGraamStartupTrace.read()
    }

    @objc private func hidePanel() {
        self.stop()
        self.removeFromSuperview()
    }

    func stop() {
        self.timer?.invalidate()
        self.timer = nil
    }
}
