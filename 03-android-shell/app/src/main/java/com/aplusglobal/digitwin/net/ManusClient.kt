package com.aplusglobal.digitwin.net

import com.aplusglobal.digitwin.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.concurrent.TimeUnit

data class ChatResult(
    val reply: String,
    val taskId: String?,
    val taskStatus: String?,
)

/** In-memory session store. Persist via EncryptedSharedPreferences in production. */
object SessionStore {
    @Volatile
    var accessToken: String? = null

    @Volatile
    var refreshToken: String? = null

    @Volatile
    var userEmail: String? = null

    val isAuthenticated: Boolean
        get() = !accessToken.isNullOrBlank()

    fun update(access: String, refresh: String, email: String) {
        accessToken = access
        refreshToken = refresh
        userEmail = email
    }

    fun clear() {
        accessToken = null
        refreshToken = null
        userEmail = null
    }
}

object ManusClient {
    private val jsonMedia = "application/json".toMediaType()
    private val refreshMutex = Mutex()
    private val http = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .build()

    private fun baseUrl(): String = BuildConfig.WORKER_BASE_URL.trimEnd('/')

    private fun JSONObject.optNullableString(key: String): String? =
        if (isNull(key)) null else optString(key).takeIf { it.isNotEmpty() }

    private fun saveAuthResponse(raw: String) {
        val json = JSONObject(raw)
        val user = json.getJSONObject("user")
        SessionStore.update(
            access = json.getString("access_token"),
            refresh = json.getString("refresh_token"),
            email = user.optString("email", ""),
        )
    }

    suspend fun register(email: String, password: String, displayName: String) = withContext(Dispatchers.IO) {
        val payload = JSONObject()
            .put("email", email)
            .put("password", password)
            .put("display_name", displayName)
            .toString()
            .toRequestBody(jsonMedia)
        val req = Request.Builder().url("${baseUrl()}/v1/auth/register").post(payload).build()
        http.newCall(req).execute().use { res ->
            val raw = res.body?.string().orEmpty()
            if (!res.isSuccessful) error("Register failed (${res.code}): $raw")
            saveAuthResponse(raw)
        }
    }

    suspend fun login(email: String, password: String) = withContext(Dispatchers.IO) {
        val payload = JSONObject()
            .put("email", email)
            .put("password", password)
            .toString()
            .toRequestBody(jsonMedia)
        val req = Request.Builder().url("${baseUrl()}/v1/auth/login").post(payload).build()
        http.newCall(req).execute().use { res ->
            val raw = res.body?.string().orEmpty()
            if (!res.isSuccessful) error("Login failed (${res.code}): $raw")
            saveAuthResponse(raw)
        }
    }

    private suspend fun refreshAccessToken(): Boolean = refreshMutex.withLock {
        val refresh = SessionStore.refreshToken ?: return@withLock false
        val payload = JSONObject().put("refresh_token", refresh).toString().toRequestBody(jsonMedia)
        val req = Request.Builder().url("${baseUrl()}/v1/auth/refresh").post(payload).build()
        http.newCall(req).execute().use { res ->
            if (!res.isSuccessful) {
                SessionStore.clear()
                return@withLock false
            }
            saveAuthResponse(res.body?.string().orEmpty())
            return@withLock true
        }
    }

    suspend fun logout() = withContext(Dispatchers.IO) {
        val refresh = SessionStore.refreshToken
        val access = SessionStore.accessToken
        if (!refresh.isNullOrBlank() && !access.isNullOrBlank()) {
            try {
                val payload = JSONObject().put("refresh_token", refresh).toString().toRequestBody(jsonMedia)
                val req = Request.Builder()
                    .url("${baseUrl()}/v1/auth/logout")
                    .addHeader("Authorization", "Bearer $access")
                    .post(payload)
                    .build()
                http.newCall(req).execute().close()
            } catch (_: Exception) {
            }
        }
        SessionStore.clear()
    }

    suspend fun sendMessage(text: String): ChatResult = withContext(Dispatchers.IO) {
        val bodyStr = JSONObject()
            .put("text", text)
            .put("channel", "android")
            .toString()

        fun executeOnce(): Pair<Int, String> {
            val token = SessionStore.accessToken ?: error("Not signed in")
            val req = Request.Builder()
                .url("${baseUrl()}/v1/chat")
                .addHeader("Authorization", "Bearer $token")
                .post(bodyStr.toRequestBody(jsonMedia))
                .build()
            return http.newCall(req).execute().use { response ->
                response.code to response.body?.string().orEmpty()
            }
        }

        var (code, raw) = executeOnce()
        if (code == 401 && refreshAccessToken()) {
            val retried = executeOnce()
            code = retried.first
            raw = retried.second
        }
        if (code !in 200..299) error("Worker error $code: $raw")
        val json = JSONObject(raw)
        ChatResult(
            reply = json.optNullableString("reply") ?: "(no reply)",
            taskId = json.optNullableString("task_id"),
            taskStatus = json.optNullableString("task_status"),
        )
    }
}
