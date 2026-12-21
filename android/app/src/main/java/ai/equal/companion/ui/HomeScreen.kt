package ai.equal.companion.ui

import ai.equal.companion.AppViewModel
import ai.equal.companion.Conn
import ai.equal.companion.VoiceState
import ai.equal.companion.data.arr
import ai.equal.companion.data.asStr
import ai.equal.companion.data.bool
import ai.equal.companion.data.obj
import ai.equal.companion.data.str
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material.icons.outlined.Psychology
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp

private val QUICK = listOf(
    "ఈరోజు నా కోసం ఏముంది? Brief me",
    "What bills are due this week?",
    "Check the Atlas tracker and email Priya a status deck",
    "Raj ki blockers gurinchi mail pampu",
)

@Composable
fun HomeScreen(vm: AppViewModel, onOpenTask: (String) -> Unit, onMemory: () -> Unit, onSettings: () -> Unit,
               onMic: () -> Unit) {
    val s by vm.ui.collectAsState()
    val level by vm.level.collectAsState()
    val mouth by vm.mouth.collectAsState()
    val speaking by vm.speaking.collectAsState()
    val celebrate by vm.celebrate.collectAsState()
    val mood = vm.mood(s, speaking, celebrate)
    var typed by remember { mutableStateOf("") }
    val name = s.config.obj("profile").str("name") ?: "there"

    Column(Modifier.fillMaxSize().background(C.Bg).padding(horizontal = 16.dp)) {
        Row(Modifier.fillMaxWidth().padding(top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Jarvis", style = MaterialTheme.typography.titleMedium)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    val (c, t) = when (s.conn) {
                        Conn.ONLINE -> C.Green to "Agents online"
                        Conn.CONNECTING -> C.Amber to "Connecting…"
                        Conn.OFFLINE -> C.Red to "Offline — check Settings"
                    }
                    Box(Modifier.size(7.dp).clip(CircleShape).background(c))
                    Spacer(Modifier.width(6.dp))
                    Text(t, style = MaterialTheme.typography.bodySmall, color = C.Muted)
                }
            }
            IconButton(onClick = onMemory) { Icon(Icons.Outlined.Psychology, "Memory", tint = C.Ink) }
            IconButton(onClick = onSettings) { Icon(Icons.Outlined.Settings, "Settings", tint = C.Ink) }
        }

        LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item {
                Spacer(Modifier.height(18.dp))
                Text("Namaste, $name", style = MaterialTheme.typography.headlineSmall)
                Text("Say it in Telugu, Hindi or English. Your agents do the rest.", color = C.Muted,
                    style = MaterialTheme.typography.bodyMedium)
                Spacer(Modifier.height(22.dp))
                Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                    Mascot(mood = mood, micLevel = level, mouth = mouth, size = 190.dp,
                        onTap = { if (s.voice != VoiceState.TRANSCRIBING) onMic() })
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    when (mood) {
                        Mood.LISTENING -> "Listening… tap me to stop"
                        Mood.THINKING -> if (s.voice == VoiceState.TRANSCRIBING) "Understanding…" else "Working on it…"
                        Mood.SPEAKING -> "Speaking…"
                        Mood.NEEDS_YOU -> "I need you for a second"
                        Mood.HAPPY -> "Done!"
                        Mood.SAD -> "I can't reach my brain — check Settings"
                        Mood.IDLE -> "Tap me and speak"
                    },
                    color = C.Muted, style = MaterialTheme.typography.bodySmall,
                    modifier = Modifier.fillMaxWidth(), textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                )
            }
            if (s.transcript.isNotBlank()) item {
                Card {
                    Column {
                        Text("I heard" + (s.transcriptLang?.let { " ($it)" } ?: "") + " — edit if needed",
                            color = C.Muted, style = MaterialTheme.typography.bodySmall)
                        OutlinedTextField(
                            value = s.transcript, onValueChange = vm::setTranscript, modifier = Modifier.fillMaxWidth(),
                            colors = fieldColors(),
                        )
                        // The Indian-name harness, visible: what was misheard and who it maps to.
                        s.heardNames.forEach { n ->
                            val cands = n.arr("candidates").map { it.asStr() }
                            val fixed = n.str("corrected_to")
                            val line = when {
                                n.bool("ambiguous") == true -> "“${n.str("span")}” → ${cands.size} contacts (${cands.joinToString()}), I'll ask"
                                fixed != null -> "Heard “${n.str("span")}” → $fixed (${cands.firstOrNull().orEmpty()})"
                                else -> "“${n.str("span")}” → ${cands.firstOrNull().orEmpty()}"
                            }
                            Text("👤 $line", style = MaterialTheme.typography.bodySmall,
                                color = if (n.bool("ambiguous") == true) C.Amber else C.Green,
                                modifier = Modifier.padding(top = 4.dp))
                        }
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                            androidx.compose.material3.TextButton(onClick = { vm.setTranscript("") }) { Text("Discard") }
                            androidx.compose.material3.Button(onClick = { vm.submit(s.transcript, "voice", onOpenTask) }) {
                                Text("Go")
                            }
                        }
                    }
                }
            }
            item {
                LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(QUICK) { q ->
                        Text(q, style = MaterialTheme.typography.bodySmall, maxLines = 1,
                            modifier = Modifier.clip(RoundedCornerShape(50)).border(1.dp, C.Line, RoundedCornerShape(50))
                                .clickable { vm.submit(q, "text", onOpenTask) }.padding(horizontal = 12.dp, vertical = 8.dp))
                    }
                }
            }
            if (s.tasks.isNotEmpty()) item {
                Text("Recent", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 8.dp))
            }
            items(s.tasks, key = { it.str("id")!! }) { t ->
                Card(Modifier.fillMaxWidth().clickable { onOpenTask(t.str("id")!!) }) {
                    Column {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(t.str("instruction").orEmpty(), style = MaterialTheme.typography.bodyMedium,
                                maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                            Spacer(Modifier.width(8.dp))
                            StatusChip(t.str("status"))
                        }
                        t.str("spoken")?.let {
                            Spacer(Modifier.height(4.dp))
                            Text(it, color = C.Muted, style = MaterialTheme.typography.bodySmall, maxLines = 2,
                                overflow = TextOverflow.Ellipsis)
                        }
                    }
                }
            }
            item { Spacer(Modifier.height(8.dp)) }
        }

        Row(Modifier.fillMaxWidth().padding(vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                value = typed, onValueChange = { typed = it }, placeholder = { Text("Or type a task…") },
                modifier = Modifier.weight(1f), maxLines = 3, colors = fieldColors(), shape = RoundedCornerShape(24.dp),
            )
            IconButton(onClick = { vm.submit(typed, "text", onOpenTask); typed = "" }, enabled = typed.isNotBlank()) {
                Icon(Icons.AutoMirrored.Filled.Send, "Send", tint = if (typed.isNotBlank()) C.Blue else C.Muted)
            }
        }
    }
}

