import argparse
import json
import os
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
START = "    private func maybeCheckForUpdates() {"
END = "    override var next: UIResponder? {"

def replace_updater(source, method):
    if source.count(START) != 1 or source.count(END) != 1:
        raise ValueError("Upstream updater changed; review before building")
    start, end = source.index(START), source.index(END)
    if end <= start or "self.currentCheckForUpdatesDisposable" not in source[start:end]:
        raise ValueError("Unexpected updater implementation")
    return source[:start] + method.rstrip() + "\n\n" + source[end:]

def patch_cached_build(source):
    """Keep upstream signing/packaging intact; add only reusable Bazel caches."""
    start = "def build(bazel, arguments):"
    end = "    bazel_command_line.invoke_build()"
    if source.count(start) != 1:
        raise ValueError("Upstream build entry point changed")
    index = source.index(start)
    tail = source[index:]
    if end not in tail:
        raise ValueError("Upstream Bazel invocation changed")
    replacement = (
        "    bazel_command_line.common_build_args.append('--repository_cache=' + os.path.expanduser('~/aygraam-repository-cache'))\n"
        "    bazel_command_line.common_build_args.extend(['--experimental_disk_cache_gc_max_size=5G', '--experimental_disk_cache_gc_idle_delay=10s'])\n"
        + end
    )
    return source[:index] + tail.replace(end, replacement, 1)

def patch_generated_display_name(source):
    # Telegram's Bazel ios_application consumes TelegramInfoPlist, not the legacy Info.plist.
    pattern = r'(?ms)^plist_fragment\(\s*\n\s*name = "TelegramInfoPlist",.*?^\)'
    matches = list(re.finditer(pattern, source))
    if len(matches) != 1:
        raise ValueError("Cannot find exactly one TelegramInfoPlist fragment")
    match = matches[0]
    fragment = match.group()
    original = r'(<key>CFBundleDisplayName</key>\s*<string>)Telegram(</string>)'
    renamed, count = re.subn(original, r'\g<1>AyGraam\g<2>', fragment)
    if count != 1:
        raise ValueError("Generated display name changed; review before building")
    return source[:match.start()] + renamed + source[match.end():]


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("Upstream startup code changed; review standalone patch")
    return source.replace(old, new, 1)

def patch_standalone_passcode(source):
    """Keep the normal passcode store, using the real signing team's private group if needed."""
    source = replace_once(source, "    public let keychainScope: String?\n", "    public let keychainScope: String?\n    public let privateStorageAccessGroup: String?\n")
    source = replace_once(source, "keychainScope: String? = nil) {", "keychainScope: String? = nil, privateStorageAccessGroup: String? = nil) {")
    source = replace_once(source, "        self.keychainScope = keychainScope\n", "        self.keychainScope = keychainScope\n        self.privateStorageAccessGroup = privateStorageAccessGroup\n")
    anchor = "        if let current = self.configuration {\n"
    source = replace_once(source, anchor, """        if let group = configuration.privateStorageAccessGroup {
            guard configuration.processRole == .mainApp,
                  !group.hasPrefix("group."),
                  group.hasSuffix("." + configuration.appGroupIdentifier.dropFirst("group.".count)),
                  privateAccessGroup?() == group else {
                throw PasscodeError.unavailable
            }
        }
""" + anchor)
    return replace_once(source, "        return configuration.appGroupIdentifier\n", "        return configuration.privateStorageAccessGroup ?? configuration.appGroupIdentifier\n")

