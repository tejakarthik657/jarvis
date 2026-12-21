package ai.equal.companion

import ai.equal.companion.context.ContextSync
import ai.equal.companion.device.BubbleService
import ai.equal.companion.device.PhoneHands
import ai.equal.companion.device.TaskNotifications
import ai.equal.companion.ui.SettingsScreen
import ai.equal.companion.ui.LineTheme
import ai.equal.companion.voice.Recorder
import ai.equal.companion.BuildConfig
import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.util.Base64
import android.webkit.JavascriptInterface
import android.webkit.PermissionRequest
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.net.URLEncoder

/**
 * The app shows the same Line web UI as the desktop (one design everywhere) and adds what only a native app can
 * do through `window.LineNative`: the microphone (pages on a plain-HTTP laptop server can't use it), phone hands,
 * notification access, background sync and server settings. The view model keeps the live stream for reminders.
 */
class MainActivity : ComponentActivity() {
    private val vm: AppViewModel by viewModels()
    private var web: WebView? = null
    private var showSettings by mutableStateOf(false)   // also opened by: adb shell am start --ez settings true
    private var recorder: Recorder? = null
    private var levelJob: Job? = null
    private var pendingTaskId: String? = null
    private var webReady = false

    private val micPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) startListening() else js("window.__native.transcript({error:'Microphone permission is needed'})")
    }
    private val contextPermissions = registerForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        syncNow()
    }
    private val memoryExport = registerForActivityResult(ActivityResultContracts.CreateDocument("text/markdown")) { uri ->
        if (uri != null) {
            lifecycleScope.launch {
                val saved = runCatching {
                    val bytes = vm.api.download("/api/v1/knowledge/export.md")
                    withContext(Dispatchers.IO) {
                        val output = checkNotNull(contentResolver.openOutputStream(uri))
                        output.use { it.write(bytes) }
                    }
                }
                vm.toast(if (saved.isSuccess) "Memory exported" else "Couldn’t export your memory")
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = Color.WHITE
        window.navigationBarColor = Color.WHITE
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            registerForActivityResult(ActivityResultContracts.RequestPermission()) {}.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
        askContextPermissions()
        handleTaskNotification(intent)
        handlePair(intent)
        handleShare(intent)
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                when {
                    showSettings -> showSettings = false
                    web?.canGoBack() == true -> web?.goBack()
                    else -> finish()
                }
            }
        })
        showSettings = intent?.getBooleanExtra("settings", false) == true
        setContent {
            LineTheme {
                val s by vm.ui.collectAsState()
                LaunchedEffect(s.toast) {
                    s.toast?.let { Toast.makeText(this@MainActivity, it, Toast.LENGTH_LONG).show(); vm.toast(null) }
                }
                Box(Modifier.fillMaxSize().background(androidx.compose.ui.graphics.Color.White).safeDrawingPadding()) {
                    AndroidView(factory = { ctx -> buildWebView(ctx) }, modifier = Modifier.fillMaxSize())
                    if (showSettings) SettingsScreen(vm, onBack = { showSettings = false; reload() })
                }
            }
        }
    }

    // ---- web view --------------------------------------------------------------------------------------
    private fun appUrl(): String {
        val p = vm.prefs
        val token = if (p.token.isNotEmpty()) "&token=" + URLEncoder.encode(p.token, "UTF-8") else ""
        return "${p.server}/app2/?native=1&v=${System.currentTimeMillis()}$token"
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun buildWebView(ctx: android.content.Context): WebView = WebView(ctx).apply {
        web = this
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG)      // lets us inspect the real page over adb (debug builds only)
        setBackgroundColor(Color.WHITE)
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.mediaPlaybackRequiresUserGesture = false
        settings.cacheMode = android.webkit.WebSettings.LOAD_NO_CACHE     // the page is served live by your PC; never show a stale copy
        clearCache(true)
        addJavascriptInterface(Bridge(), "LineNative")
        webChromeClient = object : WebChromeClient() {
            override fun onPermissionRequest(request: PermissionRequest) { request.grant(request.resources) }
        }
        webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, req: WebResourceRequest): Boolean {
                val u = req.url
                val sameServer = u.toString().startsWith(vm.prefs.server) && !u.path.orEmpty().startsWith("/artifacts/")
                if (sameServer) return false
                // files (decks), mailto:, wa.me, sms:, other sites -> the right app on the phone
                runCatching { startActivity(Intent(Intent.ACTION_VIEW, u).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
                return true
            }

            override fun onPageFinished(view: WebView, url: String) {
                webReady = true
                openPendingTask()
            }
        }
        loadUrl(appUrl())
    }

    private fun reload() { webReady = false; web?.loadUrl(appUrl()) }

    private fun js(code: String) { runOnUiThread { web?.evaluateJavascript(code, null) } }

    // ---- native mic -> bubble level -> Sarvam STT ------------------------------------------------------
    private fun startListening() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            micPermission.launch(Manifest.permission.RECORD_AUDIO); return
        }
        val r = Recorder(lifecycleScope).also { recorder = it }
        r.start()
        levelJob = lifecycleScope.launch {
            while (isActive) { js("window.__native.level(${r.level.value})"); delay(60) }
        }
    }

    private fun stopListening() {
        levelJob?.cancel()
        val wav = recorder?.stop()
        recorder = null
        js("window.__native.level(0)")
        if (wav == null) { js("window.__native.transcript({error:'I didn\\'t catch that — try again'})"); return }
        js("window.__native.transcribing()")
        lifecycleScope.launch {
            val payload = try {
                vm.api.transcribe(wav).toString()
            } catch (e: Exception) {
                JSONObject().put("error", "Couldn't transcribe: ${e.message}").toString()
            }
            js("window.__native.transcript(${JSONObject.quote(payload)})")
        }
    }

    // ---- phone controls ----------------------------------------------------------------------------
    private fun askContextPermissions() {
        val need = listOf(Manifest.permission.READ_CONTACTS, Manifest.permission.READ_SMS, Manifest.permission.READ_CALL_LOG,
            Manifest.permission.READ_CALENDAR)
            .filter { ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED }
        if (need.isNotEmpty()) contextPermissions.launch(need.toTypedArray())
    }

    private fun syncNow() {
        lifecycleScope.launch {
            val msg = runCatching { ContextSync(this@MainActivity, vm.api, vm.prefs).syncAll().message }
                .getOrElse { "Sync failed: ${it.message}" }
            vm.toast(msg)
            js("window.__native && window.__native.syncDone && window.__native.syncDone(${JSONObject.quote(msg)})")
            js("window.__native && window.__native.refresh && window.__native.refresh()")
        }
    }

    // ---- live call (LiveKit native) -----------------------------------------------------------------
    private val liveCall by lazy { ai.equal.companion.voice.LiveCall(this, vm.api, lifecycleScope) }

    private fun startCall() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            micPermission.launch(Manifest.permission.RECORD_AUDIO); return
        }
        liveCall.start(
            onLevels = { me, agent -> js("window.__native.callLevels($me,$agent)") },
            onState = { st -> js("window.__native.callState(${JSONObject.quote(st)})") },
        )
    }

    inner class Bridge {
        @JavascriptInterface fun hasCall(): Boolean = true
        @JavascriptInterface fun startCall() = runOnUiThread { this@MainActivity.startCall() }
        @JavascriptInterface fun endCall() = runOnUiThread { liveCall.stop(); js("window.__native.callState('ended')") }
        @JavascriptInterface fun startListening() = runOnUiThread { this@MainActivity.startListening() }
        @JavascriptInterface fun stopListening() = runOnUiThread { this@MainActivity.stopListening() }
        @JavascriptInterface fun openAccessibility() = startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        @JavascriptInterface fun openNotificationAccess() = startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
        @JavascriptInterface fun syncNow() = runOnUiThread { askContextPermissions(); this@MainActivity.syncNow() }
        @JavascriptInterface fun openSettings() = runOnUiThread { showSettings = true }
        @JavascriptInterface fun exportMemory() = runOnUiThread { memoryExport.launch("MEMORY.md") }
        @JavascriptInterface fun bubbleState(): String = JSONObject()
            .put("enabled", vm.prefs.bubble)
            .put("permission", Settings.canDrawOverlays(this@MainActivity))
            .put("running", BubbleService.running)
            .toString()
        @JavascriptInterface fun setBubble(on: Boolean) = runOnUiThread {
            if (on) {
                if (!Settings.canDrawOverlays(this@MainActivity)) {     // only the user can grant this: send them to the right screen
                    startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:$packageName")))
                } else { vm.prefs.bubble = true; BubbleService.start(this@MainActivity) }
            } else { vm.prefs.bubble = false; BubbleService.stop(this@MainActivity) }
        }
        @JavascriptInterface fun status(): String = JSONObject()
            .put("hands", PhoneHands.isOn)
            .put("notifications", NotificationManagerCompat.getEnabledListenerPackages(this@MainActivity).contains(packageName))
            .toString()
    }

    // ---- share sheet: anything shared becomes context, and agents act on it ----------------------------
    override fun onResume() {
        super.onResume()
        BubbleService.appVisible = true                            // the head is for other apps: hide it while Line is on screen
        if (vm.prefs.bubble && Settings.canDrawOverlays(this) && !BubbleService.running) BubbleService.start(this)
    }

    override fun onPause() {
        BubbleService.appVisible = false
        super.onPause()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleTaskNotification(intent)
        handlePair(intent)
        handleShare(intent)
    }

    /** jarvis://pair?server=http://192.168.1.5:8080&token=...  (from the QR page): save the server and reconnect. */
    private fun handlePair(intent: Intent?) {
        val data = intent?.data ?: return
        if (data.scheme !in setOf("jarvis", "lineoss", "line") || data.host != "pair") return
        val server = data.getQueryParameter("server")?.trim()?.trimEnd('/') ?: return
        if (!(server.startsWith("http://") || server.startsWith("https://"))) return
        vm.saveSettings(server, data.getQueryParameter("token").orEmpty(), vm.prefs.speakReplies)
        intent.data = null
        reload()
        vm.toast("Connected to $server")
    }

    private fun handleTaskNotification(intent: Intent?) {
        if (intent?.action != TaskNotifications.OPEN_TASK) return
        pendingTaskId = intent.getStringExtra(TaskNotifications.TASK_ID)
        openPendingTask()
    }

    private fun openPendingTask() {
        if (!webReady) return
        val id = pendingTaskId ?: return
        pendingTaskId = null
        js("window.__native.openTask(${JSONObject.quote(id)})")
    }

    private fun handleShare(intent: Intent?) {
        if (intent?.action != Intent.ACTION_SEND) return
        val text = intent.getStringExtra(Intent.EXTRA_TEXT).orEmpty()
        @Suppress("DEPRECATION")
        val uri: Uri? = if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
        else intent.getParcelableExtra(Intent.EXTRA_STREAM)
        val img = if (uri != null && intent.type?.startsWith("image/") == true) encodeImage(uri) else null
        if (text.isBlank() && img == null) return
        vm.share(text, img, if (img != null) "image/jpeg" else null, runTask = true, instruction = null) { id ->
            pendingTaskId = id
            openPendingTask()
        }
    }

    private fun encodeImage(uri: Uri): String? = runCatching {
        val bmp = contentResolver.openInputStream(uri).use { BitmapFactory.decodeStream(it) } ?: return null
        val scale = minOf(1f, 1600f / maxOf(bmp.width, bmp.height))
        val sized = if (scale < 1f) Bitmap.createScaledBitmap(bmp, (bmp.width * scale).toInt(), (bmp.height * scale).toInt(), true) else bmp
        val out = ByteArrayOutputStream()
        sized.compress(Bitmap.CompressFormat.JPEG, 82, out)
        Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
    }.getOrNull()
}
