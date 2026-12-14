package com.liveaicapture.mvp.ui

import android.graphics.BitmapFactory
import android.util.Base64
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import coil.compose.AsyncImage
import com.liveaicapture.mvp.ui.components.CamMatePage
import com.liveaicapture.mvp.ui.components.SectionCard

@Composable
fun CocreateScreen(viewModel: MainViewModel, onBack: () -> Unit, pickReference: () -> Unit) {
    val state by viewModel.communityUiState.collectAsStateWithLifecycle()
    val context = LocalContext.current
    val pickA = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        uri?.let { runCatching { context.contentResolver.takePersistableUriPermission(it, android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION) } }
        uri?.toString()?.let(viewModel::updateCocreatePersonAUri)
    }
    val pickB = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        uri?.let { runCatching { context.contentResolver.takePersistableUriPermission(it, android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION) } }
        uri?.toString()?.let(viewModel::updateCocreatePersonBUri)
    }
    val pickScene = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        uri?.let {
            runCatching { context.contentResolver.takePersistableUriPermission(it, android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION) }
            viewModel.updateCommunityReferenceImageUri(it.toString())
        }
    }
    LaunchedEffect(Unit) { viewModel.resumeCreativeJobs() }
    val result = remember(state.cocreatePreviewBase64) {
        state.cocreatePreviewBase64?.let { runCatching {
            val data = Base64.decode(it, Base64.DEFAULT)
            BitmapFactory.decodeByteArray(data, 0, data.size)?.asImageBitmap()
        }.getOrNull() }
    }
    CamMatePage(title = "双人合创", subtitle = "两张人物原图＋一张场景原图，由云端完成自然融合。", onBack = onBack) {
        item { SectionCard {
            Text("人物照片", style = MaterialTheme.typography.titleMedium)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Column(Modifier.weight(1f)) {
                    AsyncImage(state.cocreatePersonAUri, "第一张人物照", Modifier.fillMaxWidth().height(150.dp))
                    OutlinedButton(onClick = { pickA.launch(arrayOf("image/*")) }) { Text("选择人物一") }
                }
                Column(Modifier.weight(1f)) {
                    AsyncImage(state.cocreatePersonBUri, "第二张人物照", Modifier.fillMaxWidth().height(150.dp))
                    OutlinedButton(onClick = { pickB.launch(arrayOf("image/*")) }) { Text("选择人物二") }
                }
            }
            state.referenceImageUri?.let { AsyncImage(it, "本地场景原图", Modifier.fillMaxWidth().height(160.dp)) }
            OutlinedButton(onClick = { pickScene.launch(arrayOf("image/*")) }) {
                Text(if (state.referenceImageUri == null) "选择本地场景" else "更换本地场景")
            }
            OutlinedButton(onClick = pickReference) {
                Text(if (state.referencePostId == null) "选择社区参考" else "已选参考 #${state.referencePostId} · 更换")
            }
            OutlinedTextField(value = state.composeCreativePrompt, onValueChange = viewModel::updateComposeCreativePrompt,
                label = { Text("合影要求（选填）") }, modifier = Modifier.fillMaxWidth(), maxLines = 3)
            Text("确认后提交云端生成任务，并使用相应服务额度。", style = MaterialTheme.typography.bodySmall)
            Button(onClick = viewModel::composeCocreateImage,
                enabled = !state.cocreating && (state.referencePostId != null || state.referenceImageUri != null) &&
                    state.cocreatePersonAUri != null && state.cocreatePersonBUri != null) { Text("确认并开始合创") }
        } }
        item { SectionCard {
            if (state.cocreating) {
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
                Text("任务处理中，可稍后从创作记录查看。")
                TextButton(onClick = viewModel::cancelCocreateJob) { Text("取消任务") }
            }
            state.cocreateErrorMessage.takeIf { it.isNotBlank() }?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            if (state.cocreateJobStatus == "failed" && !com.liveaicapture.mvp.ui.features.creativeInputMustChange(state.cocreateErrorCode)) Button(onClick = viewModel::retryCocreateJob) { Text("重试任务") }
            result?.let { bitmap ->
                Image(bitmap, "实际生成结果", Modifier.fillMaxWidth())
                Button(onClick = { viewModel.saveCocreatePreviewToGallery { uri ->
                    Toast.makeText(context, if (uri != null) "已保存到相册" else "保存失败，请检查权限", Toast.LENGTH_SHORT).show()
                } }) { Text("保存作品") }
            }
        } }
    }
}
