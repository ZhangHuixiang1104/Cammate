package com.liveaicapture.mvp.ui.features.creation

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Photo
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.request.ImageRequest
import com.liveaicapture.mvp.ui.components.PostPhoto
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun CreationRecordRow(record: CreationRecord, server: String, token: String, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick=onClick).padding(vertical=8.dp),
        verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(14.dp)) {
        val thumbnail=record.thumbnail
        if(thumbnail!=null) PostPhoto(ImageRequest.Builder(LocalContext.current)
            .data(server.trimEnd('/')+thumbnail).addHeader("Authorization","Bearer $token").build(),
            "创作缩略图",Modifier.size(76.dp).clip(RoundedCornerShape(12.dp)),ContentScale.Fit)
        else Surface(Modifier.size(76.dp),shape=RoundedCornerShape(12.dp),color=MaterialTheme.colorScheme.surfaceVariant) {
            Box(contentAlignment=Alignment.Center) { Icon(Icons.Outlined.Photo,null,tint=MaterialTheme.colorScheme.primary) }
        }
        Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(5.dp)) {
            Text(record.title,style=MaterialTheme.typography.titleSmall,maxLines=2,overflow=TextOverflow.Ellipsis)
            Text(if(record.errorCode=="image_output_policy") "生成结果未通过云端审核" else if(record.errorCode=="image_input_policy") "输入未通过云端审核" else creationStatus(record.status),color=MaterialTheme.colorScheme.primary,style=MaterialTheme.typography.labelMedium)
            Text(SimpleDateFormat("MM月dd日 HH:mm",Locale.CHINA).format(Date(record.createdAt*1000)),
                style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Text("›",color=MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
