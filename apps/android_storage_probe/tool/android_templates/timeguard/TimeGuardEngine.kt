package com.projectbloom.project_bloom_storage_probe.timeguard

/** Pure Kotlin policy engine. No Android APIs: deterministic and JVM-testable. */
enum class TrustState {
    TRUSTED,
    TIME_ANOMALY,
    BOOT_UNVERIFIED,
    RESTORE_UNVERIFIED,
    INTEGRITY_LOCKED,
}

data class TimeSample(
    val wallUtcMs: Long,
    val elapsedRealtimeMs: Long,
    val bootCount: Long?,
    val timezoneId: String,
    val observedUtcOffsetSeconds: Int,
    val networkUtcMs: Long? = null,
)

data class TrustedAnchor(
    val wallUtcMs: Long,
    val elapsedRealtimeMs: Long,
    val bootCount: Long,
    val quality: String,
    /** State revision at which this trusted anchor was created. */
    val revision: Long,
)

data class Observation(
    val startWallUtcMs: Long,
    val startElapsedRealtimeMs: Long,
    val bootCount: Long,
    val kind: String,
)

data class PersistedTimeState(
    val formatVersion: Int = 1,
    val installationId: String,
    val revision: Long = 0,
    val state: TrustState,
    val stateReason: String,
    val stateSinceWallUtcMs: Long,
    val databaseGeneration: String? = null,
    val restoreId: String? = null,
    val bootCount: Long? = null,
    val lastObserved: TimeSample? = null,
    val lastTrusted: TrustedAnchor? = null,
    val observation: Observation? = null,
    val lastAnomalyOffsetMs: Long? = null,
    val lastAnomalyWallUtcMs: Long? = null,
)

data class TimeGuardPolicy(
    val anomalyThresholdMs: Long,
    val recoveryToleranceMs: Long,
    val observationDurationMs: Long,
) {
    init {
        require(anomalyThresholdMs > 0)
        require(recoveryToleranceMs >= 0)
        require(recoveryToleranceMs < anomalyThresholdMs)
        require(observationDurationMs > 0)
    }

    companion object {
        /** Prototype-only values. Tune on target Android devices before production approval. */
        fun prototype(): TimeGuardPolicy = TimeGuardPolicy(
            anomalyThresholdMs = 5 * 60 * 1000L,
            recoveryToleranceMs = 60 * 1000L,
            observationDurationMs = 24 * 60 * 60 * 1000L,
        )
    }
}

data class TimeGuardAssessment(
    val state: PersistedTimeState,
    val resolvedUtcMs: Long?,
    val evidenceQuality: String,
    val canGrantNonCalendarRewards: Boolean,
    val canGrantCalendarRewards: Boolean,
    val clockOffsetMs: Long?,
    /** The sample supplied to this evaluation, even when persisted state is unchanged. */
    val currentSample: TimeSample? = null,
    /** Time-zone offset at resolvedUtcMs, not at a potentially incorrect wall-clock value. */
    val resolvedUtcOffsetSeconds: Int? = null,
    val anchorRevision: Long? = null,
)

object TimeGuardEngine {
    private val trustStatePriority = mapOf(
        TrustState.TRUSTED to 0,
        TrustState.BOOT_UNVERIFIED to 1,
        TrustState.TIME_ANOMALY to 2,
        TrustState.RESTORE_UNVERIFIED to 3,
        TrustState.INTEGRITY_LOCKED to 4,
    )

    internal fun highestPriority(vararg states: TrustState): TrustState =
        states.maxBy { trustStatePriority.getValue(it) }

