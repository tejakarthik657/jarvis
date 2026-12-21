import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";

const FIELDS = [
  { key: "name", label: "Your name", placeholder: "Sai Preetham" },
  { key: "call_me", label: "What should I call you?", placeholder: "Preetham" },
  { key: "city", label: "Your city (optional)", placeholder: "Hyderabad", hint: "Only used when you ask for places nearby. Never detected, only what you type." },
  { key: "work", label: "What you do (optional)", placeholder: "Building AI agents" },
  { key: "about", label: "Anything else I should know (optional)", placeholder: "I like short answers.", long: true },
];
const SKIP_KEY = "line.onboarded";
const store = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch { return null; } return null; };

// One shared copy of the profile for the sidebar row, the sheet and the welcome, refreshed whenever any of them saves.
export function useProfile() {
  const [profile, setProfile] = useState(null);
  const load = useCallback(() => api("/api/v1/profile").then(setProfile).catch(() => {}), []);
  useEffect(() => {
    load();
    window.addEventListener("line:profile", load);
    return () => window.removeEventListener("line:profile", load);
  }, [load]);
  return [profile, load];
}

async function saveProfile(values) {
  await api("/api/v1/profile", { method: "PUT", body: JSON.stringify(values) });
  window.dispatchEvent(new Event("line:profile"));
}

function Form({ initial, fields, submitLabel, onSaved, extra }) {
  const [form, setForm] = useState(initial || {});
  const [state, setState] = useState("");
  useEffect(() => { setForm(initial || {}); }, [initial]);
  const set = (key) => (e) => { setForm({ ...form, [key]: e.target.value }); setState(""); };
  const submit = async (e) => {
    e.preventDefault();
    setState("Saving…");
    try {
      await saveProfile(Object.fromEntries(fields.map((f) => [f.key, form[f.key] || ""])));
      setState("Saved. Jarvis knows this now.");
      onSaved?.();
    } catch (err) { setState("Couldn’t save: " + err.message); }
  };
  return (
    <form onSubmit={submit} className="aboutform">
      {fields.map((f) => (
        <label key={f.key}>
          <span>{f.label}</span>
          {f.long
            ? <textarea rows={2} value={form[f.key] || ""} onChange={set(f.key)} placeholder={f.placeholder} maxLength={300} />
            : <input value={form[f.key] || ""} onChange={set(f.key)} placeholder={f.placeholder} maxLength={120} autoComplete="off" autoFocus={f.key === "name"} />}
          {f.hint && <small className="muted">{f.hint}</small>}
        </label>
      ))}
      <div className="memrow">
        <button className="chip primary" type="submit">{submitLabel}</button>
        {extra}
        {state && <small className="muted" role="status">{state}</small>}
      </div>
    </form>
  );
}

// The profile lives at the bottom of the left side, like ChatGPT and Claude: an avatar with your name. It opens a sheet.
export function ProfileRow({ onOpen }) {
  const [profile] = useProfile();
  const name = (profile?.call_me || profile?.name || "").trim();
  return (
    <button type="button" className="profilerow" onClick={onOpen || (() => window.dispatchEvent(new Event("line:open-profile")))} aria-label="Your profile">
      <span className="avatar" aria-hidden="true">{name ? name[0].toUpperCase() : "·"}</span>
      <span className="profilename">{name || "Set up your profile"}<small>{name ? "Your profile" : "So Jarvis knows you"}</small></span>
    </button>
  );
}

export function ProfileSheet({ open, onClose }) {
  const [profile] = useProfile();
  if (!open) return null;
  return (
    <div className="modal-scrim" onClick={onClose}>
      <section className="sheet" role="dialog" aria-modal="true" aria-label="Your profile" onClick={(e) => e.stopPropagation()}>
        <div className="sheethead"><h3>Your profile</h3><button type="button" className="iconbtn" onClick={onClose} aria-label="Close">×</button></div>
        <p className="muted provnote">Jarvis reads this on every request and keeps it in memory, so it knows who you are. Change it any time.</p>
        <Form initial={profile} fields={FIELDS} submitLabel="Save" onSaved={() => setTimeout(onClose, 700)} />
      </section>
    </div>
  );
}

// The first time anyone opens this Line (from the QR or the PC) and nothing is known about them: three light questions.
export function Welcome() {
  const [profile] = useProfile();
  const [skipped, setSkipped] = useState(() => store(SKIP_KEY) === "1");
  if (!profile || skipped || (profile.name || "").trim()) return null;
  const done = () => { store(SKIP_KEY, "1"); setSkipped(true); };
  const fields = [FIELDS[0], FIELDS[1], { key: "about", label: "What will you mostly use Jarvis for?", placeholder: "Mail, news, reminders, my phone", long: true }];
  return (
    <div className="modal-scrim">
      <section className="sheet" role="dialog" aria-modal="true" aria-label="Welcome to Jarvis">
        <h3>Welcome to Jarvis</h3>
        <p className="muted provnote">Two or three quick things so it can talk to you properly. Nothing private is needed, and you can change it later in your profile.</p>
        <Form initial={profile} fields={fields} submitLabel="Continue" onSaved={() => setTimeout(done, 500)}
          extra={<button type="button" className="chip" onClick={done}>Skip for now</button>} />
      </section>
    </div>
  );
}
