import { useState } from "react";
import { api } from "../api.js";
import { Card, Empty, Page, dayKey, dayLabel, fmtTime, until, useApi } from "../ui.jsx";

// Today: what is next, then what needs you. Sections without data disappear (no empty dashboards).
export default function Today() {
  const cal = useApi("/api/v1/calendar?days=2", { every: 60000 });
  const sched = useApi("/api/v1/schedules", { every: 20000 });
  const pending = useApi("/api/v1/knowledge/pending", { every: 15000 });
  const att = useApi("/api/v1/memory/attention?days=7", { every: 30000 });
  const [todo, setTodo] = useState("");
  const [busy, setBusy] = useState(false);

  const today = dayKey(Date.now() / 1000);
  const events = (cal.data?.events || []).filter((e) => dayKey(e.start) === today);          // Today shows today only
  const next = events.find((e) => e.start > Date.now() / 1000 - 1800);
  const reminders = (sched.data || []).filter((r) => dayKey(new Date(r.when).getTime() / 1000) === today);
  const items = pending.data?.pending || [];
  const due = (att.data?.due || []).filter((m) => m.source !== "calendar" && dayKey(m.due_at) === today);          // only what falls on today: no overdue pile   // events live in the agenda above
  const proposals = att.data?.proposals || [];
  const blocked = att.data?.quarantined || [];

  const add = async (e) => {
    e.preventDefault();
    if (!todo.trim()) return;
    setBusy(true);
    try { await api("/api/v1/knowledge/pending", { method: "POST", body: JSON.stringify({ title: todo.trim() }) }); setTodo(""); pending.reload(); }
    finally { setBusy(false); }
  };
  const runAll = async () => { await api("/api/v1/knowledge/run-pending?device=desktop", { method: "POST" }); pending.reload(); };
  const decide = async (id, yes) => { await api(`/api/v1/memory/${id}/${yes ? "confirm" : "reject"}`, { method: "POST" }); att.reload(); };

  return (
    <Page title="Today" sub={new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", timeZone: "Asia/Kolkata" })}>
      {next ? (
        <section className="hero">
          <small>Up next · {until(next.start)}</small>
          <h2>{next.title}</h2>
          <p>{fmtTime(next.start)}{next.end ? ` – ${fmtTime(next.end)}` : ""}{next.where ? ` · ${next.where}` : ""}{next.who?.length ? ` · with ${next.who.slice(0, 3).join(", ")}` : ""}</p>
        </section>
      ) : (
        <section className="hero quiet">
          <h2>{events.length ? "Nothing more today." : "Your day will show up here."}</h2>
          <p>{events.length ? "Enjoy the free time." : "Connect Google Calendar (CALENDAR_ICS_URL in .env), or sync from the Android app (You → Sync now)."}</p>
        </section>
      )}

      {events.length > 1 && (
        <Card title="Agenda">
          {events.map((e) => (
            <div className="evt" key={e.id}>
              <time>{fmtTime(e.start)}</time>
              <div><strong>{e.title}</strong>{(e.where || e.who?.length) ? <small>{[e.where, e.who?.length ? "with " + e.who.slice(0, 3).join(", ") : ""].filter(Boolean).join(" · ")}</small> : null}</div>
            </div>
          ))}
        </Card>
      )}

      {reminders.length > 0 && (
        <Card title="Reminders and scheduled">
          {reminders.map((r) => (
            <div className="evt" key={r.id}>
              <time>{fmtTime(new Date(r.when).getTime() / 1000)}</time>
              <div><strong>{r.title}</strong><small>{r.kind === "task" ? "Jarvis does it" : "Reminder"}{r.repeat ? ` · ${r.repeat}` : ""}</small></div>
            </div>
          ))}
        </Card>
      )}

      <Card title="Needs you" aside={items.length > 1 && <button className="link" onClick={runAll}>Do these in order</button>}>
        {items.length === 0 && due.length === 0 && proposals.length === 0 && reminders.length === 0 && <Empty hint="Say “remind me to…” or add one below.">Nothing waiting on you.</Empty>}
        {items.map((x, i) => (
          <div className="row" key={x.id}>
            <span className="rank">{i + 1}</span>
            <div><strong>{x.title}</strong>{x.why?.length ? <small>{x.why.slice(0, 2).join(" · ")}</small> : null}</div>
          </div>
        ))}
        {due.map((m) => (
          <div className="row" key={m.id}>
            <span className={`when ${m.overdue ? "late" : ""}`}>{"Today"}</span>
            <div><strong>{m.content}</strong><small>{m.source}</small></div>
          </div>
        ))}
        {proposals.map((m) => (
          <div className="row" key={m.id}>
            <div style={{ flex: 1 }}><strong>Remember this?</strong><small>{m.content}</small></div>
            <button className="chip" onClick={() => decide(m.id, true)}>Remember</button>
            <button className="chip" onClick={() => decide(m.id, false)}>No</button>
          </div>
        ))}
        <form className="inline" onSubmit={add}>
          <input value={todo} onChange={(e) => setTodo(e.target.value)} placeholder="Add something to do…" aria-label="Add a to-do" />
          <button className="chip" disabled={busy || !todo.trim()}>Add</button>
        </form>
      </Card>

      {blocked.length > 0 && (
        <details className="panel safety">
          <summary>{blocked.length} suspicious message{blocked.length > 1 ? "s" : ""} blocked for your safety</summary>
          {blocked.map((m) => <div className="row" key={m.id}><div><small>{m.content}</small><small>{(m.meta || {}).quarantine_reason || "quarantined"}</small></div></div>)}
        </details>
      )}
    </Page>
  );
}
