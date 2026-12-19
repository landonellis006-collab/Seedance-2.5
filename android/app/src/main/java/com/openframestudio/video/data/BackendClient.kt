package com.openframestudio.video.data

import com.google.gson.Gson
import com.google.gson.JsonParser
import com.google.gson.reflect.TypeToken
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.File
import java.io.IOException
import java.util.concurrent.TimeUnit

class BackendApiException(message: String, val statusCode: Int? = null) : IOException(message)

class BackendClient {
    private val gson = Gson()
    private val jsonMediaType = "application/json; charset=utf-8".toMediaType()

    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(120, TimeUnit.SECONDS)
        .writeTimeout(120, TimeUnit.SECONDS)
        .build()

    private fun Request.Builder.withOptionalAuth(token: String): Request.Builder {
        val trimmed = token.trim()
        if (trimmed.isNotEmpty()) {
            header("Authorization", "Bearer $trimmed")
        }
        return this
    }

    private fun extractErrorDetail(body: String, code: Int): String {
        if (body.isBlank()) return "Server returned HTTP $code"
        return try {
            val elem = JsonParser.parseString(body)
            if (elem.isJsonObject && elem.asJsonObject.has("detail")) {
                val detail = elem.asJsonObject.get("detail")
                if (detail.isJsonPrimitive) detail.asString else detail.toString()
            } else {
                "HTTP $code: ${body.take(240)}"
            }
        } catch (_: Exception) {
            "HTTP $code: ${body.take(240)}"
        }
    }

    private suspend fun executeString(request: Request): String = withContext(Dispatchers.IO) {
        client.newCall(request).execute().use { response ->
            val body = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw BackendApiException(extractErrorDetail(body, response.code), response.code)
            }
            body
        }
    }

    suspend fun health(serverUrl: String, token: String): CapabilitiesResponse {
        val base = StudioPresets.normalizeServerUrl(serverUrl)
        val req = Request.Builder()
            .url("$base/health")
            .get()
            .withOptionalAuth(token)
            .build()
        return gson.fromJson(executeString(req), CapabilitiesResponse::class.java)
    }

    suspend fun updateProviderConfig(
        serverUrl: String,
        token: String,
        update: ProviderConfigUpdate,
    ): CapabilitiesResponse {
        val base = StudioPresets.normalizeServerUrl(serverUrl)
        val req = Request.Builder()
            .url("$base/api/v1/providers/config")
            .put(gson.toJson(update).toRequestBody(jsonMediaType))
            .withOptionalAuth(token)
            .build()
        return gson.fromJson(executeString(req), CapabilitiesResponse::class.java)
    }

    suspend fun agentChat(
        serverUrl: String,
        token: String,
        payload: AgentChatRequest,
    ): AgentChatResponse {
        val base = StudioPresets.normalizeServerUrl(serverUrl)
        val req = Request.Builder()
            .url("$base/api/v1/agent/chat")
            .post(gson.toJson(payload).toRequestBody(jsonMediaType))
            .withOptionalAuth(token)
            .build()
        return gson.fromJson(executeString(req), AgentChatResponse::class.java)
    }

    suspend fun plan(serverUrl: String, token: String, payload: GenerateRequest): GenerationPlan {
        val base = StudioPresets.normalizeServerUrl(serverUrl)
        val req = Request.Builder()
            .url("$base/api/v1/plan")
            .post(gson.toJson(payload).toRequestBody(jsonMediaType))
            .withOptionalAuth(token)
            .build()
        return gson.fromJson(executeString(req), GenerationPlan::class.java)
    }

    suspend fun uploadImage(
        serverUrl: String,
        token: String,
        filename: String,
        contentType: String,
        bytes: ByteArray,
    ): UploadImageResponse {
        val base = StudioPresets.normalizeServerUrl(serverUrl)
        val mediaType = contentType.ifBlank { "image/png" }.toMediaType()
        val multipart = MultipartBody.Builder()
            .setType(MultipartBody.FORM)
            .addFormDataPart("file", filename, bytes.toRequestBody(mediaType))
            .build()
        val req = Request.Builder()
            .url("$base/api/v1/uploads/image")
            .post(multipart)
            .withOptionalAuth(token)
            .build()
        return gson.fromJson(executeString(req), UploadImageResponse::class.java)
    }

    suspend fun submitJob(serverUrl: String, token: String, payload: GenerateRequest): JobRecord {
        val base = StudioPresets.normalizeServerUrl(serverUrl)
        val req = Request.Builder()
            .url("$base/api/v1/jobs")
            .post(gson.toJson(payload).toRequestBody(jsonMediaType))
            .withOptionalAuth(token)
            .build()
        return gson.fromJson(executeString(req), JobRecord::class.java)
    }

    suspend fun listJobs(serverUrl: String, token: String): List<JobRecord> {
        val base = StudioPresets.normalizeServerUrl(serverUrl)
        val req = Request.Builder()
            .url("$base/api/v1/jobs")
            .get()
            .withOptionalAuth(token)
            .build()
        val listType = object : TypeToken<List<JobRecord>>() {}.type
        return gson.fromJson(executeString(req), listType)
    }

    suspend fun cancelJob(serverUrl: String, token: String, jobId: String): JobRecord {
        val base = StudioPresets.normalizeServerUrl(serverUrl)
        val req = Request.Builder()
            .url("$base/api/v1/jobs/$jobId/cancel")
            .post("".toRequestBody(null))
            .withOptionalAuth(token)
            .build()
        return gson.fromJson(executeString(req), JobRecord::class.java)
    }

    suspend fun deleteJob(serverUrl: String, token: String, jobId: String) {
        val base = StudioPresets.normalizeServerUrl(serverUrl)
        val req = Request.Builder()
            .url("$base/api/v1/jobs/$jobId")
            .delete()
            .withOptionalAuth(token)
            .build()
        withContext(Dispatchers.IO) {
            client.newCall(req).execute().use { response ->
                if (!response.isSuccessful && response.code != 204) {
                    val body = response.body?.string().orEmpty()
                    throw BackendApiException(extractErrorDetail(body, response.code), response.code)
                }
            }
        }
    }

    fun videoUrl(serverUrl: String, jobId: String): String {
        val base = StudioPresets.normalizeServerUrl(serverUrl)
        return "$base/api/v1/jobs/$jobId/video"
    }

    suspend fun downloadVideoToFile(
        serverUrl: String,
        token: String,
        jobId: String,
        destination: File,
    ): File = withContext(Dispatchers.IO) {
        destination.parentFile?.mkdirs()
        val req = Request.Builder()
            .url(videoUrl(serverUrl, jobId))
            .get()
            .withOptionalAuth(token)
            .build()
        client.newCall(req).execute().use { response ->
            if (!response.isSuccessful) {
                val body = response.body?.string().orEmpty()
                throw BackendApiException(extractErrorDetail(body, response.code), response.code)
            }
            val body = response.body ?: throw BackendApiException("Empty video response body.")
            destination.outputStream().use { out ->
                body.byteStream().copyTo(out)
            }
        }
        destination
    }
}
