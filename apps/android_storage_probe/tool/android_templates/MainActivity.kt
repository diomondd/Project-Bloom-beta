package com.projectbloom.project_bloom_storage_probe

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.Build
import java.nio.charset.StandardCharsets
import java.util.UUID
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import com.projectbloom.project_bloom_storage_probe.timeguard.TimeGuardAssessment
import com.projectbloom.project_bloom_storage_probe.timeguard.TimeGuardRuntime

class MainActivity : FlutterActivity() {
    private val channelName = "com.projectbloom/time_guard"
    private var timeEventsReceiver: BroadcastReceiver? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, channelName)
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "sample" -> TimeGuardRuntime.sampleAsync(applicationContext) { assessment ->
                        runOnUiThread { result.success(assessment.toMap()) }
                    }
                    "setDatabaseContext" -> {
                        val generation = call.argument<String>("databaseGeneration")
                        val restoreId = call.argument<String>("restoreId")
                        val operation = call.argument<String>("operation") ?: "normal"
                        if (generation.isNullOrBlank()) {
                            result.error("invalid_arguments", "databaseGeneration is required", null)
                        } else {
                            TimeGuardRuntime.setDatabaseContextAsync(
                                applicationContext, generation, restoreId, operation,
                            ) { assessment -> runOnUiThread { result.success(assessment.toMap()) } }
                        }
                    }
                    "lockIntegrity" -> {
                        val reason = call.argument<String>("reason") ?: "unspecified_integrity_failure"
                        TimeGuardRuntime.sampleAsync(applicationContext) {
                            val assessment = TimeGuardRuntime.lockIntegrity(applicationContext, reason)
                            runOnUiThread { result.success(assessment.toMap()) }
                        }
                    }
                    else -> result.notImplemented()
                }
            }
    }

    override fun onResume() {
        super.onResume()
        registerTimeEventReceiver()
        TimeGuardRuntime.sampleAsync(applicationContext)
    }

    override fun onPause() {
        unregisterTimeEventReceiver()
        super.onPause()
    }

    private fun registerTimeEventReceiver() {
        if (timeEventsReceiver != null) return
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(context: Context, intent: Intent) {
                TimeGuardRuntime.sampleAsync(applicationContext)
            }
        }
        val filter = IntentFilter().apply {
            addAction(Intent.ACTION_TIME_CHANGED)
            addAction(Intent.ACTION_TIMEZONE_CHANGED)
            addAction("android.intent.action.TIMEZONE_OFFSET_CHANGED")
            addAction(Intent.ACTION_TIME_TICK)
        }
        if (Build.VERSION.SDK_INT >= 33) {
            // These are protected system broadcasts; exported is needed for system-originated events.
            registerReceiver(receiver, filter, Context.RECEIVER_EXPORTED)
        } else {
            @Suppress("DEPRECATION")
            registerReceiver(receiver, filter)
        }
        timeEventsReceiver = receiver
    }

    private fun unregisterTimeEventReceiver() {
        val receiver = timeEventsReceiver ?: return
        try {
            unregisterReceiver(receiver)
        } finally {
            timeEventsReceiver = null
        }
    }
}

private fun TimeGuardAssessment.toMap(): Map<String, Any?> = mapOf(
    "state" to state.state.name,
    "stateReason" to state.stateReason,
    "revision" to state.revision,
    "resolvedUtcMs" to resolvedUtcMs,
    "evidenceQuality" to evidenceQuality,
    "canGrantNonCalendarRewards" to canGrantNonCalendarRewards,
    "canGrantCalendarRewards" to canGrantCalendarRewards,
    "clockOffsetMs" to clockOffsetMs,
    "observedWallUtcMs" to currentSample?.wallUtcMs,
    "elapsedRealtimeMs" to currentSample?.elapsedRealtimeMs,
    "timezoneId" to currentSample?.timezoneId,
    "observedUtcOffsetSeconds" to currentSample?.observedUtcOffsetSeconds,
    "resolvedUtcOffsetSeconds" to resolvedUtcOffsetSeconds,
    "bootCount" to currentSample?.bootCount,
    "bootSessionId" to currentSample?.bootCount?.let { boot ->
        UUID.nameUUIDFromBytes("${state.installationId}:$boot".toByteArray(StandardCharsets.UTF_8)).toString()
    },
    "anchorRevision" to anchorRevision,
    "databaseGeneration" to state.databaseGeneration,
    "restoreId" to state.restoreId,
)