def patch_standalone_launch(source):
    old = """        try! PasscodeEnvironment.shared.configure(PasscodeConfiguration(appGroupIdentifier: appGroupName, processRole: .mainApp, biometricKeychainService: walletBiometricKeychainService), privateAccessGroup: {
            BuildConfig.keychainAccessGroup(baseAppBundleId: baseAppBundleId)
        })
        let maybeAppGroupUrl = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroupName)"""
    new = """        var maybeAppGroupUrl = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroupName)
        // iOS may return an App Group URL even when the current signer cannot write there.
        if let url = maybeAppGroupUrl, !FileManager.default.isWritableFile(atPath: url.path) {
            maybeAppGroupUrl = nil
        }
        var standaloneAccessGroup: String?
        if maybeAppGroupUrl == nil {
            NSLog("AyGraam startup: App Group missing; using private app storage")
            if let group = BuildConfig.keychainAccessGroup(baseAppBundleId: baseAppBundleId),
               let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first {
                let directory = support.appendingPathComponent("AyGraamStandalone", isDirectory: true)
                do {
                    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true, attributes: nil)
                    standaloneAccessGroup = group
                    maybeAppGroupUrl = directory
                } catch {
                    NSLog("AyGraam startup: cannot create private storage")
                }
            }
        }
        if maybeAppGroupUrl != nil {
            do {
                try PasscodeEnvironment.shared.configure(PasscodeConfiguration(appGroupIdentifier: appGroupName, processRole: .mainApp, biometricKeychainService: walletBiometricKeychainService, privateStorageAccessGroup: standaloneAccessGroup), privateAccessGroup: {
                    BuildConfig.keychainAccessGroup(baseAppBundleId: baseAppBundleId)
                })
            } catch {
                NSLog("AyGraam startup: passcode configuration failed")
                maybeAppGroupUrl = nil
            }
        }"""
    source = replace_once(source, old, new)
    source = replace_once(source, "        configuration.sharedContainerIdentifier = appGroupName\n", """        if let groupURL = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroupName),
           FileManager.default.isWritableFile(atPath: groupURL.path) {
            configuration.sharedContainerIdentifier = appGroupName
        }
""")
    source = replace_once(source, "    private var pendingUrlSessionBackgroundEventsCompletion:", "    private var aygraamStartupError: String?\n\n    private var pendingUrlSessionBackgroundEventsCompletion:")
    source = replace_once(source, '            self.mainWindow?.presentNative(UIAlertController(title: nil, message: "Error 2", preferredStyle: .alert))', '            self.aygraamStartupError = "Could not open app storage or Keychain. Check the ESign signature and reinstall without changing the bundle ID. (AG-02)"\n            NSLog("AyGraam startup: AG-02")')
    source = replace_once(source, "        self.window?.makeKeyAndVisible()\n", """        self.window?.makeKeyAndVisible()
        if let message = self.aygraamStartupError {
            let alert = UIAlertController(title: "AyGraam", message: message, preferredStyle: .alert)
            alert.addAction(UIAlertAction(title: "OK", style: .default, handler: nil))
            self.window?.rootViewController?.present(alert, animated: true)
            return
        }
""")
    return source


def patch_background_registration(source):
    # Use the final installed Info.plist, not assumptions about a signing team's IDs.
    source = replace_once(source, "private var testIsLaunched = false", """func aygraamCanRegisterBackgroundTask(_ identifier: String) -> Bool {
    guard let entries = Bundle.main.object(forInfoDictionaryKey: "BGTaskSchedulerPermittedIdentifiers") as? [String] else {
        return false
    }
    return entries.contains { entry in
        entry == identifier || (entry.hasSuffix("*") && identifier.hasPrefix(String(entry.dropLast())))
    }
}

private var testIsLaunched = false""")
    anchor = '        if #available(iOS 13.0, *) {\n            let cleanupTaskId = '
    return replace_once(source, anchor, '        if #available(iOS 13.0, *), aygraamCanRegisterBackgroundTask("\\(baseAppBundleId).cleanup") {\n            let cleanupTaskId = ')

def patch_background_uploads(source):
    for counter in ("nextBackgroundProcessingTaskId", "nextBackgroundStoryProcessingTaskId"):
        anchor = "        self." + counter + " += 1"
        source = replace_once(source, anchor, """        guard aygraamCanRegisterBackgroundTask(uploadTaskId) else {
            return
        }
""" + anchor)
    return source

def mark_before(source, anchor, stage):
    indent = anchor[:len(anchor) - len(anchor.lstrip())]
    return replace_once(source, anchor, indent + 'AyGraamStartupTrace.mark("' + stage + '")\n' + anchor)

