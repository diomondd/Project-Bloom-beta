package com.projectbloom.project_bloom_storage_probe.timeguard

import android.content.ComponentName
import android.content.Context
import android.content.pm.PackageManager
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertThrows
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.security.KeyStore

@RunWith(AndroidJUnit4::class)
class TimeGuardStateStoreInstrumentedTest {
    private lateinit var context: Context
    private lateinit var stateFile: File

    @Before
    fun setUp() {
        context = ApplicationProvider.getApplicationContext()
        clearArtifactsAndKey()
        stateFile = File(File(context.noBackupFilesDir, "time"), "time_state.json")
    }

    @After
    fun tearDown() {
        clearArtifactsAndKey()
    }

    @Test
    fun keystoreHmacStateRoundTrips() {
        val expected = freshState()
        val store = TimeGuardStateStore(context)
        assertEquals(null, store.read())

        store.write(expected)

        assertTrueFileExists(stateFile)
        assertEquals(expected, TimeGuardStateStore(context).read())
    }

    @Test
    fun modifiedStatePayloadFailsHmacVerification() {
        TimeGuardStateStore(context).write(freshState())
        val original = stateFile.readText(Charsets.UTF_8)
        check(original.contains("BOOT_UNVERIFIED"))
        stateFile.writeText(original.replace("BOOT_UNVERIFIED", "TRUSTED"), Charsets.UTF_8)

        assertThrows(TimeGuardIntegrityException::class.java) {
            TimeGuardStateStore(context).read()
        }
    }

    @Test
    fun missingStateFileWithExistingKeystoreKeyFailsClosed() {
        TimeGuardStateStore(context).write(freshState())
        check(stateFile.delete())

        assertThrows(TimeGuardIntegrityException::class.java) {
            TimeGuardStateStore(context).read()
        }
    }

    @Test
    fun existingStateWithoutItsKeystoreKeyFailsClosed() {
        TimeGuardStateStore(context).write(freshState())
        val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        assertNotNull(keyStore.getKey(KEY_ALIAS, null))
        keyStore.deleteEntry(KEY_ALIAS)

        assertThrows(TimeGuardIntegrityException::class.java) {
            TimeGuardStateStore(context).read()
        }
    }

    @Test
    fun atomicFileRestoresLastCommittedBackupBeforeReading() {
        val expected = freshState()
        TimeGuardStateStore(context).write(expected)
        val backup = File(stateFile.absolutePath + ".bak")
        backup.writeBytes(stateFile.readBytes())
        stateFile.writeText("partial-corrupt-write", Charsets.UTF_8)

        assertEquals(expected, TimeGuardStateStore(context).read())
        assertFalse(backup.exists())
    }

    @Test
    fun clockChangeReceiverIsDeclaredNonExported() {
        val info = context.packageManager.getReceiverInfo(
            ComponentName(context, TimeSetReceiver::class.java),
            PackageManager.GET_META_DATA,
        )
        assertFalse(info.exported)
    }

    private fun freshState(): PersistedTimeState = TimeGuardEngine.evaluate(
        current = null,
        sample = TimeSample(
            wallUtcMs = 1_800_000_000_000L,
            elapsedRealtimeMs = 5_000L,
            bootCount = 42L,
            timezoneId = "UTC",
            observedUtcOffsetSeconds = 0,
        ),
        policy = TimeGuardPolicy.prototype(),
    ).state

    private fun clearArtifactsAndKey() {
        File(context.noBackupFilesDir, "time").deleteRecursively()
        val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        if (keyStore.containsAlias(KEY_ALIAS)) keyStore.deleteEntry(KEY_ALIAS)
    }

    private fun assertTrueFileExists(file: File) {
        org.junit.Assert.assertTrue("Expected TimeGuard state at ${file.absolutePath}", file.isFile)
    }

    companion object {
        private const val KEY_ALIAS = "com.projectbloom.timeguard.state.hmac.v1"
    }
}