    fun evaluate(
        current: PersistedTimeState?,
        sample: TimeSample,
        policy: TimeGuardPolicy,
    ): TimeGuardAssessment {
        if (sample.elapsedRealtimeMs < 0 || sample.wallUtcMs < 0 ||
            (sample.bootCount != null && sample.bootCount < 0) ||
            (sample.networkUtcMs != null && sample.networkUtcMs < 0) ||
            sample.timezoneId.isBlank() || sample.observedUtcOffsetSeconds !in -86_400..86_400) {
            return locked(current, sample, "invalid_time_sample")
        }

        if (current == null) {
            val state = PersistedTimeState(
                installationId = java.util.UUID.randomUUID().toString(),
                state = TrustState.BOOT_UNVERIFIED,
                stateReason = "first_observation_requires_stability_window",
                stateSinceWallUtcMs = sample.wallUtcMs,
                bootCount = sample.bootCount,
                lastObserved = sample,
                // Without BOOT_COUNT we cannot prove that elapsedRealtime belongs to this boot.
                // Keep facts non-calendar; begin observation only when a boot identity is available.
                observation = sample.bootCount?.let { observation(sample, "initial_boot") },
            )
            return assessment(state, sample, null, "UNVERIFIABLE", null)
        }

        if (current.state == TrustState.INTEGRITY_LOCKED) {
            return assessment(current, sample, null, "UNVERIFIABLE", null)
        }

        val previous = current.lastObserved
        if (previous != null && previous.bootCount == sample.bootCount &&
            previous.elapsedRealtimeMs > sample.elapsedRealtimeMs) {
            return locked(current, sample, "elapsed_realtime_regressed_without_boot_change")
        }

        val bootChanged = current.bootCount != null && sample.bootCount != null &&
            current.bootCount != sample.bootCount
        if (bootChanged) {
            val preservedState = if (current.state == TrustState.TRUSTED) {
                TrustState.BOOT_UNVERIFIED
            } else highestPriority(current.state, TrustState.BOOT_UNVERIFIED)
            val state = current.copy(
                revision = current.revision + 1,
                state = preservedState,
                stateReason = when (preservedState) {
                    TrustState.TIME_ANOMALY -> "reboot_during_time_anomaly_new_monotonic_chain_required"
                    TrustState.RESTORE_UNVERIFIED -> "reboot_during_restore_observation"
                    else -> "device_rebooted_new_observation_required"
                },
                stateSinceWallUtcMs = sample.wallUtcMs,
                bootCount = sample.bootCount,
                lastObserved = sample,
                lastTrusted = null,
                observation = observation(sample, "post_reboot"),
            )
            return assessment(state, sample, null, "UNVERIFIABLE", null)
        }

        if (sample.bootCount == null) {
            val preservedState = if (current.state == TrustState.TRUSTED) {
                TrustState.BOOT_UNVERIFIED
            } else highestPriority(current.state, TrustState.BOOT_UNVERIFIED)
            if (current.bootCount == null && current.state == preservedState &&
                current.lastTrusted == null && current.observation == null) {
                return assessment(current, sample, null, "UNVERIFIABLE", null)
            }
            val state = current.copy(
                revision = current.revision + 1,
                state = preservedState,
                stateReason = "boot_count_unavailable_monotonic_chain_not_persistable",
                stateSinceWallUtcMs = current.stateSinceWallUtcMs,
                bootCount = null,
                lastObserved = sample,
                lastTrusted = null,
                observation = null,
            )
            return assessment(state, sample, null, "UNVERIFIABLE", null)
        }

        val anchor = current.lastTrusted
        if (anchor != null && anchor.bootCount == sample.bootCount) {
            val elapsedDelta = safeSubtract(sample.elapsedRealtimeMs, anchor.elapsedRealtimeMs)
                ?: return locked(current, sample, "elapsed_delta_overflow")
            if (elapsedDelta < 0) return locked(current, sample, "elapsed_delta_negative")
            val expectedUtc = safeAdd(anchor.wallUtcMs, elapsedDelta)
                ?: return locked(current, sample, "expected_utc_overflow")
            val offset = safeSubtract(sample.wallUtcMs, expectedUtc)
                ?: return locked(current, sample, "clock_offset_overflow")
            val absoluteOffset = safeAbs(offset)
                ?: return locked(current, sample, "clock_offset_absolute_overflow")

            if (absoluteOffset > policy.anomalyThresholdMs) {
                if (current.state == TrustState.TIME_ANOMALY && current.observation == null &&
                    current.stateReason == "wall_clock_diverged_from_trusted_monotonic_chain") {
                    return assessment(current, sample, expectedUtc, anchor.quality, offset)
                }
                val state = current.copy(
                    revision = current.revision + 1,
                    state = TrustState.TIME_ANOMALY,
                    stateReason = "wall_clock_diverged_from_trusted_monotonic_chain",
                    stateSinceWallUtcMs = if (current.state == TrustState.TIME_ANOMALY) current.stateSinceWallUtcMs else sample.wallUtcMs,
                    bootCount = sample.bootCount,
                    lastObserved = sample,
                    // Preserve lastTrusted. It is the basis for expectedUtc while this boot continues.
                    observation = null,
                    lastAnomalyOffsetMs = offset,
                    lastAnomalyWallUtcMs = sample.wallUtcMs,
                )
                return assessment(state, sample, expectedUtc, anchor.quality, offset)
            }

            if (current.state == TrustState.TIME_ANOMALY) {
                if (absoluteOffset <= policy.recoveryToleranceMs) {
                    val existing = current.observation
                    val obs = if (existing != null && existing.bootCount == sample.bootCount &&
                        existing.kind == "same_boot_anomaly_recovery") {
                        existing
                    } else observation(sample, "same_boot_anomaly_recovery")
                    val duration = safeSubtract(sample.elapsedRealtimeMs, obs.startElapsedRealtimeMs)
                        ?: return locked(current, sample, "recovery_duration_overflow")
                    if (duration < 0) return locked(current, sample, "recovery_duration_negative")
                    if (duration >= policy.observationDurationMs) {
                        val nextRevision = current.revision + 1
                        val recovered = current.copy(
                            revision = nextRevision,
                            state = TrustState.TRUSTED,
                            stateReason = "same_boot_monotonic_chain_recovered_after_stable_observation",
                            stateSinceWallUtcMs = sample.wallUtcMs,
                            bootCount = sample.bootCount,
                            lastObserved = sample,
                            lastTrusted = TrustedAnchor(
                                expectedUtc, sample.elapsedRealtimeMs, sample.bootCount, anchor.quality, nextRevision,
                            ),
                            observation = null,
                        )
                        return assessment(recovered, sample, expectedUtc, anchor.quality, 0L)
                    }
                    val recovering = if (current.observation == obs) current else current.copy(
                        revision = current.revision + 1,
                        stateReason = "clock_returned_near_expected_utc_stability_window_in_progress",
                        bootCount = sample.bootCount,
                        lastObserved = sample,
                        observation = obs,
                        lastAnomalyOffsetMs = offset,
                    )
                    return assessment(recovering, sample, expectedUtc, "TRUSTED_MONOTONIC_CHAIN", offset)
                }

                val stillAnomalous = if (current.observation == null &&
                    current.stateReason == "time_anomaly_not_yet_within_recovery_tolerance") {
                    current
                } else current.copy(
                    revision = current.revision + 1,
                    stateReason = "time_anomaly_not_yet_within_recovery_tolerance",
                    bootCount = sample.bootCount,
                    lastObserved = sample,
                    observation = null,
                    lastAnomalyOffsetMs = offset,
                    lastAnomalyWallUtcMs = sample.wallUtcMs,
                )
                return assessment(stillAnomalous, sample, expectedUtc, "TRUSTED_MONOTONIC_CHAIN", offset)
            }

            val trusted = if (current.state == TrustState.TRUSTED) current else current.copy(
                revision = current.revision + 1,
                state = TrustState.TRUSTED,
                stateReason = "trusted_same_boot_monotonic_chain",
                bootCount = sample.bootCount,
                lastObserved = sample,
                observation = null,
            )
            return assessment(trusted, sample, expectedUtc, anchor.quality, offset)
        }

        // No trusted anchor exists for this boot (first launch, reboot, or restore).
        val existingObservation = current.observation
        val obs = if (existingObservation != null && existingObservation.bootCount == sample.bootCount) {
            existingObservation
        } else {
            observation(sample, if (current.state == TrustState.RESTORE_UNVERIFIED) "restore_observation" else "boot_observation")
        }
        val observationElapsedDelta = safeSubtract(sample.elapsedRealtimeMs, obs.startElapsedRealtimeMs)
            ?: return locked(current, sample, "observation_elapsed_delta_overflow")
        if (observationElapsedDelta < 0) return locked(current, sample, "observation_elapsed_delta_negative")
        val observedExpected = safeAdd(obs.startWallUtcMs, observationElapsedDelta)
            ?: return locked(current, sample, "observation_expected_utc_overflow")
        val observationOffset = safeSubtract(sample.wallUtcMs, observedExpected)
            ?: return locked(current, sample, "observation_clock_offset_overflow")
        val absObservationOffset = safeAbs(observationOffset)
            ?: return locked(current, sample, "observation_clock_offset_absolute_overflow")

        if (absObservationOffset > policy.anomalyThresholdMs) {
            val restarted = current.copy(
                revision = current.revision + 1,
                state = TrustState.TIME_ANOMALY,
                stateReason = "wall_clock_changed_during_unverified_observation",
                stateSinceWallUtcMs = sample.wallUtcMs,
                bootCount = sample.bootCount,
                lastObserved = sample,
                lastTrusted = null,
                observation = observation(sample, "unanchored_anomaly_recovery"),
                lastAnomalyOffsetMs = observationOffset,
                lastAnomalyWallUtcMs = sample.wallUtcMs,
            )
            return assessment(restarted, sample, null, "UNVERIFIABLE", observationOffset)
        }

        if (absObservationOffset > policy.recoveryToleranceMs) {
            val resetObservation = observation(sample, "unverified_hysteresis_reset")
            val held = current.copy(
                revision = current.revision + 1,
                state = when (current.state) {
                    TrustState.RESTORE_UNVERIFIED -> TrustState.RESTORE_UNVERIFIED
                    TrustState.TIME_ANOMALY -> TrustState.TIME_ANOMALY
                    else -> TrustState.BOOT_UNVERIFIED
                },
                stateReason = "clock_offset_in_hysteresis_band_observation_restarted",
                bootCount = sample.bootCount,
                lastObserved = sample,
                lastTrusted = null,
                observation = resetObservation,
            )
            return assessment(held, sample, null, "UNVERIFIABLE", observationOffset)
        }

        val duration = safeSubtract(sample.elapsedRealtimeMs, obs.startElapsedRealtimeMs)
            ?: return locked(current, sample, "observation_duration_overflow")
        if (duration < 0) return locked(current, sample, "observation_duration_negative")
        if (duration >= policy.observationDurationMs) {
            val nextRevision = current.revision + 1
            val trusted = current.copy(
                revision = nextRevision,
                state = TrustState.TRUSTED,
                stateReason = "boot_or_restore_stability_observed_local_time_assumed",
                stateSinceWallUtcMs = sample.wallUtcMs,
                bootCount = sample.bootCount,
                lastObserved = sample,
                lastTrusted = TrustedAnchor(
                    obs.startWallUtcMs,
                    obs.startElapsedRealtimeMs,
                    sample.bootCount,
                    "BOOT_STABILITY_ASSUMED",
                    nextRevision,
                ),
                observation = null,
            )
            // Do not retroactively grant calendar rewards for the observation window.
            return assessment(trusted, sample, null, "BOOT_STABILITY_ASSUMED", observationOffset)
        }

        val nextState = when (current.state) {
                TrustState.RESTORE_UNVERIFIED -> TrustState.RESTORE_UNVERIFIED
                TrustState.TIME_ANOMALY -> TrustState.TIME_ANOMALY
                else -> TrustState.BOOT_UNVERIFIED
            }
        val nextReason = when (current.state) {
                TrustState.RESTORE_UNVERIFIED -> "restore_stability_observation_in_progress"
                TrustState.TIME_ANOMALY -> "unanchored_anomaly_recovery_observation_in_progress"
                else -> "boot_stability_observation_in_progress"
            }
        val next = if (current.state == nextState && current.stateReason == nextReason && current.observation == obs) {
            current
        } else current.copy(
            revision = current.revision + 1,
            state = nextState,
            stateReason = nextReason,
            bootCount = sample.bootCount,
            lastObserved = sample,
            observation = obs,
        )
        return assessment(next, sample, null, "UNVERIFIABLE", observationOffset)
    }


