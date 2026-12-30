package com.projectbloom.project_bloom_storage_probe.timeguard

import android.content.Context
import android.os.Build
import android.os.SystemClock
import android.provider.Settings
import java.util.TimeZone
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/** Serializes every read/modify/write of the authenticated local TimeGuard file. */
object TimeGuardRuntime {
    private val executor: ExecutorService = Executors.newSingleThreadExecutor { runnable ->
        Thread(runnable, "bloom-timeguard-state").apply { isDaemon = true }
    }

    private val policy = TimeGuardPolicy.prototype()
    private val stateLock = Any()
    private var runtimeLockReason: String? = null

    fun sample(context: Context): TimeGuardAssessment = synchronized(stateLock) {
        runtimeLockReason?.let { return@synchronized lockedAssessment(it) }
        val appContext = context.applicationContext
        try {
            val store = TimeGuardStateStore(appContext)
            val now = captureSample(appContext)
            val current = store.read()
            val next = TimeGuardEngine.evaluate(current, now, policy)
            if (current == null || next.state != current) store.write(next.state)
            next
        } catch (error: TimeGuardIntegrityException) {
            runtimeLockReason = error.message ?: "time_state_integrity_failure"
            lockedAssessment(runtimeLockReason!!)
        } catch (error: Exception) {
            // A failed durable state operation latches a process-local integrity lock.
            runtimeLockReason = "time_state_storage_failure:${error.javaClass.simpleName}"
            lockedAssessment(runtimeLockReason!!)
        }
    }

    fun sampleAsync(context: Context, onComplete: ((TimeGuardAssessment) -> Unit)? = null) {
        executor.execute {
            val result = sample(context)
            onComplete?.invoke(result)
        }
    }

    fun setDatabaseContext(
        context: Context,
        databaseGeneration: String,
        restoreId: String?,
        operation: String,
    ): TimeGuardAssessment = synchronized(stateLock) {
        runtimeLockReason?.let { return@synchronized lockedAssessment(it) }
        val appContext = context.applicationContext
        try {
            val store = TimeGuardStateStore(appContext)
            val sample = captureSample(appContext)
            val loaded = store.read()
            val base = loaded ?: TimeGuardEngine.evaluate(null, sample, policy).state
            val next = applyDatabaseContext(base, sample, databaseGeneration, restoreId, operation)
            if (loaded == null || next != base) store.write(next)
            val assessed = TimeGuardEngine.evaluate(next, sample, policy)
            if (assessed.state != next) store.write(assessed.state)
            assessed
        } catch (error: TimeGuardIntegrityException) {
            runtimeLockReason = error.message ?: "time_state_integrity_failure"
            lockedAssessment(runtimeLockReason!!)
        } catch (error: Exception) {
            runtimeLockReason = "time_state_context_failure:${error.javaClass.simpleName}"
            lockedAssessment(runtimeLockReason!!)
        }
    }

    fun setDatabaseContextAsync(
        context: Context,
        databaseGeneration: String,
        restoreId: String?,
        operation: String,
        onComplete: (TimeGuardAssessment) -> Unit,
    ) {
        executor.execute {
            val result = setDatabaseContext(context, databaseGeneration, restoreId, operation)
            onComplete(result)
        }
    }

    fun lockIntegrity(context: Context, reason: String): TimeGuardAssessment = synchronized(stateLock) {
        runtimeLockReason = reason
        try {
            val store = TimeGuardStateStore(context.applicationContext)
            val sample = captureSample(context.applicationContext)
            val current = store.read() ?: TimeGuardEngine.evaluate(null, sample, policy).state
            val locked = TimeGuardEngine.lockIntegrity(current, sample.wallUtcMs, reason)
                .copy(lastObserved = sample)
            store.write(locked)
            TimeGuardAssessment(locked, null, "UNVERIFIABLE", false, false, null, sample)
        } catch (error: Exception) {
            runtimeLockReason = "integrity_lock_persist_failed:${error.javaClass.simpleName}"
            lockedAssessment(runtimeLockReason!!)
        }
    }

    private fun applyDatabaseContext(
        current: PersistedTimeState,
        sample: TimeSample,
        generation: String,
        newRestoreId: String?,
        operation: String,
    ): PersistedTimeState = TimeGuardEngine.applyDatabaseContext(
        current = current,
        sample = sample,
        databaseGeneration = generation,
        restoreId = newRestoreId,
        operation = operation,
    )

    private fun captureSample(context: Context): TimeSample {
        val wall = System.currentTimeMillis()
        val elapsed = SystemClock.elapsedRealtime()
        val bootCount = try {
            val value = Settings.Global.getInt(context.contentResolver, Settings.Global.BOOT_COUNT, -1)
            if (value >= 0) value.toLong() else null
        } catch (_: Exception) {
            null
        }
        val zone = TimeZone.getDefault().id
        val offsetSeconds = TimeZone.getDefault().getOffset(wall) / 1000
        val networkUtc = if (Build.VERSION.SDK_INT >= 33) {
            try {
                SystemClock.currentNetworkTimeClock().millis()
            } catch (_: Exception) {
                null
            }
        } else null
        return TimeSample(
            wallUtcMs = wall,
            elapsedRealtimeMs = elapsed,
            bootCount = bootCount,
            timezoneId = zone,
            observedUtcOffsetSeconds = offsetSeconds,
            networkUtcMs = networkUtc,
        )
    }

    private fun lockedAssessment(reason: String): TimeGuardAssessment {
        val state = PersistedTimeState(
            installationId = "unavailable",
            state = TrustState.INTEGRITY_LOCKED,
            stateReason = reason,
            stateSinceWallUtcMs = System.currentTimeMillis(),
        )
        return TimeGuardAssessment(state, null, "UNVERIFIABLE", false, false, null)
    }
}
