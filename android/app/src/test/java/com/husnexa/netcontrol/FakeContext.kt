package com.husnexa.netcontrol

import android.content.Context
import android.content.ContextWrapper

/** A Context that is never really used: the checks under test refuse before touching it. */
object FakeContext {
    fun create(): Context = object : ContextWrapper(null) {}
}
