package com.liveaicapture.mvp.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.*
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.liveaicapture.mvp.ui.features.home.HomeContent

/** State/navigation boundary; child components receive only the values they render. */
@Composable
fun HomeScreen(viewModel: MainViewModel, openCamera: () -> Unit, openPoseRecommend: () -> Unit,
    openAiCompose: () -> Unit, openAgent: () -> Unit, openCommunity: () -> Unit,
    openSettings: () -> Unit, openRetouch: () -> Unit = openAiCompose, openPost: (Int)->Unit = {openCommunity()}) {
    val auth by viewModel.authUiState.collectAsStateWithLifecycle()
    val camera by viewModel.uiState.collectAsStateWithLifecycle()
    val community by viewModel.communityUiState.collectAsStateWithLifecycle()
    var showRecent by remember { mutableStateOf(false) }
    if(showRecent && camera.lastPhotoUri!=null) com.liveaicapture.mvp.ui.components.FullPhoto(camera.lastPhotoUri,"最近拍摄",{showRecent=false})
    val gallery=rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if(uri!=null) { viewModel.onGalleryPhotoSelected(uri.toString()); openRetouch() }
    }
    LaunchedEffect(auth.authenticated) {
        if(auth.authenticated && community.feed.isEmpty() && !community.loadingFeed) viewModel.refreshCommunityFeed(reset=true)
    }
    HomeContent(posts=community.feed.filter { it.imageUrl.isNotBlank() }.take(3),
        authHeader=community.authHeader, loading=community.loadingFeed, onCamera=openCamera,
        onGallery={gallery.launch("image/*")}, onPose=openPoseRecommend, onAgent=openAgent,
        onCommunity=openCommunity, photoUri=camera.lastPhotoUri, onPost=openPost, onRecent={showRecent=true}, onEditRecent=openRetouch)
}
