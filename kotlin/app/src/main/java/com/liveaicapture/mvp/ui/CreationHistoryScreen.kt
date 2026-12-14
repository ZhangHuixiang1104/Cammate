package com.liveaicapture.mvp.ui

import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.*
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.viewmodel.compose.viewModel
import com.liveaicapture.mvp.data.SessionRepository
import com.liveaicapture.mvp.ui.components.CamMatePage
import com.liveaicapture.mvp.ui.features.creation.*
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun CreationHistoryScreen(main: MainViewModel,onBack:()->Unit,model: CreationHistoryViewModel=viewModel()) {
    val camera by main.uiState.collectAsStateWithLifecycle()
    val auth by main.authUiState.collectAsStateWithLifecycle()
    val state by model.state.collectAsStateWithLifecycle()
    val context=LocalContext.current
    var deleteIds by remember{mutableStateOf<Set<Int>>(emptySet())}
    LaunchedEffect(state.deleted){if(state.deleted.isNotEmpty())main.forgetDeletedCreations(state.deleted)}
    var token by remember {mutableStateOf("")}
    val server=camera.settings.serverUrl
    LaunchedEffect(server,auth.user?.id,auth.authenticated) {
        token=if(auth.authenticated)SessionRepository(context.applicationContext).readSession().bearerToken else ""
        model.configure(server,token)
    }
    val owner=LocalLifecycleOwner.current
    DisposableEffect(owner) {
        val observer=LifecycleEventObserver {_,event->
            if(event==Lifecycle.Event.ON_STOP)model.pause()
            if(event==Lifecycle.Event.ON_START)model.resume()
        }
        owner.lifecycle.addObserver(observer)
        onDispose{owner.lifecycle.removeObserver(observer);model.pause()}
    }
    if(deleteIds.isNotEmpty())AlertDialog(onDismissRequest={deleteIds=emptySet()},
        title={Text("删除创作记录？")},text={Text("关联的私有图片将清理，进行中的任务将取消。已保存到手机或独立发布的图片不受影响。")},
        confirmButton={TextButton(onClick={model.delete(deleteIds);deleteIds=emptySet()}){Text("删除")}},
        dismissButton={TextButton(onClick={deleteIds=emptySet()}){Text("取消")}})
    val back={if(state.selectedId!=null)model.back() else onBack()}
    BackHandler(onBack=back)
    CamMatePage(title=if(state.selectedId==null)"创作记录" else "作品详情",onBack=back,
        topActionText="刷新",onTopAction={if(state.selectedId==null)model.refresh() else {model.pause();model.resume()}}) {
        state.error?.let { message ->item{
            Text(message,color=MaterialTheme.colorScheme.error)
            TextButton(onClick={if(state.selectedId==null)model.refresh() else model.resume()}){Text("重新加载")}
        }}
        if(state.selectedId!=null) {
            val detail=state.detail
            if(detail==null && state.error==null)item{CircularProgressIndicator()}
            detail?.let { value ->item{
                TextButton(onClick={deleteIds=setOf(value.id)},enabled=!state.actionBusy){Text("删除记录",color=MaterialTheme.colorScheme.error)}
                CreationDetailContent(value,server,token,state.actionBusy,
                    onCancel={model.act("cancel")},onRetry={model.act("retry")},
                    onSave={main.saveAgentResult(value.id){saved->
                        Toast.makeText(context,if(saved!=null)"已保存到相册" else "保存失败，请重试",Toast.LENGTH_SHORT).show()
                    }})
            }}
        } else {
            item {
                androidx.compose.foundation.layout.Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.SpaceBetween) {
                    var expanded by remember{mutableStateOf(false)}
                    Box {
                        TextButton(onClick={expanded=true}){Text(when(state.filter){"active"->"进行中";"success"->"已完成";"unfinished"->"未完成";else->"全部记录"})}
                        DropdownMenu(expanded,onDismissRequest={expanded=false}) {
                            listOf("all" to "全部","active" to "进行中","success" to "已完成","unfinished" to "未完成").forEach{(key,label)->
                                DropdownMenuItem(text={Text(label)},onClick={expanded=false;model.filter(key)})
                            }
                        }
                    }
                    TextButton(onClick={deleteIds=state.selected},enabled=state.selected.isNotEmpty()&&!state.actionBusy){Text("删除所选（${state.selected.size}）")}
                }
            }
            if(state.loading)item{LinearProgressIndicator(Modifier.fillMaxWidth())}
            if(!state.loading && state.records.isEmpty() && state.error==null)item{
                Text("还没有创作记录",style=MaterialTheme.typography.titleLarge)
                Text("从一张照片开始，生成的作品和任务都会保存在这里。")
            }
            items(state.records.size,key={state.records[it].id}) { index ->
                val record=state.records[index]
                Row(verticalAlignment=androidx.compose.ui.Alignment.CenterVertically) {
                    Checkbox(record.id in state.selected,onCheckedChange={model.toggle(record.id)})
                    Box(Modifier.weight(1f)){CreationRecordRow(record,server,token){model.open(record.id)}}
                    TextButton(onClick={deleteIds=setOf(record.id)},enabled=!state.actionBusy){Text("删除",style=MaterialTheme.typography.labelSmall)}
                }
            }
            if(state.nextCursor!=null)item{TextButton(onClick={model.refresh(true)},enabled=!state.loading){Text("加载更多")}}
        }
    }
}
