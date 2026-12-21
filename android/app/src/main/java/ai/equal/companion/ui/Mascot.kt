package ai.equal.companion.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.Spring
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin
import kotlin.random.Random

enum class Mood { IDLE, LISTENING, THINKING, SPEAKING, NEEDS_YOU, HAPPY, SAD }

/**
 * "Uni" — the Line mascot. A soft living blob, drawn entirely in code:
 * breathes and floats when idle, blinks and glances around, leans in and pulses with your voice while listening,
 * swirls while agents work, lip-syncs to the real reply audio, frowns when it needs you, hops when a task is done.
 */
@Composable
fun Mascot(
    mood: Mood,
    micLevel: Float,
    mouth: Float,
    modifier: Modifier = Modifier,
    size: Dp = 168.dp,
    reduceMotion: Boolean = false,
    onTap: () -> Unit = {},
) {
    // ---- clock -------------------------------------------------------------------------------------
    var time by remember { mutableFloatStateOf(0f) }
    LaunchedEffect(reduceMotion) {
        if (reduceMotion) return@LaunchedEffect
        val start = withFrameNanos { it }
        while (true) withFrameNanos { time = (it - start) / 1_000_000_000f }
    }

    // ---- blink: every 2.5-5.5 s, ~140 ms, sometimes a double blink ------------------------------
    val blink = remember { Animatable(0f) }
    LaunchedEffect(Unit) {
        while (true) {
            delay(Random.nextLong(2500, 5500))
            repeat(if (Random.nextFloat() < 0.2f) 2 else 1) {
                blink.animateTo(1f, tween(70)); blink.animateTo(0f, tween(90)); delay(90)
            }
        }
    }

    // ---- gaze: idle saccades; thinking looks up-right; listening looks at you ----------------------
    val gazeX = remember { Animatable(0f) }
    val gazeY = remember { Animatable(0f) }
    LaunchedEffect(mood) {
        while (true) {
            val (tx, ty) = when (mood) {
                Mood.THINKING -> 0.55f to -0.6f
                Mood.LISTENING, Mood.SPEAKING, Mood.NEEDS_YOU -> 0f to 0.05f
                Mood.HAPPY -> 0f to 0f
                Mood.SAD -> 0f to 0.5f
                Mood.IDLE -> (Random.nextFloat() - 0.5f) * 1.2f to (Random.nextFloat() - 0.5f) * 0.6f
            }
            launch { gazeX.animateTo(tx, spring(dampingRatio = 0.7f, stiffness = 260f)) }
            gazeY.animateTo(ty, spring(dampingRatio = 0.7f, stiffness = 260f))
            delay(if (mood == Mood.IDLE) Random.nextLong(1400, 3200) else 600)
        }
    }

    // ---- tap squish + happy hop ------------------------------------------------------------------
    val squash = remember { Animatable(0f) }
    val hop = remember { Animatable(0f) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(mood) {
        if (mood == Mood.HAPPY) {
            hop.animateTo(1f, tween(180)); hop.animateTo(0f, spring(dampingRatio = 0.35f, stiffness = Spring.StiffnessLow))
        }
    }

    // ---- smoothed inputs ---------------------------------------------------------------------------
    val lip by animateFloatAsState(if (mood == Mood.SPEAKING) mouth else 0f, tween(60), label = "lip")
    val mic by animateFloatAsState(if (mood == Mood.LISTENING) micLevel else 0f, tween(90), label = "mic")
    val top by animateColorAsState(
        when (mood) { Mood.NEEDS_YOU -> Color(0xFFFFC163); Mood.SAD -> Color(0xFF8A93A6); else -> Color(0xFF6E8BFF) },
        tween(500), label = "top")
    val bottom by animateColorAsState(
        when (mood) { Mood.NEEDS_YOU -> Color(0xFFFF8A3D); Mood.SAD -> Color(0xFF4E5566); Mood.HAPPY -> Color(0xFF8F6BFF)
            else -> Color(0xFF7B5CFF) }, tween(500), label = "bottom")
    val wobble by animateFloatAsState(
        when (mood) { Mood.THINKING -> 0.065f; Mood.LISTENING -> 0.04f; Mood.SPEAKING -> 0.03f; else -> 0.018f },
        tween(600), label = "wobble")
    var pressed by remember { mutableStateOf(false) }

    Canvas(
        modifier
            .size(size)
            .semantics { contentDescription = "Jarvis assistant, ${mood.name.lowercase()}" }
            .pointerInput(Unit) {
                detectTapGestures(onPress = {
                    pressed = true
                    scope.launch { squash.animateTo(1f, tween(90)) }
                    tryAwaitRelease()
                    pressed = false
                    scope.launch { squash.animateTo(0f, spring(dampingRatio = 0.3f, stiffness = 500f)) }
                }, onTap = { onTap() })
            }
    ) {
        val s = this.size.minDimension
        val cx = this.size.width / 2
        val breathe = 1f + 0.022f * sin(time * 1.7f)
        val floatY = s * 0.025f * sin(time * 1.15f) - s * 0.12f * hop.value
        val pulse = 1f + 0.14f * mic + 0.05f * lip
        val sq = squash.value
        val r = s * 0.31f * breathe * pulse
        val cy = this.size.height / 2 + floatY

        // glow
        drawCircle(Brush.radialGradient(listOf(bottom.copy(alpha = 0.35f + 0.25f * mic), Color.Transparent),
            center = Offset(cx, cy), radius = r * 1.75f), radius = r * 1.75f, center = Offset(cx, cy))

        withTransform({
            scale(1f + 0.12f * sq, 1f - 0.14f * sq, pivot = Offset(cx, cy + r))
            rotate(if (mood == Mood.THINKING) 4f * sin(time * 0.9f) else 2f * sin(time * 0.6f), pivot = Offset(cx, cy))
        }) {
            // body: superellipse-ish blob with travelling harmonics
            val path = Path()
            val n = 72
            for (i in 0..n) {
                val th = (i.toFloat() / n) * 2f * PI.toFloat()
                val k = 1f + wobble * sin(3 * th + time * 1.6f) + wobble * 0.7f * sin(5 * th - time * 1.1f) +
                    (if (mood == Mood.THINKING) wobble * 0.6f * sin(2 * th + time * 2.4f) else 0f)
                val rx = r * k * 1.02f
                val ry = r * k * 0.96f
                val x = cx + rx * cos(th)
                val y = cy + ry * sin(th)
                if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
            }
            path.close()
            drawPath(path, Brush.linearGradient(listOf(top, bottom), Offset(cx - r, cy - r), Offset(cx + r, cy + r)))
            // sheen
            drawOval(Color.White.copy(alpha = 0.18f), topLeft = Offset(cx - r * 0.55f, cy - r * 0.78f),
                size = Size(r * 0.7f, r * 0.32f))

            drawFace(mood, cx, cy, r, gazeX.value, gazeY.value, blink.value, lip, time)
        }
    }
}

private fun DrawScope.drawFace(mood: Mood, cx: Float, cy: Float, r: Float, gx: Float, gy: Float, blink: Float,
                               lip: Float, time: Float) {
    val eyeDx = r * 0.34f
    val eyeY = cy - r * 0.12f + gy * r * 0.05f
    val eyeW = r * 0.22f
    val eyeH = r * (if (mood == Mood.LISTENING) 0.33f else 0.29f) * (1f - 0.92f * blink)
    val ink = Color(0xFF151827)
    for (side in listOf(-1f, 1f)) {
        val ex = cx + side * eyeDx + gx * r * 0.06f
        if (mood == Mood.HAPPY) {
            // ^ ^ closed happy eyes
            val p = Path().apply {
                moveTo(ex - eyeW * 0.55f, eyeY + eyeH * 0.15f)
                quadraticTo(ex, eyeY - eyeH * 0.55f, ex + eyeW * 0.55f, eyeY + eyeH * 0.15f)
            }
            drawPath(p, Color.White, style = Stroke(width = r * 0.075f, cap = StrokeCap.Round))
            continue
        }
        drawRoundRect(Color.White, topLeft = Offset(ex - eyeW / 2, eyeY - eyeH / 2), size = Size(eyeW, eyeH.coerceAtLeast(1f)),
            cornerRadius = CornerRadius(eyeW / 2, eyeW / 2))
        if (blink < 0.6f) {
            val pr = eyeW * 0.3f
            drawCircle(ink, radius = pr, center = Offset(ex + gx * eyeW * 0.22f, eyeY + gy * eyeH * 0.22f + eyeH * 0.05f))
            drawCircle(Color.White, radius = pr * 0.34f,
                center = Offset(ex + gx * eyeW * 0.22f + pr * 0.35f, eyeY + gy * eyeH * 0.22f - pr * 0.25f))
        }
        // worried / sad brows
        if (mood == Mood.NEEDS_YOU || mood == Mood.SAD) {
            val by = eyeY - eyeH * 0.85f
            drawLine(Color.White.copy(alpha = 0.9f), Offset(ex - eyeW * 0.5f, by + side * -eyeW * 0.12f),
                Offset(ex + eyeW * 0.5f, by + side * eyeW * 0.12f), strokeWidth = r * 0.05f, cap = StrokeCap.Round)
        }
    }
    // mouth
    val my = cy + r * 0.32f
    when {
        mood == Mood.SPEAKING || lip > 0.02f -> {
            val w = r * (0.22f + 0.12f * lip)
            val h = r * (0.05f + 0.30f * lip)
            drawRoundRect(ink, topLeft = Offset(cx - w / 2, my - h / 2), size = Size(w, h),
                cornerRadius = CornerRadius(w / 2, h / 2))
            if (lip > 0.35f) drawRoundRect(Color(0xFFFF7A9C), topLeft = Offset(cx - w * 0.28f, my + h * 0.05f),
                size = Size(w * 0.56f, h * 0.38f), cornerRadius = CornerRadius(w * 0.28f, h * 0.2f))
        }
        mood == Mood.THINKING -> drawCircle(ink, radius = r * 0.055f, center = Offset(cx + r * 0.12f, my))
        mood == Mood.LISTENING -> drawOval(ink, topLeft = Offset(cx - r * 0.08f, my - r * 0.05f), size = Size(r * 0.16f, r * 0.11f))
        mood == Mood.SAD || mood == Mood.NEEDS_YOU -> {
            val p = Path().apply { moveTo(cx - r * 0.14f, my + r * 0.04f); quadraticTo(cx, my - r * 0.06f, cx + r * 0.14f, my + r * 0.04f) }
            drawPath(p, ink, style = Stroke(width = r * 0.05f, cap = StrokeCap.Round))
        }
        else -> {
            val smile = if (mood == Mood.HAPPY) 0.16f else 0.09f + 0.01f * sin(time * 0.8f)
            val p = Path().apply {
                moveTo(cx - r * 0.15f, my - r * 0.02f)
                quadraticTo(cx, my + r * smile, cx + r * 0.15f, my - r * 0.02f)
            }
            drawPath(p, ink, style = Stroke(width = r * 0.055f, cap = StrokeCap.Round))
        }
    }
    // cheeks when happy/speaking
    if (mood == Mood.HAPPY || mood == Mood.SPEAKING) {
        for (side in listOf(-1f, 1f)) drawCircle(Color(0xFFFF8FB1).copy(alpha = 0.35f), radius = r * 0.08f,
            center = Offset(cx + side * r * 0.52f, cy + r * 0.12f))
    }
}
