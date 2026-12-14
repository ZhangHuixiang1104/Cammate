package com.liveaicapture.mvp.network

import android.content.Context
import com.liveaicapture.mvp.data.ShootingReference
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.util.UUID
import java.util.concurrent.TimeUnit

/** Only communicates with the configured backend. Reference IDs never become arbitrary URLs. */
class ReferenceApiClient {
    private val http=OkHttpClient.Builder().connectTimeout(6,TimeUnit.SECONDS)
        .callTimeout(40,TimeUnit.SECONDS).build()

    private fun request(server:String,token:String,path:String,body:JSONObject?=null):ByteArray {
        val builder=Request.Builder().url(server.trimEnd('/')+path).header("Authorization","Bearer $token")
        if(body!=null)builder.post(body.toString().toRequestBody("application/json".toMediaType()))
        return http.newCall(builder.build()).execute().use { response ->
            if(!response.isSuccessful)throw IOException(when(response.code){
                401->"登录已失效，请重新登录";404->"参考或方案已删除";429->"请求较多，请稍后再试";else->"参考服务暂未响应，请重试"})
            response.body?.bytes()?:throw IOException("参考服务返回为空")
        }
    }

    suspend fun selected(server:String,token:String,id:Int,version:Int,index:Int):ShootingReference=withContext(Dispatchers.IO) {
        val detail=JSONObject(String(request(server,token,"/references/$id")))
        val versions=detail.getJSONArray("versions")
        val selected=(0 until versions.length()).map{versions.getJSONObject(it)}.firstOrNull{it.getInt("id")==version&&it.getString("status")=="success"}
            ?:throw IOException("拍摄方案已不可用")
        val plans=selected.getJSONArray("plans")
        require(index in 0 until plans.length())
        val plan=plans.getJSONObject(index)
        val steps=plan.getJSONArray("steps")
        val goal=(plan.getString("name")+"："+(0 until steps.length()).joinToString("；"){steps.getString(it)}).take(160)
        ShootingReference(id,version,index,detail.getString("title"),goal,detail.getString("image_url"))
    }

    suspend fun scene(context:Context,server:String,token:String,id:Int):String=withContext(Dispatchers.IO) {
        val bytes=request(server,token,"/references/$id/image?variant=original")
        val directory=File(context.cacheDir,"reference-inputs").apply{mkdirs()}
        // This is a copy: deleting a saved reference cannot invalidate an already submitted job.
        val file=File(directory,"$id-${UUID.randomUUID()}.jpg")
        file.writeBytes(bytes)
        android.net.Uri.fromFile(file).toString()
    }

    suspend fun compare(server:String,token:String,reference:ShootingReference,image:String):JSONObject=withContext(Dispatchers.IO) {
        val body=JSONObject().put("image_base64",image).put("version_id",reference.versionId).put("plan_index",reference.planIndex)
        JSONObject(String(request(server,token,"/references/${reference.id}/compare",body)))
    }
}