    /**
     * Applies database-operation evidence without weakening an existing integrity lock.
     * A restore is recognized even when TimeGuard has no prior database binding (for
     * example, importing a portable backup into a freshly installed app).
     */
    fun applyDatabaseContext(
        current: PersistedTimeState,
        sample: TimeSample,
        databaseGeneration: String,
        restoreId: String?,
        operation: String,
    ): PersistedTimeState {
        if (current.state == TrustState.INTEGRITY_LOCKED) return current
        if (databaseGeneration.isBlank()) {
            return lockIntegrity(current, sample.wallUtcMs, "database_generation_missing")
        }

        val oldGeneration = current.databaseGeneration
        val oldRestoreId = current.restoreId
        if (operation == "restore") {
            if (restoreId.isNullOrBlank() ||
                (oldGeneration != null &&
                    (oldGeneration == databaseGeneration || oldRestoreId == restoreId))) {
                return lockIntegrity(current, sample.wallUtcMs, "restore_metadata_transition_invalid")
            }
            return current.copy(
                revision = current.revision + 1,
                state = TrustState.RESTORE_UNVERIFIED,
                stateReason = "verified_restore_requires_new_time_observation",
                stateSinceWallUtcMs = sample.wallUtcMs,
                databaseGeneration = databaseGeneration,
                restoreId = restoreId,
                bootCount = sample.bootCount,
                lastObserved = sample,
                lastTrusted = null,
                observation = sample.bootCount?.let { observation(sample, "restore_observation") },
                lastAnomalyOffsetMs = null,
                lastAnomalyWallUtcMs = null,
            )
        }

        if (oldGeneration == null) {
            if (operation != "normal" && operation != "initial") {
                return lockIntegrity(current, sample.wallUtcMs, "database_operation_without_prior_binding")
            }
            return current.copy(
                revision = current.revision + 1,
                databaseGeneration = databaseGeneration,
                restoreId = restoreId,
            )
        }

        if (oldGeneration == databaseGeneration && oldRestoreId == restoreId) return current

        return when (operation) {
            "key_rotation", "migration", "purge" -> {
                if (oldRestoreId != restoreId) {
                    lockIntegrity(current, sample.wallUtcMs, "non_restore_operation_changed_restore_id")
                } else {
                    current.copy(
                        revision = current.revision + 1,
                        databaseGeneration = databaseGeneration,
                        restoreId = restoreId,
                    )
                }
            }
            else -> lockIntegrity(
                current,
                sample.wallUtcMs,
                "unexplained_database_generation_or_restore_id_change",
            )
        }
    }

