package com.liveaicapture.mvp.ui.components

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/** Root Scaffold owns system insets; this page owns only its optional local bar. */
@Composable
fun CamMatePage(
    title: String, onBack: (() -> Unit)? = null, backText: String = "返回",
    topActionText: String? = null, onTopAction: (() -> Unit)? = null,
    subtitle: String? = null, showHeader: Boolean = true, horizontalPadding: Dp = 20.dp,
    bottomBar: @Composable (() -> Unit)? = null, content: LazyListScope.() -> Unit,
) {
    Scaffold(contentWindowInsets=WindowInsets(0,0,0,0),
        containerColor=MaterialTheme.colorScheme.background,
        bottomBar={ bottomBar?.invoke() }) { padding ->
        LazyColumn(Modifier.fillMaxSize().padding(padding).consumeWindowInsets(padding),
            contentPadding=PaddingValues(horizontal=horizontalPadding, vertical=12.dp),
            verticalArrangement=Arrangement.spacedBy(20.dp)) {
            if (showHeader) item {
                Column(verticalArrangement=Arrangement.spacedBy(8.dp)) {
                    Row(Modifier.fillMaxWidth(), verticalAlignment=Alignment.CenterVertically) {
                        Text(title, style=MaterialTheme.typography.titleLarge, modifier=Modifier.weight(1f))
                        if(onTopAction!=null && !topActionText.isNullOrBlank()) {
                            TextButton(onClick=onTopAction, modifier=Modifier.widthIn(max=132.dp)) { Text(topActionText) }
                        }
                        if(onBack!=null) TextButton(onClick=onBack) { Text(backText) }
                    }
                    subtitle?.takeIf { it.isNotBlank() }?.let {
                        Text(it, style=MaterialTheme.typography.bodyMedium, color=MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
            content()
            item { Spacer(Modifier.height(8.dp)) }
        }
    }
}

/** Compatibility name for existing sections: grouping no longer implies a framed card. */
@Composable
fun SectionCard(modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    Column(modifier.fillMaxWidth().padding(vertical=8.dp),
        verticalArrangement=Arrangement.spacedBy(12.dp)) { content() }
}
