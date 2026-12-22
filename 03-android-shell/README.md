# Option 3 — Android Shell

Kotlin / Jetpack Compose app (`com.aplusglobal.digitwin`) wired to per-user JWT authentication (`/v1/auth/register`, `/v1/auth/login`, `/v1/auth/refresh`, `/v1/auth/logout`) and `/v1/chat`.

## Configuration
- `WORKER_BASE_URL` defaults to `http://10.0.2.2:8080` for local emulator testing. Use HTTPS in release builds (`usesCleartextTraffic="false"` in `src/main/AndroidManifest.xml`, enabled only in `src/debug/AndroidManifest.xml`).
- `SessionStore` holds the in-memory JWT and refresh token pair; replace with Android Keystore / `EncryptedSharedPreferences` before production release.
