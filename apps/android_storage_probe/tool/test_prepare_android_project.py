from pathlib import Path
import importlib.util
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("prepare_android_project", ROOT / "tool/prepare_android_project.py")
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)

checks = []
def check(label, condition):
    checks.append((label, bool(condition)))

with tempfile.TemporaryDirectory(prefix="bloom_android_prep_test_") as tmp:
    tmp = Path(tmp)
    kts = tmp / "build.gradle.kts"
    kts.write_text("android {\n  defaultConfig {\n    minSdk = flutter.minSdkVersion\n  }\n}\n", encoding="utf-8")
    module.patch_min_sdk(kts)
    check("Kotlin Gradle minSdk is raised to 24", "minSdk = 24" in kts.read_text())

    groovy = tmp / "build.gradle"
    groovy.write_text("android {\n  defaultConfig {\n    minSdkVersion flutter.minSdkVersion\n  }\n}\n", encoding="utf-8")
    module.patch_min_sdk(groovy)
    check("Groovy Gradle minSdk is raised to 24", "minSdkVersion 24" in groovy.read_text())

    manifest = tmp / "AndroidManifest.xml"
    manifest.write_text(
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android">'
        '<application android:label="Probe"><activity android:name=".MainActivity" />'
        '</application></manifest>',
        encoding="utf-8",
    )
    module.patch_manifest(manifest)
    root = ET.parse(manifest).getroot()
    app = root.find("application")
    ns = "{http://schemas.android.com/apk/res/android}"
    check("Manifest remains valid XML", app is not None)
    check(
        "Manifest has required backup controls",
        app is not None
        and app.get(ns + "allowBackup") == "false"
        and app.get(ns + "fullBackupContent") == "false"
        and app.get(ns + "dataExtractionRules") == "@xml/data_extraction_rules",
    )

    rules = ET.fromstring(module.DATA_EXTRACTION_RULES)
    cloud = rules.find("cloud-backup")
    transfer = rules.find("device-transfer")
    expected = {
        "root", "file", "database", "sharedpref", "external",
        "device_root", "device_file", "device_database", "device_sharedpref",
    }
    actual_cloud = {x.attrib["domain"] for x in cloud.findall("exclude")} if cloud is not None else set()
    actual_transfer = {x.attrib["domain"] for x in transfer.findall("exclude")} if transfer is not None else set()
    check("Cloud backup and D2D both exclude all app storage domains", actual_cloud == expected and actual_transfer == expected)

for label, ok in checks:
    print(("PASS" if ok else "FAIL") + ": " + label)
print(f"RESULT: {sum(ok for _, ok in checks)}/{len(checks)} Android preparation fixture checks passed")
if not all(ok for _, ok in checks):
    raise SystemExit(1)
