# AyGraam — recovery baseline

This directory deliberately preserves the user-owned tg-ayo source revision
`51701ad6beffb39322fd7480ca6b071b56757abb` (branch fix/ipa-path, successful
[Actions run 16](https://github.com/wyrtex/tg-ayo/actions/runs/44530433396)).
The upstream ref, patch, branding scripts, build-only profile script and
assets are byte-for-byte copies of that revision. The active Actions workflow
uses the same macOS 26 build route and pins Telegram-iOS 13.2
(`14a2ebfc4632055855d49926e31f2b0c6d6e8edc`).
Only the app display name, final bundle ID, build number and artifact name
differ, plus non-invasive CI validation. No previous AyGraam startup patch
is applied. The final app still requires valid re-signing in ESign; the
bundled test certificates are not valid for installing on a device.

The old 13.5 experimental source and scripts remain in the parent directory,
and the prior workflow is preserved in Git history. This is a launch-control
build, not a final product: previous AyGraam diagnostics, custom release
updater and encrypted compiled cache are not applied to it. Test the phone
number screen first; passcode/keychain behavior and the other features need
device validation before normal use. Do not replace the known working
tg-ayo install (different bundle ID).
