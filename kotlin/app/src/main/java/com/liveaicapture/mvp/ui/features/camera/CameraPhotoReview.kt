package com.liveaicapture.mvp.ui.features.camera

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun CameraPhotoReview(uri:String,onDismiss:()->Unit,onEdit:()->Unit,onChoose:()->Unit) {
    ModalBottomSheet(onDismissRequest=onDismiss,sheetState=rememberModalBottomSheetState(skipPartiallyExpanded=true),
        containerColor=CameraBackground,contentColor=androidx.compose.ui.graphics.Color.White) {
        Column(Modifier.fillMaxWidth().heightIn(max=640.dp).verticalScroll(rememberScrollState()).navigationBarsPadding().padding(20.dp),verticalArrangement=Arrangement.spacedBy(12.dp)) {
            Text("照片已保存在相册",style=MaterialTheme.typography.titleMedium)
            AsyncImage(model=uri,contentDescription="刚拍的照片",contentScale=ContentScale.Fit,
                modifier=Modifier.fillMaxWidth().heightIn(max=360.dp))
            Button(onClick=onEdit,modifier=Modifier.fillMaxWidth()) { Text("修图") }
            Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(8.dp)) {
                TextButton(onClick=onChoose,modifier=Modifier.weight(1f)) { Text("从相册换一张") }
                TextButton(onClick=onDismiss,modifier=Modifier.weight(1f)) { Text("继续拍摄") }
            }
        }
    }
}
