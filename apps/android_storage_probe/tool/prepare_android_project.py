#!/usr/bin/env python3
"""Apply Bloom Android storage and TIME-001 native scaffolding after flutter create."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / "android"
APP_GRADLE_CANDIDATES = [ANDROID / "app" / "build.gradle.kts", ANDROID / "app" / "build.gradle"]
MANIFEST = ANDROID / "app" / "src" / "main" / "AndroidManifest.xml"
XML_DIR = ANDROID / "app" / "src" / "main" / "res" / "xml"
TEMPLATES = ROOT / "tool" / "android_templates"

DATA_EXTRACTION_RULES = """<?xml version="1.0" encoding="utf-8"?>
<data-extraction-rules>
    <cloud-backup>
        <exclude domain="root" path="." />
        <exclude domain="file" path="." />
        <exclude domain="database" path="." />
        <exclude domain="sharedpref" path="." />
        <exclude domain="external" path="." />
        <exclude domain="device_root" path="." />
        <exclude domain="device_file" path="." />
        <exclude domain="device_database" path="." />
        <exclude domain="device_sharedpref" path="." />
    </cloud-backup>
    <device-transfer>
        <exclude domain="root" path="." />
        <exclude domain="file" path="." />
        <exclude domain="database" path="." />
        <exclude domain="sharedpref" path="." />
        <exclude domain="external" path="." />
        <exclude domain="device_root" path="." />
        <exclude domain="device_file" path="." />
        <exclude domain="device_database" path="." />
        <exclude domain="device_sharedpref" path="." />
    </device-transfer>
