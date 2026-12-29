#!/usr/bin/env python3
"""Apply Bloom's Android storage-probe hardening to a Flutter-created project."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / "android"
APP_GRADLE_CANDIDATES = [ANDROID / "app" / "build.gradle.kts", ANDROID / "app" / "build.gradle"]
MANIFEST = ANDROID / "app" / "src" / "main" / "AndroidManifest.xml"
XML_DIR = ANDROID / "app" / "src" / "main" / "res" / "xml"

DATA_EXTRACTION_RULES = """<?xml version=\"1.0\" encoding=\"utf-8\"?>
<data-extraction-rules>
    <cloud-backup>
        <exclude domain=\"root\" path=\".\" />
        <exclude domain=\"file\" path=\".\" />
        <exclude domain=\"database\" path=\".\" />
        <exclude domain=\"sharedpref\" path=\".\" />
        <exclude domain=\"external\" path=\".\" />
        <exclude domain=\"device_root\" path=\".\" />
        <exclude domain=\"device_file\" path=\".\" />
        <exclude domain=\"device_database\" path=\".\" />
        <exclude domain=\"device_sharedpref\" path=\".\" />
    </cloud-backup>
    <device-transfer>
        <exclude domain=\"root\" path=\".\" />
        <exclude domain=\"file\" path=\".\" />
        <exclude domain=\"database\" path=\".\" />
        <exclude domain=\"sharedpref\" path=\".\" />
        <exclude domain=\"external\" path=\".\" />
        <exclude domain=\"device_root\" path=\".\" />
        <exclude domain=\"device_file\" path=\".\" />
        <exclude domain=\"device_database\" path=\".\" />
        <exclude domain=\"device_sharedpref\" path=\".\" />
    </device-transfer>
</data-extraction-rules>
"""


def patch_min_sdk(path: Path) -> None:
    original = path.read_text(encoding="utf-8")
    if path.name.endswith(".kts"):
        updated, count = re.subn(r"(?m)^([ \t]*minSdk[ \t]*=[ \t]*)flutter\.minSdkVersion\b", r"\g<1>24", original)
        if count == 0 and not re.search(r"(?m)^\s*minSdk\s*=\s*24\s*$", original):
            raise RuntimeError(f"Could not safely set minSdk=24 in {path}; inspect Gradle file manually.")
    else:
        updated, count = re.subn(r"(?m)^([ \t]*minSdkVersion[ \t]+)flutter\.minSdkVersion\b", r"\g<1>24", original)
        if count == 0 and not re.search(r"(?m)^\s*minSdkVersion\s+24\s*$", original):
            raise RuntimeError(f"Could not safely set minSdkVersion 24 in {path}; inspect Gradle file manually.")
    path.write_text(updated, encoding="utf-8")


def patch_manifest(path: Path) -> None:
    original = path.read_text(encoding="utf-8")
    match = re.search(r"<application\b[^>]*>", original, flags=re.DOTALL)
    if not match:
        raise RuntimeError(f"Could not find <application> in {path}.")

    tag = match.group(0)
    attributes = {
        "android:allowBackup": "false",
        "android:fullBackupContent": "false",
        "android:dataExtractionRules": "@xml/data_extraction_rules",
    }
    for name, value in attributes.items():
        pattern = rf"{re.escape(name)}=\"[^\"]*\""
        replacement = f'{name}="{value}"'
        if re.search(pattern, tag):
            tag = re.sub(pattern, replacement, tag)
        else:
            tag = tag[:-1] + f'\n        {replacement}>'
    path.write_text(original[:match.start()] + tag + original[match.end():], encoding="utf-8")


def main() -> None:
    if not ANDROID.exists() or not MANIFEST.exists():
        raise SystemExit(
            "Android project not found. Run `flutter create --platforms=android .` "
            "from the probe directory first."
        )
    gradle = next((p for p in APP_GRADLE_CANDIDATES if p.exists()), None)
    if gradle is None:
        raise SystemExit("android/app/build.gradle(.kts) not found; unsupported Flutter Android template.")

    patch_min_sdk(gradle)
    patch_manifest(MANIFEST)
    XML_DIR.mkdir(parents=True, exist_ok=True)
    (XML_DIR / "data_extraction_rules.xml").write_text(DATA_EXTRACTION_RULES, encoding="utf-8")

    manifest = MANIFEST.read_text(encoding="utf-8")
    required = [
        'android:allowBackup="false"',
        'android:fullBackupContent="false"',
        'android:dataExtractionRules="@xml/data_extraction_rules"',
    ]
    missing = [value for value in required if value not in manifest]
    if missing:
        raise SystemExit(f"Android manifest verification failed: {missing}")
    print("PASS: Android minSdk=24")
    print("PASS: Android Auto Backup disabled")
    print("PASS: cloud backup and device-transfer exclusion rules written")
    print("NOTE: inspect the generated manifest/Gradle diff before building.")


if __name__ == "__main__":
    main()
