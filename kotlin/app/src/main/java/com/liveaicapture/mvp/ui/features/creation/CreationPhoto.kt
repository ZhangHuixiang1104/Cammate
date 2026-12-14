package com.liveaicapture.mvp.ui.features.creation

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage

/** Only show the user's actual selection; never manufacture a recent photo. */
@Composable
fun CreationPhoto(photoUri: String?) {
    if (photoUri.isNullOrBlank()) return
    Column(verticalArrangement=Arrangement.spacedBy(8.dp)) {
        AsyncImage(model=photoUri,contentDescription="当前选择的创作照片",
            modifier=Modifier.fillMaxWidth().heightIn(max=280.dp).aspectRatio(1.2f).clip(RoundedCornerShape(14.dp)),
            contentScale=ContentScale.Fit)
        Text("从这张照片开始，原图保留。",style=MaterialTheme.typography.bodySmall,
            color=MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
