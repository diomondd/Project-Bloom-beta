package com.projectbloom.project_bloom_storage_probe.timeguard

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.AtomicFile
import android.util.Base64
import android.system.Os
import android.system.OsConstants
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.nio.charset.StandardCharsets
import java.security.KeyStore
import java.security.MessageDigest
import javax.crypto.KeyGenerator
import javax.crypto.Mac
import javax.crypto.SecretKey

/** Authenticated, installation-local state. It is deliberately outside Android backup. */
class TimeGuardStateStore(context: Context) {
    private val directory = File(context.noBackupFilesDir, "time").apply {
        if (!exists() && !mkdirs()) error("Cannot create TimeGuard directory")
    }
    private val atomicFile = AtomicFile(File(directory, "time_state.json"))

    @Synchronized
    fun read(): PersistedTimeState? {
        if (!hasCommittedStateArtifact()) {
            if (getMacKey(createIfMissing = false) != null) {
                throw TimeGuardIntegrityException("time_state_missing_for_existing_hmac_key")
            }
            return null
        }
        try {
            val key = getMacKey(createIfMissing = false)
                ?: throw TimeGuardIntegrityException("hmac_key_missing_for_existing_state")
            // openRead restores AtomicFile's previous committed copy when a write was interrupted.
            val input = atomicFile.openRead()
            val recoveredSize = atomicFile.baseFile.length()
            if (recoveredSize <= 0 || recoveredSize > MAX_STATE_BYTES) {
                input.close()
                throw TimeGuardIntegrityException("time_state_file_size_invalid")
            }
            val envelopeText = input.bufferedReader(StandardCharsets.UTF_8).use { it.readText() }
            val envelope = JSONObject(envelopeText)
            require(envelope.getInt("envelopeVersion") == 1) { "unsupported_time_state_envelope" }
            val payload = envelope.getString("payload")
            val suppliedMac = Base64.decode(envelope.getString("mac"), Base64.NO_WRAP)
            val expectedMac = calculateMac(key, payload.toByteArray(StandardCharsets.UTF_8))
            if (!MessageDigest.isEqual(suppliedMac, expectedMac)) {
                throw TimeGuardIntegrityException("time_state_hmac_mismatch")
            }
            return decodeState(JSONObject(payload))
        } catch (error: TimeGuardIntegrityException) {
            throw error
        } catch (error: Exception) {
            throw TimeGuardIntegrityException("time_state_decode_or_read_failed", error)
        }
    }

    @Synchronized
    fun write(state: PersistedTimeState) {
        val hasState = hasCommittedStateArtifact()
        val existingKey = getMacKey(createIfMissing = false)
        if (!hasState && existingKey != null) {
            throw TimeGuardIntegrityException("time_state_missing_for_existing_hmac_key")
        }
        val key = existingKey ?: getMacKey(createIfMissing = !hasState)
            ?: throw TimeGuardIntegrityException("hmac_key_unavailable")
        val payload = encodeState(state).toString()
        val mac = calculateMac(key, payload.toByteArray(StandardCharsets.UTF_8))
        val envelope = JSONObject()
            .put("envelopeVersion", 1)
            .put("payload", payload)
            .put("mac", Base64.encodeToString(mac, Base64.NO_WRAP))
        var output: FileOutputStream? = null
        try {
            output = atomicFile.startWrite()
            output.write(envelope.toString().toByteArray(StandardCharsets.UTF_8))
            output.flush()
            output.fd.sync()
            atomicFile.finishWrite(output)
            output = null
            try {
                syncDirectory()
            } catch (syncError: Exception) {
                // Keep the authenticated file: deleting it could turn a durability error into
                // an apparently fresh installation on the next process start.
                throw syncError
            }
        } catch (error: Throwable) {
            if (output != null) atomicFile.failWrite(output)
            throw error
        }
    }

    private fun syncDirectory() {
        val descriptor = Os.open(directory.absolutePath, OsConstants.O_RDONLY, 0)
        try {
            Os.fsync(descriptor)
        } finally {
            Os.close(descriptor)
        }
    }

    private fun hasCommittedStateArtifact(): Boolean {
        val base = atomicFile.baseFile
        return base.exists() || File(base.absolutePath + ".bak").exists()
    }