def patch_startup_diagnostics(source, helpers):
    # AppDelegate, scene lifecycle and async account readiness are separate stages.
    for anchor, stage in [
        ("        precondition(!testIsLaunched)", "A01 AppDelegate entered"),
        ("        CrashReportCollector.shared.start()", "A02 crash reporting initialization"),
        ("        ChatInputDictationModels.registerClient()", "A03 dictation registration"),
        ("        let (window, hostView) = nativeWindowHostView()", "A04 creating native window"),
        ("        hostView.containerView.layer.addSublayer(MetalEngine.shared.rootLayer)", "A05 starting Metal renderer"),
        ("        if !UIDevice.current.isBatteryMonitoringEnabled {", "A06 Metal initialized"),
        ("        var maybeAppGroupUrl = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroupName)", "A07 resolving App Group"),
        ("            NSLog(\"AyGraam startup: App Group missing; using private app storage\")", "A08 App Group missing; using private storage"),
        ("                    standaloneAccessGroup = group", "A09 private Keychain and storage available"),
        ("                try PasscodeEnvironment.shared.configure(PasscodeConfiguration(appGroupIdentifier: appGroupName, processRole: .mainApp, biometricKeychainService: walletBiometricKeychainService, privateStorageAccessGroup: standaloneAccessGroup), privateAccessGroup: {", "A10 configuring passcode environment"),
        ("                NSLog(\"AyGraam startup: passcode configuration failed\")", "E10 passcode configuration failed"),
        ("        let buildConfig = BuildConfig(baseAppBundleId: baseAppBundleId)", "A11 loading build configuration"),
        ("        let signatureDict = BuildConfigExtra.signatureDict()", "A12 reading app signature"),
        ("        let networkArguments = NetworkInitializationArguments(", "A13 constructing network arguments"),
        ("        guard let appGroupUrl = maybeAppGroupUrl else {", "A14 resolving storage root"),
        ("            NSLog(\"AyGraam startup: AG-02\")", "E14 no usable App Group or private storage / AG-02"),
        ("        let rootPath: String", "A15 preparing storage path"),
        ("        let deviceSpecificEncryptionParameters = BuildConfig.deviceSpecificEncryptionParameters(rootPath, baseAppBundleId: baseAppBundleId)", "A16 opening device encryption keys"),
        ("        TempBox.initializeShared(basePath: rootPath, processType: \"app\", launchSpecificId: Int64.random(in: Int64.min ... Int64.max))", "A17 encryption keys available; initializing TempBox"),
        ("        if !writeAbilityTestSuccess {", "A18 storage write test finished"),
        ("        let legacyLogs: [String] = [", "A19 storage accessible"),
        ("        let accountManager: AccountManager<TelegramAccountManagerTypes> = setupAccountManager(basePath: rootPath + \"/accounts-metadata\", isTemporary: false, isReadOnly: false, useCaches: true, removeDatabaseOnError: true, resetLocalSecrets: {", "A20 opening account database"),
        ("        self.accountManager = accountManager", "A21 account database opened"),
        ("        let pushRegistry = PKPushRegistry(queue: .main)", "A22 setting up push registry"),
        ("        let sharedContextSignal = currentPresentationDataAndSettings(accountManager: accountManager, systemUserInterfaceStyle: systemUserInterfaceStyle)", "A23 waiting for presentation settings"),
        ("            self.mainWindow?.hostView.containerView.backgroundColor =  initialPresentationDataAndSettings.presentationData.theme.chatList.backgroundColor", "A24 presentation settings received"),
        ("            let sharedContext = SharedAccountContextImpl(mainWindow: self.mainWindow, sharedContainerPath: legacyBasePath, basePath: rootPath, encryptionParameters: encryptionParameters, accountManager: accountManager, appLockContext: appLockContext, notificationController: nil, applicationBindings: applicationBindings, initialPresentationDataAndSettings: initialPresentationDataAndSettings, networkArguments: networkArguments, hasInAppPurchases: buildConfig.isAppStoreBuild && buildConfig.apiId == 1, rootPath: rootPath, legacyBasePath: legacyBasePath, apsNotificationToken: self.notificationTokenPromise.get() |> map(Optional.init), voipNotificationToken: self.voipTokenPromise.get() |> map(Optional.init), firebaseSecretStream: self.firebaseSecretStream.get(), setNotificationCall: { call in", "A25 constructing shared account context"),
        ("            presentationDataPromise.set(sharedContext.presentationData)", "A26 shared account context constructed"),
        ("            let sharedApplicationContext = SharedApplicationContext(sharedContext: sharedContext, notificationManager: notificationManager, wakeupManager: wakeupManager)", "A27 constructing application context"),
        ("            Logger.shared.logToFile = loggingSettings.logToFile", "A28 shared application context available"),
        ("        self.context.set(self.sharedContextPromise.get()", "A29 subscribing to authorized account"),
        ("        self.authContext.set(self.sharedContextPromise.get()", "A30 subscribing to login account"),
        ("                    return UnauthorizedApplicationContext(apiId: buildConfig.apiId, apiHash: buildConfig.apiHash, sharedContext: sharedApplicationContext.sharedContext, account: account, otherAccountPhoneNumbers: otherAccountPhoneNumbers)", "A31 constructing login controller"),
        ("                let isReady: Signal<Bool, NoError> = context.isReady.get()", "A32 waiting for login controller readiness"),
        ("                    progressDisposable.dispose()", "A33 login controller ready"),
        ("                    self.mainWindow.present(context.rootController, on: .root)", "A34 presenting login controller"),
        ("                    self.mainWindow.viewController = context.rootController", "A35 presenting authorized root"),
        ("        self.maybeCheckForUpdates()\n        \n        if #available(iOS 13.0, *) {", "A36 startup services configured"),
        ("        let _ = self.urlSession(identifier: \"\\(baseAppBundleId).backroundSession\")", "A37 initializing background URL session"),
        ("        return true\n    }\n    \n    func application(_ application: UIApplication, configurationForConnecting", "A38 didFinishLaunching returning"),
        ("        let configuration = UISceneConfiguration(name: \"Default Configuration\", sessionRole: connectingSceneSession.role)", "S01 configuring UIKit scene"),
        ("        self.statusBarHost?.scene = scene", "S03 attaching scene to main window"),
        ("        self.window?.makeKeyAndVisible()", "S04 making window visible"),
    ]:
        source = mark_before(source, anchor, stage)
    source = replace_once(source, '        if !writeAbilityTestSuccess {\n', '        if !writeAbilityTestSuccess {\n            AyGraamStartupTrace.mark("E18 storage write test failed")\n            self.aygraamStartupError = "Storage write test failed (E18)"\n')
    source = replace_once(source, '        if maybeAppGroupUrl != nil {\n', '        if maybeAppGroupUrl != nil {\n            AyGraamStartupTrace.mark(standaloneAccessGroup == nil ? "A09 shared container available" : "A09 standalone container available")\n')
    source = replace_once(source, '        self.window?.makeKeyAndVisible()\n', '        self.window?.makeKeyAndVisible()\n        self.aygraamShowStartupPanel()\n        AyGraamStartupTrace.mark("S05 window visible, diagnostics installed")\n')
    source = replace_once(source, '        if let message = self.aygraamStartupError {\n            let alert = UIAlertController(title: "AyGraam", message: message, preferredStyle: .alert)\n            alert.addAction(UIAlertAction(title: "OK", style: .default, handler: nil))\n            self.window?.rootViewController?.present(alert, animated: true)\n            return\n        }', '        if self.aygraamStartupError != nil {\n            AyGraamStartupTrace.mark("E99 startup stopped; see preceding error")\n            return\n        }')
    source = replace_once(source, '                    self.mainWindow.present(context.rootController, on: .root)\n', '                    self.mainWindow.present(context.rootController, on: .root)\n                    self.aygraamWaitForVisibleRoot(context.rootController.view, kind: "login")\n')
    source = replace_once(source, '                    self.mainWindow.viewController = context.rootController\n', '                    self.mainWindow.viewController = context.rootController\n                    self.aygraamWaitForVisibleRoot(context.rootController.view, kind: "authorized")\n')
    source = replace_once(source, '    private var aygraamStartupError: String?\n', '    private var aygraamStartupError: String?\n' + """    private var aygraamStartupPanel: AyGraamStartupPanel?
    private var aygraamStartupFinished = false

    private func aygraamShowStartupPanel() {
        guard !self.aygraamStartupFinished, self.aygraamStartupPanel == nil, let window = self.window else { return }
        let panel = AyGraamStartupPanel(frame: window.bounds)
        panel.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        window.addSubview(panel)
        self.aygraamStartupPanel = panel
    }

    private func aygraamWaitForVisibleRoot(_ root: UIView, kind: String, attempt: Int = 0) {
        guard !self.aygraamStartupFinished else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [weak self, weak root] in
            guard let self, let root, !self.aygraamStartupFinished else { return }
            if let window = root.window, window.windowScene != nil, !window.isHidden,
               !root.isHidden, root.alpha > 0.0, root.bounds.width > 0, root.bounds.height > 0 {
                AyGraamStartupTrace.finish("OK root attached: " + kind)
                self.aygraamStartupFinished = true
                self.aygraamStartupPanel?.stop()
                self.aygraamStartupPanel?.removeFromSuperview()
                self.aygraamStartupPanel = nil
            } else if attempt < 39 {
                self.aygraamWaitForVisibleRoot(root, kind: kind, attempt: attempt + 1)
            } else {
                AyGraamStartupTrace.mark("E40 root not attached after 20 seconds: " + kind)
            }
        }
    }
""")
    launch_method = "    func application(_ application: UIApplication, didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {"
    source = replace_once(source, launch_method, """    func application(_ application: UIApplication, willFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        AyGraamStartupTrace.mark("A00 willFinishLaunching")
        return true
    }

""" + launch_method)
    return source + "\n\n" + helpers.rstrip() + "\n"

