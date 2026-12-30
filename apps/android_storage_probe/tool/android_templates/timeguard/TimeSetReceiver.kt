package com.projectbloom.project_bloom_storage_probe.timeguard

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Handles system time/time-zone changes even while the app process was stopped. */
class TimeSetReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val pending = goAsync()
        TimeGuardRuntime.sampleAsync(context.applicationContext) {
            pending.finish()
        }
    }
}
