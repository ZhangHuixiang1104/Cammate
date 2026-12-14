package com.liveaicapture.mvp.ui.features.camera

import android.util.Base64
import com.liveaicapture.mvp.camera.LiveGuidancePolicy
import com.liveaicapture.mvp.data.CameraUiState
import com.liveaicapture.mvp.data.ShootingReference
import com.liveaicapture.mvp.network.ReferenceApiClient
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.update

/** One explicit two-photo comparison. Scheduling, frame capture and navigation are separate. */
internal class CameraReferenceRequest(
    private val state:MutableStateFlow<CameraUiState>,
    private val policy:LiveGuidancePolicy,
    private val isActive:()->Boolean,
    private val generation:()->Long,
) {
    suspend fun run(reference:ShootingReference,frame:ByteArray,stamp:Long,epoch:Long,server:String,token:String) {
        val started=System.currentTimeMillis()
        try {
            val result=ReferenceApiClient().compare(server,token,reference,Base64.encodeToString(frame,Base64.NO_WRAP))
            val current=epoch==generation()&&isActive()&&state.value.shootingReference==reference
            if(current&&policy.accepts(stamp,System.currentTimeMillis()-started,18000)) {
                val ready=result.optString("state")=="ready"
                state.update{it.copy(
                    tipText=result.getString("instruction"),guidanceObservation=result.getString("observation"),
                    guidanceOptional=result.optString("optional_instruction"),guidanceState=result.getString("state"),
                    guidanceAction=if(ready)"hold" else "none",guidanceNeedsRecheck=false,guidanceStale=false,
                    overlay=it.overlay.copy(targetPointNorm=null),moveHintText="",statusText="参考对比已更新")}
            } else if(current)state.update{it.copy(statusText="取景已更新，可重新对比参考")}
        } catch(cancelled:CancellationException){throw cancelled}
        catch(error:Exception){if(epoch==generation())state.update{it.copy(statusText=error.message?:"参考对比失败")}}
        finally{if(epoch==generation())state.update{it.copy(analyzingTips=false)}}
    }
}
