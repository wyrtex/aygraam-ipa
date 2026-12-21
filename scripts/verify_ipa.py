import pathlib
import plistlib
import re
import sys
import zipfile

def verify_ipa(path, expected_id):
    with zipfile.ZipFile(path) as archive:
        paths = [p for p in archive.namelist() if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", p)]
        if len(paths) != 1:
            raise ValueError(f"Expected exactly one main app in IPA, found {paths!r}")
        data = plistlib.loads(archive.read(paths[0]))
        executable_name = data.get("CFBundleExecutable")
        executable = str(pathlib.PurePosixPath(paths[0]).parent / str(executable_name))
        if not executable_name or executable not in archive.namelist() or archive.getinfo(executable).file_size == 0:
            raise ValueError(f"Missing or empty app executable: {executable!r}")
        name = data.get("CFBundleDisplayName")
        bundle = data.get("CFBundleIdentifier")
        build = str(data.get("CFBundleVersion", ""))
        print(f"IPA metadata: name={name!r}, bundle={bundle!r}, build={build!r}, executable={executable_name!r}", file=sys.stderr)
        if name != "AyGraam":
            raise ValueError(f"Incorrect display name: expected AyGraam, got {name!r}")
        if bundle != expected_id:
            raise ValueError(f"Incorrect bundle ID: expected {expected_id!r}, got {bundle!r}")
        if not build.isdigit():
            raise ValueError(f"Build must be numeric, got {build!r}")
        if data.get("UIFileSharingEnabled") is not True or data.get("LSSupportsOpeningDocumentsInPlace") is not True:
            raise ValueError("Startup diagnostic log is not accessible in Files")
        scene_entries = data.get("UIApplicationSceneManifest", {}).get("UISceneConfigurations", {}).get("UIWindowSceneSessionRoleApplication", [])
        if not any(entry.get("UISceneDelegateClassName") == "SceneDelegate" for entry in scene_entries):
            raise ValueError("Missing main UIKit SceneDelegate configuration")
        bad_file = archive.testzip()
        if bad_file is not None:
            raise ValueError(f"Corrupted IPA entry: {bad_file!r}")
        return build

if __name__ == "__main__":
    try:
        print(verify_ipa(sys.argv[1], sys.argv[2]))
    except (ValueError, OSError, zipfile.BadZipFile) as exc:
        raise SystemExit(str(exc))