    private fun getMacKey(createIfMissing: Boolean): SecretKey? {
        val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val existing = keyStore.getKey(KEY_ALIAS, null) as? SecretKey
        if (existing != null) return existing
        if (!createIfMissing) return null
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_HMAC_SHA256, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(KEY_ALIAS, KeyProperties.PURPOSE_SIGN)
                .setDigests(KeyProperties.DIGEST_SHA256)
                .build(),
        )
        return generator.generateKey()
    }

    private fun calculateMac(key: SecretKey, data: ByteArray): ByteArray =
        Mac.getInstance("HmacSHA256").run {
            init(key)
            doFinal(data)
        }

    private fun encodeState(state: PersistedTimeState): JSONObject = JSONObject()
        .put("formatVersion", state.formatVersion)
        .put("installationId", state.installationId)
        .put("revision", state.revision)
        .put("state", state.state.name)
        .put("stateReason", state.stateReason)
        .put("stateSinceWallUtcMs", state.stateSinceWallUtcMs)
        .putNullable("databaseGeneration", state.databaseGeneration)
        .putNullable("restoreId", state.restoreId)
        .putNullable("bootCount", state.bootCount)
        .put("lastObserved", state.lastObserved?.let(::encodeSample) ?: JSONObject.NULL)
        .put("lastTrusted", state.lastTrusted?.let(::encodeAnchor) ?: JSONObject.NULL)
        .put("observation", state.observation?.let(::encodeObservation) ?: JSONObject.NULL)
        .putNullable("lastAnomalyOffsetMs", state.lastAnomalyOffsetMs)
        .putNullable("lastAnomalyWallUtcMs", state.lastAnomalyWallUtcMs)

    private fun encodeSample(sample: TimeSample) = JSONObject()
        .put("wallUtcMs", sample.wallUtcMs)
        .put("elapsedRealtimeMs", sample.elapsedRealtimeMs)
        .putNullable("bootCount", sample.bootCount)
        .put("timezoneId", sample.timezoneId)
        .put("observedUtcOffsetSeconds", sample.observedUtcOffsetSeconds)
        .putNullable("networkUtcMs", sample.networkUtcMs)

    private fun encodeAnchor(anchor: TrustedAnchor) = JSONObject()
        .put("wallUtcMs", anchor.wallUtcMs)
        .put("elapsedRealtimeMs", anchor.elapsedRealtimeMs)
        .put("bootCount", anchor.bootCount)
        .put("quality", anchor.quality)
        .put("revision", anchor.revision)

    private fun encodeObservation(value: Observation) = JSONObject()
        .put("startWallUtcMs", value.startWallUtcMs)
        .put("startElapsedRealtimeMs", value.startElapsedRealtimeMs)
        .put("bootCount", value.bootCount)
        .put("kind", value.kind)

    private fun decodeState(json: JSONObject): PersistedTimeState {
        val formatVersion = json.getInt("formatVersion")
        require(formatVersion == 1) { "unsupported_time_state_payload_version" }
        val state = PersistedTimeState(
            formatVersion = formatVersion,
            installationId = json.getString("installationId"),
            revision = json.getLong("revision"),
            state = TrustState.valueOf(json.getString("state")),
            stateReason = json.getString("stateReason"),
            stateSinceWallUtcMs = json.getLong("stateSinceWallUtcMs"),
            databaseGeneration = json.nullableString("databaseGeneration"),
            restoreId = json.nullableString("restoreId"),
            bootCount = json.nullableLong("bootCount"),
            lastObserved = json.nullableObject("lastObserved")?.let(::decodeSample),
            lastTrusted = json.nullableObject("lastTrusted")?.let(::decodeAnchor),
            observation = json.nullableObject("observation")?.let(::decodeObservation),
            lastAnomalyOffsetMs = json.nullableLong("lastAnomalyOffsetMs"),
            lastAnomalyWallUtcMs = json.nullableLong("lastAnomalyWallUtcMs"),
        )
        require(state.revision >= 0) { "negative_time_state_revision" }
        require(state.installationId.isNotBlank()) { "missing_installation_id" }
        require(state.stateSinceWallUtcMs >= 0) { "state_since_time_invalid" }
        require(state.bootCount == null || state.bootCount >= 0) { "boot_count_invalid" }
        if (state.lastTrusted != null) {
            val anchor = state.lastTrusted
            require(state.bootCount != null && anchor.bootCount == state.bootCount) {
                "trusted_anchor_boot_mismatch"
            }
            require(anchor.wallUtcMs >= 0 && anchor.elapsedRealtimeMs >= 0 &&
                anchor.quality.isNotBlank() && anchor.revision >= 0 && anchor.revision <= state.revision) {
                "trusted_anchor_invalid"
            }
        }
        if (state.observation != null) {
            val observation = state.observation
            require(state.bootCount != null && observation.bootCount == state.bootCount) {
                "observation_boot_mismatch"
            }
            require(observation.startWallUtcMs >= 0 && observation.startElapsedRealtimeMs >= 0 && observation.kind.isNotBlank()) {
                "observation_invalid"
            }
        }
        if (state.lastObserved != null) {
            val observed = state.lastObserved
            require(observed.bootCount == state.bootCount) { "last_observed_boot_mismatch" }
            require(observed.elapsedRealtimeMs >= 0 && observed.wallUtcMs >= 0 && observed.timezoneId.isNotBlank()) {
                "last_observed_time_invalid"
            }
            require(observed.observedUtcOffsetSeconds in -86_400..86_400) { "last_observed_offset_invalid" }
            require(observed.networkUtcMs == null || observed.networkUtcMs >= 0) { "last_observed_network_time_invalid" }
            if (state.lastTrusted != null) {
                require(state.lastTrusted.elapsedRealtimeMs <= observed.elapsedRealtimeMs) {
                    "trusted_anchor_after_last_observation"
                }
            }
            if (state.observation != null) {
                require(state.observation.startElapsedRealtimeMs <= observed.elapsedRealtimeMs) {
                    "observation_after_last_observation"
                }
            }
        }
        return state
    }

    private fun decodeSample(json: JSONObject) = TimeSample(
        wallUtcMs = json.getLong("wallUtcMs"),
        elapsedRealtimeMs = json.getLong("elapsedRealtimeMs"),
        bootCount = json.nullableLong("bootCount"),
        timezoneId = json.getString("timezoneId"),
        observedUtcOffsetSeconds = if (json.has("observedUtcOffsetSeconds")) {
            json.getInt("observedUtcOffsetSeconds")
        } else {
            // Read old prototype files written before the field was made explicit.
            json.getInt("utcOffsetSeconds")
        },
        networkUtcMs = json.nullableLong("networkUtcMs"),
    )

    private fun decodeAnchor(json: JSONObject) = TrustedAnchor(
        wallUtcMs = json.getLong("wallUtcMs"),
        elapsedRealtimeMs = json.getLong("elapsedRealtimeMs"),
        bootCount = json.getLong("bootCount"),
        quality = json.getString("quality"),
        revision = if (json.has("revision")) json.getLong("revision") else 0L,
    )

    private fun decodeObservation(json: JSONObject) = Observation(
        startWallUtcMs = json.getLong("startWallUtcMs"),
        startElapsedRealtimeMs = json.getLong("startElapsedRealtimeMs"),
        bootCount = json.getLong("bootCount"),
        kind = json.getString("kind"),
    )

    private fun JSONObject.putNullable(name: String, value: Any?): JSONObject =
        put(name, value ?: JSONObject.NULL)

    private fun JSONObject.nullableString(name: String): String? =
        if (isNull(name)) null else getString(name)

    private fun JSONObject.nullableLong(name: String): Long? =
        if (isNull(name)) null else getLong(name)

    private fun JSONObject.nullableObject(name: String): JSONObject? =
        if (isNull(name)) null else getJSONObject(name)

    companion object {
        private const val KEY_ALIAS = "com.projectbloom.timeguard.state.hmac.v1"
        private const val MAX_STATE_BYTES = 128 * 1024L
    }
}

class TimeGuardIntegrityException(message: String, cause: Throwable? = null) :
    IllegalStateException(message, cause)
