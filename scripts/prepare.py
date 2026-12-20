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

def patch_tree(root):
    path = root / "submodules/TelegramUI/Sources/AppDelegate.swift"
    method = (ROOT / "patches/update-method.swift").read_text()
    path.write_text(replace_updater(path.read_text(), method))
    plist = root / "Telegram/Telegram-iOS/Info.plist"
    text = plist.read_text()
    old = "<string>${APP_NAME}</string>"
    if text.count(old) != 1:
        raise ValueError("Upstream display name changed")
    plist.write_text(text.replace(old, "<string>AyGraam</string>", 1))

def config(root, output):
    template = root / "build-system/template_minimal_development_configuration.json"
    data = json.loads(template.read_text())
    api_id, api_hash, team = [os.environ.get(k, "") for k in ("TG_API_ID", "TG_API_HASH", "APPLE_TEAM_ID")]
    bundle = os.environ.get("AYGRAAM_BUNDLE_ID") or "net.aygraam.ios"
    if not api_id.isdigit() or int(api_id) <= 0 or not re.fullmatch(r"[a-fA-F0-9]{32}", api_hash) or not re.fullmatch(r"[A-Z0-9]{10}", team):
        raise ValueError("Configure TG_API_ID, TG_API_HASH, APPLE_TEAM_ID in Actions secrets")
    if not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", bundle):
        raise ValueError("Invalid bundle identifier")
    data.update(bundle_id=bundle, api_id=api_id, api_hash=api_hash, team_id=team,
                app_specific_url_scheme="aygraam", is_internal_build="false",
                is_appstore_build="false", enable_siri=False, enable_icloud=False)
    output.write_text(json.dumps(data, indent=2))
    output.chmod(0o600)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("upstream", type=pathlib.Path)
    parser.add_argument("--config", type=pathlib.Path)
    args = parser.parse_args()
    patch_tree(args.upstream)
    if args.config:
        config(args.upstream, args.config)