@Composable
fun VoiceOrb(state: VoiceState, level: Float, onClick: () -> Unit) {
    val pulse by animateFloatAsState(if (state == VoiceState.LISTENING) 1f + level * 0.35f else 1f, label = "pulse")
    Box(contentAlignment = Alignment.Center, modifier = Modifier.size(150.dp)) {
        Box(Modifier.size(150.dp).scale(pulse).clip(CircleShape)
            .background(Brush.radialGradient(listOf(C.Blue.copy(alpha = 0.35f), C.Bg))))
        Box(
            Modifier.size(96.dp).clip(CircleShape)
                .background(Brush.linearGradient(listOf(C.Blue, C.Violet)))
                .clickable(enabled = state != VoiceState.TRANSCRIBING, onClick = onClick),
            contentAlignment = Alignment.Center,
        ) {
            when (state) {
                VoiceState.TRANSCRIBING -> CircularProgressIndicator(color = androidx.compose.ui.graphics.Color.White,
                    modifier = Modifier.size(34.dp), strokeWidth = 3.dp)
                VoiceState.LISTENING -> Icon(Icons.Filled.Stop, "Stop", tint = androidx.compose.ui.graphics.Color.White,
                    modifier = Modifier.size(38.dp))
                VoiceState.IDLE -> Icon(Icons.Filled.Mic, "Speak", tint = androidx.compose.ui.graphics.Color.White,
                    modifier = Modifier.size(40.dp))
            }
        }
    }
}

@Composable
fun fieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = C.Blue, unfocusedBorderColor = C.Line, focusedContainerColor = C.Surface,
    unfocusedContainerColor = C.Surface, cursorColor = C.Blue,
)
