package com.husnexa.netcontrol.service

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.husnexa.netcontrol.data.Store

/** "Start on boot": brings the notification back after the phone restarts (the phone version of "Start with Windows"). */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED) return
        val store = Store(context)
        if (store.startOnBoot && store.showNotification) {
            try {
                KeepAliveService.start(context)
            } catch (_: Exception) {
            }
        }
    }
}
