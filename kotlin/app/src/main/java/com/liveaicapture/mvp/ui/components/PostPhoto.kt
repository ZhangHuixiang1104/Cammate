package com.liveaicapture.mvp.ui.components

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.dp
import coil.compose.SubcomposeAsyncImage

/** Shared image loading and retry UI; source selection stays in the media layer. */
@Composable
fun PostPhoto(model: Any?, contentDescription: String?, modifier: Modifier = Modifier,
              contentScale: ContentScale = ContentScale.Crop,
              failureLabel:(Throwable)->String = {"图片暂未加载"}) {
    var attempt by remember(model) { mutableStateOf(0) }
    key(attempt) {
        SubcomposeAsyncImage(model = model, contentDescription = contentDescription,
            modifier = modifier, contentScale = contentScale,
            loading = {
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
                }
            }, error = { failure ->
                Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Center) {
                    Text(failureLabel(failure.result.throwable), style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                    TextButton(onClick = { attempt++ }) { Text("重新加载") }
                }
            })
    }
}
