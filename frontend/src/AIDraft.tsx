import { useEffect, useState } from "react";
import { json, request, sample, type Entry, type Profile, type Status } from "./api";

type Row = Omit<Entry, "id">;
type Draft = { title: string; summary: string; skills: string[]; experience: Row[]; education: Row[]; projects: Row[] };
// Give every row its own id
const withIds = (rows: Row[]): Entry[] => rows.map(row => ({ id: crypto.randomUUID(), ...row }));
// Convert the rows to plain text
const asText = (rows: Row[]) => rows.map(r =>
  [[r.title, r.subtitle, r.date].filter(Boolean).join(" | "), r.description].filter(Boolean).join("\n")).join("\n\n");

/** Short notes in, editable CV draft out. Hidden until the server has an AI key. */
export function AIDraft({ data, hasContent, apply }: { data: Profile; hasContent: boolean; apply: (p: Profile) => void }) {
  const [ready, setReady] = useState(false);
  const [notes, setNotes] = useState("");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  // Ask the server whether Gemini is available
  useEffect(() => {
    request<Status>("status").then(s => setReady(!!s.generative_ai?.configured)).catch(() => {});
  }, []);
  // Hide this box if AI is not set up
  if (!ready) return null;
  // Send the notes to the server and fill in the CV
  const write = async () => {
    // Ask before replacing the current CV
    if (hasContent && !confirm("Replace the current CV content with an AI draft? Your own contact details are kept.")) return;
    setBusy(true);
    setMessage("");
    try {
      const d = await request<Draft>("ai/draft-cv", json({ notes, consent_external_ai: consent }));
      // The fictional example's contact details must not end up on a real CV.
      const contact = data.email === sample.email ? { name: "", email: "", location: "", phone: "", linkedin: "", website: "" } : {};
      apply({
        ...data, ...contact, title: d.title, summary: d.summary, skills: d.skills.join(", "),
        experience: asText(d.experience), education: asText(d.education), projects: asText(d.projects),
        entries: { experience: withIds(d.experience), education: withIds(d.education), projects: withIds(d.projects) },
      });
      setMessage("Draft ready. Check every line, then add your name and contact details.");
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return <div className="cv-suggestion-card" style={{ marginBottom: 16 }}>
    <h3>Write my CV from a few details</h3>
    <label>Your details (English or Roman Urdu)<textarea rows={4} maxLength={4000} value={notes} onChange={e => setNotes(e.target.value)}
      placeholder="e.g. BS AI student at UIT University. I know Python and SQL. Made a chatbot project and a sales dashboard. Looking for an internship." /></label>
    <label style={{ display: "flex", gap: 8, alignItems: "flex-start" }}><input type="checkbox" style={{ width: "auto" }} checked={consent} onChange={e => setConsent(e.target.checked)} />
      <span>Send these notes to Google Gemini to write the draft. Google may use free-tier text to improve its products, so leave out private information.</span></label>
    <button type="button" className="primary" disabled={busy || !consent || notes.trim().length < 20} onClick={write}>{busy ? "Writing…" : "Write draft"}</button>
    {message && <p role="status">{message}</p>}
  </div>;
}
