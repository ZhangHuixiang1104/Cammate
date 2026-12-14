package com.liveaicapture.mvp.qa

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import com.liveaicapture.mvp.R
import com.liveaicapture.mvp.data.*
import com.liveaicapture.mvp.ui.CameraOverlay
import com.liveaicapture.mvp.ui.CreationScreen
import com.liveaicapture.mvp.ui.components.*
import com.liveaicapture.mvp.ui.features.camera.*
import com.liveaicapture.mvp.ui.features.home.HomeContent
import com.liveaicapture.mvp.ui.features.community.CommunityFeedTile
import com.liveaicapture.mvp.ui.features.reference.RecommendationGallery
import com.liveaicapture.mvp.ui.features.reference.PoseDetailCard
import com.liveaicapture.mvp.ui.features.profile.ProfileHeader
import com.liveaicapture.mvp.ui.theme.CamMateTheme

/** Only compiled with -PcammateUiReview=true. Never present in the delivery APK. */
class UiReviewActivity: ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val initial=intent.getStringExtra("screen")?:"home"
        setContent { CamMateTheme {
            var screen by remember { mutableStateOf(initial) }
            Scaffold(containerColor=if(screen=="camera") Color(0xFF151714) else MaterialTheme.colorScheme.background,
                bottomBar={if(screen!="camera")RootNavigation(screen){screen=it}}) { padding ->
                CompositionLocalProvider(LocalRootNavigationProvided provides true) {
                    Box(Modifier.fillMaxSize().padding(padding).consumeWindowInsets(padding)) {
                        when(screen) {
                            "reference" -> CamMatePage("拍摄参考", subtitle = "先找灵感，再看机位、光线与动作建议。") {
                                item { Text("寻找下一张好照片", style = MaterialTheme.typography.titleLarge) }
                                item { RecommendationGallery(previewPosts(), "", {}) }
                            }
                            "reference-detail" -> CamMatePage("参考详情", onBack = { screen = "reference" }) {
                                item { PoseDetailCard(previewPosts()[0], "", null) }
                            }
                            "camera"->ReviewCamera {screen="home"}
                            "creation"->com.liveaicapture.mvp.ui.features.creation.CreationContent(null,{}, {}, {}, {}, {})
                            "settings"->Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp)) {
                                ProfileHeader("摄影同学","把喜欢的日常，慢慢收集起来。",12,28,6,{}, {}, {
                                    Image(painterResource(R.drawable.review_photo),"预览头像",Modifier.size(72.dp),contentScale=ContentScale.Crop)
                                })
                                Spacer(Modifier.height(24.dp));Text("我的作品",style=MaterialTheme.typography.titleMedium)
                                Spacer(Modifier.height(12.dp));Image(painterResource(R.drawable.review_sea),"预览作品",Modifier.fillMaxWidth().height(240.dp),contentScale=ContentScale.Crop)
                            }
                            "community"->Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp)) {
                                Text("社区",style=MaterialTheme.typography.titleLarge)
                                Spacer(Modifier.height(20.dp))
                                Row(horizontalArrangement=Arrangement.spacedBy(12.dp)) {
                                    previewPosts().take(2).forEach { post -> Box(Modifier.weight(1f)) {
                                        CommunityFeedTile(post,"",false,false,{}, {}, {}, "接力")
                                    } }
                                }
                            }
                            else->HomeContent(previewPosts(),"",false,{screen="camera"},{},{},{screen="creation"},{screen="community"})
                        }
                    }
                }
            }
        } }
    }
}

private fun previewPosts()=listOf(R.drawable.review_sea,R.drawable.review_photo,R.drawable.review_sea).mapIndexed { i,res ->
    CommunityPostItem(i+1,1,"摄影同学",null,"android.resource://com.liveaicapture.mvp/$res","portrait","海边",5,"",
        if(i==0)"今天，拍点喜欢的。" else "蓝调时刻，留下海风","original","manual",24,3,false,null,null,0)
}

@Composable
private fun ReviewCamera(onBack: () -> Unit) {
    var ui by remember { mutableStateOf(CameraUiState(detectedScene=SceneType.PORTRAIT,sceneConfidence=.92f,
        tipText="人物向左稍移，保留右侧海面留白；保持镜头水平。",moveHintText="移动引导：向左一点")) }
    var zoom by remember { mutableFloatStateOf(1f) }
    var ev by remember { mutableIntStateOf(0) }
    var timer by remember { mutableIntStateOf(0) }
    var active by remember { mutableStateOf<CameraSettingSheet?>(null) }
    var details by remember { mutableStateOf(false) }
    var flash by remember { mutableStateOf(false) }
    val actions=CameraActions(onBack=onBack,onRequestPermission={},onToggleAiPanel={details=!details},
        onDismissFlashMenu={flash=false},onOpenFlashMenu={flash=true},onFlashOff={flash=false},onFlashOn={flash=false},onTorchOn={flash=false},
        onShootingGoal={ui=ui.copy(shootingGoal=it)},onToggleAutoGuidance={ui=ui.copy(autoGuidanceEnabled=it)},
        onRequestAnalyze={},onOpenExposure={active=if(active==CameraSettingSheet.EXPOSURE)null else CameraSettingSheet.EXPOSURE},
        onOpenZoom={active=if(active==CameraSettingSheet.ZOOM)null else CameraSettingSheet.ZOOM},
        onOpenTimer={active=if(active==CameraSettingSheet.TIMER)null else CameraSettingSheet.TIMER},onTimerSecChange={timer=it},
        onZoomRatioChange={zoom=it},onExposureIndexChange={ev=it},onSelectCaptureMode={ui=ui.copy(settings=ui.settings.copy(captureMode=it))},
        onOpenGallery={},onSwitchLens={},onCapture={},onDismissSettings={active=null},onToggleAi={ui=ui.copy(aiEnabled=!ui.aiEnabled)})
    CameraScreenContent(CameraPresentationState(ui,0f,true,CameraLens.BACK,FlashMode.OFF,false,true,zoom,ev,-4,4,.5f,1f,3f,
        timer,0,true,details,flash,active),actions) {
        Image(painterResource(R.drawable.review_photo),"布局验收示例取景，不是真实相机",Modifier.fillMaxSize(),contentScale=ContentScale.Crop)
        CameraOverlay(ui.overlay,0f)
    }
}