    fun lockIntegrity(current: PersistedTimeState, wallUtcMs: Long, reason: String): PersistedTimeState =
        current.copy(
            revision = current.revision + 1,
            state = TrustState.INTEGRITY_LOCKED,
            stateReason = reason,
            stateSinceWallUtcMs = wallUtcMs,
            observation = null,
        )

    private fun observation(sample: TimeSample, kind: String) = Observation(
        startWallUtcMs = sample.wallUtcMs,
        startElapsedRealtimeMs = sample.elapsedRealtimeMs,
        bootCount = requireNotNull(sample.bootCount) { "observation_requires_boot_identity" },
        kind = kind,
    )

    private fun assessment(
        state: PersistedTimeState,
        sample: TimeSample,
        resolvedUtcMs: Long?,
        quality: String,
        offset: Long?,
    ): TimeGuardAssessment {
        val integrityOkay = state.state != TrustState.INTEGRITY_LOCKED
        val schemaQuality = when {
            resolvedUtcMs != null && quality == "TRUSTED_MONOTONIC_CHAIN" -> "TRUSTED_ANCHOR_CHAIN"
            quality == "BOOT_STABILITY_ASSUMED" -> "BOOT_STABILITY_ASSUMED"
            state.state == TrustState.RESTORE_UNVERIFIED -> "UNVERIFIED_RESTORE"
            state.state == TrustState.INTEGRITY_LOCKED -> "UNVERIFIED_INTEGRITY"
            state.state == TrustState.TIME_ANOMALY -> "UNVERIFIED_BOOT"
            else -> "UNVERIFIED_BOOT"
        }
        val canCalendar = integrityOkay && resolvedUtcMs != null &&
            schemaQuality in setOf("TRUSTED_ANCHOR_CHAIN", "BOOT_STABILITY_ASSUMED")
        return TimeGuardAssessment(
            state = state,
            resolvedUtcMs = resolvedUtcMs,
            evidenceQuality = schemaQuality,
            canGrantNonCalendarRewards = integrityOkay,
            canGrantCalendarRewards = canCalendar,
            clockOffsetMs = offset,
            currentSample = sample,
            resolvedUtcOffsetSeconds = resolvedUtcMs?.let {
                java.util.TimeZone.getTimeZone(sample.timezoneId).getOffset(it) / 1000
            },
            anchorRevision = state.lastTrusted?.revision,
        )
    }

    private fun locked(current: PersistedTimeState?, sample: TimeSample, reason: String): TimeGuardAssessment {
        val base = current ?: PersistedTimeState(
            installationId = java.util.UUID.randomUUID().toString(),
            state = TrustState.INTEGRITY_LOCKED,
            stateReason = reason,
            stateSinceWallUtcMs = sample.wallUtcMs,
            bootCount = sample.bootCount,
        )
        val locked = lockIntegrity(base, sample.wallUtcMs, reason).copy(lastObserved = sample)
        return assessment(locked, sample, null, "UNVERIFIABLE", null)
    }

    private fun safeAdd(left: Long, right: Long): Long? = try {
        Math.addExact(left, right)
    } catch (_: ArithmeticException) {
        null
    }

    private fun safeSubtract(left: Long, right: Long): Long? = try {
        Math.subtractExact(left, right)
    } catch (_: ArithmeticException) {
        null
    }

    private fun safeAbs(value: Long): Long? =
        if (value == Long.MIN_VALUE) null else kotlin.math.abs(value)
}
