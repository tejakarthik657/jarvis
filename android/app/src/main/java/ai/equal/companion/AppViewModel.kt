package ai.equal.companion

import ai.equal.companion.context.ContextSync
import ai.equal.companion.data.arr
import ai.equal.companion.data.jsonOf
import ai.equal.companion.data.num
import ai.equal.companion.data.obj
import ai.equal.companion.data.str
import ai.equal.companion.device.Reminders
import ai.equal.companion.device.PhoneHands
import ai.equal.companion.device.TaskNotifications
import ai.equal.companion.voice.Recorder
import ai.equal.companion.voice.Speaker
import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject

enum class Conn { CONNECTING, ONLINE, OFFLINE }
enum class VoiceState { IDLE, LISTENING, TRANSCRIBING }

data class LiveFrame(val url: String, val pageUrl: String, val title: String, val step: Int)

data class UiState(
    val conn: Conn = Conn.CONNECTING,
    val config: JsonObject? = null,
    val tasks: List<JsonObject> = emptyList(),
    val details: Map<String, JsonObject> = emptyMap(),
    val pending: List<JsonObject> = emptyList(),
    val frames: Map<String, LiveFrame> = emptyMap(),          // agent_id -> latest browser frame
    val liveViews: Map<String, String> = emptyMap(),          // agent_id -> AgentCore live view URL
    val handoffs: Map<String, JsonObject> = emptyMap(),       // task_id -> comms.handoff event data
    val activity: Map<String, List<JsonObject>> = emptyMap(), // task_id -> recent events
    val voice: VoiceState = VoiceState.IDLE,
    val transcript: String = "",
    val transcriptLang: String? = null,
    val heardNames: List<JsonObject> = emptyList(),           // name harness output for the current transcript
    val rawTranscript: String = "",
    val memory: JsonObject? = null,
    val toast: String? = null,
    val syncing: Boolean = false,
)

class AppViewModel(app: Application) : AndroidViewModel(app) {
    private val equal = app as EqualApp
    val api = equal.api
    val prefs = equal.prefs
    private val recorder = Recorder(viewModelScope)
    private val speaker = Speaker(app, api)
    private val sync = ContextSync(app, api, prefs)
    private val mine = mutableSetOf<String>()      // tasks started on this device (spoken back)
    private val refreshJobs = mutableMapOf<String, Job>()

    private val _ui = MutableStateFlow(UiState())
    val ui: StateFlow<UiState> = _ui.asStateFlow()
    val level = recorder.level
    val mouth = speaker.mouth
    val speaking = speaker.speaking
    private val _celebrate = MutableStateFlow(false)
    val celebrate: StateFlow<Boolean> = _celebrate

    /** What the mascot should feel right now, derived from real state (never decorative). */
    fun mood(s: UiState, speakingNow: Boolean, celebrating: Boolean): ai.equal.companion.ui.Mood = when {
        s.pending.isNotEmpty() -> ai.equal.companion.ui.Mood.NEEDS_YOU
        s.voice == VoiceState.LISTENING -> ai.equal.companion.ui.Mood.LISTENING
        speakingNow -> ai.equal.companion.ui.Mood.SPEAKING
        s.voice == VoiceState.TRANSCRIBING ||
            s.tasks.any { it.str("status") in setOf("CREATED", "PLANNING", "RUNNING", "SYNTHESIZING") } ->
            ai.equal.companion.ui.Mood.THINKING
        celebrating -> ai.equal.companion.ui.Mood.HAPPY
        s.conn == Conn.OFFLINE -> ai.equal.companion.ui.Mood.SAD
        else -> ai.equal.companion.ui.Mood.IDLE
    }

    private var streamJob: Job? = null

    init {
        connect()
        viewModelScope.launch {   // presence: the phone is online and the user is on it while the app is open
            while (true) {
                runCatching { api.post("/api/v1/devices/hello", jsonOf("device" to "phone", "name" to android.os.Build.MODEL, "active" to true)) }
                delay(30_000)
            }
        }
    }

    fun connect() {
        streamJob?.cancel()
        streamJob = viewModelScope.launch {
            while (true) {
                _ui.update { it.copy(conn = Conn.CONNECTING) }
                try {
                    val cfg = api.get("/api/v1/config") as JsonObject
                    _ui.update { it.copy(config = cfg) }
                    refreshTasks(); refreshPending()
                    if (!PhoneHands.isOn) TaskNotifications.reconcile(equal, _ui.value.tasks)
                    _ui.update { it.copy(conn = Conn.ONLINE) }
                    api.events().collect { onEvent(it) }
                } catch (e: Exception) {
                    _ui.update { it.copy(conn = Conn.OFFLINE) }
                }
                delay(3000)
            }
        }
    }

