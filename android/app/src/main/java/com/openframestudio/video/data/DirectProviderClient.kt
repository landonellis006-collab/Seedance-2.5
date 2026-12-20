package com.openframestudio.video.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.security.KeyStore
import java.util.UUID
import java.util.concurrent.TimeUnit
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Secrets are encrypted with a non-exportable Android Keystore key, never included in backup. */
class DeviceProviderKeys(context: Context) {
    private val prefs = context.getSharedPreferences("device_provider_keys", Context.MODE_PRIVATE)
    private val alias = "openframe_provider_keys_v1"

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build())
        }.generateKey()
    }

    fun has(id: String): Boolean = prefs.contains(id)
    fun remove(id: String) { prefs.edit().remove(id).apply() }
    fun save(id: String, secret: String) {
        require(id in DirectProviderClient.ids && secret.isNotBlank())
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val bytes = cipher.iv + cipher.doFinal(secret.trim().toByteArray(Charsets.UTF_8))
        prefs.edit().putString(id, Base64.encodeToString(bytes, Base64.NO_WRAP)).apply()
    }
    fun read(id: String): String? {
        val encoded = prefs.getString(id, null) ?: return null
        val bytes = Base64.decode(encoded, Base64.NO_WRAP)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, bytes.copyOfRange(0, 12)))
        return String(cipher.doFinal(bytes.copyOfRange(12, bytes.size)), Charsets.UTF_8)
    }
}

