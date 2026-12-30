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
    kts.write_text("android {\n  defaultConfig {\n    minSdk = flutter.minSdkVersion\n  }\n}\ndependencies {\n    androidTestImplementation(\"androidx.test:core:1.3.0\")\n    androidTestImplementation(\"androidx.test:runner:1.3.0\")\n    androidTestImplementation(\"androidx.test.ext:junit:1.2.0\")\n}\n", encoding="utf-8")
    module.patch_min_sdk(kts)
    module.patch_test_dependencies(kts)
    module.patch_instrumentation_runner(kts)
    kts_text = kts.read_text()
    check("Kotlin Gradle minSdk is raised to 24", "minSdk = 24" in kts_text)
    check("Kotlin Gradle installs JUnit and AndroidX instrumentation dependencies", all(term in kts_text for term in [
        'testImplementation("junit:junit:4.13.2")',
        'androidTestImplementation("androidx.test:core:1.7.0")',
        'androidTestImplementation("androidx.test:runner:1.7.0")',
        'androidTestImplementation("androidx.test.ext:junit:1.3.0")',
    ]))
    check("Kotlin Gradle replaces stale AndroidX Test pins", all(version not in kts_text for version in [
        'androidx.test:core:1.3.0',
        'androidx.test:runner:1.3.0',
        'androidx.test.ext:junit:1.2.0',
    ]))
    check("Kotlin Gradle configures AndroidJUnitRunner", 'testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"' in kts_text)
    check("Kotlin Gradle aligns AndroidX Test versions across configurations", all(term in kts_text for term in [
        "// Project Bloom AndroidX Test version alignment",
        '"androidx.test:runner:1.7.0"',
        "configurations.configureEach",
    ]))

    groovy = tmp / "build.gradle"
    groovy.write_text("android {\n  defaultConfig {\n    minSdkVersion flutter.minSdkVersion\n  }\n}\ndependencies {\n    androidTestImplementation 'androidx.test:runner:1.3.0'\n}\n", encoding="utf-8")
    module.patch_min_sdk(groovy)
    module.patch_test_dependencies(groovy)
    module.patch_instrumentation_runner(groovy)
    groovy_text = groovy.read_text()
    check("Groovy Gradle minSdk is raised to 24", "minSdkVersion 24" in groovy_text)
    check("Groovy Gradle replaces stale AndroidX Test runner pin", "androidTestImplementation 'androidx.test:runner:1.7.0'" in groovy_text and "runner:1.3.0" not in groovy_text)
    check("Groovy Gradle configures AndroidJUnitRunner", 'testInstrumentationRunner "androidx.test.runner.AndroidJUnitRunner"' in groovy_text)
    check("Groovy Gradle aligns AndroidX Test versions across configurations", "configurations.configureEach" in groovy_text and '"androidx.test:runner:1.7.0"' in groovy_text)
    module.patch_test_dependencies(groovy)
    check("AndroidX Test alignment patch is idempotent", groovy_text == groovy.read_text())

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
    receiver = app.find("receiver") if app is not None else None
    check(
        "Manifest contains non-exported TIME_SET/TIMEZONE_CHANGED receiver",
        receiver is not None
        and receiver.get(ns + "name") == ".timeguard.TimeSetReceiver"
        and receiver.get(ns + "exported") == "false"
        and {x.attrib.get("{http://schemas.android.com/apk/res/android}name") for x in receiver.findall("intent-filter/action")} == {
            "android.intent.action.TIME_SET", "android.intent.action.TIMEZONE_CHANGED"
        },
    )
    module.patch_manifest(manifest)
    root_after_second_patch = ET.parse(manifest).getroot()
    app_after_second_patch = root_after_second_patch.find("application")
    check("Manifest receiver patch is idempotent", len(app_after_second_patch.findall("receiver")) == 1)

    kts = tmp / "app.gradle.kts"
    kts.write_text("plugins {}\ndependencies {\n    implementation(\"x:y:1\")\n}\n", encoding="utf-8")
    module.patch_test_dependencies(kts)
    check("Kotlin Gradle test dependency patch is idempotent", kts.read_text().count('testImplementation("junit:junit:4.13.2")') == 1)
    groovy_junit = tmp / "app.gradle"
    groovy_junit.write_text("dependencies {\n    implementation 'x:y:1'\n}\n", encoding="utf-8")
    module.patch_test_dependencies(groovy_junit)
    check("Groovy Gradle test dependency patch is idempotent", groovy_junit.read_text().count("testImplementation 'junit:junit:4.13.2'") == 1)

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

    original_android = module.ANDROID
    module.ANDROID = tmp / "android"
    template_test_root = module.ANDROID / "app" / "src" / "test" / "kotlin" / "fixture"
    template_test_root.mkdir(parents=True, exist_ok=True)
    module.install_native_sources()
    installed_main = module.ANDROID / "app" / "src" / "main" / "kotlin" / "com" / "projectbloom" / "project_bloom_storage_probe" / "MainActivity.kt"
    installed_engine = module.ANDROID / "app" / "src" / "main" / "kotlin" / "com" / "projectbloom" / "project_bloom_storage_probe" / "timeguard" / "TimeGuardEngine.kt"
    installed_test = module.ANDROID / "app" / "src" / "test" / "kotlin" / "com" / "projectbloom" / "project_bloom_storage_probe" / "timeguard" / "TimeGuardEngineTest.kt"
    installed_android_test = module.ANDROID / "app" / "src" / "androidTest" / "kotlin" / "com" / "projectbloom" / "project_bloom_storage_probe" / "timeguard" / "TimeGuardStateStoreInstrumentedTest.kt"
    check("Native Flutter bridge copied into generated Android source", installed_main.exists() and "com.projectbloom/time_guard" in installed_main.read_text())
    check("TimeGuard engine and storage sources copied", installed_engine.exists() and (installed_engine.parent / "TimeGuardStateStore.kt").exists() and (installed_engine.parent / "TimeGuardRuntime.kt").exists())
    check("Kotlin JVM unit tests copied into generated Android test source", installed_test.exists())
    check("Android Keystore/AtomicFile instrumentation tests copied", installed_android_test.exists())
    module.ANDROID = original_android

# Guard the hosted emulator script against relative-cd leakage between commands.
workflow = (ROOT.parents[1] / ".github" / "workflows" / "android-storage-probe.yml").read_text(encoding="utf-8")
workflow_lines = [line.strip() for line in workflow.splitlines()]
check(
    "Emulator Gradle command changes directory in the same shell command",
    'cd "$GITHUB_WORKSPACE/apps/android_storage_probe/android" && ./gradlew :app:connectedDebugAndroidTest' in workflow_lines,
)
check(
    "Emulator Flutter integration command changes directory in the same shell command",
    'cd "$GITHUB_WORKSPACE/apps/android_storage_probe" && flutter test integration_test/sqlcipher_drift_smoke_test.dart -d emulator-5554' in workflow_lines,
)

for label, ok in checks:
    print(("PASS" if ok else "FAIL") + ": " + label)
print(f"RESULT: {sum(ok for _, ok in checks)}/{len(checks)} Android preparation fixture checks passed")
if not all(ok for _, ok in checks):
    raise SystemExit(1)
