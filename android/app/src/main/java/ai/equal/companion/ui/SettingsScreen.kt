package ai.equal.companion.ui

import ai.equal.companion.AppViewModel
import ai.equal.companion.data.arr
import ai.equal.companion.data.asStr
import ai.equal.companion.data.bool
import ai.equal.companion.data.str
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.SwitchDefaults
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ButtonDefaults
import androidx.compose.ui.graphics.Color
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

@Composable
private fun Section(title: String, content: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(bottom = 12.dp).border(1.dp, C.Line, RoundedCornerShape(16.dp)).padding(16.dp)) {
        Text(title, style = MaterialTheme.typography.titleMedium)
        Spacer(Modifier.height(8.dp))
        content()
    }
}

@Composable
fun SettingsScreen(vm: AppViewModel, onBack: () -> Unit) {
    val s by vm.ui.collectAsState()
    var server by remember { mutableStateOf(vm.prefs.server) }
    var token by remember { mutableStateOf(vm.prefs.token) }
    var speak by remember { mutableStateOf(vm.prefs.speakReplies) }
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val handsOn = ai.equal.companion.device.PhoneHands.isOn
    val field = RoundedCornerShape(12.dp)
    Column(Modifier.fillMaxSize().background(C.Bg).verticalScroll(rememberScrollState()).padding(16.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back", tint = C.Ink) }
            Text("Server", style = MaterialTheme.typography.headlineSmall)
        }
        Spacer(Modifier.height(12.dp))
        Section("Where Jarvis runs") {
            val online = s.conn.toString().uppercase() == "ONLINE"
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(bottom = 10.dp)) {
                Box(Modifier.size(8.dp).background(if (online) C.Green else C.Red, CircleShape))
                Text(if (online) "  Connected" else "  Not connected (${s.conn})", style = MaterialTheme.typography.bodyMedium)
            }
            OutlinedTextField(server, { server = it }, label = { Text("Server address") }, singleLine = true,
                modifier = Modifier.fillMaxWidth(), shape = field, colors = fieldColors(),
                supportingText = { Text("Your PC: http://<pc-ip>:8080 · or the cloud address") })
            OutlinedTextField(token, { token = it }, label = { Text("Access token") }, singleLine = true,
                modifier = Modifier.fillMaxWidth().padding(top = 6.dp), shape = field, colors = fieldColors(),
                visualTransformation = PasswordVisualTransformation())
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 8.dp)) {
                Text("Speak replies aloud", modifier = Modifier.weight(1f))
                Switch(speak, { speak = it }, colors = SwitchDefaults.colors(checkedTrackColor = C.Ink, checkedThumbColor = Color.White))
            }
            Button(onClick = { vm.saveSettings(server, token, speak); onBack() }, modifier = Modifier.fillMaxWidth().height(48.dp),
                shape = field, colors = ButtonDefaults.buttonColors(containerColor = C.Ink, contentColor = Color.White)) { Text("Save and reconnect") }
            val c = s.config
            if (c != null) {
                Text("Models: " + c.arr("llm_providers").joinToString { it.asStr() }.ifBlank { "none configured" } +
                    " · Voice: ${if (c.bool("voice_stt") == true) "Sarvam" else "device only"} · Computer: ${c.str("browser_mode")}",
                    color = C.Muted, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 10.dp))
            }
        }
        Section("Phone hands") {
            Text(if (handsOn) "On. Jarvis can open apps and read the screen when you ask. Sends, payments and deletes always ask you first."
                 else "Off. Turn on Jarvis phone hands in Accessibility so Jarvis can use your apps for you.",
                color = C.Muted, style = MaterialTheme.typography.bodySmall)
            androidx.compose.material3.OutlinedButton(onClick = {
                ctx.startActivity(android.content.Intent(android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS))
            }, shape = field, modifier = Modifier.padding(top = 8.dp)) { Text(if (handsOn) "Manage in Accessibility" else "Turn on phone hands") }
        }
        Section("Background knowledge") {
            Text("Every 15 minutes, even with the app closed: calendar and contacts, and notifications once allowed. OTPs are never stored.",
                color = C.Muted, style = MaterialTheme.typography.bodySmall)
            androidx.compose.material3.OutlinedButton(onClick = {
                ctx.startActivity(android.content.Intent(android.provider.Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
            }, shape = field, modifier = Modifier.padding(top = 8.dp)) { Text("Allow notification access") }
        }
    }
}