    fun toast(msg: String?) = _ui.update { it.copy(toast = msg) }

    // ---- events ----------------------------------------------------------------------------
    private fun onEvent(e: JsonObject) {
        val type = e.str("type") ?: return
        if (type == "ping") return
        if (!PhoneHands.isOn) TaskNotifications.onEvent(equal, e)
        val taskId = e.str("task_id")
        val data = e.obj("data")
        val agentId = e.str("agent_id")
        if (taskId != null) {
            _ui.update { s ->
                val list = (s.activity[taskId].orEmpty() + e).takeLast(120)
                s.copy(activity = s.activity + (taskId to list))
            }
            scheduleRefresh(taskId)
        }
        when (type) {
            "approval.requested", "approval.decided", "approval.expired" -> viewModelScope.launch { refreshPending() }
            "browser.screenshot" -> if (agentId != null) _ui.update {
                it.copy(frames = it.frames + (agentId to LiveFrame(data.str("url") ?: "", data.str("page_url") ?: "",
                    data.str("title") ?: "", data.num("step")?.toInt() ?: 0)))
            }
            "browser.session" -> data.str("live_view_url")?.let { u ->
                if (agentId != null) _ui.update { it.copy(liveViews = it.liveViews + (agentId to u)) }
            }
            "comms.handoff" -> if (taskId != null && data != null) _ui.update { it.copy(handoffs = it.handoffs + (taskId to data)) }
            "device.reminder" -> {
                val at = data.num("epoch_ms")?.toLong() ?: return
                Reminders.schedule(getApplication(), data.str("title") ?: "Reminder", data.str("note") ?: "", at)
                toast("Reminder set: ${data.str("title")}")
            }
            "task.created", "task.status" -> viewModelScope.launch { refreshTasks() }
            "task.completed" -> viewModelScope.launch {
                refreshTasks()
                launch { _celebrate.value = true; delay(2200); _celebrate.value = false }
                if (taskId != null && taskId in mine && prefs.speakReplies) {
                    val spoken = data.str("spoken")
                    val lang = (api.get("/api/v1/tasks/$taskId") as JsonObject).str("language") ?: "en-IN"
                    if (!spoken.isNullOrBlank()) speaker.speak(spoken, lang)
                }
            }
            "memory.proposed", "memory.confirmed", "context.ingested" -> viewModelScope.launch { refreshMemory() }
        }
    }

    private fun scheduleRefresh(taskId: String) {
        if (refreshJobs[taskId]?.isActive == true) return
        refreshJobs[taskId] = viewModelScope.launch { delay(250); refreshTask(taskId) }
    }

    // ---- data ------------------------------------------------------------------------------
    suspend fun refreshTasks() = runCatching {
        val arr = api.get("/api/v1/tasks?limit=30") as JsonArray
        _ui.update { s -> s.copy(tasks = arr.filterIsInstance<JsonObject>()) }
    }

    suspend fun refreshTask(id: String) = runCatching {
        val t = api.get("/api/v1/tasks/$id") as JsonObject
        _ui.update { it.copy(details = it.details + (id to t)) }
    }

    suspend fun refreshPending() = runCatching {
        val arr = api.get("/api/v1/approvals?status=pending") as JsonArray
        _ui.update { it.copy(pending = arr.filterIsInstance<JsonObject>()) }
    }

    fun refreshMemory() = viewModelScope.launch {
        runCatching { api.get("/api/v1/memory") as JsonObject }.onSuccess { m -> _ui.update { it.copy(memory = m) } }
    }

    fun loadTask(id: String) = viewModelScope.launch { refreshTask(id) }

    // ---- voice -------------------------------------------------------------------------------
    fun startListening() {
        speaker.stop()
        recorder.start()
        _ui.update { it.copy(voice = VoiceState.LISTENING) }
    }

