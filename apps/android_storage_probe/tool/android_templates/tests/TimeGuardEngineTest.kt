package com.projectbloom.project_bloom_storage_probe.timeguard

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TimeGuardEngineTest {
    private val policy = TimeGuardPolicy(
        anomalyThresholdMs = 100L,
        recoveryToleranceMs = 20L,
        observationDurationMs = 1_000L,
    )

    private fun sample(wall: Long, elapsed: Long, boot: Long = 1L) = TimeSample(
        wallUtcMs = wall,
        elapsedRealtimeMs = elapsed,
        bootCount = boot,
        timezoneId = "Europe/Warsaw",
        observedUtcOffsetSeconds = 3_600,
    )

    @Test
    fun trustStatePriorityMatchesTime001Order() {
        val expected = listOf(
            TrustState.TRUSTED,
            TrustState.BOOT_UNVERIFIED,
            TrustState.TIME_ANOMALY,
            TrustState.RESTORE_UNVERIFIED,
            TrustState.INTEGRITY_LOCKED,
        )
        for (left in expected) {
            for (right in expected) {
                val expectedState = expected[maxOf(expected.indexOf(left), expected.indexOf(right))]
                assertEquals(expectedState, TimeGuardEngine.highestPriority(left, right))
            }
        }
    }

    private fun trustedState(): PersistedTimeState {
        val first = TimeGuardEngine.evaluate(null, sample(10_000, 100), policy)
        assertEquals(TrustState.BOOT_UNVERIFIED, first.state.state)
        val afterWindow = TimeGuardEngine.evaluate(first.state, sample(11_000, 1_100), policy)
        assertEquals(TrustState.TRUSTED, afterWindow.state.state)
        assertFalse("Observation-window events are not backfilled", afterWindow.canGrantCalendarRewards)
        val nextEvent = TimeGuardEngine.evaluate(afterWindow.state, sample(11_100, 1_200), policy)
        assertTrue(nextEvent.canGrantCalendarRewards)
        return nextEvent.state
    }

    @Test
    fun initialBootRequiresObservationAndDoesNotBackfillCalendarRewards() {
        val first = TimeGuardEngine.evaluate(null, sample(10_000, 100), policy)
        assertEquals(TrustState.BOOT_UNVERIFIED, first.state.state)
        assertFalse(first.canGrantCalendarRewards)
        assertTrue(first.canGrantNonCalendarRewards)

        val finished = TimeGuardEngine.evaluate(first.state, sample(11_000, 1_100), policy)
        assertEquals(TrustState.TRUSTED, finished.state.state)
        assertNull(finished.resolvedUtcMs)
        assertFalse(finished.canGrantCalendarRewards)

        val next = TimeGuardEngine.evaluate(finished.state, sample(11_100, 1_200), policy)
        assertNotNull(next.resolvedUtcMs)
        assertTrue(next.canGrantCalendarRewards)
    }

    @Test
    fun sameBootWallClockJumpUsesTrustedMonotonicExpectedUtc() {
        val trusted = trustedState()
        val result = TimeGuardEngine.evaluate(trusted, sample(9_000_000, 1_300), policy)
        assertEquals(TrustState.TIME_ANOMALY, result.state.state)
        assertEquals(11_200L, result.resolvedUtcMs)
        assertEquals("BOOT_STABILITY_ASSUMED", result.evidenceQuality)
        assertTrue(result.canGrantCalendarRewards)
    }

    @Test
    fun laterWallClockAnomalyDoesNotUpgradeAssumedRootToTrustedAnchorChain() {
        val trusted = trustedState()
        assertEquals("BOOT_STABILITY_ASSUMED", trusted.lastTrusted?.quality)
        val result = TimeGuardEngine.evaluate(trusted, sample(9_000_000, 1_300), policy)
        assertEquals(TrustState.TIME_ANOMALY, result.state.state)
        assertEquals(11_200L, result.resolvedUtcMs)
        assertEquals("BOOT_STABILITY_ASSUMED", result.evidenceQuality)
        assertTrue(result.canGrantCalendarRewards)
    }

    @Test
    fun rebootDuringAnomalyPreservesCauseButInvalidatesOldMonotonicChain() {
        val trusted = trustedState()
        val anomalous = TimeGuardEngine.evaluate(trusted, sample(9_000_000, 1_300), policy)
        val rebooted = TimeGuardEngine.evaluate(anomalous.state, sample(9_000_100, 50, boot = 2), policy)
        assertEquals(TrustState.TIME_ANOMALY, rebooted.state.state)
        assertTrue(rebooted.state.stateReason.contains("reboot_during_time_anomaly"))
        assertNull(rebooted.state.lastTrusted)
        assertFalse(rebooted.canGrantCalendarRewards)
    }

    @Test
    fun anomalyRecoveryRequiresFullStableWindow() {
        val trusted = trustedState()
        val anomaly = TimeGuardEngine.evaluate(trusted, sample(5_000_000, 1_300), policy)
        val expectedAtRecovery = 11_200L
        val firstHealthy = TimeGuardEngine.evaluate(anomaly.state, sample(expectedAtRecovery, 1_300), policy)
        assertEquals(TrustState.TIME_ANOMALY, firstHealthy.state.state)
        assertFalse(firstHealthy.state.observation == null)
        val stillRecovering = TimeGuardEngine.evaluate(firstHealthy.state, sample(expectedAtRecovery + 500, 1_800), policy)
        assertEquals(TrustState.TIME_ANOMALY, stillRecovering.state.state)
        val recovered = TimeGuardEngine.evaluate(stillRecovering.state, sample(expectedAtRecovery + 1_000, 2_300), policy)
        assertEquals(TrustState.TRUSTED, recovered.state.state)
        assertEquals(expectedAtRecovery + 1_000, recovered.resolvedUtcMs)
    }

    @Test
    fun clockJumpDuringUnverifiedBootRestartsObservation() {
        val first = TimeGuardEngine.evaluate(null, sample(10_000, 100), policy)
        val jumped = TimeGuardEngine.evaluate(first.state, sample(50_000, 200), policy)
        assertEquals(TrustState.TIME_ANOMALY, jumped.state.state)
        assertFalse(jumped.canGrantCalendarRewards)
        assertEquals(200L, jumped.state.observation?.startElapsedRealtimeMs)
        val stableWindow = TimeGuardEngine.evaluate(jumped.state, sample(51_000, 1_200), policy)
        assertEquals(TrustState.TRUSTED, stableWindow.state.state)
        assertFalse(stableWindow.canGrantCalendarRewards)
        assertEquals("BOOT_STABILITY_ASSUMED", stableWindow.evidenceQuality)
    }

    @Test
    fun integrityLockBlocksAllRewardClasses() {
        val trusted = trustedState()
        val locked = TimeGuardEngine.lockIntegrity(trusted, 20_000, "test_integrity_failure")
        val result = TimeGuardEngine.evaluate(locked, sample(20_100, 1_300), policy)
        assertEquals(TrustState.INTEGRITY_LOCKED, result.state.state)
        assertFalse(result.canGrantNonCalendarRewards)
        assertFalse(result.canGrantCalendarRewards)
    }

    @Test
    fun elapsedRealtimeRegressionWithoutBootChangeLocksIntegrity() {
        val trusted = trustedState()
        val result = TimeGuardEngine.evaluate(trusted, sample(11_100, 1_000), policy)
        assertEquals(TrustState.INTEGRITY_LOCKED, result.state.state)
        assertFalse(result.canGrantNonCalendarRewards)
    }

    @Test
    fun missingBootCountDoesNotPersistAnInvalidObservation() {
        val first = TimeGuardEngine.evaluate(
            null,
            TimeSample(10_000, 100, null, "Europe/Warsaw", 3_600),
            policy,
        )
        assertEquals(TrustState.BOOT_UNVERIFIED, first.state.state)
        assertNull(first.state.observation)
        assertFalse(first.canGrantCalendarRewards)

        val stillUnknown = TimeGuardEngine.evaluate(
            first.state,
            TimeSample(11_000, 1_100, null, "Europe/Warsaw", 3_600),
            policy,
        )
        assertEquals(TrustState.BOOT_UNVERIFIED, stillUnknown.state.state)
        assertNull(stillUnknown.state.observation)
        assertNull(stillUnknown.state.lastTrusted)

        val available = TimeGuardEngine.evaluate(
            stillUnknown.state,
            sample(11_100, 1_200, boot = 7),
            policy,
        )
        assertNotNull(available.state.observation)
        assertEquals(7L, available.state.observation?.bootCount)
        assertFalse(available.canGrantCalendarRewards)
    }

    @Test
    fun steadyTrustedSamplingDoesNotMutateDurableState() {
        val trusted = trustedState()
        val next = TimeGuardEngine.evaluate(trusted, sample(11_150, 1_250), policy)
        assertEquals(trusted, next.state)
        assertTrue(next.canGrantCalendarRewards)
        assertEquals(11_150L, next.resolvedUtcMs)
    }

    @Test
    fun liveSampleCarriesTravelTimezoneWithoutMutatingTrustedState() {
        val trusted = trustedState()
        val travelSample = TimeSample(
            wallUtcMs = 11_150,
            elapsedRealtimeMs = 1_250,
            bootCount = 1,
            timezoneId = "Europe/London",
            observedUtcOffsetSeconds = 0,
        )
        val result = TimeGuardEngine.evaluate(trusted, travelSample, policy)
        assertEquals(trusted, result.state)
        assertEquals("Europe/London", result.currentSample?.timezoneId)
        assertEquals(0, result.currentSample?.observedUtcOffsetSeconds)
        assertEquals(11_150L, result.resolvedUtcMs)
        assertNotNull(result.anchorRevision)
    }

    @Test
    fun networkClockDiagnosticCannotReanchorOrUpgradeTrust() {
        val trusted = trustedState()
        val result = TimeGuardEngine.evaluate(
            trusted,
            sample(11_150, 1_250).copy(networkUtcMs = 99_999_999),
            policy,
        )
        assertEquals(trusted, result.state)
        assertEquals(11_150L, result.resolvedUtcMs)
        assertEquals(99_999_999L, result.currentSample?.networkUtcMs)
        assertEquals("BOOT_STABILITY_ASSUMED", result.evidenceQuality)
        assertTrue(result.canGrantCalendarRewards)
    }

    @Test
    fun resolvedOffsetUsesResolvedUtcInsteadOfIncorrectWallClock() {
        val anchorUtc = 1_768_478_400_000L // 2026-01-15T12:00:00Z
        val wrongWallUtc = 1_784_116_800_000L // 2026-07-15T12:00:00Z
        val initial = sample(anchorUtc, 1_000)
        val trusted = PersistedTimeState(
            installationId = "time-zone-offset-test",
            state = TrustState.TRUSTED,
            stateReason = "test_trusted_anchor",
            stateSinceWallUtcMs = anchorUtc,
            bootCount = 1,
            lastObserved = initial,
            lastTrusted = TrustedAnchor(anchorUtc, 1_000, 1, "BOOT_STABILITY_ASSUMED", 3),
        )
        val shifted = TimeGuardEngine.evaluate(
            trusted,
            TimeSample(
                wallUtcMs = wrongWallUtc,
                elapsedRealtimeMs = 2_000,
                bootCount = 1,
                timezoneId = "America/Los_Angeles",
                observedUtcOffsetSeconds = -7 * 3_600,
            ),
            policy,
        )
        assertEquals(anchorUtc + 1_000, shifted.resolvedUtcMs)
        assertEquals(-8 * 3_600, shifted.resolvedUtcOffsetSeconds)
        assertEquals(-7 * 3_600, shifted.currentSample?.observedUtcOffsetSeconds)
    }

    @Test
    fun unknownBootCountNeverCreatesCrossProcessCalendarTrust() {
        val unknown = TimeSample(10_000, 100, null, "UTC", 0)
        val first = TimeGuardEngine.evaluate(null, unknown, policy)
        val second = TimeGuardEngine.evaluate(first.state, unknown.copy(wallUtcMs = 11_000, elapsedRealtimeMs = 1_100), policy)
        assertFalse(second.canGrantCalendarRewards)
        assertNull(second.state.lastTrusted)
        assertEquals(TrustState.BOOT_UNVERIFIED, second.state.state)
    }
    @Test
    fun restoreIntoFreshInstallationStartsRestoreObservation() {
        val firstInstall = TimeGuardEngine.evaluate(null, sample(10_000, 100), policy).state
        val restored = TimeGuardEngine.applyDatabaseContext(
            current = firstInstall,
            sample = sample(10_100, 200),
            databaseGeneration = "restored-generation",
            restoreId = "restore-001",
            operation = "restore",
        )
        assertEquals(TrustState.RESTORE_UNVERIFIED, restored.state)
        assertEquals("restored-generation", restored.databaseGeneration)
        assertEquals("restore-001", restored.restoreId)
        assertNull(restored.lastTrusted)
        assertEquals("restore_observation", restored.observation?.kind)
    }

    @Test
    fun keyRotationPreservesTrustedAnchorButUnexpectedGenerationLocks() {
        val trusted = trustedState().copy(
            databaseGeneration = "generation-a",
            restoreId = "restore-base",
        )
        val rotated = TimeGuardEngine.applyDatabaseContext(
            current = trusted,
            sample = sample(11_200, 1_300),
            databaseGeneration = "generation-b",
            restoreId = "restore-base",
            operation = "key_rotation",
        )
        assertEquals(TrustState.TRUSTED, rotated.state)
        assertEquals(trusted.lastTrusted, rotated.lastTrusted)
        assertEquals("generation-b", rotated.databaseGeneration)

        val unexplained = TimeGuardEngine.applyDatabaseContext(
            current = rotated,
            sample = sample(11_300, 1_400),
            databaseGeneration = "generation-c",
            restoreId = "restore-base",
            operation = "normal",
        )
        assertEquals(TrustState.INTEGRITY_LOCKED, unexplained.state)
    }

    @Test
    fun restoreRequiresNewRestoreIdAndIntegrityLockCannotBeCleared() {
        val trusted = trustedState().copy(
            databaseGeneration = "generation-a",
            restoreId = "restore-base",
        )
        val invalidRestore = TimeGuardEngine.applyDatabaseContext(
            current = trusted,
            sample = sample(11_200, 1_300),
            databaseGeneration = "generation-b",
            restoreId = "restore-base",
            operation = "restore",
        )
        assertEquals(TrustState.INTEGRITY_LOCKED, invalidRestore.state)

        val stillLocked = TimeGuardEngine.applyDatabaseContext(
            current = TimeGuardEngine.lockIntegrity(trusted, 11_200, "test_lock"),
            sample = sample(11_300, 1_400),
            databaseGeneration = "generation-b",
            restoreId = "restore-new",
            operation = "restore",
        )
        assertEquals(TrustState.INTEGRITY_LOCKED, stillLocked.state)
    }

}
