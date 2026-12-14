package com.liveaicapture.mvp.ui.components

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp

/** One owner for root navigation. Older screens can migrate without double footers. */
val LocalRootNavigationProvided = staticCompositionLocalOf { false }

@Composable
fun RootNavigation(route: String?, navigate: (String) -> Unit) {
    Surface(color = MaterialTheme.colorScheme.surface) {
    Row(Modifier.fillMaxWidth().navigationBarsPadding().padding(vertical=6.dp)) {
        listOf(Triple("home", "拍摄", Icons.Outlined.CameraAlt),
               Triple("community", "社区", Icons.Outlined.People),
               Triple("creation", "创作", Icons.Outlined.AutoAwesome),
               Triple("settings", "我的", Icons.Outlined.PersonOutline)).forEach { (target, label, icon) ->
            val selected = route==target
            val color=if(selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
            Column(Modifier.weight(1f).selectable(selected=selected,role=Role.Tab,
                onClick={if(!selected) navigate(target)}).heightIn(min=60.dp).padding(horizontal=2.dp,vertical=5.dp),
                horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(4.dp)) {
                Icon(icon,contentDescription=null,tint=color,modifier=Modifier.size(24.dp))
                Text(label,color=color,style=MaterialTheme.typography.labelMedium,maxLines=1,overflow=TextOverflow.Clip)
            }
        }
    }
    }
}
