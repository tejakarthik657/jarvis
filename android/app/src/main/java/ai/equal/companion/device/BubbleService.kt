package ai.equal.companion.device

import ai.equal.companion.MainActivity
import ai.equal.companion.data.Api
import ai.equal.companion.data.Prefs
import android.animation.ValueAnimator
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.IBinder
import android.provider.Settings
import android.net.Uri
import android.webkit.JavascriptInterface
import android.webkit.PermissionRequest
import android.webkit.WebChromeClient
import android.webkit.WebSettings
import android.webkit.WebView
import android.widget.FrameLayout
import android.Manifest
import android.content.pm.PackageManager
import android.os.Handler
import android.os.Looper
import org.json.JSONArray
import java.net.URLEncoder
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.TextView
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlin.math.abs
import kotlin.math.hypot

/**
 * The floating head (like Messenger chat heads): a small round button that stays on top of every app.
 *  - drag it anywhere; it settles on the nearest screen edge and remembers where it was
 *  - the ring shows what Line is doing: grey = idle, purple = working, red + dot = waiting for your OK
 *  - tap it to bring Line forward (a waiting approval is shown there); drag it onto the X at the bottom to turn it off
 * It needs "Display over other apps", which only the user can grant. It polls the server, so it also works off the home screen.
 */
class BubbleService : Service() {
    private lateinit var wm: WindowManager
    private lateinit var prefs: Prefs
    private lateinit var api: Api
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var head: HeadView? = null
    private var dismiss: TextView? = null
    private var lp: WindowManager.LayoutParams? = null
    private var poller: Job? = null
    private var web: WebView? = null
    private var panelLp: WindowManager.LayoutParams? = null
    private val ui = Handler(Looper.getMainLooper())

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        instance = this
        wm = getSystemService(WINDOW_SERVICE) as WindowManager
        prefs = Prefs(this)
        api = Api(prefs)
        goForeground()
        if (!Settings.canDrawOverlays(this)) { stopSelf(); return }
        addHead()
        startPolling()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int = START_STICKY

    override fun onDestroy() {
        instance = null
        poller?.cancel()
        scope.cancel()
        collapse()
        runCatching { head?.let { wm.removeView(it) } }
        runCatching { dismiss?.let { wm.removeView(it) } }
        head = null; dismiss = null
        super.onDestroy()
    }

    // ---- the always-on notification a foreground service needs (kept small and quiet) ----------------------------
    private fun goForeground(withMicType: Boolean = false) {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Floating bubble", NotificationManager.IMPORTANCE_MIN))
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val n: Notification = NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(ai.equal.companion.R.drawable.ic_fg)
            .setContentTitle("Jarvis bubble is on")
            .setContentText("Tap to open Jarvis. Turn it off in You > This phone.")
            .setContentIntent(open).setOngoing(true).setPriority(NotificationCompat.PRIORITY_MIN).build()
        val special = if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0
        // The microphone service type is claimed ONLY while the panel is open (so Android and Samsung show no microphone
        // indicator while the head just sits there), and released when it folds away.
        val mic = androidx.core.content.ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        val type = if (withMicType && mic && Build.VERSION.SDK_INT >= 30) special or ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE else special
        try {
            ServiceCompat.startForeground(this, NOTIFICATION_ID, n, type)
        } catch (e: SecurityException) {
            ServiceCompat.startForeground(this, NOTIFICATION_ID, n, special)
        }
    }

    // ---- the head ------------------------------------------------------------------------------------------------
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private fun addHead() {
        val size = dp(88)          // the disc is ~57dp in the middle; the rest is room for the purple glow
        val saved = getSharedPreferences("equal", MODE_PRIVATE)
        val view = HeadView(this)
        val params = WindowManager.LayoutParams(
            size, size, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = saved.getInt("bubble_x", resources.displayMetrics.widthPixels - size + dp(4))
            y = saved.getInt("bubble_y", resources.displayMetrics.heightPixels / 3)
        }
        view.setOnTouchListener(Drag(params, size))
        wm.addView(view, params)
        head = view; lp = params
        applyVisibility()
    }

