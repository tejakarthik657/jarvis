import { useMemo, useState } from "react";
import { Empty, Page, fmtClock, useApi } from "../ui.jsx";
import { api } from "../api.js";

const FILTERS = [["all", "All"], ["voice", "Conversation"], ["tool", "Tools"], ["route", "Routing"], ["timing", "Timing"],
  ["agent", "Agents"], ["task", "Tasks"], ["approval", "Approvals"], ["device", "Devices"]];
const clip = (s, n) => (s && s.length > n ? s.slice(0, n - 1) + "…" : s || "");
const duration = (ms) => ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${ms} ms`;
const joined = (...parts) => parts.filter(Boolean).join(" · ");

// Turn raw events into readable rows. Anything unknown is skipped, so the trace stays signal, not noise.
function rows(tr) {
  const out = [], agents = new Map((tr.agents || []).map((a) => [a.id, a]));
  const tasks = new Map((tr.tasks || []).map((t) => [t.id, t]));
  const calls = new Map(), phases = new Map();
  for (const e of tr.events || []) {
    const d = e.data || {}, a = agents.get(e.agent_id), task = tasks.get(e.task_id);
    const push = (kind, cat, title, detail = "", extra = {}) => out.push({ key: e.seq, ts: e.ts, kind, cat, title, detail, ...extra });
    switch (e.type) {
      case "session.turn": push(d.role === "user" ? "You" : "Jarvis", "voice", d.text, d.surface ? `via ${d.surface}` : "", { device: d.device }); break;
      case "mcp.call": {
        const key = d.call_id || d.tool;
        calls.set(key, [...(calls.get(key) || []), out.length]);
        push("Tool", "tool", d.tool, d.purpose, { device: d.device, args: d.args });
        break;
      }
      case "mcp.result": {
        const key = d.call_id || d.tool, pending = calls.get(key);
        const i = pending?.shift();
        const result = { ms: d.ms, result: d.result, ok: d.ok };
        if (i === undefined) push("Tool", "tool", d.tool, "", result);
        else Object.assign(out[i], result);
        if (!pending?.length) calls.delete(key);
        break;
      }
      case "tool.call": push("Tool", "tool", d.tool, joined(a?.title, d.purpose || d.output),
        { ms: d.duration_ms, args: d.input, result: d.output, ok: !["failed", "error"].includes(d.status) }); break;
      case "intent.understood": {
        const choices = (d.clauses || []).map((c) => joined(c.intent?.replaceAll("_", " "), c.route, c.device,
          c.confidence != null && `${Math.round(c.confidence * 100)}% confidence`));
        push("Route", "route", choices.join(" / ") || (d.tools?.join(", ") || "Agent selected the next step"),
          joined(d.tier, d.reason), { ms: d.ms, args: d.clauses });
        break;
      }
      case "desktop.handoff": push("Route", "route", "Open in the PC browser", d.reason, { device: d.device, result: d.urls }); break;
      case "voice.timing": push("Timing", "timing", d.stage, joined(d.provider, d.model, d.language, d.surface), { ms: d.ms, ok: d.ok }); break;
      case "agent.model": push("Timing", "timing", `Model step ${d.step}`, d.provider, { ms: d.ms }); break;
      case "turn.timing": push("Timing", "timing", "Request processing", joined(d.surface, d.status), { ms: d.ms }); break;
      case "task.status": {
        const previous = phases.get(e.task_id);
        if (previous?.status === d.status) break;
        if (previous && ["PLANNING", "RUNNING", "SYNTHESIZING"].includes(previous.status)) {
          const phase = { PLANNING: "Planning", RUNNING: "Running agents", SYNTHESIZING: "Preparing the result" }[previous.status];
          push("Timing", "timing", phase, task?.instruction, { ms: Math.round((e.ts - previous.ts) * 1000) });
        }
        phases.set(e.task_id, { status: d.status, ts: e.ts });
        break;
      }
      case "agent.step": if (d.calls) push("Agent", "agent", `Step ${d.step}: ${d.calls.map((c) => c.tool).join(", ")}`, d.calls.filter((c) => !c.ok).map((c) => `${c.tool} ${c.failure}`).join("; ")); break;
      case "task.created": push("Task", "task", "New task: " + (d.instruction || ""), d.source ? "from " + d.source : ""); break;
      case "task.queued": push("Queued", "device", `Waiting for your ${d.target_device}: ${d.instruction}`, "asked from " + (d.origin_device || "?")); break;
      case "plan.created": push("Plan", "task", `${(d.steps || []).length} agents planned`, (d.steps || []).map((s) => `${s.agent}: ${s.title}`).join(" · ")); break;
      case "agent.created": push("Spawn", "agent", `${d.role || ""} · ${d.title || ""}`, d.depends_on?.length ? "waits for " + d.depends_on.join(", ") : "runs in parallel"); break;
      case "agent.status": if (["COMPLETED", "FAILED", "SKIPPED", "CANCELLED"].includes(d.status) && a) push("Agent", "agent", `${a.title} — ${d.status.toLowerCase()}`, d.error || d.summary,
        { ms: a.started_at != null && a.finished_at != null ? Math.round((a.finished_at - a.started_at) * 1000) : null,
          ok: d.status !== "FAILED" }); break;
      case "approval.requested": push("Ask", "approval", d.title, d.target || "", { args: d.payload }); break;
      case "approval.decided": push("Answer", "approval", d.approved ? "Approved" : "Declined", d.note || (d.choice ? "chose " + d.choice : "")); break;
      case "device.online": push("Device", "device", `${d.device || "device"} came online`, d.name || ""); break;
      case "security.quarantined": push("Blocked", "approval", "Blocked a suspicious message", d.reason || ""); break;
      case "security.blocked": push("Blocked", "approval", "Policy blocked " + d.action, (d.denied || []).join(", ")); break;
      case "consolidate.done": push("Memory", "task", "Conversation learned", `${d.facts || 0} facts · ${d.commitments || 0} to-dos`); break;
      case "task.completed": push("Done", "task", d.spoken || "Task finished", task?.error, {
        ms: task && task.source !== "quick" ? Math.round((task.updated_at - task.created_at) * 1000) : null,
        ok: task?.status !== "FAILED",
      }); break;
      default: break;
    }
  }
  return out;
}

// Human in the loop on decisions: flag a tool or routing choice and say what it should have done. The correction is saved as
// one of your "Rules for me", which the agent reads on every request, so the next decision follows it.
function Flag({ request, decision }) {
  const [open, setOpen] = useState(false), [text, setText] = useState(""), [done, setDone] = useState(false);
  if (done) return <small className="d" style={{ color: "#2b7a4b" }}>Saved as a rule. Jarvis will follow it next time.</small>;
  if (!open) return <button className="chip" style={{ marginLeft: 8, fontSize: 12, padding: "2px 10px" }} onClick={() => setOpen(true)}>Flag · correct this</button>;
  const save = async (e) => {
    e.preventDefault(); if (!text.trim()) return;
    const rule = `When I ask "${clip(request || "something like this", 60)}", ${text.trim()} (instead of ${clip(decision, 40)})`;
    await api("/api/v1/knowledge/user-model", { method: "PATCH", body: JSON.stringify({ constraints: [rule] }) });
    setDone(true);
  };
  return (
    <form onSubmit={save} style={{ display: "flex", gap: 8, marginTop: 8 }}>
      <input autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder="What should it have done?" aria-label="Correction"
        style={{ flex: 1, padding: "7px 12px", border: "1px solid #DEDEE4", borderRadius: 10, font: "inherit", fontSize: 13 }} />
      <button className="chip on" type="submit" style={{ fontSize: 12 }}>Save as a rule</button>
    </form>
  );
}

export default function Trace() {
  const list = useApi("/api/v1/sessions", { every: 4000 });
  const [sid, setSid] = useState(null);
  const [cat, setCat] = useState("all");
  const [open, setOpen] = useState(null);
  const id = sid || list.data?.current || list.data?.sessions?.[0]?.id;
  const tr = useApi(id ? `/api/v1/sessions/${id}/trace` : "/api/v1/sessions", { every: id ? 4000 : 0 });
  const all = useMemo(() => tr.data?.session?.id === id && tr.data?.events ? rows(tr.data) : [], [tr.data, id]);
  const shown = all.filter((r) => cat === "all" || r.cat === cat || (cat === "timing" && r.ms != null));
  const askedBefore = (key) => { let q = ""; for (const r of all) { if (r.key === key) break; if (r.kind === "You") q = r.title; } return q; };

  return (
    <Page title="Trace" sub="Conversation, routing decisions, tool calls and timings."
      action={list.data?.sessions?.length > 0 && (
        <select value={id || ""} onChange={(e) => setSid(e.target.value)} aria-label="Session">
          {list.data.sessions.map((s) => <option key={s.id} value={s.id}>{(s.title || "Untitled").slice(0, 40)}</option>)}
        </select>)}>
      {id && <div className="trace-session"><span>Session ID</span> <code>{id}</code></div>}
      <div className="filters">{FILTERS.map(([k, l]) => <button key={k} className={`chip ${cat === k ? "on" : ""}`} onClick={() => setCat(k)}>{l}</button>)}</div>
      {list.error || tr.error ? <Empty>{list.error || tr.error}</Empty> : shown.length === 0 ? <Empty>No events in this view.</Empty> : (
        <div className="trace">
          {shown.map((r) => (
            <div key={r.key} className={`trow ${r.ok === false ? "bad" : ""}`}>
              <time dateTime={new Date(r.ts * 1000).toISOString()} title={new Date(r.ts * 1000).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" }) + " IST"}>{fmtClock(r.ts)}</time>
              <span className="kind">{r.kind}</span>
              <div>
                {r.args != null || r.result != null ?
                  <button className="t" aria-expanded={open === r.key} onClick={() => setOpen(open === r.key ? null : r.key)}>{clip(r.title, 160)}</button>
                  : <span className="t">{clip(r.title, 160)}</span>}
                {(r.ms != null || r.device || r.ok === false) && <small> · {joined(r.ms != null && duration(r.ms), r.device, r.ok === false && "Failed")}</small>}
                {(r.cat === "tool" || r.cat === "route") && <Flag request={askedBefore(r.key)} decision={r.title} />}
                {r.detail && <small className="d">{clip(r.detail, 200)}</small>}
                {open === r.key && (r.args || r.result) && <pre>{JSON.stringify({ args: r.args, result: r.result }, null, 1)}</pre>}
              </div>
            </div>
          ))}
        </div>
      )}
    </Page>
  );
}
