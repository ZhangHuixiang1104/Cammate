package com.liveaicapture.mvp.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.liveaicapture.mvp.ui.components.CamMatePage
import com.liveaicapture.mvp.ui.components.FeatureEntry
import com.liveaicapture.mvp.ui.features.creation.CreationPhotoPicker

@Composable
fun CreationScreen(main: MainViewModel,openAgent:()->Unit,openCompose:()->Unit,
    openCocreate:()->Unit,openHistory:()->Unit,openRetouch:()->Unit = openAgent) {
    val state by main.uiState.collectAsStateWithLifecycle()
    val picker=rememberLauncherForActivityResult(ActivityResultContracts.GetContent()){uri->
        uri?.let{main.onGalleryPhotoSelected(it.toString())}
    }
    com.liveaicapture.mvp.ui.features.creation.CreationContent(
        state.lastPhotoUri,{picker.launch("image/*")},openAgent,openCompose,openCocreate,openHistory,openRetouch)
}
