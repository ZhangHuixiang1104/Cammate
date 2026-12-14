package com.liveaicapture.mvp.data

import android.app.Application
import com.liveaicapture.mvp.camera.PhotoMedia
import com.liveaicapture.mvp.network.AuthApiClient
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/** Writes are serialized; UI state only receives server-confirmed data. */
internal class ProfileRepository(application: Application, private val api: AuthApiClient) {
    private val media = PhotoMedia(application)
    private val writes = Mutex()
    suspend fun update(server: String, token: String, nickname: String? = null, bio: String? = null): AuthUser =
        writes.withLock { api.updateProfile(server, token, nickname, bio) }
    suspend fun avatar(server: String, token: String, uri: String?): AuthUser = writes.withLock {
        val image = if (uri == null) null else withContext(Dispatchers.IO) { media.encodePhotoUriToBase64(uri) }
        api.updateAvatar(server, token, image)
    }
}