    fun stopListening() {
        val wav = recorder.stop()
        if (wav == null) {
            _ui.update { it.copy(voice = VoiceState.IDLE) }
            return
        }
        _ui.update { it.copy(voice = VoiceState.TRANSCRIBING) }
        viewModelScope.launch {
            try {
                val r = api.transcribe(wav)
                _ui.update {
                    it.copy(voice = VoiceState.IDLE, transcript = r.str("text").orEmpty(), transcriptLang = r.str("language_code"),
                        rawTranscript = r.str("raw_text").orEmpty(),
                        heardNames = r.arr("names").filterIsInstance<JsonObject>())
                }
            } catch (e: Exception) {
                _ui.update { it.copy(voice = VoiceState.IDLE) }
                toast("Couldn't transcribe: ${e.message}")
            }
        }
    }

    fun setTranscript(text: String) = _ui.update { it.copy(transcript = text) }

    fun submit(text: String, source: String = "text", onCreated: (String) -> Unit = {}) {
        if (text.isBlank()) return
        val lang = if (source == "voice") _ui.value.transcriptLang else null
        viewModelScope.launch {
            try {
                val t = api.post("/api/v1/tasks", jsonOf("instruction" to text.trim(), "source" to source, "language" to lang)) as JsonObject
                val id = t.str("id")!!
                mine += id
                _ui.update { it.copy(transcript = "", transcriptLang = null, heardNames = emptyList(), rawTranscript = "") }
                refreshTasks()
                onCreated(id)
            } catch (e: Exception) {
                toast("Couldn't reach Jarvis: ${e.message}")
            }
        }
    }

    fun cancel(taskId: String) = viewModelScope.launch {
        runCatching { api.post("/api/v1/tasks/$taskId/cancel") }
    }

    fun speakAgain(taskId: String) = viewModelScope.launch {
        val t = _ui.value.details[taskId] ?: return@launch
        val spoken = t.obj("result").str("spoken") ?: return@launch
        speaker.speak(spoken, t.str("language") ?: "en-IN")
    }

    // ---- approvals & placeholders ---------------------------------------------------------
    fun decide(approvalId: String, approved: Boolean, choice: String? = null, payload: Map<String, Any?>? = null) =
        viewModelScope.launch {
            try {
                api.post("/api/v1/approvals/$approvalId/decision",
                    jsonOf("approved" to approved, "choice" to choice, "payload" to payload))
            } catch (e: Exception) {
                toast(e.message)
            }
            refreshPending()
        }

    // ---- memory ----------------------------------------------------------------------------
    fun confirmMemory(id: String) = viewModelScope.launch { runCatching { api.post("/api/v1/memory/$id/confirm") }; refreshMemory() }
    fun rejectMemory(id: String) = viewModelScope.launch { runCatching { api.post("/api/v1/memory/$id/reject") }; refreshMemory() }
    fun deleteMemory(id: String) = viewModelScope.launch { runCatching { api.delete("/api/v1/memory/$id") }; refreshMemory() }
    fun editMemory(id: String, text: String) = viewModelScope.launch {
        runCatching { api.put("/api/v1/memory/$id", jsonOf("content" to text)) }; refreshMemory()
    }
    fun addMemory(text: String) = viewModelScope.launch {
        runCatching { api.post("/api/v1/memory", jsonOf("content" to text, "category" to "semantic")) }; refreshMemory()
    }

    fun syncContext() = viewModelScope.launch {
        _ui.update { it.copy(syncing = true) }
        val msg = runCatching { sync.syncAll().message }.getOrElse { "Sync failed: ${it.message}" }
        _ui.update { it.copy(syncing = false, toast = msg) }
        refreshMemory()
    }

    fun share(text: String, imageB64: String?, mime: String?, runTask: Boolean, instruction: String?, onTask: (String) -> Unit) =
        viewModelScope.launch {
            try {
                val r = api.post("/api/v1/context/share", jsonOf("text" to text, "image_b64" to imageB64, "mime" to mime,
                    "run_task" to runTask, "instruction" to instruction)) as JsonObject
                val facts = r.arr("facts").size
                toast(if (runTask) "Shared — agents are on it" else "Remembered $facts thing(s)")
                r.str("task_id")?.let { mine += it; refreshTasks(); onTask(it) }
            } catch (e: Exception) {
                toast("Share failed: ${e.message}")
            }
        }

    fun saveSettings(server: String, token: String, speak: Boolean) {
        prefs.server = server; prefs.token = token; prefs.speakReplies = speak
        connect()
    }

    fun fileUrl(path: String) = api.fileUrl(path)

    override fun onCleared() {
        speaker.shutdown()
        super.onCleared()
    }
}