/** Direct text-to-video, one vendor clip at a time; backend-only editing/stitching is not implied. */
class DirectProviderClient {
    companion object {
        val ids = listOf("seedance26", "happywan_prime", "kling_4_5", "pixverse_v7")
    }
    private val http = OkHttpClient.Builder().connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS).build()

    private fun obj(vararg pairs: Pair<String, Any>): JsonObject = JsonObject().apply {
        for ((name, value) in pairs) when (value) {
            is String -> addProperty(name, value)
            is Number -> addProperty(name, value)
            is Boolean -> addProperty(name, value)
            is JsonObject -> add(name, value)
            is com.google.gson.JsonArray -> add(name, value)
        }
    }
    private fun request(url: String, key: String, pixverse: Boolean, payload: JsonObject? = null): JsonObject {
        val builder = Request.Builder().url(url)
        if (pixverse) {
            builder.header("API-KEY", key).header("Ai-trace-id", UUID.randomUUID().toString())
        } else builder.header("Authorization", "Bearer $key")
        if (payload != null) builder.post(payload.toString().toRequestBody("application/json".toMediaType()))
        http.newCall(builder.build()).execute().use { response ->
            val body = response.body?.string().orEmpty()
            // Do not surface response bodies: some gateways echo credentials or request content.
            if (!response.isSuccessful) throw IllegalStateException("Provider returned HTTP ${response.code}. Check credentials, account access and endpoint.")
            val parsed = JsonParser.parseString(body)
            if (!parsed.isJsonObject) throw IllegalStateException("Provider returned an invalid response.")
            return parsed.asJsonObject
        }
    }
    private fun JsonObject.field(name: String): String? =
        get(name)?.takeUnless { it.isJsonNull }?.asString
    private fun JsonObject.child(name: String): JsonObject =
        get(name)?.takeIf { it.isJsonObject }?.asJsonObject ?: JsonObject()

    suspend fun generate(id: String, key: String, prompt: String, onStatus: (String) -> Unit, customBase: String = ""): String = withContext(Dispatchers.IO) {
        require(id in ids && key.isNotBlank() && prompt.isNotBlank())
        val base = when (id) {
            "seedance26" -> "https://ark.ap-southeast.bytepluses.com/api/v3"
            "happywan_prime" -> "https://ap-southeast-1.maas.qwencloudapi.com"
            "kling_4_5" -> "https://api-singapore.klingai.com"
            else -> "https://app-api.pixverse.ai"
        }
        val providerBase = if (customBase.isBlank()) base else customBase.trim().trimEnd('/')
        val host = providerBase.toHttpUrlOrNull()?.host
        require(providerBase.startsWith("https://") && host != null &&
            (customBase.isBlank() || (id == "happywan_prime" &&
                (host == "maas.qwencloudapi.com" || host.endsWith(".maas.qwencloudapi.com") ||
                 host == "maas.aliyuncs.com" || host.endsWith(".maas.aliyuncs.com"))))) {
            "Use an official HTTPS HappyWan QwenCloud or Alibaba Model Studio endpoint."
        }
        val pix = id == "pixverse_v7"
        val endpoint: String
        val payload: JsonObject
        when (id) {
            "seedance26" -> {
                endpoint = "$providerBase/contents/generations/tasks"
                payload = obj("model" to "dreamina-seedance-2-6-261215", "duration" to 5,
                    "resolution" to "720p", "ratio" to "16:9", "generate_audio" to false,
                    "content" to com.google.gson.JsonArray().apply { add(obj("type" to "text", "text" to prompt)) })
            }
            "happywan_prime" -> {
                endpoint = "$providerBase/api/v1/services/aigc/video-generation/video-synthesis"
                payload = obj("model" to "happywan-prime", "input" to obj("prompt" to prompt),
                    "parameters" to obj("resolution" to "720P", "ratio" to "16:9", "duration" to 5, "audio" to false))
            }
            "kling_4_5" -> {
                endpoint = "$providerBase/text-to-video/kling-4.5-preview"
                payload = obj("prompt" to prompt, "settings" to obj("duration" to 5, "resolution" to "1080p", "aspect_ratio" to "16:9"),
                    "options" to obj("watermark_info" to obj("enabled" to false)))
            }
            else -> {
                endpoint = "$providerBase/openapi/v2/video/text/generate"
                payload = obj("model" to "v7", "prompt" to prompt, "duration" to 5,
                    "quality" to "720p", "aspect_ratio" to "16:9", "generate_audio_switch" to false)
            }
        }
        onStatus("Submitting to ${id}… This request may consume vendor credits.")
        val create = if (id == "happywan_prime") {
            // DashScope async header is mandatory for task creation.
            val req = Request.Builder().url(endpoint).header("Authorization", "Bearer $key")
                .header("X-DashScope-Async", "enable")
                .post(payload.toString().toRequestBody("application/json".toMediaType())).build()
            http.newCall(req).execute().use { r ->
                val body = r.body?.string().orEmpty()
                if (!r.isSuccessful) throw IllegalStateException("Provider returned HTTP ${r.code}. Check credentials, workspace URL and access.")
                JsonParser.parseString(body).asJsonObject
            }
        } else request(endpoint, key, pix, payload)
        val task = when (id) {
            "seedance26" -> create.field("id")
            "happywan_prime" -> create.child("output").field("task_id")
            "kling_4_5" -> {
                if (create.field("code") != "0") throw IllegalStateException("Kling rejected the generation request.")
                create.child("data").field("id")
            }
            else -> {
                if (create.field("ErrCode") != "0") throw IllegalStateException("PixVerse rejected the generation request.")
                create.child("Resp").field("video_id")
            }
        } ?: throw IllegalStateException("Provider did not return a task ID. Check account and endpoint access.")
        repeat(120) {
            delay(5000)
            onStatus("Waiting for $id video…")
            val statusUrl = when (id) {
                "seedance26" -> "$providerBase/contents/generations/tasks/$task"
                "happywan_prime" -> "$providerBase/api/v1/tasks/$task"
                "kling_4_5" -> "$providerBase/tasks?task_ids=$task"
                else -> "$providerBase/openapi/v2/video/result/$task"
            }
            val result = request(statusUrl, key, pix)
            when (id) {
                "seedance26" -> {
                    if (result.field("status") == "succeeded") return@withContext result.child("content").field("video_url")
                        ?: error("Video completed without a URL")
                    if (result.field("status") in listOf("failed", "cancelled", "expired")) error("Seedance task failed.")
                }
                "happywan_prime" -> {
                    val output = result.child("output")
                    if (output.field("task_status") == "SUCCEEDED") return@withContext (output.field("video_url")
                        ?: output.field("output_video_url") ?: output.field("result_url") ?: error("Video completed without a URL"))
                    if (output.field("task_status") in listOf("FAILED", "CANCELED")) error("HappyWan task failed.")
                }
                "kling_4_5" -> {
                    val data = result.getAsJsonArray("data")?.firstOrNull()?.asJsonObject
                    if (data?.field("status") == "succeeded") {
                        val outputs = data.getAsJsonArray("outputs")
                        return@withContext outputs?.firstOrNull()?.asJsonObject?.field("url") ?: error("Video completed without a URL")
                    }
                    if (data?.field("status") in listOf("failed", "cancelled", "expired")) error("Kling task failed.")
                }
                else -> {
                    if (result.field("ErrCode") != "0") error("PixVerse status check failed.")
                    val resp = result.child("Resp")
                    if (resp.field("status") == "1") return@withContext resp.field("url") ?: error("Video completed without a URL")
                    if (resp.field("status") in listOf("7", "8")) error("PixVerse task failed or was blocked.")
                }
            }
        }
        error("Timed out waiting for provider video.")
    }
}
