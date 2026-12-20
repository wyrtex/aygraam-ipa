import pathlib, plistlib, re, sys, zipfile

with zipfile.ZipFile(sys.argv[1]) as archive:
    paths = [p for p in archive.namelist() if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", p)]
    if len(paths) != 1:
        raise SystemExit("Expected exactly one main app in IPA")
    data = plistlib.loads(archive.read(paths[0]))
    executable = str(pathlib.PurePosixPath(paths[0]).parent / data["CFBundleExecutable"])
    assert executable in archive.namelist(), "Missing app executable"
    assert data["CFBundleDisplayName"] == "AyGraam", "Incorrect display name"
    assert data["CFBundleIdentifier"] == sys.argv[2], "Incorrect bundle ID"
    build = str(data["CFBundleVersion"])
    assert build.isdigit(), "Build must be numeric"
    assert archive.testzip() is None, "Corrupted IPA"
    print(build)
