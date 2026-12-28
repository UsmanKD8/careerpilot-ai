import { useState } from "react";
import { ArrowLeft, ArrowRight, Check, Download, Eye, FileText, Plus, Trash2 } from "lucide-react";
import type { Profile } from "./api";
import { AIDraft } from "./AIDraft";
import "./resume.css";

type Kind = "experience" | "education" | "projects";
type Entry = { id: string; title: string; subtitle: string; date: string; description: string };
type Sections = Record<Kind, Entry[]>;
type Props = {
  data: Profile;
  edit: (p: Profile) => void;
  template: string;
  choose: (t: string) => void;
  step: number;
  change: (n: number) => void;
  gaps: { skill: string; count: number }[];
  onAnalyze: () => void;
  onBlank: () => void;
  onSample: () => void;
};
const kinds: Kind[] = ["experience", "education", "projects"];
const labels = {
  experience: { heading: "Professional experience", singular: "position", title: "Job title", subtitle: "Company or organization", date: "Dates", description: "Responsibilities and achievements", hint: "Describe what you did, the tools you used, and an actual result. Use one line per achievement or a short paragraph.", examples: ["Software Engineering Intern", "Studio North", "Jun 2025 – Present", "Developed reusable React components for an internal dashboard.\n- Implemented automated tests for key user flows."] },
  education: { heading: "Education", singular: "education", title: "Degree or qualification", subtitle: "University or school", date: "Graduation date / dates", description: "Relevant details", hint: "Add relevant coursework, academic activities, honors or a genuine GPA if helpful.", examples: ["BS Artificial Intelligence", "UIT University", "Expected 2028", "Relevant coursework: Data Structures, Linear Algebra, Machine Learning."] },
  projects: { heading: "Selected projects", singular: "project", title: "Project name", subtitle: "Technologies / context", date: "Dates (optional)", description: "Project description", hint: "Explain the problem, your contribution, technologies and results. A paragraph or achievement bullets are both welcome.", examples: ["CareerPilot AI", "Python, FastAPI, React", "2026", "Built a CV editor and skill-aware recommendation system using TF-IDF and cosine similarity."] },
};
const tabs = ["Contact & summary", "Experience", "Education", "Projects", "Skills"];
const templates = [
  { name: "Modern", label: "Modern", detail: "Clean teal accent and strong hierarchy", className: "modern" },
  { name: "Classic", label: "Classic", detail: "Traditional serif, centered name", className: "classic" },
  { name: "Minimal", label: "Minimal", detail: "Quiet blue layout, generous whitespace", className: "minimal" },
  { name: "Executive", label: "Executive", detail: "Bold navy nameplate, structured sections", className: "executive" },
];