def patch_startup_shared_context(source):
    for anchor, stage in [
        ("            print(\"SharedAccountContextImpl: records appeared in \\(CFAbsoluteTimeGetCurrent() - startTime)\")", "C01 account records received"),
        ("            var addedSignals: [(AccountRecordId, Signal<AddedAccountResult, NoError>)] = []", "C02 processing account records"),
        ("                addedAuthSignal = accountWithId(accountManager: accountManager, networkArguments: networkArguments, id: authRecord.0, encryptionParameters: encryptionParameters, supplementary: !applicationBindings.isMainApp, isSupportUser: false, rootPath: rootPath, beginWithTestingEnvironment: authRecord.1, backupData: nil, auxiliaryMethods: makeTelegramAccountAuxiliaryMethods(uploadInBackground: appDelegate?.uploadInBackround))", "C03 opening login account"),
        ("                print(\"SharedAccountContextImpl: accounts processed in \\(CFAbsoluteTimeGetCurrent() - startTime)\")", "C06 account processing emitted"),
        ("                    self.activeAccountsPromise.set(.single(self.activeAccountsValue!))", "C07 publishing active accounts"),
        ("                    self.beginNewAuth(testingEnvironment: self.testingEnvironment)", "C08 no account exists; creating login account"),
    ]:
        source = mark_before(source, anchor, stage)
    source = replace_once(source, '                        case let .unauthorized(account):\n                            return .single(account)', '                        case let .unauthorized(account):\n                            AyGraamStartupTrace.mark("C04 login account opened")\n                            return .single(account)')
    source = replace_once(source, '                        case .upgrading:\n                            return .complete()', '                        case .upgrading:\n                            AyGraamStartupTrace.mark("C05 login account upgrading")\n                            return .complete()')
    return source

