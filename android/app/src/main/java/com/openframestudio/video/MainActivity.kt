package com.openframestudio.video

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.viewmodel.compose.viewModel
import com.openframestudio.video.ui.StudioScreen
import com.openframestudio.video.ui.StudioViewModel
import com.openframestudio.video.ui.theme.OpenFrameTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            OpenFrameTheme {
                val studioViewModel: StudioViewModel = viewModel()
                StudioScreen(viewModel = studioViewModel)
            }
        }
    }
}
