import ApiKeys from "../ApiKeys.jsx";
import Skills from "../Skills.jsx";
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { Card, Empty, Page, ago, useApi } from "../ui.jsx";
import { Devices, MemoryUpdates, Providers } from "../Providers.jsx";

const AREAS = [["family", "Family"], ["health", "Health"], ["money", "Money"], ["work", "Work"], ["personal", "Personal"]];
const native = typeof window !== "undefined" ? window.LineNative : null;

function Ask() {
  const [q, setQ] = useState("");
  const [out, setOut] = useState(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    if (!q.trim()) return;
    setBusy(true);
    try { setOut(await api("/api/v1/memory/ask", { method: "POST", body: JSON.stringify({ question: q }) })); }
    catch (err) { setOut({ answer: err.message, sources: [] }); }
    finally { setBusy(false); }
  };
  return (
    <div>
      <form className="askbox" onSubmit={submit}>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask your memory — “Rent entha Raj uncle ki?”" aria-label="Ask your memory" />
        <button className="chip primary" disabled={busy}>{busy ? "…" : "Ask"}</button>
      </form>
      {out && (
        <section className="answer">
          <p>{out.answer}</p>
          {out.abstained && <small>I didn’t guess: nothing I know says this.</small>}
          {(out.sources || []).map((s) => <div className="source" key={s.n}><span>{s.n}</span><div><small>{s.source}</small>{s.content}</div></div>)}
        </section>
      )}
    </div>
  );
}

function Priorities({ model, reload }) {
  const set = async (k, v) => { await api("/api/v1/knowledge/user-model", { method: "PATCH", body: JSON.stringify({ priorities: { [k]: v } }) }); reload(); };
  return AREAS.map(([k, label]) => (
    <div className="prio" key={k}>
      <span>{label}</span>
      <div role="radiogroup" aria-label={label}>
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} role="radio" aria-checked={(model.priorities?.[k] || 3) === n} className={(model.priorities?.[k] || 3) >= n ? "on" : ""} onClick={() => set(k, n)} aria-label={`${label} ${n}`} />
        ))}
      </div>
    </div>
  ));
}

function Chips({ title, field, values, reload }) {
  const [v, setV] = useState("");
  const add = async (e) => { e.preventDefault(); if (!v.trim()) return; await api("/api/v1/knowledge/user-model", { method: "PATCH", body: JSON.stringify({ [field]: [v.trim()] }) }); setV(""); reload(); };
  return (
    <div className="chiprow">
      <h3>{title}</h3>
      <div>{(values || []).map((x) => <span className="tag" key={x}>{x}</span>)}
        <form onSubmit={add}><input value={v} onChange={(e) => setV(e.target.value)} placeholder="Add…" aria-label={`Add ${title}`} /></form></div>
    </div>
  );
}

// Messenger-style floating head over other apps (Android app only). Turning it on needs "Display over other apps",
// which only you can grant; the toggle takes you to that screen and picks up the change when you come back.
// "Sync now": says what it is doing and what it found (the phone reports back through window.__native.syncDone).
function SyncNow() {
  const [note, setNote] = useState("");
  useEffect(() => {
    window.__native = { ...(window.__native || {}), syncDone: (m) => setNote(String(m || "Done")) };
  }, []);
  return (
    <>
      <button className="chip" onClick={() => { setNote("Syncing…"); native.syncNow(); }}>Sync now</button>
      {note && <small className="muted" role="status" style={{ flexBasis: "100%" }}>{note}</small>}
    </>
  );
}

function FloatingBubble() {
  const read = () => { try { return JSON.parse(native.bubbleState()); } catch { return null; } };
  const [st, setSt] = useState(read);
  useEffect(() => { const t = setInterval(() => setSt(read()), 1500); return () => clearInterval(t); }, []);
  if (!st || typeof native.setBubble !== "function") return null;
  const on = st.enabled && st.permission;
  const flip = () => { native.setBubble(!on); setTimeout(() => setSt(read()), 600); };
  return (
    <div className="bubblerow">
      <div>
        <strong>Floating bubble</strong>
        <small>{on ? (st.running ? "On: a round button stays over your apps. Hold it 3 seconds to talk hands-free, tap it to mute, drag it to the × to turn it off." : "On, starting…")
          : st.enabled && !st.permission ? "Allow “Display over other apps” for Jarvis, then come back." : "A small round button that stays over other apps and shows what Jarvis is doing."}</small>
      </div>
      <button className={`chip ${on ? "" : "primary"}`} onClick={flip}>{on ? "Turn off" : st.enabled && !st.permission ? "Open settings" : "Turn on"}</button>
    </div>
  );
}

export default function You() {
  const um = useApi("/api/v1/knowledge/user-model");
  const mem = useApi("/api/v1/memory/timeline?limit=60&skip_calendar=true", { every: 30000 });
  const [history, setHistory] = useState(false);
  const model = um.data?.model;
  const facts = (mem.data || []).filter((m) => m.status !== "quarantined" && m.category !== "calendar" && (history || !m.invalid_at));

  return (
    <Page title="You" sub="What Jarvis knows, where it came from, and how to change it. Old versions are kept, never overwritten.">
      <Ask />
      <ApiKeys />
      <Skills />
      <MemoryUpdates onDone={() => mem.reload()} />
      {native && (
        <Card title="This phone">
          <div className="actions">
            <button className="chip" onClick={() => native.openAccessibility()}>Phone hands</button>
            <button className="chip" onClick={() => native.openNotificationAccess()}>Notifications</button>
            <SyncNow />
            <button className="chip" onClick={() => native.openSettings()}>Server</button>
          </div>
          <FloatingBubble />
        </Card>
      )}
      {model && (
        <Card title="What matters to you" aside={<small className="muted">Used to order your pending work</small>}>
          <Priorities model={model} reload={um.reload} />
          <Chips title="Routines" field="routines" values={model.routines} reload={um.reload} />
          <Chips title="Rules for me" field="constraints" values={model.constraints} reload={um.reload} />
        </Card>
      )}
      <Card title="Facts" aside={<button className="link" onClick={() => setHistory(!history)}>{history ? "Hide old versions" : "Show old versions"}</button>}>
        {facts.length === 0 ? <Empty hint="Facts are learned from your messages, calls, calendar and our conversations.">Nothing learned yet.</Empty> :
          facts.map((m) => (
            <div className="row" key={m.id}>
              <time className="muted">{ago(m.occurred_at || m.created_at)}</time>
              <div><span className={m.invalid_at ? "old" : ""}>{m.content}</span><small>{m.source}{m.invalid_at ? " · replaced by a newer fact" : ""}{m.status === "proposed" ? " · awaiting your OK" : ""}</small></div>
            </div>
          ))}
      </Card>
      <Devices />
      <Providers />
    </Page>
  );
}
