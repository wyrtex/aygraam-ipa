"""Check that the production artifact includes the client port and launch instrumentation."""
import pathlib
import plistlib
import re
import sys
import zipfile


def verify(path, expected):
    with zipfile.ZipFile(path) as archive:
        manifest, = [n for n in archive.namelist() if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", n)]
        app = str(pathlib.PurePosixPath(manifest).parent)
        info = plistlib.loads(archive.read(manifest))
        if str(info["CFBundleVersion"]) != expected or info["CFBundleShortVersionString"] != "13.5":
            raise ValueError("Unexpected build or upstream version")
        if not info.get("NSSupportsLiveActivities"):
            raise ValueError("Missing Live Activities flag")
        if not any(x.startswith(app + "/PlugIns/") and "widget" in x.lower() and x.endswith(".appex/Info.plist") for x in archive.namelist()):
            raise ValueError("Missing widget extension")
        binary = archive.read(app + "/" + info["CFBundleExecutable"])
        if b"M00 main entered" not in binary:
            raise ValueError("Launch trace missing from main executable")
        for lib in ("TelegramCoreFramework", "TelegramUIFramework", "WidgetRuntimeFramework",
                    "PostboxFramework", "SwiftSignalKitFramework", "MtProtoKitFramework"):
            entry = app + "/Frameworks/" + lib + ".framework/" + lib
            if archive.getinfo(entry).file_size < 4096:
                raise ValueError("Empty framework " + lib)
        ui = archive.read(app + "/Frameworks/TelegramUIFramework.framework/TelegramUIFramework")
        if b"AyGraamTransferPreference" not in ui:
            raise ValueError("Transfer activity code missing")
        for marker in (b"AGProfileRefresh", b"ag.activity.plot", b"AGPrivateProfile"):
            if marker not in ui:
                raise ValueError("Missing AyGraam profile component " + marker.decode())
        print("Verified 13.5 client, widget, frameworks, startup, transfers, profile refresh, graph and field masks")


if __name__ == "__main__":
    verify(sys.argv[1], sys.argv[2])