def patch_startup_scene(source):
    source = mark_before(source, "        guard session.role == .windowApplication, let windowScene = scene as? UIWindowScene else {", "S02 SceneDelegate willConnect")
    source = replace_once(source, "        guard let appDelegate = self.appDelegate else {\n            return\n        }\n        #if targetEnvironment(macCatalyst)", '        guard let appDelegate = self.appDelegate else {\n            AyGraamStartupTrace.mark("E02 AppDelegate not available")\n            return\n        }\n        #if targetEnvironment(macCatalyst)')
    return mark_before(source, "        self.appDelegate?.handleDidBecomeActive()", "S06 scene became active")

def patch_diagnostic_plist(source):
    pattern = r'(?ms)^plist_fragment\(\s*\n\s*name = "TelegramInfoPlist",.*?^\)'
    matches = list(re.finditer(pattern, source))
    if len(matches) != 1:
        raise ValueError("TelegramInfoPlist changed")
    match = matches[0]
    fragment = replace_once(match.group(), "    <key>UIFileSharingEnabled</key>\n    <false/>", "    <key>UIFileSharingEnabled</key>\n    <true/>\n    <key>LSSupportsOpeningDocumentsInPlace</key>\n    <true/>")
    return source[:match.start()] + fragment + source[match.end():]


