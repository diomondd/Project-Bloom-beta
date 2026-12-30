# Test evidence and gates

`Draft_0_10_Test_Summary.txt` and `reports/Project_Bloom_TIME_001_Test_Report_Draft_0_1.md` describe the latest local TIME-001, Kotlin engine, source-contract, Android setup, economy/domain and logical reference migration checks. `Android_CI_Readiness_Draft_0_10.md` records hosted baseline CI run #13 and the remaining device gates. Draft 0.8 test files/reports are retained as historical evidence.

The current PASS results use ordinary SQLite and a logical migration fixture. They do not prove actual Drift + SQLCipher runtime, Android Keystore/HMAC, BOOT_COUNT OEM behavior, manifest time-receiver delivery, elapsedRealtime behavior on physical devices, or file/database crash durability.

`DBENC-001` remains `DEVICE_VALIDATION_REQUIRED`; TIME-001 remains `ANDROID_DEVICE_VALIDATION_REQUIRED`.
