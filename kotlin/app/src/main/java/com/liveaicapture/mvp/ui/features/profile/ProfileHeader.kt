package com.liveaicapture.mvp.ui.features.profile

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

@Composable
fun ProfileHeader(nickname: String,bio: String,postCount: Int,likedCount: Int,commentCount: Int,
    onEdit: () -> Unit,onLikes: () -> Unit,avatar: @Composable () -> Unit) {
    Column(verticalArrangement=Arrangement.spacedBy(16.dp)) {
        Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
            Text("我的",style=MaterialTheme.typography.titleLarge,modifier=Modifier.weight(1f))
            TextButton(onClick=onEdit) { Text("编辑资料") }
        }
        Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(16.dp)) {
            avatar()
            Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(7.dp)) {
                Text(nickname,style=MaterialTheme.typography.headlineSmall)
                Text(bio,style=MaterialTheme.typography.bodyMedium,color=MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceEvenly) {
            ProfileCount(postCount,"作品",Modifier.weight(1f))
            ProfileCount(likedCount,"喜欢",Modifier.weight(1f).clickable(onClick=onLikes))
            ProfileCount(commentCount,"收到评论",Modifier.weight(1f))
        }
        HorizontalDivider(color=MaterialTheme.colorScheme.outline)
    }
}

@Composable
private fun ProfileCount(value: Int,label: String,modifier: Modifier) {
    Column(modifier.padding(vertical=10.dp),horizontalAlignment=Alignment.CenterHorizontally,
        verticalArrangement=Arrangement.spacedBy(6.dp)) {
        Text(value.toString(),style=MaterialTheme.typography.headlineSmall)
        Text(label,style=MaterialTheme.typography.bodySmall,color=MaterialTheme.colorScheme.onSurfaceVariant)
    }
}
