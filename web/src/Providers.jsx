import { useState } from "react";
import { api } from "./api.js";
import { Card, useApi } from "./ui.jsx";

const WHERE = { backend: "PC + phone", pc: "PC", mobile: "Phone" };

// What runs each capability and what it could run on: an API (someone else's servers) or self-hosted (yours).
// Read-only on purpose: providers are chosen in .env, and options that are not built say so ("planned").
export function Providers() {
  const { data } = useApi("/api/v1/providers", { every: 30000 });
  const caps = data?.capabilities || [];
  return (
    <Card title="Engines: API keys or your own server">
      <p className="muted provnote">Each part can run on an API (your keys) or on a server you host. The language model can already point at any OpenAI-compatible server, such as a Qwen model on vLLM. Self-hosted speech and voice models are planned and need a GPU server, so they are listed here but not running yet.</p>
      <div className="provlist">
        {caps.map((c) => (
          <div className="prov" key={c.id}>
            <div className="provhead">
              <strong>{c.name}{c.selfhosted_only && <span className="tag own onlyown">Self-hosted only</span>}</strong>
              <small>{WHERE[c.where] || c.where} · now: {c.current}</small>
            </div>
            {c.note && <p className="muted provnote">{c.note}</p>}
            <ul>
              {c.options.map((o) => (
                <li key={o.id} className={o.ready ? "ready" : ""}>
                  <span className={`tag ${o.kind === "api" ? "api" : "own"}`}>{o.kind === "api" ? "API" : "Self-hosted"}</span>
                  <span className="provlabel">{o.label}</span>
                  <em>{o.ready ? "✓ " : ""}{o.status}</em>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </Card>
  );
}

// Memory: it updates by itself after a quiet moment; you can also update it now, or have Line do it on a schedule.
export function MemoryUpdates({ onDone }) {
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");
  const run = async () => {
    setBusy("now"); setNote("");
    try {
      const r = await api("/api/v1/session/consolidate", { method: "POST" });
      setNote(r.skipped ? "Nothing new since the last update." : `Saved: ${r.facts || 0} facts, ${r.commitments || 0} to-dos${r.summary ? " and a summary" : ""}.`);
      onDone?.();
    } catch (e) { setNote("Couldn't update: " + e.message); }
    setBusy("");
  };
  const schedule = async () => {
    setBusy("sched"); setNote("");
    const at = new Date(); at.setHours(2, 0, 0, 0); if (at <= new Date()) at.setDate(at.getDate() + 1);
    const pad = (n) => String(n).padStart(2, "0");
    const when = `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())}T02:00`;
    try {
      await api("/api/v1/schedules", { method: "POST", body: JSON.stringify({ instruction: "update my memory", title: "Update my memory", when_iso: when, repeat: "daily" }) });
      setNote("Scheduled: Jarvis will update your memory every night at 2:00 (see Activity).");
    } catch (e) { setNote("Couldn't schedule: " + e.message); }
    setBusy("");
  };
  return (
    <Card title="Memory updates">
      <p className="muted provnote">Memory updates by itself about 2.5 minutes after you stop talking. You can also update it now, or schedule it. Say it too: “update my memory”, “every night update my memory”.</p>
      <div className="memrow">
        <button className="chip primary" onClick={run} disabled={!!busy}>{busy === "now" ? "Updating…" : "Update now"}</button>
        <button className="chip" onClick={schedule} disabled={!!busy}>{busy === "sched" ? "…" : "Update every night at 2:00"}</button>
      </div>
      {note && <p className="muted" role="status">{note}</p>}
    </Card>
  );
}

// Who has this server's access token: every browser or app that used it, so a stranger who scanned a code is visible.
export function Devices() {
  const { data } = useApi("/api/v1/clients", { every: 15000 });
  const rows = data?.clients || [];
  const when = (t) => {
    const s = Math.max(0, Date.now() / 1000 - t);
    return s < 90 ? "now" : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`;
  };
  return (
    <Card title="Devices with access" aside={<small className="muted">{rows.length} so far</small>}>
      <p className="muted provnote">Everyone who scans your code or opens your link with the access token appears here. If you see a device you do not know, change the access token (deploy/publish.py --rotate-token) and every device is signed out.</p>
      {rows.length === 0 && <p className="muted">Nothing yet.</p>}
      {rows.map((r) => (
        <div className="devrow" key={r.id}>
          <div>{r.label}{r.you ? " (this device)" : ""}<small>{r.ip} · first seen {when(r.first_seen)} · {r.requests} visits</small></div>
          {r.active ? <span className="live">active now</span> : <small>{when(r.last_seen)}</small>}
        </div>
      ))}
    </Card>
  );
}
