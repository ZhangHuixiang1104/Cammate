package com.liveaicapture.mvp.ui.features.home

import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import com.liveaicapture.mvp.R

/** Bundled original illustration: never silently use somebody's post as the brand cover. */
@Composable
fun HomeBrandHero() {
    Box(Modifier.fillMaxWidth().aspectRatio(2.05f).clip(RoundedCornerShape(18.dp))) {
        Image(painterResource(R.drawable.home_photography_hero),"摄影主题品牌封面",Modifier.fillMaxSize(),contentScale=ContentScale.Crop)
        Column(Modifier.align(Alignment.TopStart).padding(20.dp),verticalArrangement=Arrangement.spacedBy(6.dp)) {
            Text("留住当下，\n拍出自己的感觉。",style=MaterialTheme.typography.titleMedium,
                modifier=Modifier.fillMaxWidth(.58f))
            Text("观察光线 · 找到角度",style=MaterialTheme.typography.labelSmall,
                color=MaterialTheme.colorScheme.onSurfaceVariant,modifier=Modifier.fillMaxWidth(.55f))
        }
    }
}
