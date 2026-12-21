import { useEffect, useRef, useState } from "react";

// "Thread": one living line. On wide screens a horizontal line; the phone uses the same line.
// Moods: idle | listening | thinking | speaking | needs | done. `levelRef` is audio level 0..1.
function useNarrow() {
  const q = "(max-width: 760px)";
  const [n, setN] = useState(() => matchMedia(q).matches);
  useEffect(() => {
    const m = matchMedia(q), on = () => setN(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return n;
}

const SPEED = { idle: 1.4, listening: 3.2, thinking: 5.5, speaking: 3.4, needs: 2, done: 2.4 };
const BASE = { idle: 0.015, listening: 0.03, thinking: 0.06, speaking: 0.03, needs: 0.05, done: 0.02 };

export default function Thread({ mood, levelRef }) {
  const ref = useRef(null);
  const st = useRef({ lv: 0, t: 0 });
  const ring = false;                  // the same living line on every screen (the phone no longer gets a ring)
  useEffect(() => {
    const c = ref.current, g = c.getContext("2d");
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf;
    const draw = () => {
      const W = c.width, H = c.height, s = st.current;
      s.lv += ((levelRef?.current || 0) - s.lv) * 0.22;
      s.t += reduce ? 0 : 0.016;
      const t = s.t, lv = s.lv, speed = SPEED[mood] || 1.4, base = BASE[mood] || 0.015;
      g.clearRect(0, 0, W, H);
      const lines = mood === "idle" ? 2 : 4;
      for (let i = 0; i < lines; i++) {
        g.beginPath();
        if (ring) {
          const R = W * 0.3, A = (base + 0.2 * lv) * W * (1 - i * 0.2), N = 240;
          for (let k = 0; k <= N; k++) {
            const a = (k / N) * Math.PI * 2;
            const wob = mood === "idle" ? Math.sin(t * 1.2 + i) * W * 0.004 : 0;
            const r = R + A * Math.sin(a * (5 + i) + t * (speed + i * 0.6) + i * 1.3) + wob;
            const x = W / 2 + r * Math.cos(a), y = H / 2 + r * Math.sin(a);
            k ? g.lineTo(x, y) : g.moveTo(x, y);
          }
          g.closePath();
        } else {
          const cy = H / 2, span = W * 0.9, x0 = (W - span) / 2, A = (base * H + H * 0.36 * lv) * (1 - i * 0.22);
          for (let k = 0; k <= 220; k++) {
            const u = k / 220, env = Math.pow(1 - Math.pow(2 * u - 1, 2), 2);
            const wob = mood === "idle" ? Math.sin(t * 1.2 + i) * H * 0.006 : 0;
            const y = cy + A * env * Math.sin(u * (9 + i * 1.7) + t * (speed + i * 0.6) + i * 1.3) + wob;
            const x = x0 + u * span;
            k ? g.lineTo(x, y) : g.moveTo(x, y);
          }
        }
        g.strokeStyle = `rgba(10,10,10,${0.92 - i * 0.2})`;
        g.lineWidth = (i ? 1.4 : 2.6) * (W / 900) * (ring ? 2.2 : 1);
        g.lineCap = "round";
        g.stroke();
      }
      if (mood === "needs") {                        // a small marker asks for attention
        const r = (5 + 2 * Math.sin(t * 4)) * (W / 900) * (ring ? 2.2 : 1);
        g.fillStyle = "#0a0a0a";
        g.beginPath();
        g.arc(W / 2, ring ? H / 2 : H / 2 - H * 0.32, r, 0, Math.PI * 2);
        g.fill();
      }
      raf = requestAnimationFrame(draw);
    };
    draw();
    return () => cancelAnimationFrame(raf);
  }, [mood, levelRef, ring]);
  return ring
    ? <canvas ref={ref} width={600} height={600} className="thread ring" aria-label="Jarvis" key="ring" />
    : <canvas ref={ref} width={900} height={220} className="thread" aria-label="Jarvis" key="line" />;
}
