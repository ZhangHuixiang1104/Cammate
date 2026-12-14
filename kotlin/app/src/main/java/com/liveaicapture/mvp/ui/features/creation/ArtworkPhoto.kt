package com.liveaicapture.mvp.ui.features.creation

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import coil.network.HttpException
import coil.request.ImageRequest
import com.liveaicapture.mvp.ui.components.FullPhoto
import com.liveaicapture.mvp.ui.components.PostPhoto
import com.liveaicapture.mvp.ui.support.scopedImageKey

internal fun creationPhotoFailure(error:Throwable)=when((error as? HttpException)?.response?.code) {
    401,403->"登录已失效，请重新登录后查看"
    404->"图片文件未找到，任务记录仍保留"
    410->"图片已超过保留期"
    409->"任务尚未生成可查看的图片"
    else->"图片加载失败，请重试或查看原图"
}

@Composable
fun ArtworkPhoto(server:String,token:String,path:String,label:String,modifier:Modifier=Modifier,originalPath:String=path) {
    var enlarged by remember(path){mutableStateOf(false)}
    val context=LocalContext.current
    fun request(value:String):ImageRequest {
        val url=server.trimEnd('/')+value
        val key=scopedImageKey(url,"Bearer $token")
        return ImageRequest.Builder(context).data(url).addHeader("Authorization","Bearer $token")
            .memoryCacheKey(key).diskCacheKey(key).crossfade(true).build()
    }
    val preview=remember(server,token,path){request(path)}
    val original=remember(server,token,originalPath){request(originalPath)}
    Column(modifier) {
        PostPhoto(preview,label,Modifier.fillMaxWidth().aspectRatio(.85f).clickable{enlarged=true},
            ContentScale.Fit,failureLabel=::creationPhotoFailure)
        if(originalPath!=path) TextButton(onClick={enlarged=true}){Text("查看原图")}
    }
    if(enlarged) FullPhoto(original,label,{enlarged=false})
}
