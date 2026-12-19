package com.openframestudio.video

import android.app.Application
import com.openframestudio.video.data.BackendClient
import com.openframestudio.video.data.SettingsStore

class OpenFrameApp : Application() {
    lateinit var settingsStore: SettingsStore
        private set

    lateinit var backendClient: BackendClient
        private set

    override fun onCreate() {
        super.onCreate()
        settingsStore = SettingsStore(this)
        backendClient = BackendClient()
    }
}