// Check whether an entry has any content
function nonempty(e: Entry) {
  return Boolean(e.title.trim() || e.subtitle.trim() || e.date.trim() || e.description.trim());
}
// Convert old plain text into separate entries
function parseLegacy(raw: string, kind: Kind): Entry[] {
  // No text means no entries
  if (!raw.trim()) return [];
  return raw.trim().split(/\n\s*\n/).filter(Boolean).map((block, i) => {
    const [first, ...rest] = block.split(/\r?\n/);
    const parts = first.split(/\s*[·•|]\s*|\s+[–—]\s+/).map(s => s.trim());
    let title = parts[0] || "", subtitle = "", date = "", description = rest.join("\n");
    // The line has title, subtitle and date
    if (parts.length >= 3) {
      subtitle = parts[1];
      date = parts.slice(2).join(" · ");
    // The line has only two parts
    } else if (parts.length === 2) {
      // For projects, move the second part to the description
      if (kind === "projects") description = [parts[1], description].filter(Boolean).join("\n");
      else subtitle = parts[1];
    }
    return { id: `legacy-${kind}-${i}`, title, subtitle, date, description };
  });
}
// Get the experience, education and project entries
function readSections(data: Profile): Sections {
  return {
    experience: data.entries?.experience ?? parseLegacy(data.experience, "experience"),
    education: data.entries?.education ?? parseLegacy(data.education, "education"),
    projects: data.entries?.projects ?? parseLegacy(data.projects, "projects"),
  };
}
// Convert entries back to plain text
function serializeEntries(entries: Entry[]) {
  return entries.filter(nonempty).map(e => [
    [e.title, e.subtitle, e.date].map(v => v.trim()).filter(Boolean).join(" | "),
    e.description.trim(),
  ].filter(Boolean).join("\n")).join("\n\n");
}
// Shorten a link for display
function cleanLink(s?: string) {
  return s?.trim() || "";
}
// Split the skills text into a list
function skillsList(value: string) {
  return Array.from(new Map(value.split(/[,;\n]/).map(s => s.trim()).filter(Boolean).map(s => [s.toLowerCase(), s])).values());
}
// Convert the whole CV to plain text for analysis
export function profileText(data: Profile) {
  const sections = readSections(data);
  const header = [data.name, data.title, data.email, data.phone, data.location, cleanLink(data.linkedin), cleanLink(data.website)].map(s => s?.trim()).filter(Boolean).join("\n");
  const body = [
    ["Summary", data.summary.trim()],
    ["Experience", serializeEntries(sections.experience)],
    ["Education", serializeEntries(sections.education)],
    ["Projects", serializeEntries(sections.projects)],
    ["Skills", skillsList(data.skills).join(", ")],
  ].filter(([, content]) => content).map(([heading, content]) => heading + "\n" + content);
  return [header, ...body].filter(Boolean).join("\n\n");
}
// Create an empty entry
function newEntry(): Entry {
  return { id: globalThis.crypto?.randomUUID?.() ?? `entry-${Date.now()}-${Math.random()}`, title: "", subtitle: "", date: "", description: "" };
}
// Show a description with paragraphs and bullets
function Description({ value }: { value: string }) {
  const lines = value.trim().split(/\r?\n/);
  const chunks: { bullet: boolean; lines: string[] }[] = [];
  for (const line of lines) {
    // Skip empty lines
    if (!line.trim()) continue;
    const bullet = /^\s*[-•*]\s+/.test(line);
    const text = bullet ? line.replace(/^\s*[-•*]\s+/, "") : line.trim();
    const last = chunks[chunks.length - 1];
    // Add the line to the same group if its type matches
    if (last?.bullet === bullet) last.lines.push(text);
    else chunks.push({ bullet, lines: [text] });
  }
  return <div className="cv-desc">{chunks.map((chunk, i) => chunk.bullet ?
    <ul key={i}>{chunk.lines.map((line, n) => <li key={n}>{line}</li>)}</ul> :
    chunk.lines.map((line, n) => <p key={`${i}-${n}`}>{line}</p>))}</div>;
}
// Show the live CV preview
function ResumePreview({ data, template, sections }: { data: Profile; template: string; sections: Sections }) {
  const style = templates.find(t => t.name === template) ?? templates[0];
  const contacts = [data.email, data.phone, data.location, data.linkedin, data.website].map(v => v?.trim()).filter(Boolean);
  return <article className={`cv-paper cv-theme-${style.className}`} aria-label="Live CV preview">
    <div className="cv-mast">
      <h1>{data.name.trim() || <span className="cv-placeholder">Your name</span>}</h1>
      {data.title.trim() && <p className="cv-paper-title">{data.title.trim()}</p>}
      {contacts.length > 0 && <div className="cv-contacts">{contacts.map((v, i) => <span key={i}>{v}</span>)}</div>}
    </div>
    <div className="cv-paper-body">
      {data.summary.trim() && <div className="cv-paper-section"><h3>Professional Summary</h3><Description value={data.summary} /></div>}
      {kinds.map(kind => {
        const actual = sections[kind].filter(nonempty);
        return actual.length ? <div key={kind} className="cv-paper-section">
          <h3>{kind === "experience" ? "Experience" : kind === "education" ? "Education" : "Projects"}</h3>
          {actual.map(entry => <div key={entry.id} className="cv-paper-entry">
            <div className="cv-entry-head"><div>
              {entry.title.trim() && <h4>{entry.title}</h4>}
              {entry.subtitle.trim() && <p className="cv-paper-subtitle">{entry.subtitle}</p>}
            </div>{entry.date.trim() && <span className="cv-paper-date">{entry.date}</span>}</div>
            {entry.description.trim() && <Description value={entry.description} />}
          </div>)}
        </div> : null;
      })}
      {skillsList(data.skills).length > 0 && <div className="cv-paper-section"><h3>Skills</h3><p className="cv-paper-skills">{skillsList(data.skills).join(" · ")}</p></div>}
      {!profileText(data) && <p className="cv-empty-paper">Start with your name and professional summary. Your CV will appear here as you type.</p>}
    </div>
  </article>;
}
// Show a small picture of a CV template
function TemplateThumbnail({ variant }: { variant: string }) {
  return <span className={`cv-mini cv-mini-${variant}`} aria-hidden="true">
    <span className="cv-mini-heading" /><span className="cv-mini-sub" />
    {[0, 1, 2].map(i => <span className="cv-mini-section" key={i}><b /><i /><i style={{ width: i === 1 ? "62%" : "82%" }} /></span>)}
  </span>;
}
// The main CV builder screen
export function CVBuilder({ data, edit, template, choose, step, change, gaps, onAnalyze, onBlank, onSample }: Props) {
  const sections = readSections(data);
  const activeStep = Math.max(0, Math.min(tabs.length - 1, step));
  const [newSkill, setNewSkill] = useState("");
  const [previewOnly, setPreviewOnly] = useState(false);
  const [notice, setNotice] = useState("");
  // Update one field of the CV
  const setField = (field: "name" | "title" | "email" | "phone" | "location" | "linkedin" | "website" | "summary" | "skills", value: string) => edit({ ...data, [field]: value });
  // Save the changed entries of a section
  const saveEntries = (kind: Kind, list: Entry[]) => {
    const entries = { ...sections, [kind]: list };
    edit({ ...data, entries, experience: serializeEntries(entries.experience), education: serializeEntries(entries.education), projects: serializeEntries(entries.projects) });
  };
  // Update one field of an entry
  const update = (kind: Kind, id: string, field: keyof Omit<Entry, "id">, value: string) =>
    saveEntries(kind, sections[kind].map(entry => entry.id === id ? { ...entry, [field]: value } : entry));
  // Add new skills to the CV
  const addSkill = (raw: string) => {
    const skills = skillsList([data.skills, raw].filter(Boolean).join(", "));
    // Ignore empty input
    if (!raw.trim()) return;
    setField("skills", skills.join(", "));
    setNewSkill("");
  };
  const completion = [
    !!data.name.trim() && !!data.email.trim(),
    !!data.summary.trim(),
    sections.experience.some(nonempty) || sections.projects.some(nonempty),
    sections.education.some(nonempty),
    skillsList(data.skills).length > 0,
  ].filter(Boolean).length;
  // Print the CV or save it as a PDF
  const exportPdf = () => {
    // A name is required before exporting
    if (!data.name.trim()) { setNotice("Add your name before exporting."); change(0); setPreviewOnly(false); return; }
    setNotice("");
    window.print();
  };
  // Download the CV as a text file
  const downloadText = () => {
    const body = profileText(data);
    // Nothing to download
    if (!body) return;
    const url = URL.createObjectURL(new Blob([body], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = (data.name.trim().replace(/[^\p{L}\p{N}\s_-]/gu, "").replace(/\s+/g, "-") || "CareerPilot") + "-CV.txt";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 500);
  };
  // Show the form for editing the entries of a section
  const entryEditor = (kind: Kind) => {
    const info = labels[kind];
    return <>
      <h3 className="cv-step-title">{info.heading}</h3>
      <p className="cv-step-hint">{info.hint}</p>
      {sections[kind].length === 0 && <div className="cv-empty-entry"><FileText /><strong>No {kind} added yet</strong><p>Use the button below to create your first entry. This section is optional unless relevant to your CV.</p></div>}
      {sections[kind].map((entry, i) => <div className="cv-entry-card" key={entry.id}>
        <div className="cv-entry-card-top"><span>{info.singular} {i + 1}</span><button type="button" className="cv-delete" aria-label={`Remove ${info.singular} ${i + 1}`} onClick={() => saveEntries(kind, sections[kind].filter(e => e.id !== entry.id))}><Trash2 /> Remove</button></div>
        <label>{info.title}<input placeholder={info.examples[0]} value={entry.title} onChange={e => update(kind, entry.id, "title", e.target.value)} /></label>
        <label>{info.subtitle}<input placeholder={info.examples[1]} value={entry.subtitle} onChange={e => update(kind, entry.id, "subtitle", e.target.value)} /></label>
        <label>{info.date}<input placeholder={info.examples[2]} value={entry.date} onChange={e => update(kind, entry.id, "date", e.target.value)} /></label>
        <label>{info.description}<textarea rows={5} placeholder={info.examples[3]} value={entry.description} onChange={e => update(kind, entry.id, "description", e.target.value)} /></label>
        <small>Paragraphs and lines starting with “- ” are supported.</small>
      </div>)}
      <button type="button" className="secondary cv-add-entry" onClick={() => saveEntries(kind, [...sections[kind], newEntry()])}><Plus /> Add {info.singular}</button>
    </>;
  };
  return <div className={`cv-builder${previewOnly ? " cv-preview-only" : ""}`}>
    <div className="cv-builder-banner">
      <div><p className="cv-overline">Career toolkit / Resume studio</p><h2>Build a CV worth reading</h2><p>Your experience, clearly presented. Choose a layout, build each section, then export a text-selectable PDF.</p></div>
      <div className="cv-completion"><span>{completion}/5 essentials ready</span><progress value={completion} max={5} /><small>Draft saved locally as you type</small></div>
    </div>
    <div className="cv-workspace">
      <section className="cv-editor">
        <div className="cv-editor-top"><div><h2>CV details</h2><small>Step {activeStep + 1} of {tabs.length}</small></div><div className="cv-draft-actions"><button className="link" onClick={onSample}>Load example</button><button className="link" onClick={onBlank}>Start blank</button></div></div>
        <AIDraft data={data} hasContent={!!profileText(data)} apply={p => { edit(p); change(0); }} />
        <div className="cv-steps" aria-label="CV sections">{tabs.map((tab, i) => <button key={tab} type="button" aria-current={activeStep === i ? "step" : undefined} className={activeStep === i ? "cv-step-active" : ""} onClick={() => change(i)}><span>{i + 1}</span>{tab}</button>)}</div>
        {activeStep === 0 && <>
          <h3 className="cv-step-title">Personal details</h3><p className="cv-step-hint">Keep contact information concise. No photo or sensitive personal identifiers are necessary.</p>
          <label>Full name<input autoComplete="name" value={data.name} placeholder="Your full name" onChange={e => setField("name", e.target.value)} /></label>
          <label>Professional title<input value={data.title} placeholder="e.g. Machine Learning Engineer" onChange={e => setField("title", e.target.value)} /></label>
          <div className="cv-form-pair"><label>Email address<input type="email" autoComplete="email" value={data.email} placeholder="you@example.com" onChange={e => setField("email", e.target.value)} /></label><label>Phone (optional)<input type="tel" autoComplete="tel" value={data.phone ?? ""} placeholder="+92 300 0000000" onChange={e => setField("phone", e.target.value)} /></label></div>
          <label>Location<input autoComplete="address-level2" value={data.location} placeholder="City, Country" onChange={e => setField("location", e.target.value)} /></label>
          <label>LinkedIn (optional)<input value={data.linkedin ?? ""} placeholder="linkedin.com/in/yourname" onChange={e => setField("linkedin", e.target.value)} /></label>
          <label>Portfolio or GitHub (optional)<input value={data.website ?? ""} placeholder="github.com/yourname" onChange={e => setField("website", e.target.value)} /></label>
          <label>Professional summary<textarea rows={5} value={data.summary} placeholder="Describe your background, strongest skills, demonstrated work, and desired role in 2–3 sentences." onChange={e => setField("summary", e.target.value)} /></label>
          <div className="cv-summary-tip"><small>{data.summary.trim().split(/\s+/).filter(Boolean).length} words</small><small>Tip: write a brief, specific paragraph. Avoid unverifiable claims.</small></div>
        </>}
        {activeStep === 1 && entryEditor("experience")}
        {activeStep === 2 && entryEditor("education")}
        {activeStep === 3 && entryEditor("projects")}
        {activeStep === 4 && <>
          <h3 className="cv-step-title">Skills & tools</h3><p className="cv-step-hint">List skills you can demonstrate. Each chip is included on the CV and in job matching.</p>
          <div className="cv-skill-input"><label>Add a skill<input value={newSkill} placeholder="e.g. Python" onChange={e => setNewSkill(e.target.value)} onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); addSkill(newSkill); } }} /></label><button className="secondary" type="button" onClick={() => addSkill(newSkill)}><Plus /> Add</button></div>
          <div className="cv-skill-list">{skillsList(data.skills).map(s => <span key={s}>{s}<button aria-label={`Remove skill ${s}`} onClick={() => setField("skills", skillsList(data.skills).filter(v => v !== s).join(", "))}>×</button></span>)}</div>
          <label>Edit skills as text<textarea value={data.skills} onChange={e => setField("skills", e.target.value)} rows={3} placeholder="Python, SQL, React" /></label>
          {gaps.length > 0 && <div className="cv-suggestion-card"><h3>Suggested by matching jobs</h3><p>Only add a suggestion if you actually know the skill.</p><div className="cv-skill-list">{gaps.filter(g => !skillsList(data.skills).some(s => s.toLowerCase() === g.skill.toLowerCase())).slice(0, 12).map(g => <button key={g.skill} className="secondary" onClick={() => addSkill(g.skill)}><Plus /> {g.skill}</button>)}</div></div>}
        </>}
        <div className="cv-editor-footer"><button className="link" disabled={activeStep === 0} onClick={() => change(activeStep - 1)}><ArrowLeft /> Back</button><button className="primary" onClick={() => activeStep < tabs.length - 1 ? change(activeStep + 1) : onAnalyze()}>{activeStep < tabs.length - 1 ? "Continue" : "Analyze CV"} <ArrowRight /></button></div>
      </section>
      <div className="cv-preview">
        <div className="cv-preview-tools"><div className="cv-preview-title"><div><span className="cv-overline">Live document</span><h2>Choose your layout</h2></div><button className="secondary cv-preview-toggle" onClick={() => setPreviewOnly(!previewOnly)}><Eye /> {previewOnly ? "Edit details" : "Focus preview"}</button></div>
          <div className="cv-template-grid" role="group" aria-label="CV templates">{templates.map(t => <button type="button" key={t.name} className={template === t.name ? "cv-template-selected" : ""} aria-pressed={template === t.name} title={t.detail} onClick={() => choose(t.name)}><TemplateThumbnail variant={t.className} /><span>{t.label}{template === t.name && <Check />}</span></button>)}</div>
          <div className="cv-download-row"><div><strong>{templates.find(t => t.name === template)?.label ?? "Modern"} template</strong><small>A4 · Selectable text</small></div><div><button type="button" className="link" disabled={!profileText(data)} onClick={downloadText}>Save TXT</button><button type="button" className="primary" onClick={exportPdf}><Download /> Print / Save PDF</button></div></div>
          {notice && <p role="status" className="cv-export-notice">{notice}</p>}
        </div>
        <ResumePreview data={data} template={template} sections={sections} />
        <p className="cv-export-tip">PDF tip: select “Save as PDF”, A4 paper, and turn off browser headers and footers. Long CVs flow naturally onto more pages.</p>
      </div>
    </div>
  </div>;
}
