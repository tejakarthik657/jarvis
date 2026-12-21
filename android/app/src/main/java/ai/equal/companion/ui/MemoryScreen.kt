package ai.equal.companion.ui

import ai.equal.companion.AppViewModel
import ai.equal.companion.data.obj
import ai.equal.companion.data.objs
import ai.equal.companion.data.str
import ai.equal.companion.data.num
import android.content.Intent
import android.provider.Settings
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** "What Line knows about you" — inspect, confirm, edit and delete memory (PRD 7.4). */
@Composable
fun MemoryScreen(vm: AppViewModel, onBack: () -> Unit, requestContextPermissions: () -> Unit) {
    val s by vm.ui.collectAsState()
    LaunchedEffect(Unit) { vm.refreshMemory() }
    val m = s.memory
    val ctx = LocalContext.current
    var adding by remember { mutableStateOf("") }
    var editing by remember { mutableStateOf<String?>(null) }
    var editText by remember { mutableStateOf("") }
    val fmt = remember { SimpleDateFormat("d MMM, HH:mm", Locale.getDefault()) }

    Column(Modifier.fillMaxSize().background(C.Bg)) {
        Row(Modifier.fillMaxWidth().padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back", tint = C.Ink) }
            Text("What Jarvis knows", style = MaterialTheme.typography.titleMedium)
        }
        LazyColumn(Modifier.padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            item {
                Card(Modifier.fillMaxWidth()) {
                    Column {
                        Text("Personal context", style = MaterialTheme.typography.titleMedium)
                        Text("Contacts, bill & delivery SMS, call history and notifications stay useful only to you. " +
                            "OTPs are never stored.", color = C.Muted, style = MaterialTheme.typography.bodySmall)
                        Spacer(Modifier.height(8.dp))
                        Row {
                            Button(onClick = { requestContextPermissions(); vm.syncContext() }, enabled = !s.syncing) {
                                Text(if (s.syncing) "Syncing…" else "Sync phone context")
                            }
                            Spacer(Modifier.width(8.dp))
                            OutlinedButton(onClick = {
                                ctx.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
                            }) { Text("Notifications") }
                        }
                    }
                }
            }
            val proposals = m.objs("proposals")
            if (proposals.isNotEmpty()) {
                item { Text("Should I remember these?", style = MaterialTheme.typography.titleMedium) }
                items(proposals, key = { "p" + it.str("id") }) { p ->
                    Card(Modifier.fillMaxWidth()) {
                        Column {
                            Text(p.str("content").orEmpty(), style = MaterialTheme.typography.bodyMedium)
                            if ((p.obj("meta")?.get("conflicts_with")?.toString()?.length ?: 2) > 2) {
                                Text("⚠ Conflicts with something I already know — confirming replaces it.",
                                    color = C.Amber, style = MaterialTheme.typography.bodySmall)
                            }
                            Row {
                                TextButton(onClick = { vm.confirmMemory(p.str("id")!!) }) { Text("Remember") }
                                TextButton(onClick = { vm.rejectMemory(p.str("id")!!) }) { Text("No", color = C.Muted) }
                            }
                        }
                    }
                }
            }
            item {
                Text("Profile", style = MaterialTheme.typography.titleMedium)
                m.obj("profile")?.forEach { (k, v) ->
                    Text("$k: ${v.toString().trim('"')}", color = C.Muted, style = MaterialTheme.typography.bodySmall)
                }
            }
            val people = m.objs("entities").filter { it.str("type") == "person" }
            if (people.isNotEmpty()) item {
                Text("People (${people.size})", style = MaterialTheme.typography.titleMedium)
                people.take(30).forEach { e ->
                    val ids = e.obj("identifiers")
                    Text("${e.str("canonical_name")} — ${e.str("relationship").orEmpty()} ${ids.str("email") ?: ""}",
                        style = MaterialTheme.typography.bodySmall, color = C.Muted)
                }
            }
            item {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    OutlinedTextField(adding, { adding = it }, placeholder = { Text("Tell me something to remember") },
                        modifier = Modifier.weight(1f), colors = fieldColors())
                    TextButton(onClick = { vm.addMemory(adding); adding = "" }, enabled = adding.isNotBlank()) { Text("Add") }
                }
            }
            items(m.objs("memories"), key = { it.str("id")!! }) { mem ->
                val id = mem.str("id")!!
                Card(Modifier.fillMaxWidth()) {
                    Column {
                        if (editing == id) {
                            OutlinedTextField(editText, { editText = it }, modifier = Modifier.fillMaxWidth(), colors = fieldColors())
                            Row {
                                TextButton(onClick = { vm.editMemory(id, editText); editing = null }) { Text("Save") }
                                TextButton(onClick = { editing = null }) { Text("Cancel", color = C.Muted) }
                            }
                        } else {
                            Text(mem.str("content").orEmpty(), style = MaterialTheme.typography.bodyMedium)
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                val ts = mem.num("occurred_at")?.let { fmt.format(Date((it * 1000).toLong())) } ?: ""
                                Text("${mem.str("source")} · ${mem.str("category")} · $ts", color = C.Muted,
                                    style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                                IconButton(onClick = { editing = id; editText = mem.str("content").orEmpty() }) {
                                    Icon(Icons.Outlined.Edit, "Edit", tint = C.Muted)
                                }
                                IconButton(onClick = { vm.deleteMemory(id) }) { Icon(Icons.Outlined.Delete, "Delete", tint = C.Muted) }
                            }
                        }
                    }
                }
            }
            item { Spacer(Modifier.height(24.dp)) }
        }
    }
}
