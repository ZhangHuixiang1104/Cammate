package com.liveaicapture.mvp.ui.features.community

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.staggeredgrid.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import com.liveaicapture.mvp.data.CommunityPostItem

/** Headers and photos share a single scroll; each photograph is individually lazy. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun CommunityFeedLayout(posts: List<CommunityPostItem>, loading: Boolean, hasMore: Boolean,
    pickerMode: Boolean, onMore: () -> Unit, onRefresh: () -> Unit,
    header: @Composable () -> Unit, tile: @Composable (CommunityPostItem) -> Unit) {
    val columns = if (LocalDensity.current.fontScale > 1.3f || LocalConfiguration.current.screenWidthDp < 360) 1 else 2
    LazyVerticalStaggeredGrid(columns = StaggeredGridCells.Fixed(columns),
        modifier = Modifier.fillMaxSize(), contentPadding = PaddingValues(start=16.dp, end=16.dp, top=12.dp, bottom=88.dp),
        verticalItemSpacing = 12.dp, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        item(span = StaggeredGridItemSpan.FullLine, key = "header") {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Row(Modifier.fillMaxWidth()) {
                    Text(if(pickerMode) "选择参考画面" else "社区", style=MaterialTheme.typography.titleLarge, modifier=Modifier.weight(1f))
                    TextButton(onClick=onRefresh, enabled=!loading) { Text("刷新") }
                }
                header()
            }
        }
        if (loading) item(span=StaggeredGridItemSpan.FullLine, key="loading") { LinearProgressIndicator(Modifier.fillMaxWidth()) }
        if (posts.isEmpty() && !loading) item(span=StaggeredGridItemSpan.FullLine, key="empty") {
            Column(Modifier.padding(vertical=32.dp), verticalArrangement=Arrangement.spacedBy(8.dp)) {
                Text("还没有找到照片", style=MaterialTheme.typography.titleMedium)
                Text("试试其他分类，或发布你的第一张作品。", color=MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        items(posts, key={it.id}, contentType={"photo"}) { tile(it) }
        if (posts.isNotEmpty()) item(span=StaggeredGridItemSpan.FullLine, key="more") {
            TextButton(onClick=onMore, enabled=hasMore&&!loading, modifier=Modifier.fillMaxWidth()) {
                Text(if(hasMore) "加载更多" else "已经看到这里了")
            }
        }
    }
}