def patch_tree(root, unsigned=False):
    path = root / "submodules/TelegramUI/Sources/AppDelegate.swift"
    method = (ROOT / "patches/update-method.swift").read_text()
    source = replace_updater(path.read_text(), method)
    if unsigned:
        source = patch_standalone_launch(source)
        source = patch_startup_diagnostics(source, (ROOT / "patches/startup-diagnostics.swift").read_text())
        source = patch_background_registration(source)
        wakeup = root / "submodules/TelegramUI/Sources/SharedWakeupManager.swift"
        wakeup.write_text(patch_background_uploads(wakeup.read_text()))
        scene = root / "submodules/TelegramUI/Sources/SceneDelegate.swift"
        scene.write_text(patch_startup_scene(scene.read_text()))
        shared = root / "submodules/TelegramUI/Sources/SharedAccountContext.swift"
        shared.write_text(patch_startup_shared_context(shared.read_text()))
        main = root / "Telegram/Telegram-iOS/main.m"
        main.write_text((ROOT / "patches/startup-main.m").read_text())
        passcode = root / "submodules/PasscodeCore/Sources/Passcode.swift"
        passcode.write_text(patch_standalone_passcode(passcode.read_text()))
    path.write_text(source)
    plist = root / "Telegram/Telegram-iOS/Info.plist"
    text = plist.read_text()
    old = "<string>${APP_NAME}</string>"
    if text.count(old) != 1:
        raise ValueError("Upstream display name changed")
    plist.write_text(text.replace(old, "<string>AyGraam</string>", 1))
    bazel_build = root / "Telegram/BUILD"
    build_source = patch_generated_display_name(bazel_build.read_text())
    if unsigned:
        build_source = patch_diagnostic_plist(build_source)
    bazel_build.write_text(build_source)
    if unsigned:
        make = root / "build-system/Make/Make.py"
        make.write_text(patch_cached_build(make.read_text()))

def config(root, output):
    template = root / "build-system/appstore-configuration.json"
    data = json.loads(template.read_text())
    api_id, api_hash = [os.environ.get(k, "") for k in ("TG_API_ID", "TG_API_HASH")]
    # Use the team of Telegram's public, self-signed, build-only fixtures.
    # The user's real team and signature are supplied by ESign after compilation.
    team = data["team_id"]
    bundle = os.environ.get("AYGRAAM_BUNDLE_ID") or "net.aygraam.ios"
    if not api_id.isdigit() or int(api_id) <= 0 or not re.fullmatch(r"[a-fA-F0-9]{32}", api_hash) or not re.fullmatch(r"[A-Z0-9]{10}", team):
        raise ValueError("Configure TG_API_ID and TG_API_HASH in Actions secrets; check upstream fixture team")
    if not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", bundle):
        raise ValueError("Invalid bundle identifier")
    if bundle == data["bundle_id"] or bundle.startswith("ph.telegra.Telegraph."):
        raise ValueError("AyGraam needs its own final bundle identifier")
    # Compile with upstream's public fixture namespace, then rebind the IPA before ESign.
    data.update(api_id=api_id, api_hash=api_hash, team_id=team,
                app_specific_url_scheme="aygraam", is_internal_build="false",
                is_appstore_build="true", enable_siri=False, enable_icloud=False)
    output.write_text(json.dumps(data, indent=2))
    output.chmod(0o600)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("upstream", type=pathlib.Path)
    parser.add_argument("--config", type=pathlib.Path)
    parser.add_argument("--unsigned", action="store_true")
    args = parser.parse_args()
    patch_tree(args.upstream, unsigned=args.unsigned)
    if args.config:
        config(args.upstream, args.config)

