package com.liveaicapture.mvp.ui.features.creation

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.*

data class CreationHistoryState(val records: List<CreationRecord> = emptyList(),
    val detail: CreationDetail? = null, val selectedId: Int? = null,
    val loading: Boolean = false, val error: String? = null, val nextCursor: Int? = null,
    val actionBusy: Boolean = false,val selected:Set<Int> = emptySet(),val filter:String="all",val deleted:Set<Int> = emptySet())

/** 记录页独立状态；离开详情停止轮询，旧账号响应不能覆盖新账号。 */
class CreationHistoryViewModel: ViewModel() {
    private val repository=CreationHistoryRepository()
    private val mutable=MutableStateFlow(CreationHistoryState())
    val state=mutable.asStateFlow()
    private var server=""
    private var token=""
    private var generation=0L
    private var polling: Job?=null
    private var listing: Job?=null

    fun configure(url: String,bearer: String) {
        if(server==url && token==bearer)return
        generation++;polling?.cancel();listing?.cancel()
        server=url;token=bearer;mutable.value=CreationHistoryState()
        if(bearer.isNotBlank())refresh()
        else mutable.update { it.copy(error="请先登录后查看创作记录") }
    }
    fun refresh(more: Boolean=false) {
        if(listing?.isActive==true || token.isBlank())return
        val current=generation;val auth=token;val host=server
        val cursor=if(more)mutable.value.nextCursor else null
        listing=viewModelScope.launch {
            mutable.update { it.copy(loading=true,error=null) }
            try {
                val page=repository.page(host,auth,cursor,mutable.value.filter)
                if(current==generation)mutable.update { it.copy(
                    records=(if(more)it.records+page.items else page.items).distinctBy{r->r.id},
                    nextCursor=page.cursor,loading=false) }
            } catch(cancelled: CancellationException){throw cancelled}
            catch(error: Exception){if(current==generation)mutable.update{it.copy(loading=false,error=error.message)}}
        }
    }
    fun toggle(id:Int){mutable.update{it.copy(selected=if(id in it.selected)it.selected-id else it.selected+id)}}
    fun filter(value:String) {
        if(value==mutable.value.filter)return
        generation++;listing?.cancel();listing=null;pause()
        mutable.update{it.copy(filter=value,records=emptyList(),selected=emptySet(),nextCursor=null)}
        refresh()
    }
    fun delete(ids:Set<Int>) {
        if(ids.isEmpty()||mutable.value.actionBusy)return
        val current=generation;val auth=token;val host=server
        viewModelScope.launch {
            mutable.update{it.copy(actionBusy=true,error=null)}
            try {
                repository.delete(host,auth,ids)
                if(current==generation) {
                    if(mutable.value.selectedId in ids)pause()
                    mutable.update{it.copy(records=it.records.filterNot{r->r.id in ids},selected=it.selected-ids,
                        selectedId=if(it.selectedId in ids)null else it.selectedId,
                        detail=if(it.selectedId in ids)null else it.detail,deleted=ids)}
                }
            } catch(cancelled:CancellationException){throw cancelled}
            catch(error:Exception){if(current==generation)mutable.update{it.copy(error=error.message)}}
            finally{if(current==generation)mutable.update{it.copy(actionBusy=false)}}
        }
    }

    fun open(id: Int) {
        polling?.cancel();mutable.update { it.copy(selectedId=id,detail=null,error=null) };resume()
    }
    fun resume() {
        val id=mutable.value.selectedId?:return
        if(polling?.isActive==true || token.isBlank())return
        val current=generation;val auth=token;val host=server
        polling=viewModelScope.launch {
            do {
                try {
                    val detail=repository.detail(host,auth,id)
                    if(current!=generation || mutable.value.selectedId!=id)return@launch
                    mutable.update { it.copy(detail=detail,error=null) }
                    if(detail.status !in setOf("queued","running"))return@launch
                } catch(cancelled: CancellationException){throw cancelled}
                catch(error: Exception) {
                    if(current==generation)mutable.update { it.copy(error=error.message) }
                    return@launch
                }
                delay(2000)
            } while(isActive)
        }
    }
    fun pause(){polling?.cancel();polling=null}
    fun back(){pause();mutable.update{it.copy(selectedId=null,detail=null,error=null)};refresh()}
    fun act(action: String) {
        val id=mutable.value.selectedId?:return
        if(mutable.value.actionBusy)return
        val current=generation;val auth=token;val host=server
        viewModelScope.launch {
            mutable.update{it.copy(actionBusy=true,error=null)}
            try{repository.act(host,auth,id,action);if(current==generation){pause();resume()}}
            catch(cancelled: CancellationException){throw cancelled}
            catch(error: Exception){if(current==generation)mutable.update{it.copy(error=error.message)}}
            finally{if(current==generation)mutable.update{it.copy(actionBusy=false)}}
        }
    }
}
