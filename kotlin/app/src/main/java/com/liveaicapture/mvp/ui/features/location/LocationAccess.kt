package com.liveaicapture.mvp.ui.features.location

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import org.json.JSONObject

/** 只在点击并确认后单次取位；离开页面取消监听，不申请后台定位。 */
@Composable
fun LocationAccess(onLocation:(JSONObject?)->Unit) {
    val context=LocalContext.current
    var consent by remember{mutableStateOf(false)}
    var busy by remember{mutableStateOf(false)}
    var status by remember{mutableStateOf("使用当前位置")}
    var cancel by remember{mutableStateOf<(() -> Unit)?>(null)}
    val latest by rememberUpdatedState(onLocation)
    val locate={
        cancel?.invoke();busy=true;status="正在定位…"
        cancel=singleLocation(context){location->
            busy=false
            if(location==null){status="定位失败，可手动输入地点";latest(null)}
            else {
                val accuracy=if(location.hasAccuracy())location.accuracy.toDouble() else 10000.0
                status=if(accuracy>1000)"已使用大致位置 · 可清除" else "已使用当前位置 · 可清除"
                latest(JSONObject().put("latitude",location.latitude).put("longitude",location.longitude)
                    .put("accuracy_m",accuracy.coerceIn(0.0,100000.0))
                    .put("captured_at",location.time/1000).put("source","device").put("crs","wgs84"))
            }
        }
    }
    val permission=rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()){ result->
        if(result.values.any{it})locate() else {status="未授权，可手动输入城市";latest(null)}
    }
    DisposableEffect(Unit){onDispose{cancel?.invoke()}}
    TextButton(enabled=!busy,onClick={
        if(status.startsWith("已使用")){status="使用当前位置";latest(null)}
        else consent=true
    }){Text(status)}
    if(consent)AlertDialog(onDismissRequest={consent=false},
        title={Text("使用本次位置")},
        text={Text("获取本次手机位置，用于查询附近地点与步行路线，坐标将发送至高德地图。天气按所在城市查询。不后台持续定位，你也可以直接手动输入城市。")},
        confirmButton={TextButton(onClick={
            consent=false
            val fine=ContextCompat.checkSelfPermission(context,Manifest.permission.ACCESS_FINE_LOCATION)==PackageManager.PERMISSION_GRANTED
            val coarse=ContextCompat.checkSelfPermission(context,Manifest.permission.ACCESS_COARSE_LOCATION)==PackageManager.PERMISSION_GRANTED
            if(fine||coarse)locate() else permission.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION,Manifest.permission.ACCESS_COARSE_LOCATION))
        }){Text("同意并定位")}},
        dismissButton={TextButton(onClick={consent=false}){Text("手动输入")}})
}

@Suppress("DEPRECATION","MissingPermission")
private fun singleLocation(context:Context,finish:(Location?)->Unit):()->Unit {
    val manager=context.getSystemService(Context.LOCATION_SERVICE) as LocationManager
    val handler=Handler(Looper.getMainLooper())
    var done=false
    lateinit var listener:LocationListener
    fun complete(value:Location?){
        if(done)return
        done=true;manager.removeUpdates(listener);handler.removeCallbacksAndMessages(null);finish(value)
    }
    listener=object:LocationListener{
        override fun onLocationChanged(location:Location){complete(location)}
        override fun onProviderDisabled(provider:String){}
        override fun onProviderEnabled(provider:String){}
        override fun onStatusChanged(provider:String?,status:Int,extras:Bundle?){}
    }
    try {
        val providers=listOf(LocationManager.NETWORK_PROVIDER,LocationManager.GPS_PROVIDER)
            .filter{manager.isProviderEnabled(it)}
        if(providers.isEmpty())handler.post{complete(null)}
        else {
            val recent=providers.mapNotNull{runCatching{manager.getLastKnownLocation(it)}.getOrNull()}
                .filter{System.currentTimeMillis()-it.time in 0..120000}.maxByOrNull{it.time}
            if(recent!=null)handler.post{complete(recent)}
            else providers.forEach { runCatching{manager.requestSingleUpdate(it,listener,Looper.getMainLooper())} }
            handler.postDelayed({complete(null)},10000)
        }
    } catch(_:SecurityException){handler.post{complete(null)}}
    return {done=true;manager.removeUpdates(listener);handler.removeCallbacksAndMessages(null)}
}
