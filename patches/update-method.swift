    private func maybeCheckForUpdates() {
        #if targetEnvironment(simulator)
        return
        #else
        let timestamp = CFAbsoluteTimeGetCurrent()
        if let previous = self.lastCheckForUpdatesTimestamp, timestamp - previous < 10.0 * 60.0 {
            return
        }
        self.lastCheckForUpdatesTimestamp = timestamp
        guard let endpoint = URL(string: "https://api.github.com/repos/wyrtex/aygraam-ipa/releases/latest"),
              let page = URL(string: "https://github.com/wyrtex/aygraam-ipa/releases/latest"),
              let currentString = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String,
              let current = Int(currentString) else {
            return
        }

        let _ = (self.sharedContextPromise.get()
        |> take(1)
        |> deliverOnMainQueue).start(next: { sharedContext in
            self.currentCheckForUpdatesDisposable.set((downloadHTTPData(url: endpoint)
            |> deliverOnMainQueue).start(next: { data in
                guard let release = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                      release["draft"] as? Bool == false,
                      release["prerelease"] as? Bool == false,
                      let tag = release["tag_name"] as? String,
                      tag.hasPrefix("build-"),
                      let latest = Int(tag.dropFirst(6)), latest > current,
                      let assets = release["assets"] as? [[String: Any]],
                      assets.contains(where: { ($0["name"] as? String) == "AyGraam.ipa" }) else {
                    return
                }
                let notes = String((release["body"] as? String ?? "").prefix(800))
                let presentationData = sharedContext.sharedContext.currentPresentationData.with { $0 }
                let alertController = textAlertController(
                    sharedContext: sharedContext.sharedContext,
                    title: "Доступно обновление AyGraam",
                    text: "Сборка \(latest)\n\n" + notes,
                    actions: [
                        TextAlertAction(type: .genericAction, title: presentationData.strings.Common_Cancel, action: {}),
                        TextAlertAction(type: .defaultAction, title: "Обновить", action: {
                            sharedContext.sharedContext.applicationBindings.openUrl(page.absoluteString)
                        })
                    ]
                )
                sharedContext.sharedContext.mainWindow?.present(alertController, on: .root, blockInteraction: false, completion: {})
            }))
        })
        #endif
    }
