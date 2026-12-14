package com.liveaicapture.mvp.ui.features.creation

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AddPhotoAlternate
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

@Composable
fun CreationPhotoPicker(photoUri:String?,onPick:()->Unit) {
    if(photoUri.isNullOrBlank())Surface(Modifier.fillMaxWidth().clickable(onClick=onPick),
        shape=RoundedCornerShape(20.dp),border=BorderStroke(1.dp,MaterialTheme.colorScheme.outlineVariant),
        color=MaterialTheme.colorScheme.surface){
        Column(Modifier.fillMaxWidth().heightIn(min=92.dp).padding(16.dp),
            horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.Center){
            Icon(Icons.Outlined.AddPhotoAlternate,null,Modifier.size(35.dp),tint=MaterialTheme.colorScheme.primary)
            Spacer(Modifier.height(16.dp))
            Text("选择一张待处理照片",style=MaterialTheme.typography.titleMedium)
            Text("照片选好后，可进入精修或创作；聊天无需先选图",style=MaterialTheme.typography.bodySmall)
            TextButton(onClick=onPick){Text("选择照片")}
        }
    } else Column{
        CreationPhoto(photoUri)
        TextButton(onClick=onPick){Text("更换照片")}
    }
}