</data-extraction-rules>
"""

RECEIVER_XML = '''
        <receiver
            android:name=".timeguard.TimeSetReceiver"
            android:enabled="true"
            android:exported="false">
            <intent-filter>
                <action android:name="android.intent.action.TIME_SET" />
                <action android:name="android.intent.action.TIMEZONE_CHANGED" />
            </intent-filter>
        </receiver>
'''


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
        tag = re.sub(pattern, replacement, tag) if re.search(pattern, tag) else tag[:-1] + f'\n        {replacement}>'
    updated = original[:match.start()] + tag + original[match.end():]

    receiver_marker = 'android:name=".timeguard.TimeSetReceiver"'
    if receiver_marker not in updated:
        close = updated.find("</application>")
        if close < 0:
            raise RuntimeError(f"Could not find </application> in {path}.")
        updated = updated[:close] + RECEIVER_XML + updated[close:]
    path.write_text(updated, encoding="utf-8")


def patch_test_dependencies(path: Path) -> None:
    original = path.read_text(encoding="utf-8")
    if path.name.endswith(".kts"):
        block = re.search(r"(?s)(dependencies\s*\{)(.*?)(\n\})", original)
        if block is None:
            original += "\n\ndependencies {\n}\n"
            block = re.search(r"(?s)(dependencies\s*\{)(.*?)(\n\})", original)
        assert block is not None
        body = block.group(2)
        entries = [
            ('junit:junit:4.13.2', 'testImplementation("junit:junit:4.13.2")'),
            ('androidx.test:core:', 'androidTestImplementation("androidx.test:core:1.7.0")'),
            ('androidx.test:runner:', 'androidTestImplementation("androidx.test:runner:1.7.0")'),
            ('androidx.test.ext:junit:', 'androidTestImplementation("androidx.test.ext:junit:1.3.0")'),
        ]
    else:
        block = re.search(r"(?s)(dependencies\s*\{)(.*?)(\n\})", original)
        if block is None:
            original += "\n\ndependencies {\n}\n"
            block = re.search(r"(?s)(dependencies\s*\{)(.*?)(\n\})", original)
        assert block is not None
        body = block.group(2)
        entries = [
            ('junit:junit:4.13.2', "testImplementation 'junit:junit:4.13.2'"),
            ('androidx.test:core:', "androidTestImplementation 'androidx.test:core:1.7.0'"),
            ('androidx.test:runner:', "androidTestImplementation 'androidx.test:runner:1.7.0'"),
            ('androidx.test.ext:junit:', "androidTestImplementation 'androidx.test.ext:junit:1.3.0'"),
        ]
    versions = {
        "androidx.test:core": "1.7.0",
        "androidx.test:runner": "1.7.0",
        "androidx.test.ext:junit": "1.3.0",
    }
    for module, version in versions.items():
        pattern = rf"(androidTestImplementation\s*(?:\(\s*)?['\"]{re.escape(module)}:)[^'\"]+(['\"]\s*\)?)"
        body = re.sub(pattern, rf"\g<1>{version}\g<2>", body)
    additions = [line for marker, line in entries if marker not in body]
    if additions:
        body = body + "\n    " + "\n    ".join(additions)
        original = original[:block.start(2)] + body + original[block.end(2):]
    force_marker = "// Project Bloom AndroidX Test version alignment"
    if force_marker not in original:
        original += f'''\n\n{force_marker}\nconfigurations.configureEach {{\n    resolutionStrategy.force(\n        "androidx.test:core:1.7.0",\n        "androidx.test:runner:1.7.0",\n        "androidx.test.ext:junit:1.3.0"\n    )\n}}\n'''
    path.write_text(original, encoding="utf-8")

def patch_instrumentation_runner(path: Path) -> None:
    original = path.read_text(encoding="utf-8")
    if "androidx.test.runner.AndroidJUnitRunner" in original:
        return
    if path.name.endswith(".kts"):
        default_config = re.search(r"(?s)(defaultConfig\s*\{)(.*?)(\n\s*\})", original)
        if default_config is None:
            raise RuntimeError(f"Could not find defaultConfig block in {path}.")
        line = '\n        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"'
    else:
        default_config = re.search(r"(?s)(defaultConfig\s*\{)(.*?)(\n\s*\})", original)
        if default_config is None:
            raise RuntimeError(f"Could not find defaultConfig block in {path}.")
        line = '\n        testInstrumentationRunner "androidx.test.runner.AndroidJUnitRunner"'
    updated = original[:default_config.end(2)] + line + original[default_config.end(2):]
    path.write_text(updated, encoding="utf-8")


def install_native_sources() -> None:
    package_root = ANDROID / "app" / "src" / "main" / "kotlin" / "com" / "projectbloom" / "project_bloom_storage_probe"
    timeguard_root = package_root / "timeguard"
    timeguard_root.mkdir(parents=True, exist_ok=True)
    shutil.copy2(TEMPLATES / "MainActivity.kt", package_root / "MainActivity.kt")
    for source in (TEMPLATES / "timeguard").glob("*.kt"):
        shutil.copy2(source, timeguard_root / source.name)

    test_root = ANDROID / "app" / "src" / "test" / "kotlin" / "com" / "projectbloom" / "project_bloom_storage_probe" / "timeguard"
    test_root.mkdir(parents=True, exist_ok=True)
    for source in (TEMPLATES / "tests").glob("*.kt"):
        shutil.copy2(source, test_root / source.name)

    android_test_root = ANDROID / "app" / "src" / "androidTest" / "kotlin" / "com" / "projectbloom" / "project_bloom_storage_probe" / "timeguard"
    android_test_root.mkdir(parents=True, exist_ok=True)
    for source in (TEMPLATES / "android_tests").glob("*.kt"):
        shutil.copy2(source, android_test_root / source.name)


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
    patch_test_dependencies(gradle)
    patch_instrumentation_runner(gradle)
    patch_manifest(MANIFEST)
    XML_DIR.mkdir(parents=True, exist_ok=True)
    (XML_DIR / "data_extraction_rules.xml").write_text(DATA_EXTRACTION_RULES, encoding="utf-8")
    install_native_sources()

    manifest = MANIFEST.read_text(encoding="utf-8")
    required = [
        'android:allowBackup="false"',
        'android:fullBackupContent="false"',
        'android:dataExtractionRules="@xml/data_extraction_rules"',
        'android:name=".timeguard.TimeSetReceiver"',
        'android:exported="false"',
    ]
    missing = [value for value in required if value not in manifest]
    if missing:
        raise SystemExit(f"Android manifest verification failed: {missing}")
    if not (package_root := ANDROID / "app" / "src" / "main" / "kotlin" / "com" / "projectbloom" / "project_bloom_storage_probe" / "MainActivity.kt").exists():
        raise SystemExit("MainActivity TimeGuard bridge was not installed.")
    print("PASS: Android minSdk=24")
    print("PASS: Android Auto Backup disabled")
    print("PASS: cloud backup and device-transfer exclusions written")
    print("PASS: TimeGuard MainActivity bridge installed")
    print("PASS: manifest receiver installed for TIME_SET and TIMEZONE_CHANGED")
    print("PASS: deterministic Kotlin TimeGuard unit tests installed")
    print("PASS: Android instrumentation runner and Keystore/AtomicFile tests installed")
    print("NOTE: inspect the generated manifest/Gradle diff before building.")


if __name__ == "__main__":
    main()
