package com.openframestudio.video.ui

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.openframestudio.video.data.DeviceProviderKeys
import com.openframestudio.video.data.DirectProviderClient
import kotlinx.coroutines.launch

@Composable
fun DirectProviders() {
    val context = LocalContext.current
    val keys = remember { DeviceProviderKeys(context.applicationContext) }
    val client = remember { DirectProviderClient() }
    val scope = rememberCoroutineScope()
    var prompt by remember { mutableStateOf("") }
    var happywanEndpoint by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("") }
    var videoUrl by remember { mutableStateOf("") }
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Direct provider mode — no computer server", style = MaterialTheme.typography.titleMedium)
            Text("Enter the actual API credentials below, not just their names. They are encrypted on this device and sent only to the selected provider over HTTPS. Saving a key does not verify it. A generation request may spend vendor credits. Direct mode currently makes one 5-second, 720p text-to-video clip; backend-only features such as stitching, uploads, and the queue do not apply.", style = MaterialTheme.typography.bodySmall)
            OutlinedTextField(value = happywanEndpoint, onValueChange = { happywanEndpoint = it },
                label = { Text("HappyWan workspace HTTPS endpoint (optional)") },
                placeholder = { Text("https://your-workspace.region.maas.aliyuncs.com") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            DirectProviderClient.ids.forEach { id ->
                val label = when (id) {
                    "seedance26" -> "Seedance 2.6 (BytePlus Ark)"
                    "happywan_prime" -> "HappyWan Prime (QwenCloud)"
                    "kling_4_5" -> "Kling 4.5"
                    else -> "PixVerse V7"
                }
                var input by remember(id) { mutableStateOf("") }
                var saved by remember(id) { mutableStateOf(keys.has(id)) }
                Text("$label: ${if (saved) "Stored on device (not verified)" else "No credential saved"}")
                OutlinedTextField(value = input, onValueChange = { input = it },
                    label = { Text("$label API credential") }, visualTransformation = PasswordVisualTransformation(),
                    singleLine = true, modifier = Modifier.fillMaxWidth())
                Button(onClick = {
                    try {
                        keys.save(id, input)
                        input = ""
                        saved = true
                        status = "Credential stored for $label; not yet verified."
                    } catch (_: Exception) { status = "Could not securely store the credential on this device." }
                }, enabled = input.isNotBlank() && !busy) { Text("Save $label credential") }
                if (saved) {
                    OutlinedButton(onClick = { keys.remove(id); saved = false; status = "Removed $label credential." }, enabled = !busy) {
                        Text("Remove $label credential")
                    }
                    Button(onClick = {
                        busy = true
                        videoUrl = ""
                        scope.launch {
                            try {
                                val key = keys.read(id) ?: error("No credential saved")
                                videoUrl = client.generate(id, key, prompt, { message -> status = message },
                                    if (id == "happywan_prime") happywanEndpoint else "")
                                status = "$label completed a video."
                            } catch (err: Exception) {
                                status = "$label request failed: ${if (err is IllegalStateException) err.message else "network or device error"}. Check provider access and network."
                            } finally { busy = false }
                        }
                    }, enabled = !busy && prompt.isNotBlank()) { Text("Generate with $label") }
                }
            }
            OutlinedTextField(value = prompt, onValueChange = { prompt = it },
                label = { Text("Text-to-video prompt for direct generation") },
                modifier = Modifier.fillMaxWidth(), minLines = 2)
            if (status.isNotEmpty()) Text(status, style = MaterialTheme.typography.bodySmall)
            if (videoUrl.startsWith("https://")) {
                Button(onClick = {
                    context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(videoUrl)))
                }) { Text("Open generated video") }
            }
        }
    }
}