    private fun showDismiss(on: Boolean) {
        if (on && dismiss == null) {
            val t = TextView(this).apply {
                text = "×"; textSize = 26f; setTextColor(Color.WHITE); gravity = Gravity.CENTER
                background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setColor(Color.argb(230, 20, 20, 20)) }
            }
            val s = dp(64)
            val p = WindowManager.LayoutParams(
                s, s, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE, PixelFormat.TRANSLUCENT
            ).apply { gravity = Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL; y = dp(48) }
            wm.addView(t, p); dismiss = t
        } else if (!on) {
            dismiss?.let { runCatching { wm.removeView(it) } }; dismiss = null
        }
    }

    private inner class Drag(val params: WindowManager.LayoutParams, val size: Int) : View.OnTouchListener {
        var downX = 0f; var downY = 0f; var startX = 0; var startY = 0; var moved = false; var longFired = false
        private val longPress = Runnable { longFired = true; buzz(); if (web == null) startVoice() else stopVoice() }
        override fun onTouch(v: View, e: MotionEvent): Boolean {
            when (e.action) {
                MotionEvent.ACTION_DOWN -> {
                    downX = e.rawX; downY = e.rawY; startX = params.x; startY = params.y; moved = false; longFired = false
                    ui.postDelayed(longPress, 3000)                       // hold 3 seconds: it buzzes and starts listening
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = e.rawX - downX; val dy = e.rawY - downY
                    if (!moved && hypot(dx, dy) > dp(16)) { moved = true; ui.removeCallbacks(longPress); showDismiss(true) }
                    if (moved) {
                        params.x = (startX + dx).toInt(); params.y = (startY + dy).toInt()
                        runCatching { wm.updateViewLayout(v, params) }
                    }
                }
                MotionEvent.ACTION_CANCEL -> { ui.removeCallbacks(longPress); showDismiss(false) }
                MotionEvent.ACTION_UP -> {
                    ui.removeCallbacks(longPress)
                    if (longFired) return true
                    if (!moved) { tap(); return true }
                    val dm = resources.displayMetrics
                    val cx = params.x + size / 2; val cy = params.y + size / 2
                    showDismiss(false)
                    if (hypot((cx - dm.widthPixels / 2).toFloat(), (cy - (dm.heightPixels - dp(80))).toFloat()) < dp(70)) {
                        prefs.bubble = false; stopSelf(); return true          // dropped on the X: turn it off
                    }
                    settle(v, params, size)
                }
            }
            return true
        }
    }

    /** Glide to the nearest left or right edge, then remember the spot. */
    private fun settle(v: View, params: WindowManager.LayoutParams, size: Int) {
        val dm = resources.displayMetrics
        val target = if (params.x + size / 2 < dm.widthPixels / 2) -dp(3) else dm.widthPixels - size + dp(4)
        params.y = params.y.coerceIn(dp(24), dm.heightPixels - size - dp(96))
        ValueAnimator.ofInt(params.x, target).apply {
            duration = 180
            addUpdateListener { params.x = it.animatedValue as Int; runCatching { wm.updateViewLayout(v, params) } }
            start()
        }
        getSharedPreferences("equal", MODE_PRIVATE).edit().putInt("bubble_x", target).putInt("bubble_y", params.y).apply()
    }

    // ---- voice: hold the head for 3 seconds and it listens and talks; tap it to mute or unmute ---------------------
    private inner class PanelBridge {
        /** The page reports what it is doing: listening, thinking, speaking or muted. */
        @JavascriptInterface fun state(s: String) {
            ui.post {
                val next = when (s) { "listening" -> State.LISTENING; "muted" -> State.MUTED; "speaking" -> State.TALKING; "thinking" -> State.WORKING; else -> State.LISTENING }
                if (web != null) head?.set(next)
            }
        }
        @JavascriptInterface fun collapse() { ui.post { stopVoice() } }
        @JavascriptInterface fun resize(json: String) {}
        @JavascriptInterface fun openLink(url: String) {
            if (url.startsWith("http://") || url.startsWith("https://") || url.startsWith("sms:") || url.startsWith("mailto:"))
                runCatching { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
        }
    }

    private fun buzz() {
        runCatching {
            val v = if (Build.VERSION.SDK_INT >= 31) (getSystemService(android.os.VibratorManager::class.java)).defaultVibrator
                    else @Suppress("DEPRECATION") (getSystemService(VIBRATOR_SERVICE) as android.os.Vibrator)
            v.vibrate(android.os.VibrationEffect.createOneShot(60, android.os.VibrationEffect.DEFAULT_AMPLITUDE))
        }
    }

    private var lastTap = 0L
    private fun tap() {
        val now = System.currentTimeMillis(); if (now - lastTap < 700) return; lastTap = now
        if (web != null) { web?.evaluateJavascript("window.headTap && window.headTap()", null); return }   // mute / unmute
        if (head?.currentState() == State.NEEDS) { openApp(); return }                                       // an approval is waiting
        android.widget.Toast.makeText(this, "Hold for 3 seconds to talk", android.widget.Toast.LENGTH_SHORT).show()
    }

    /** No window of its own: a 1-pixel hidden page runs the same voice code as the PC bar. */
    @android.annotation.SuppressLint("SetJavaScriptEnabled")
    fun startVoice() {
        if (web != null) return
        val view = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            settings.cacheMode = WebSettings.LOAD_NO_CACHE
            addJavascriptInterface(PanelBridge(), "LineBubble")
            webChromeClient = object : WebChromeClient() {
                override fun onPermissionRequest(request: PermissionRequest) {
                    val ok = androidx.core.content.ContextCompat.checkSelfPermission(this@BubbleService, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                    if (ok) request.grant(request.resources) else request.deny()
                }
            }
            settings.mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
            // The microphone (getUserMedia, AudioWorklet) only works on a secure origin, and the server is plain http on the
            // hotspot. So the page is loaded under an https name and talks to the server with absolute urls (CORS is open).
            val token = if (prefs.token.isNotEmpty()) "&token=" + URLEncoder.encode(prefs.token, "UTF-8") else ""
            val server = prefs.server.trimEnd('/')
            val self = this
            scope.launch {
                val html = withContext(Dispatchers.IO) {
                    runCatching {
                        val c = java.net.URL("$server/overlay?device=phone&head=1$token").openConnection() as java.net.HttpURLConnection
                        c.connectTimeout = 6000; c.readTimeout = 8000
                        c.inputStream.bufferedReader().use { it.readText() }
                    }.getOrNull()
                }
                if (html == null || web !== self) { if (html == null) { android.widget.Toast.makeText(this@BubbleService, "Can't reach Jarvis", android.widget.Toast.LENGTH_SHORT).show(); stopVoice() }; return@launch }
                val page = html.replaceFirst("<head>", "<head><script>window.__API=" + org.json.JSONObject.quote(server) + ";</script>")
                self.loadDataWithBaseURL("https://appassets.androidplatform.net/overlay?device=phone&head=1$token", page, "text/html", "utf-8", null)
            }
        }
        val lp = WindowManager.LayoutParams(
            1, 1, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT
        ).apply { gravity = Gravity.TOP or Gravity.START }
        wm.addView(view, lp)
        web = view; panelLp = lp
        head?.set(State.LISTENING)
        goForeground(true)                                   // the microphone type, only while a voice session runs
    }

    fun stopVoice() {
        val w = web ?: return
        runCatching { w.stopLoading(); w.loadUrl("about:blank"); w.destroy() }          // also releases the microphone
        runCatching { wm.removeView(w) }
        web = null; panelLp = null
        head?.set(State.IDLE)
        runCatching { goForeground(false) }
    }

    fun collapse() = stopVoice()

    private fun openApp() {
        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT))
    }

    /** Hidden while the Line app itself is on screen (the head is for the OTHER apps). */
    fun applyVisibility() {
        if (appVisible && web != null) stopVoice()
        head?.visibility = if (appVisible) View.GONE else View.VISIBLE
    }

    // ---- what it shows -------------------------------------------------------------------------------------------
    private fun startPolling() {
        poller = scope.launch {
            while (isActive) {
                val next = runCatching {
                    val pending = (api.get("/api/v1/approvals?status=pending") as? JsonArray)?.size ?: 0
                    val activity = api.get("/api/v1/session/activity") as? JsonObject
                    val working = activity?.get("active")?.jsonPrimitive?.booleanOrNull == true
                    if (pending > 0) State.NEEDS else if (working) State.WORKING else State.IDLE
                }.getOrDefault(State.OFFLINE)
                if (web == null) head?.set(next)
                delay(if (next == State.IDLE || next == State.OFFLINE) 3000 else 1200)
            }
        }
    }

    enum class State { IDLE, WORKING, NEEDS, OFFLINE, LISTENING, MUTED, TALKING }

    /** The round head: a white disc, the Line mark, a ring in the state's colour, and a purple glow while it listens or talks. */
    private class HeadView(context: Context) : View(context) {
        private var state = State.IDLE
        private var pulse = 0f
        private val purple = Color.parseColor("#7464E9")
        private val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE; setShadowLayer(10f, 0f, 4f, Color.argb(70, 0, 0, 0)) }
        private val ring = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
        private val glow = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
        private val logo = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE; strokeWidth = 4.2f; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND
            color = Color.parseColor("#1A1714")
        }
        /** The Line logo (one ink line with a single loop), the same points as res/drawable/ic_fg.xml, in its 108-unit box. */
        private val logoPath = android.graphics.Path().apply {
            val p = floatArrayOf(23.76f, 40.98f, 24.26f, 40.98f, 24.76f, 40.98f, 25.25f, 40.98f, 25.75f, 40.98f, 26.25f, 40.98f, 26.75f, 40.98f, 27.25f, 40.98f, 27.75f, 40.98f, 28.24f, 40.98f, 28.74f, 40.98f, 29.24f, 40.98f, 29.74f, 40.98f, 30.24f, 40.98f, 30.73f, 40.98f, 31.23f, 40.98f, 31.73f, 40.98f, 32.23f, 40.98f, 32.73f, 40.98f, 33.23f, 40.98f, 33.72f, 40.98f, 34.22f, 40.98f, 34.72f, 40.98f, 35.22f, 40.98f, 35.72f, 40.98f, 36.21f, 40.98f, 43.92f, 42.12f, 50.70f, 45.33f, 55.78f, 50.06f, 58.69f, 55.48f, 59.34f, 60.64f, 58.03f, 64.64f, 55.41f, 66.78f, 52.35f, 66.68f, 49.80f, 64.37f, 48.64f, 60.25f, 49.47f, 55.03f, 52.56f, 49.63f, 57.81f, 45.00f, 64.70f, 41.94f, 71.83f, 40.98f, 72.32f, 40.98f, 72.82f, 40.98f, 73.32f, 40.98f, 73.82f, 40.98f, 74.32f, 40.98f, 74.82f, 40.98f, 75.31f, 40.98f, 75.81f, 40.98f, 76.31f, 40.98f, 76.81f, 40.98f, 77.31f, 40.98f, 77.81f, 40.98f, 78.30f, 40.98f, 78.80f, 40.98f, 79.30f, 40.98f, 79.80f, 40.98f, 80.30f, 40.98f, 80.79f, 40.98f, 81.29f, 40.98f, 81.79f, 40.98f, 82.29f, 40.98f, 82.79f, 40.98f, 83.29f, 40.98f, 83.78f, 40.98f, 84.20f, 40.98f)
            moveTo(p[0], p[1]); var i = 2; while (i < p.size) { lineTo(p[i], p[i + 1]); i += 2 }
        }
        private val dot = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#E23744") }
        private val slash = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#0A0A0A"); strokeWidth = 5f; strokeCap = Paint.Cap.ROUND }
        private var animator: ValueAnimator? = null
        // The same glow as the PC orb (desktop/orb.py): a soft ring of colour that slowly turns around the disc,
        // brighter and faster while Line listens, talks or works.
        private val rainbow = intArrayOf(Color.parseColor("#7AA2FF"), Color.parseColor("#9D7CFF"), Color.parseColor("#FF8CC8"),
            Color.parseColor("#FFC482"), Color.parseColor("#78DCCD"), Color.parseColor("#7AA2FF"))
        private val halo = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
        private val haloMatrix = android.graphics.Matrix()
        private var haloFor = -1f
        private var spin = 0f
        private val spinner = ValueAnimator.ofFloat(0f, 360f).apply {
            duration = 6000; repeatCount = ValueAnimator.INFINITE; interpolator = android.view.animation.LinearInterpolator()
            addUpdateListener { spin = it.animatedValue as Float; invalidate() }
        }

        init { setLayerType(LAYER_TYPE_SOFTWARE, null) }

        override fun onAttachedToWindow() { super.onAttachedToWindow(); spinner.start() }

        fun currentState() = state

        private fun glowing(s: State) = s == State.LISTENING || s == State.TALKING || s == State.WORKING || s == State.NEEDS

        fun set(s: State) {
            if (s == state) return
            state = s
            animator?.cancel()
            spinner.cancel(); spinner.duration = if (glowing(s)) 1800L else 6000L; spinner.start()
            fill.setShadowLayer(if (s == State.LISTENING || s == State.TALKING || s == State.WORKING) 26f else 10f, 0f, if (glowing(s)) 0f else 4f,
                if (s == State.NEEDS) Color.argb(160, 226, 55, 68) else if (glowing(s)) Color.argb(230, 116, 100, 233) else Color.argb(70, 0, 0, 0))
            if (glowing(s)) {
                animator = ValueAnimator.ofFloat(0f, 1f).apply {
                    duration = if (s == State.TALKING) 900 else 1500; repeatCount = ValueAnimator.INFINITE; repeatMode = ValueAnimator.RESTART
                    addUpdateListener { pulse = it.animatedValue as Float; invalidate() }
                    start()
                }
            } else { pulse = 0f }
            invalidate()
        }

        override fun onDetachedFromWindow() { animator?.cancel(); spinner.cancel(); super.onDetachedFromWindow() }

        override fun onDraw(c: Canvas) {
            val w = width.toFloat(); val cx = w / 2; val r = w * 0.325f
            val accent = if (state == State.NEEDS) Color.parseColor("#E23744") else purple
            if (state != State.OFFLINE) {
                if (haloFor != w) {
                    haloFor = w
                    halo.shader = android.graphics.SweepGradient(cx, cx, rainbow, null)
                    halo.maskFilter = android.graphics.BlurMaskFilter(r * 0.34f, android.graphics.BlurMaskFilter.Blur.NORMAL)
                }
                haloMatrix.setRotate(spin, cx, cx)
                halo.shader.setLocalMatrix(haloMatrix)
                val breathe = 0.78f + 0.22f * kotlin.math.sin(Math.toRadians(spin * 2.0)).toFloat()
                halo.alpha = ((if (glowing(state)) 255 else 240) * breathe).toInt()
                c.drawCircle(cx, cx, r * 1.24f, halo)
            }
            if (glowing(state)) {                                   // three soft waves moving outward
                for (i in 0..2) {
                    val t = (pulse + i / 3f) % 1f
                    glow.color = Color.argb((150 * (1f - t)).toInt(), Color.red(accent), Color.green(accent), Color.blue(accent))
                    c.drawCircle(cx, cx, r + (w / 2 - r) * t, glow)
                }
            }
            c.drawCircle(cx, cx, r, fill)
            ring.strokeWidth = if (glowing(state)) 7f else 4f
            ring.color = when (state) {
                State.IDLE -> Color.parseColor("#DCD6F5")
                State.OFFLINE -> Color.parseColor("#E9E9EC")
                State.MUTED -> Color.parseColor("#A1A1AA")
                else -> accent
            }
            c.drawCircle(cx, cx, r - 2f, ring)
            logo.alpha = if (state == State.OFFLINE) 90 else 255
            // The app's own logo (ic_fg: one ink line with a loop), drawn on the white disc
            val k = (r * 2f * 0.80f) / 60.5f                        // the line is about 60 units wide in the 108-unit icon
            c.save(); c.translate(cx, cx); c.scale(k, k); c.translate(-54f, -54f)
            c.drawPath(logoPath, logo)
            c.restore()
            if (state == State.MUTED) c.drawLine(cx - r * 0.55f, cx - r * 0.55f, cx + r * 0.55f, cx + r * 0.55f, slash)
            if (state == State.NEEDS) c.drawCircle(cx + r * 0.72f, cx - r * 0.72f, 9f, dot)
        }
    }

    companion object {
        private const val CHANNEL = "bubble"
        private const val NOTIFICATION_ID = 7421
        @Volatile var instance: BubbleService? = null
        /** True while the Line app is in front: the head hides itself then. */
        @Volatile var appVisible = false
            set(v) { field = v; instance?.applyVisibility() }

        val running get() = instance != null

        fun start(context: Context) {
            if (!Settings.canDrawOverlays(context)) return
            androidx.core.content.ContextCompat.startForegroundService(context, Intent(context, BubbleService::class.java))
        }

        fun stop(context: Context) { context.stopService(Intent(context, BubbleService::class.java)) }
    }
}
