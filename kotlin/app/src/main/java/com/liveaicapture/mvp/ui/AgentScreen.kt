package com.liveaicapture.mvp.ui

import android.annotation.SuppressLint
import android.app.Application
import android.util.Base64
import android.webkit.WebResourceResponse
import android.widget.Toast
import java.io.ByteArrayInputStream
import java.util.UUID
import kotlinx.coroutines.launch
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import com.liveaicapture.mvp.camera.PhotoMedia
import android.net.Uri
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.webkit.WebSettings
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.liveaicapture.mvp.data.SessionRepository
import org.json.JSONObject

/** Original mobile screens stay native; the Agent uses the shared responsive UI. */
@SuppressLint("SetJavaScriptEnabled")
@Composable
fun AgentScreen(viewModel: MainViewModel, onBack: () -> Unit, section: String = "chat", openCamera: () -> Unit = {},
                openCompose: () -> Unit = {}, openCocreate: () -> Unit = {}, referenceId:Int?=null, openReferenceChat:(Int)->Unit = {}) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val auth by viewModel.authUiState.collectAsStateWithLifecycle()
    val server = state.settings.serverUrl.trimEnd('/')
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val references = remember { com.liveaicapture.mvp.network.ReferenceApiClient() }
    var token by remember(server) { mutableStateOf<String?>(null) }
    var nativePhoto by remember(server) { mutableStateOf<ByteArray?>(null) }
    val nativePath = remember { "/agent/native-input/" + UUID.randomUUID().toString() }
    var webView by remember { mutableStateOf<WebView?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }
    var selectedLocation by remember { mutableStateOf<JSONObject?>(null) }
    var chooser by remember { mutableStateOf<ValueCallback<Array<Uri>>?>(null) }
    val imagePicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        chooser?.onReceiveValue(uri?.let { arrayOf(it) })
        chooser = null
    }
    LaunchedEffect(server, auth.user?.id, auth.authenticated) {
        selectedLocation = null
        if (!auth.authenticated) { token=null;nativePhoto=null;return@LaunchedEffect }
        val session = SessionRepository(context.applicationContext).readSession()
        if (section == "photo") {
            nativePhoto = withContext(Dispatchers.IO) {
                state.lastPhotoUri?.let { uri -> runCatching {
                    val encoded = PhotoMedia(context.applicationContext as Application).encodePhotoUriToBase64(uri)
                    Base64.decode(encoded, Base64.DEFAULT)
                }.getOrNull() }
            }
        }
        token = session.bearerToken
    }
    val returnFromAgent = { if (webView?.canGoBack() == true) webView?.goBack() else onBack(); Unit }
    BackHandler(onBack=returnFromAgent)
    DisposableEffect(Unit) {
        onDispose {
            chooser?.onReceiveValue(null)
            webView?.stopLoading()
        }
    }
    Column(Modifier.fillMaxSize().imePadding()) {
        androidx.compose.foundation.layout.Row(verticalAlignment=androidx.compose.ui.Alignment.CenterVertically) {
            TextButton(onClick = returnFromAgent) { Text("‹ 返回") }
            Text(if(section=="tasks") "创作记录" else if(section=="references") "拍摄参考" else "摄影助手",modifier=Modifier.weight(1f),
                style=androidx.compose.material3.MaterialTheme.typography.titleMedium)
            if(section!="references") key(auth.user?.id) { com.liveaicapture.mvp.ui.features.location.LocationAccess { location ->
                selectedLocation = location
                webView?.evaluateJavascript("window.CammateLocation?.receive("+(location?.toString()?:"null")+");",null)
            } }
        }
        if (loading) LinearProgressIndicator(Modifier.fillMaxWidth())
        error?.let {
            Text(it)
            TextButton(onClick = { error = null; loading = true; webView?.reload() }) { Text("重新连接") }
        }
        val sessionToken = token
        if (sessionToken != null) {
            key(server, sessionToken) {
                AndroidView(
                    modifier = Modifier.weight(1f).fillMaxWidth(),
                    factory = { ctx ->
                        WebView(ctx).apply {
                            webView = this
                            settings.textZoom = (ctx.resources.configuration.fontScale * 100).toInt().coerceIn(85, 200)
                            settings.javaScriptEnabled = true
                            settings.domStorageEnabled = true
                            settings.allowFileAccess = false
                            settings.allowContentAccess = true
                            settings.mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
                            webViewClient = object : WebViewClient() {
                                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                                    val action = trustedAgentAction(request.url.toString(), view.url.orEmpty(), server)
                                    if (action != null) {
                                        when (action.name) {
                                            "refchat" -> action.referenceId?.let(openReferenceChat)
                                            "refshoot" -> scope.launch {
                                                try {
                                                    val selected=references.selected(server,sessionToken,action.referenceId!!,action.versionId!!,action.planIndex!!)
                                                    if(SessionRepository(ctx.applicationContext).readSession().bearerToken==sessionToken){viewModel.attachShootingReference(selected);openCamera()}
                                                } catch(failure:kotlinx.coroutines.CancellationException){throw failure}
                                                catch(failure:Exception){Toast.makeText(ctx,failure.message,Toast.LENGTH_SHORT).show()}
                                            }
                                            "refcompose" -> scope.launch {
                                                try {
                                                    val scene=references.scene(ctx,server,sessionToken,action.referenceId!!)
                                                    if(SessionRepository(ctx.applicationContext).readSession().bearerToken!=sessionToken)throw kotlinx.coroutines.CancellationException("Session changed")
                                                    viewModel.enterCreationDraft("compose");viewModel.useLatestPhotoForCreation()
                                                    viewModel.updateCommunityReferenceImageUri(scene);openCompose()
                                                } catch(failure:kotlinx.coroutines.CancellationException){throw failure}
                                                catch(failure:Exception){Toast.makeText(ctx,failure.message,Toast.LENGTH_SHORT).show()}
                                            }
                                            "shoot" -> action.goal?.let { viewModel.setShootingGoal(it); openCamera() }
                                            "compose" -> openCompose()
                                            "cocreate" -> openCocreate()
                                            "logout" -> viewModel.logout()
                                            "save" -> action.jobId?.let { id -> viewModel.saveAgentResult(id) { saved ->
                                                Toast.makeText(ctx, if (saved != null) "已保存到相册" else "保存失败，请检查权限后重试", Toast.LENGTH_SHORT).show()
                                            } }
                                        }
                                        return true
                                    }
                                    val external=request.url
                                    if(request.hasGesture() && trustedAgentPage(view.url.orEmpty(),server) &&
                                        external.scheme=="https" && external.host in setOf("uri.amap.com","www.amap.com","open-meteo.com")) {
                                        runCatching { ctx.startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW,external)) }
                                        return true
                                    }
                                    return !trustedAgentPage(request.url.toString(), server)
                                }
                                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
                                    val bytes = nativePhoto
                                    if (request.method == "GET" && request.url.toString() == server + nativePath && bytes != null) {
                                        return WebResourceResponse("image/jpeg", null, 200, "OK",
                                            mapOf("Cache-Control" to "no-store"), ByteArrayInputStream(bytes))
                                    }
                                    return super.shouldInterceptRequest(view, request)
                                }

                                override fun onPageFinished(view: WebView, url: String) {
                                    loading = false
                                    if (!trustedAgentPage(url, server)) return
                                    val data = JSONObject().put("token", sessionToken).put("section", section).put("userId",auth.user?.id)
                                    if (nativePhoto != null) data.put("nativePhotoPath", nativePath)
                                    referenceId?.let{data.put("referenceId",it)}
                                    selectedLocation?.let{data.put("location",it)}
                                    view.evaluateJavascript(
                                        "window.__cammateSession=" + data.toString() +
                                        ";if(window.CammateHost){window.CammateHost.receiveSession(window.__cammateSession);}", null
                                    )
                                }
                                override fun onReceivedError(view: WebView, request: WebResourceRequest,
                                    failure: android.webkit.WebResourceError) {
                                    if (request.isForMainFrame) {
                                        loading = false
                                        error = "连接失败，请检查网络和设置中的服务器地址。"
                                    }
                                }
                            }
                            webChromeClient = object : WebChromeClient() {
                                override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>,
                                    params: FileChooserParams): Boolean {
                                    chooser?.onReceiveValue(null)
                                    chooser = callback
                                    imagePicker.launch(arrayOf("image/jpeg", "image/png", "image/webp"))
                                    return true
                                }
                            }
                            loadUrl(if(section=="references") "$server/references/ui#app" else "$server/agent/ui#app")
                        }
                    },
                    onRelease = { view ->
                        if (webView === view) webView = null
                        view.stopLoading()
                        view.destroy()
                    },
                )
            }
        }
    }
}
