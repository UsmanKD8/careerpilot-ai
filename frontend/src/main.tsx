import { useRef, useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  Send,
  LayoutDashboard,
  FilePenLine,
  ScanText,
  BriefcaseBusiness,
  ChartNoAxesColumn,
  Bookmark,
  Settings,
  Moon,
  Sun,
  ArrowRight,
  ArrowUpRight,
  X,
  Search,
  Download,
  CloudUpload,
  Check,
  ChevronRight,
  CircleCheck,
  PanelLeft,
  ListChecks,
  CalendarDays,
  Target,
  Plus,
  Circle,
  Inbox,
  CalendarCheck,
  ArrowLeft,
  SlidersHorizontal,
} from "lucide-react";
import {
  sample,
  isOldSample,
  request,
  json,
  useAnalysis,
  extract,
  checks,
  type Profile,
  type Job,
  type Status,
  type Facets,
  type JobPreferences,
  type MatchMethod,
  type WorkspaceMetadata,
  type Ranked,
  metadataRows,
} from "./api";
import { Sky } from "./Sky";
import { CVBuilder, profileText } from "./CVBuilder";
import { Preferences, preferenceLabel } from "./Preferences";
import { LiveDiscovery, type LiveJob } from "./LiveDiscovery";
import "./style.css";

const pages = [
  "Dashboard",
  "CV Builder",
  "CV Analyzer",
  "Job Matches",
  "Skill Gap",
  "Saved Jobs",
  "Settings",
  "Home",
  "Applications",
];
const icons = [
  LayoutDashboard,
  FilePenLine,
  ScanText,
  BriefcaseBusiness,
  ChartNoAxesColumn,
  Bookmark,
  Settings,
  Send,
  ListChecks,
];
// Create the link of a page
const url = (i: number) => "#" + pages[i].toLowerCase().replace(" ", "-");
// Find the current page from the address bar
const route = () =>
  Math.max(
    0,
    pages.findIndex((_, i) => url(i) === location.hash),
  );
// Store a value in the browser so it stays after a reload
function useLocal<T>(key: string, initial: T) {
  const [value, set] = useState<T>(() => {
    try {
      return JSON.parse(localStorage.getItem(key) ?? "null") ?? initial;
    } catch {
      return initial;
    }
  });
  // Save the value whenever it changes
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {
      console.warn("Storage unavailable");
    }
  }, [value, key]);
  return [value, set] as const;
}
// Show a logo for a job
function Logo({ id }: { id: string }) {
  return (
    <span
      className="logo"
      style={{
        background: ["#165e50", "#4967bf", "#7850b3", "#c05a32", "#126d84"][
          (Number(id) || 0) % 5
        ],
      }}
    >
      <BriefcaseBusiness />
    </span>
  );
}
// Show the CV score as a gauge
function Gauge({ score }: { score: number }) {
  return (
    <div className="gauge">
      <svg viewBox="0 0 240 129">
        <path
          d="M14 118a106 106 0 0 1 212 0"
          stroke="var(--line)"
          strokeWidth="17"
          fill="none"
          strokeLinecap="round"
        />
        <path
          className="draw"
          d="M14 118a106 106 0 0 1 212 0"
          pathLength="100"
          stroke="#18a878"
          strokeDasharray={score + " 101"}
          strokeWidth="17"
          fill="none"
          strokeLinecap="round"
          opacity={score ? 1 : 0}
        />
      </svg>
      <div>
        {score}
        <small>/100</small>
      </div>
    </div>
  );
}
// The CV analyzer screen
function Analyzer({
  cv,
  source,
  setSource,
  apply,
  report,
  status,
}: {
  cv: string;
  source: Source | null;
  setSource: (value: Source | null) => void;
  apply: (skills: string[]) => void;
  report: ReturnType<typeof useAnalysis>["report"];
  status: React.ReactNode;
}) {
  const value = source?.text ?? cv,
    name = source?.name ?? "Current CV";
  const [busy, load] = useState(false),
    [error, warn] = useState("");
  // Read the uploaded CV file
  async function open(file: File) {
    // Ignore a new file while one is loading
    if (busy) return;
    load(true);
    warn("");
    try {
      const t = await extract(file);
      // Show an error if the file has no text
      if (!t.trim()) throw Error("No readable text. Try a text-based PDF.");
      setSource({ text: t, name: file.name });
    } catch (e) {
      warn(e instanceof Error ? e.message : "Cannot read file.");
    } finally {
      load(false);
    }
  }
  return (
    <div className="split">
      <section>
        <div className="row">
          <h2>CV source</h2>
          <button
            className="link"
            disabled={busy}
            onClick={() => {
              setSource(null);
              warn("");
            }}
          >
            Use current CV
          </button>
        </div>
        <label
          className="upload"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            // Open the dropped file
            if (e.dataTransfer.files.length) open(e.dataTransfer.files[0]);
          }}
        >
          <CloudUpload />
          <strong>{busy ? "Reading…" : "Drop a CV here or browse"}</strong>
          <small>PDF, DOCX or TXT up to 5 MB · Processed on our server, never stored</small>
          <input
            className="sr-only"
            type="file"
            accept=".pdf,.docx,.txt"
            disabled={busy}
            onChange={(e) => {
              const f = e.target.files?.[0];
              // Open the selected file
              if (f) open(f);
              e.target.value = "";
            }}
          />
        </label>
        {error && <p role="alert">{error}</p>}
        <label>
          {name}
          <textarea
            rows={12}
            value={value}
            disabled={busy}
            onChange={(e) =>
              setSource({ name: "Edited text", text: e.target.value })
            }
          />
        </label>
        <small>{value.trim().split(/\s+/).filter(Boolean).length} words</small>
      </section>
      <section>
        <h2>CV score</h2>
        {status}
        {report && (
          <>
            <Gauge score={report.score} />
            <p className="center">Weighted checklist · Not an ATS or hiring probability</p>
            {Object.entries(report.breakdown).map(([key, check]) => (
              <div className="check" key={key}>
                {check.points >= check.maximum ? (
                  <CircleCheck />
                ) : (
                  <Circle className="warn" />
                )}
                {key}
                <strong className="ml-auto">
                  {check.points}/{check.maximum}
                </strong>
              </div>
            ))}
            <h3>Prioritized improvements</h3>
            <p>Start with the checks that have the most points available. Include only accurate experience and metrics.</p>
            {report.improvement_priorities?.length ? report.improvement_priorities.map((priority)=><div className="improvement-card" key={priority.category}><div className="row"><strong>{priority.category}</strong><em>{priority.points_available??0} points available</em></div><ul>{priority.actions?.map(action=><li key={action}>{action}</li>)}</ul></div>) : report.suggestions.map(t=><p key={t}>{t}</p>)}
            {report.missing_information?.length ? <p className="missing-info">Missing: {report.missing_information.join(", ")}</p> : null}
            <a className="primary mt-4" href={url(3)}>
              View matches <ArrowRight />
            </a>
            <h3>Detected skills</h3>
            <div className="tags">
              {report.skills.map((s) => (
                <span key={s}>{s}</span>
              ))}
              {!report.skills.length && "No matching skills yet."}
            </div>
            {report.negated_skills?.length ? <p className="missing-info">Explicitly negated and not counted: {report.negated_skills.join(", ")}</p> : null}
            {report.skill_details?.length ? <details className="evidence-details"><summary>Why these skills were detected</summary>{report.skill_details.map(skill=><div key={skill.name} className="skill-evidence"><strong>{skill.name} <small>{skill.category}</small></strong><q>{skill.evidence}</q></div>)}</details> : null}
            {report.skills.length > 0 && (
              <button
                className="secondary"
                onClick={() => apply(report.skills)}
              >
                Add skills to CV <ArrowRight />
              </button>
            )}
          </>
        )}
      </section>
    </div>
  );
}
const fields = {
  name: "Full name",
  title: "Professional title",
  email: "Email",
  location: "Location",
  summary: "Summary",
  skills: "Skills",
  experience: "Experience",
  education: "Education",
  projects: "Projects",
};
const keys = Object.keys(fields) as (keyof typeof fields)[];
const blankProfile: Profile = {name:"",title:"",email:"",location:"",summary:"",skills:"",experience:"",education:"",projects:""};
// Split the skills text into a list
function splitSkills(s: string) {
  return s
    .split(/[,;\n]/)
    .map((x) => x.trim())
    .filter(Boolean);
}
// Add new skills without repeating any
function mergeSkills(s: string, more: string[]) {
  return [
    ...new Map(
      [...splitSkills(s), ...more].map((x) => [x.toLowerCase(), x]),
    ).values(),
  ].join(", ");
}
const stages = ["Applied", "Interview", "Offer", "Closed"];
type Records = Record<string, { stage: string; note: string; date: string }>;
type Source = { name: string; text: string };
type State = { saved: string[]; custom: Job[]; records: Records };
// Load the workspace before opening the app
function Boot() {
  const [initial, set] = useState<State>(),
    [dataset, describe] = useState<Status["dataset"]>(),
    [failed, fail] = useState(false);
  // Get the saved workspace and server status once
  useEffect(() => {
    request<State>("workspace")
      .then(set)
      .catch(() => fail(true));
    request<Status>("status")
      .then((s) => describe(s.dataset))
      .catch(() => {}); // optional: only used for labels
  }, []);
  // Show a loading or error message until the data is ready
  if (!initial)
    return (
      <main className="p-8">
        {failed ? (
          <button onClick={() => location.reload()}>
            The server is not responding. Click here to reconnect.
          </button>
        ) : (
          "Opening CareerPilot…"
        )}
      </main>
    );
  return <App initial={initial} dataset={dataset} />;
}
// The main app with all pages
function App({
  initial,
  dataset,
}: {
  initial: State;
  dataset?: Status["dataset"];
}) {
  const pending = useRef("All");
  const [custom, modify] = useState(initial.custom),
    [saved, save] = useState(initial.saved),
    [records, record] = useState(initial.records);
  const [source, setSource] = useState<Source | null>(null);
  const [metadata,setMetadata]=useState<Ranked[]>([]);
  const [missingWorkspaceIds,setMissingWorkspaceIds]=useState<string[]>([]);
  // Load the details of saved jobs
  const loadMetadata=()=>request<WorkspaceMetadata>("workspace/jobs").then(meta=>{setMetadata(metadataRows(meta));setMissingWorkspaceIds(meta.missing_ids)}).catch(()=>{});
  // Load the saved job details once at the start
  useEffect(()=>{loadMetadata()},[]);
  const queue = useRef(Promise.resolve()),
    firstRender = useRef(true);
  const [sync, notify] = useState(""),
    [retrySave, again] = useState(0);
  // Save the workspace whenever it changes
  useEffect(() => {
    // Do not save on the first load
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    let active = true;
    notify("Saving…");
    queue.current = queue.current
      .then(() =>
        request("workspace", {
          ...json({ saved, custom, records }, "PUT"),
          keepalive: false,
        }),
      )
      .then(() => {
        // Clear the saving message
        if (active) notify("");
        return loadMetadata();
      })
      .catch(() => {
        // Show that saving failed
        if (active) notify("Save failed");
      });
    return () => {
      active = false;
    };
  }, [custom, saved, records, retrySave]);
  // Replace the old example CV with the new one
  useEffect(() => { if (isOldSample(data)) edit(sample); }, []);
  const [page, go] = useState(route),
    [open, toggle] = useState(false),
    [compact, collapse] = useState(false);
  const [dark, theme] = useLocal("cp.theme", false),
    [data, edit] = useLocal<Profile>("cp.profile", sample),
    [template, choose] = useLocal("cp.template", "Modern"),
    [target, select] = useLocal("cp.target", "");
  const [method,setMethod]=useLocal<MatchMethod>("cp.matchMethod","hybrid");
  const [discoveryMode,setDiscoveryMode]=useLocal<"live"|"archive">("cp.discoveryMode","live");
  const [liveSummary, setLiveSummary]=useLocal<{count:number;partial:boolean;title?:string;country?:string;kind:"employment"|"freelance";fetchedAt?:string}|null>("cp.lastLiveSearch",null);
  const [preferences, setPreferences] = useLocal<JobPreferences>("cp.preferences.v2", {});
  const [prefConfigured, configured] = useLocal("cp.preferences.configured", false);
  const [facets, setFacets] = useState<Facets>();
  const [facetsError,setFacetsError] = useState("");
  const [showPrefs, togglePrefs] = useState(false);
  // Load the options for the filter menus
  const loadFacets = () => request<Facets>("jobs/facets").then(setFacets).catch(e=>setFacetsError(e.message));
  // Load the filter options once at the start
  useEffect(()=>{loadFacets()},[]);
  // Save the new preferences and reset the filters
  function applyPreferences(next:JobPreferences) {
    setPreferences(next); configured(true); search(""); filter("All locations"); limit(false);
  }
  const [query, search] = useState(""),
    [place, filter] = useState("All locations"),
    [detail, show] = useState(""),
    [term, type] = useState(""),
    [group, stage] = useState("All"),
    [sort, order] = useState("Best match"),
    [step, change] = useState(0),
    [strong, limit] = useState(false);
  // Listen for page changes and keyboard shortcuts
  useEffect(() => {
    // Reset the screen when the page changes
    function navigate() {
      go(route());
      toggle(false);
      show("");
      search("");
      filter("All locations");
      limit(false);
      stage(pending.current);
      pending.current = "All";
      window.scrollTo(0, 0);
    }
    // Handle keyboard shortcuts
    function shortcut(e: KeyboardEvent) {
      // Ctrl+K opens the search
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        type("");
        show("search");
      }
      // Escape closes the menu
      if (e.key === "Escape") toggle(false);
    }
    window.addEventListener("hashchange", navigate);
    window.addEventListener("keydown", shortcut);
    return () => {
      window.removeEventListener("hashchange", navigate);
      window.removeEventListener("keydown", shortcut);
    };
  }, []);
  const cv = profileText(data);
  const active = source?.text ?? cv;
  const { report, list, stableList, metadataList, error, retry } = useAnalysis(active, custom, preferences, metadata, method);
  const eligible = list.filter(j=>j.is_recommendation !== false && j.matches_filters !== false && !j.id.startsWith("custom-live-"));
  const currentJobs = report ? list : stableList;
  const allJobs = [...currentJobs,...metadataList.filter(j=>!currentJobs.some(c=>c.id===j.id))].filter(j=>!j.id.startsWith("custom-") || custom.some(c=>c.id===j.id));
  const eligibleFocus = list.find(j=>j.id===target && j.matches_filters !== false) || eligible[0];
  const chosenFocus = list.find(j=>j.id===target);
  const status = report ? null : (
    <div role="status" className="my-4">
      {error ? (
        <button className="link" onClick={retry}>
          {error} · Retry
        </button>
      ) : !active.trim() ? (
        <a href={url(2)}>Enter CV text to see matches</a>
      ) : (
        "Analyzing CV…"
      )}
    </div>
  );
  const selected = allJobs.find((j) => j.id === detail),
    focus = chosenFocus && (chosenFocus.matches_filters !== false || chosenFocus.id.startsWith("custom-") || saved.includes(chosenFocus.id) || records[chosenFocus.id]) ? chosenFocus : eligibleFocus;
  const focusList = focus && !eligible.some(j=>j.id===focus.id) ? [focus,...eligible] : eligible;
  const positive = eligible.filter((j) => j.score > 0);
  const gaps = [...new Set(eligible.flatMap((j) => j.missing))]
    .map((skill) => ({
      skill,
      count: eligible.filter((j) => j.missing.includes(skill)).length,
    }))
    .sort((a, b) => b.count - a.count);
  // Add or remove a bookmark
  const bookmark = (id: string) =>
    save(old=>old.includes(id) ? old.filter((s) => s !== id) : [...old, id]);
  // Save a copy of a live job in the workspace
  function snapshotLive(j:LiveJob) {
    // Stop if the job id is not valid
    if(!j.id.startsWith("custom-live-")) {alert("Could not preserve the listing: provider ID format is invalid.");return false}
    // Stop at the limit of 100 saved listings
    if(!custom.some(c=>c.id===j.id) && custom.length>=100){alert("You have reached the 100 saved/imported listing limit. Remove an old imported listing before adding another.");return false}
    const snapshot:Job={id:j.id,title:j.title.slice(0,200),company:(j.company||"").slice(0,200),location:(j.location||"").slice(0,300),description:(j.description||"").slice(0,16000),
      skills:(j.required||[]).slice(0,150),country:j.country||undefined,remote:j.remote??undefined,experience_level:j.experience_level||undefined,employment_type:j.employment_type||undefined,
      source:j.source,source_url:j.source_url,application_url:j.application_url,published_at:j.published_at,date_kind:j.date_kind==="updated"?"updated":"published",expires_at:j.expires_at,fetched_at:j.fetched_at||null,kind:j.kind,
      salary_min:j.salary_min,salary_max:j.salary_max,currency:j.currency,salary_period:j.salary_period,salary_text:j.salary_text,eligible_locations:(Array.isArray(j.eligible_locations)?j.eligible_locations:j.eligible_locations?[j.eligible_locations]:[]).slice(0,100),eligibility_note:j.eligibility_note,timezone_restrictions:(j.timezone_restrictions||[]).filter((x):x is number=>typeof x==="number"&&Number.isFinite(x)).slice(0,100)};
    modify(old=>[snapshot,...old.filter(c=>c.id!==snapshot.id)]);
    return true;
  }
  // Save or remove a live job
  function saveLive(j:LiveJob){if(saved.includes(j.id)){bookmark(j.id);return}if(snapshotLive(j))save(old=>old.includes(j.id)?old:[...old,j.id]);}
  // Open the skill gap page for a live job
  function compareLive(j:LiveJob){if(!active.trim()){alert("Build or upload a CV before opening the skill-gap analysis.");return}if(snapshotLive(j)){select(j.id);location.hash=url(4);}}
  // Mark a live job as applied
  function trackLive(j:LiveJob){if(!records[j.id]&&!confirm("Mark this listing as applied? CareerPilot tracks your own activity only and does not submit applications."))return false;if(!snapshotLive(j))return false;record(old=>old[j.id]?old:{...old,[j.id]:{stage:"Applied",note:"",date:""}});stage("All");location.hash=url(8);return true;}
  // Allow only safe web links
  const publicUrl=(raw?:string|null)=>{try{const u=new URL(raw||"");return ["https:","http:"].includes(u.protocol)&&!u.username&&!u.password?raw||undefined:undefined}catch{return undefined}};
  const tracked = allJobs.filter((j) => records[j.id]),
    interviews = tracked.filter((j) => records[j.id].stage === "Interview");
  // Check whether a job matches the search text
  const matches = (j: (typeof list)[number], q: string) =>
    [j.title, j.company, j.location, ...j.skills]
      .join(" ")
      .toLowerCase()
      .includes(q.trim().toLowerCase());
  const filtered = (page===5 ? allJobs : eligible).filter(
    (j) =>
      (page !== 5 || saved.includes(j.id)) &&
      (place === "All locations" || place === j.location) &&
      matches(j, query) &&
      (!strong || j.score >= 60),
  );
  // Sort the jobs by title
  if (sort === "Title A–Z")
    filtered.sort((a, b) => a.title.localeCompare(b.title));
  // Show a list of jobs
  const jobList = (items: typeof list) => (
    <div>
      {items.map((j) => (
        <div key={j.id} className="job">
          <button onClick={() => show(j.id)}>
            <Logo id={j.id} />
            <span className="grow text-left">
              <strong>{j.title}</strong>
              <small>
                {[j.company,j.location!=="Unspecified"?j.location:"",j.remote===true?"Remote":j.remote===false?"Non-remote":"", j.country && !j.location.includes(j.country)?j.country:""].filter(Boolean).join(" · ") || "Location and employer not stated"}
              </small>
              <span className="job-meta">{j.id.startsWith("custom-live-")?"Saved live-source snapshot · "+(j.source||"Provider unknown"):j.id.startsWith("custom-")?"Your imported posting":"Historical archive"}{j.experience_level?" · "+j.experience_level.replaceAll("_"," "):""}{j.matches_filters===false&&!j.id.startsWith("custom-live-")?" · Outside current preferences":""}</span>
              <small>{j.skills.slice(0,4).join(" · ")}              </small>
            </span>
            <em className={j.score < 60 ? "neutral" : ""}>{j.unscored?"Not scored":j.score+"% match"}</em>
          </button>
          <button
            className="icon"
            aria-label={(saved.includes(j.id) ? "Unsave " : "Save ") + j.title}
            onClick={() => bookmark(j.id)}
          >
            <Bookmark className={saved.includes(j.id) ? "filled" : ""} />
          </button>
        </div>
      ))}
      {!items.length && (
        <div className="empty">
          <Inbox />
          <h3>
            {page === 5 && !saved.length
              ? "No bookmarks yet"
              : "No roles match these filters"}
          </h3>
          <div className="actions">
            {page===3 && <button className="secondary" onClick={()=>applyPreferences({})}>Clear search preferences</button>}
            <button className="primary" onClick={()=>show("add")}><Plus/> Compare a current job</button>
          </div>
        </div>
      )}
    </div>
  );
  const brand = (
    <a className="brand" href={url(7)}>
      <svg viewBox="0 0 40 40">
        <path fill="#0a8061" d="M1 16L39 2 24 39l-7-14L32 9 13 22Z" />
        <path fill="#ee8844" d="M12 26l-3 11 10-6Z" />
      </svg>
      <span>CareerPilot</span>
      <sup>AI</sup>
    </a>
  );
  const first = data.name.trim().split(" ")[0] || "there";
  const avatar = (
    <a href={url(6)} className="avatar" aria-label="Open profile">
      {data.name
        .trim()
        .split(/\s+/)
        .slice(0, 2)
        .map((s) => s[0])
        .join("")
        .toUpperCase() || "?"}
    </a>
  );
  // Show one menu link
  const nav = (i: number) => {
    const Icon = icons[i];
    return (
      <a
        key={i}
        title={pages[i]}
        href={url(i)}
        onClick={() => {
          toggle(false);
          show("");
        }}
        className={page === i ? "active" : ""}
      >
        <Icon />
        <span>{pages[i]}</span>
        {i === 5 && <small>{saved.length}</small>}
      </a>
    );
  };
  const hero = (
    <div className="hero">
      <Sky />
      <div className="intro">
        <div className="date">
          <CalendarDays />
          {new Date().toLocaleDateString("en-US", {
            weekday: "long",
            month: "long",
            day: "numeric",
          })}
        </div>
        <h1>
          {page === 7 ? (
            "Find your next role."
          ) : (
            <>
              Welcome back, <span>{first}!</span>
            </>
          )}
        </h1>
        <p>
          {page === 7 ? (
            "Build your CV and discover jobs that fit your skills."
          ) : report ? (
            <>
              You have{" "}
              <strong>
                {eligible.filter((j) => j.score >= 60).length} strong{" "}
                {eligible.filter((j) => j.score >= 60).length === 1
                  ? "match"
                  : "matches"}
              </strong>{" "}
              in the historical archive for the current search preferences.
            </>
          ) : "Build or upload a CV to get personalized, explainable recommendations."}
        </p>
        <div className="actions">
          <a className="primary" href={url(page === 7 ? 0 : 3)}>
            {page === 7 ? "Open dashboard" : "Explore jobs"}
            <ArrowRight />
          </a>
          <a className="secondary" href={url(1)}>
            <FilePenLine /> {page === 7 ? "Build CV" : "Edit CV"}
          </a>
        </div>
      </div>
    </div>
  );
  // Show input boxes for some CV fields
  const editor = (subset: (keyof typeof fields)[]) => (
    <div className="inputs">
      {subset.map((k) => {
        const Input = keys.indexOf(k) < 4 ? "input" : "textarea";
        return (
          <label key={k}>
            {fields[k]}
            {k === "skills" && " (comma-separated)"}
            <Input
              value={data[k]}
              rows={k === "experience" ? 6 : 4}
              onChange={(e) => edit({ ...data, [k]: e.target.value })}
            />
          </label>
        );
      })}
    </div>
  );
  // Open the CV section that needs the most improvement
  const nextStep = () => {
    setSource(null);
    // Open the builder tab that belongs to the weakest check (the first suggestion comes from it).
    const weakest = report?.improvement_priorities?.[0]?.category ?? "";
    change(
      /contact|summary/i.test(weakest)
        ? 0
        : /education/i.test(weakest)
          ? 2
          : /skills/i.test(weakest)
            ? 4
            : /project/i.test(weakest) ? 3 : 1,
    );
  };
  const finder = (
    <button
      className="finder"
      aria-label="Open search"
      onClick={() => {
        type("");
        show("search");
      }}
    >
      <Search />
      <span>Search jobs, pages...</span>
      <kbd>Ctrl K</kbd>
    </button>
  );
  // Update the tracking details of a job
  function update(id: string, patch: Partial<Records[string]>) {
    record({
      ...records,
      [id]: {
        ...({ stage: "Applied", date: "", note: "" } as Partial<
          Records[string]
        >),
        ...records[id],
        ...patch,
      },
    });
  }
  return (
    <div
      className={
        "app " +
        (dark ? "dark " : "") +
        (open ? "open " : "") +
        (compact ? "compact" : "")
      }
    >
      {open && (
        <button
          className="shade"
          aria-label="Close navigation"
          onClick={() => toggle(false)}
        />
      )}
      {page !== 7 && (
        <aside>
          {brand}
          <nav>
            <small>Workspace</small>
            {[0, 1, 2].map(nav)}
            <small>Job search</small>
            {[3, 4, 5, 8].map(nav)}
          </nav>
          <div className="grow" />
          <div className="goal">
            <div className="row">
              <Target />
              Profile setup <b>{keys.filter((k) => data[k].trim()).length}/9</b>
            </div>
            <progress
              max="9"
              value={keys.filter((k) => data[k].trim()).length}
            />
            <a href={url(1)} className="link">
              Review CV <ArrowRight />
            </a>
          </div>
          <nav className="bottom">{nav(6)}</nav>
          <div className="user">
            {avatar}
            <a href={url(6)}>
              {data.name || "Your profile"}
              <small>{data.title}</small>
            </a>
          </div>
        </aside>
      )}
      <main className={page === 7 ? "landing" : ""}>
        <header>
          {page === 7 ? (
            brand
          ) : (
            <>
              <button
                className="icon"
                aria-label="Toggle navigation"
                onClick={() =>
                  innerWidth <= 850 ? toggle(!open) : collapse(!compact)
                }
              >
                <PanelLeft />
              </button>
              <strong>{pages[page]}</strong>
            </>
          )}
          <div className="grow" />
          {finder}
          <button
            className="icon"
            aria-label="Toggle theme"
            onClick={() => theme(!dark)}
          >
            {dark ? <Sun /> : <Moon />}
          </button>
          {avatar}
        </header>
        <div className="content" key={page}>
          {sync && (
            <button className="link" onClick={() => again((n) => n + 1)}>
              {sync}
              {sync === "Save failed" ? " · Retry" : ""}
            </button>
          )}
          {source && page !== 2 && (
            <div className="row mb-4">
              <small>Matching from {source.name} · This session only</small>
              <button className="link" onClick={() => setSource(null)}>
                Use builder CV
              </button>
            </div>
          )}
          {!source && (data.email === sample.email || data.email === "rayyan@example.com") && <p className="lab-tag" role="note">EXAMPLE CV · Placeholder profile for demonstration. Edit before real use.</p>}
          {(page===0 || page===4 || (page===3 && discoveryMode==="archive")) && status}
          {(page === 7 || page === 0) && hero}
          {page===0 && !prefConfigured && <Preferences first value={preferences} onApply={applyPreferences} facets={facets}/>}
          {page===0 && <div className="live-dashboard-card"><div><span className="eyebrow">LIVE DISCOVERY</span><h2>{liveSummary?liveSummary.count.toLocaleString()+" fetched "+(liveSummary.kind==="freelance"?"freelance listings":"job listings"):"Search current opportunities"}</h2><p>{liveSummary?[(liveSummary.title||"Any role"),(liveSummary.country||"Any location"),liveSummary.fetchedAt?"Observed "+new Date(liveSummary.fetchedAt).toLocaleString():"",liveSummary.partial?"Partial/capped provider coverage":"Fetched, deduplicated provider results"].filter(Boolean).join(" · "):"Use connected public feeds to discover up-to-date jobs and freelance projects; archive results remain separate."}</p></div><a className="primary" href={url(3)} onClick={()=>setDiscoveryMode("live")}>Discover live jobs <ArrowRight/></a></div>}
          {page===0 && prefConfigured && <div className="search-summary"><div><span className="eyebrow">YOUR SEARCH</span><strong>{preferenceLabel(preferences)}</strong><small>Historical posting archive, not live availability</small></div><a className="secondary" href={url(3)}>Edit search <ArrowRight/></a></div>}
          {page===0 && !active.trim() && <div className="welcome-card"><h2>Start your career workspace</h2><p>Create your CV or analyze an existing document before ranking jobs.</p><div className="actions"><a className="primary" href={url(1)}>Build CV <ArrowRight/></a><a className="secondary" href={url(2)}>Upload CV</a></div></div>}
          {page === 7 && (
            <div className="launch">
              {[1, 2, 3, 8].map((i, n) => {
                const Icon = icons[i];
                return (
                  <a href={url(i)} key={i}>
                    <Icon />
                    <h2>{pages[i]}</h2>
                    <p>
                      {
                        [
                          "Choose a layout and export a PDF.",
                          "Check your CV against a weighted checklist.",
                          "Compare your skills with job postings.",
                          "Keep notes and follow-up dates.",
                        ][n]
                      }
                    </p>
                    <ArrowUpRight />
                  </a>
                );
              })}
            </div>
          )}
          {page === 0 && report && (
            <>
              <section className="stats">
                {[3, 5, 8, 8].map((i, n) => {
                  const Icon = [
                    BriefcaseBusiness,
                    Bookmark,
                    Send,
                    CalendarCheck,
                  ][n];
                  return (
                    <a
                      key={n}
                      href={url(i)}
                      onClick={() => {
                        // Show only interviews when this card is clicked
                        if (n === 3) pending.current = "Interview";
                      }}
                    >
                      <i>
                        <Icon />
                      </i>
                      <div>
                        <small>
                          {
                            [
                              "Ranked archive roles",
                              "Saved jobs",
                              "Applications",
                              "Interviews",
                            ][n]
                          }
                        </small>
                        <strong>
                          {
                            [
                              positive.length,
                              saved.length,
                              tracked.length,
                              interviews.length,
                            ][n]
                          }
                        </strong>
                      </div>
                      <ArrowUpRight />
                    </a>
                  );
                })}
              </section>
              <div className="columns">
                <section className="topjobs">
                  <div className="row">
                    <h2>Top archive matches</h2>
                    <a className="link" href={url(3)}>
                      View all <ArrowRight />
                    </a>
                  </div>
                  {positive.length ? (
                    jobList(positive.slice(0, 4))
                  ) : (
                    <p>
                      No matching roles. Add relevant skills or explore all
                      jobs.
                    </p>
                  )}
                </section>
                <section className="health">
                  <div className="row">
                    <h2>CV score</h2>
                    <a className="link" href={url(2)}>
                      Details <ArrowRight />
                    </a>
                  </div>
                  <Gauge score={report.score} />
                  <div className="center">
                    <em>
                      {checks(report).passed} of {checks(report).total} checks
                      passed
                    </em>
                    <p>
                      {report?.suggestions[0] ||
                        "All checks passed. Review your CV for your next role."}
                    </p>
                  </div>
                  <a className="secondary" href={url(1)} onClick={nextStep}>
                    {report?.suggestions.length ? "Improve CV" : "Review CV"}
                    <ArrowRight />
                  </a>
                </section>
                <section>
                  <div className="row">
                    <h2>Applications</h2>
                    <a className="link" href={url(8)}>
                      Open tracker <ArrowRight />
                    </a>
                  </div>
                  {tracked.slice(0, 3).map((j) => (
                    <button
                      className="track"
                      key={j.id}
                      onClick={() => show(j.id)}
                    >
                      <Logo id={j.id} />
                      <strong>{j.title}</strong>
                      <em>{records[j.id].stage}</em>
                    </button>
                  ))}
                  {!tracked.length && <p>Track a job from its detail view.</p>}
                </section>
                <section>
                  <h2>Skills to learn</h2>
                  {gaps.slice(0, 3).map((g) => (
                    <div className="bar" key={g.skill}>
                      <div className="row">
                        {g.skill}
                        <small>
                          {g.count} of {eligible.length} results
                        </small>
                      </div>
                      <progress max={eligible.length} value={g.count} />
                    </div>
                  ))}
                  {!gaps.length && <p>{eligible.length?"No missing skills detected in these results.":"No eligible roles for this search."}</p>}
                  <a className="link" href={url(4)}>
                    Compare skills <ArrowRight />
                  </a>
                </section>
              </div>
            </>
          )}

          {page === 1 && <CVBuilder data={data} edit={(p)=>{edit(p);setSource(null)}} template={template} choose={choose} step={step} change={change} gaps={gaps} onAnalyze={()=>{setSource(null);location.hash=url(2)}} onBlank={()=>{if(!profileText(data)||confirm("Start a blank CV? This replaces your current draft.")){edit(blankProfile);setSource(null);change(0)}}} onSample={()=>{if(!profileText(data)||confirm("Load the fictional example CV? This replaces your current draft.")){edit(sample);setSource(null);change(0)}}}/>}
          {page === 2 && (
            <Analyzer
              cv={cv}
              source={source}
              setSource={setSource}
              report={report}
              status={status}
              apply={(skills) => {
                // Ask before adding the detected skills
                if(!confirm("Only add skills you personally have. Add the detected skills to your editable CV?")) return;
                setSource(null);
                edit({ ...data, skills: mergeSkills(data.skills, skills) });
                change(4);
                location.hash = url(1);
              }}
            />
          )}
          {page===3 && <div className="discovery-switch"><button className={discoveryMode==="live"?"active":""} aria-pressed={discoveryMode==="live"} onClick={()=>setDiscoveryMode("live")}><BriefcaseBusiness/> Live discovery <small>Current provider feeds</small></button><button className={discoveryMode==="archive"?"active":""} aria-pressed={discoveryMode==="archive"} onClick={()=>setDiscoveryMode("archive")}><Inbox/> Historical archive <small>Local matching dataset</small></button><button className="secondary" onClick={()=>show("add")}><Plus/> Add posting manually</button></div>}
          {page===3 && discoveryMode==="live" && <LiveDiscovery preferences={preferences} text={active} saved={saved} onSave={saveLive} onCompare={compareLive} onTrack={trackLive} onSummary={setLiveSummary} onPreferences={applyPreferences}/>}
          {((page === 3 && discoveryMode==="archive") || page === 5) && (
            <section>
              {page === 3 && <>
                <div className="row mb-5"><div><span className="eyebrow">DISCOVER & COMPARE</span><h2>Historical job archive</h2><p className="subtle">Rank historical postings against your CV. Current feed listings are kept separate in Live discovery.</p></div><button className="primary" onClick={()=>show("add")}><Plus/> Add current job</button></div>
                <div className="search-summary"><div><strong>{preferenceLabel(preferences)}</strong><small>{report?.candidate_jobs!==undefined ? report.candidate_jobs.toLocaleString()+" eligible archive postings before ranking" : "Set a preferred location and target role."}</small></div><button className="secondary" onClick={()=>togglePrefs(!showPrefs)}><SlidersHorizontal/>{showPrefs?"Hide":"Edit"} preferences</button></div>
                {(showPrefs || !prefConfigured) && <Preferences key={JSON.stringify(preferences)} value={preferences} onApply={applyPreferences} facets={facets}/>}
                <div className="match-method"><label>Match model<select value={method} onChange={e=>setMethod(e.target.value as MatchMethod)}><option value="hybrid">Hybrid · skills + TF-IDF (recommended)</option><option value="tfidf">TF-IDF · text similarity</option><option value="semantic">Semantic hybrid · MiniLM + skills</option></select></label><small>{method==="semantic"?"Local MiniLM model compares meaning plus words and skills. First run can take several seconds; fallback is disclosed.":method==="tfidf"?"Text similarity alone, without skill-coverage weighting.":"40% skill score (rare skills count more) + 60% text score; transparent and fast."}</small>{report?.note && <p role="status">{report.note}</p>}</div>
                {facetsError && <p role="alert">Could not load archive coverage. <button onClick={()=>{setFacetsError("");loadFacets()}} className="link">Retry</button></p>}
              </>}
              {page===5 && missingWorkspaceIds.some(id=>saved.includes(id)) && <p className="missing-info">Some bookmarked postings are no longer in the imported dataset; their IDs are retained.</p>}
              {page===5 && <div className="row mb-5"><div><h2>Saved jobs</h2><p>Bookmarks remain available even if your search preferences change.</p></div><a className="secondary" href={url(3)}>Explore roles <ArrowRight/></a></div>}
              <div className="filters">
                <label>
                  <Search />
                  <input
                    aria-label="Search jobs"
                    placeholder="Filter displayed results"
                    value={query}
                    onChange={(e) => search(e.target.value)}
                  />
                </label>
                <select
                  aria-label="Location"
                  value={place}
                  onChange={(e) => filter(e.target.value)}
                >
                  {[
                    "All locations",
                    ...new Set((page===5?allJobs:eligible).map((j) => j.location)),
                  ].map((l) => (
                    <option key={l}>{l}</option>
                  ))}
                </select>
                <select
                  aria-label="Sort by"
                  value={sort}
                  onChange={(e) => order(e.target.value)}
                >
                  <option>Best match</option>
                  <option>Title A–Z</option>
                </select>
              </div>
              <div className="row toolbar">
                <small>
                  {filtered.length} {filtered.length === 1 ? "role" : "roles"}
                  {page===3 && report?.candidate_jobs!==undefined ? " · ranked from "+report.candidate_jobs.toLocaleString()+" eligible archive postings" : ""}
                </small>
                <button
                  className={strong ? "primary" : "secondary"}
                  aria-pressed={strong}
                  onClick={() => limit(!strong)}
                >
                  <SlidersHorizontal />
                  60%+ match
                </button>
              </div>
              {page===3 && report && report.candidate_jobs===0 && <div className="empty-search"><h3>No eligible archive postings</h3><p>Our local archive has limited country and work-arrangement coverage. This does not mean no jobs exist in your chosen location. Broaden the preferences or paste a current posting to compare against your CV.</p>{!filtered.length && <div className="actions mt-4"><button className="secondary" onClick={()=>applyPreferences({})}>Clear search preferences</button><button className="primary" onClick={()=>show("add")}><Plus/> Compare a current job</button></div>}</div>}
              {!report && page===3 ? null : page===3 && report?.candidate_jobs===0 && !filtered.length ? null : jobList(filtered)}
              {page===3 && custom.some(j=>!j.id.startsWith("custom-live-") && allJobs.some(r=>r.id===j.id && r.matches_filters===false)) && <div className="mt-4"><h3>Your imported jobs outside search preferences</h3>{jobList(allJobs.filter(j=>j.id.startsWith("custom-") && !j.id.startsWith("custom-live-") && j.matches_filters===false))}</div>}
            </section>
          )}
          {page === 4 && focus && (
            <div className="split">
              <section>
                <h2>Compare your skills</h2>
                {focus.id.startsWith("custom-live-") ? <p className="lab-tag">SOURCE SNAPSHOT · {focus.source||"Public provider"}. Local comparison; verify availability on the original listing.</p> : focus.matches_filters===false && <p className="lab-tag">This saved or imported role is outside current search preferences.</p>}
                <label>
                  Target role
                  <select
                    value={focus.id}
                    onChange={(e) => select(e.target.value)}
                  >
                    {focusList.map((j) => (
                      <option key={j.id} value={j.id}>
                        {[j.title, j.label].filter(Boolean).join(" · ")}
                      </option>
                    ))}
                  </select>
                </label>
                <Gauge score={Math.round(focus.score)} />
                <p className="center">Matching algorithm: {focus.method?.toUpperCase() || "HYBRID"}{focus.semantic_pct!==undefined ? " · Semantic similarity "+focus.semantic_pct+"%" : ""}</p>
                <p className="center">
                  Skill score {focus.skill_pct ?? focus.coverage_pct}% × 0.40 + text score{" "}
                  {focus.text_pct ?? focus.similarity_pct}% × 0.60
                </p>
                <p className="center">
                  {focus.skills.length - focus.missing.length} of{" "}
                  {focus.skills.length} required skills in your CV
                </p>
                {focus.skills.map((s) => (
                  <div className="row skill" key={s}>
                    {s}
                    {focus.missing.includes(s) ? (
                      <small>Missing</small>
                    ) : (
                      <CircleCheck />
                    )}
                  </div>
                ))}
              </section>
              <section>
                <h2>Learning plan</h2>
                <p>
                  Practice skills not detected for {focus.title}. Check off a
                  project when you finish it.
                </p>
                {focus.missing.map((s) => (
                  <Practice key={s} skill={s} />
                ))}
                {!focus.missing.length && (
                  <p>All required skills are listed on your CV.</p>
                )}
                <a className="link" href={url(1)} onClick={() => change(4)}>
                  Update CV skills <ArrowRight />
                </a>
              </section>
            </div>
          )}
          {page===4 && !focus && report && <section className="center"><h2>No role selected</h2><p>Change search preferences or compare a current posting to build a learning plan.</p><a className="primary" href={url(3)}>Find roles <ArrowRight/></a></section>}
          {page === 4 && focus && <AILab key={focus.id + ":" + active + ":"+JSON.stringify(preferences)+":"+method} text={active} jobId={focus.id} title={focus.title} missing={focus.missing} custom={custom.some(j => j.id === focus.id)} filters={preferences} method={focus.method||method} />}
          {page === 4 && focus && <CareerWorkshop key={focus.id + ":" + active} text={active} jobId={focus.id} title={focus.title} missing={focus.missing} custom={custom.some(j => j.id === focus.id)} description={focus.description} company={focus.company} />}
          {page === 6 && (
            <div className="split">
              <section>
                <h2>Profile details</h2>
                {editor(keys.slice(0, 4))}
                <small>Changes also update your CV on this device.</small>
                <a className="link mt-4" href={url(1)} onClick={()=>change(0)}>Edit summary, phone, links and CV details <ArrowRight/></a>
              </section>
              <section>
                <h2>Workspace preferences</h2>
                <button className="secondary mt-5" onClick={() => theme(!dark)}>
                  Switch to {dark ? "light" : "dark"} mode
                </button>
                <h3>Demo workspace</h3>
                <p>
                  The starter CV is an example.{" "}
                  Live discovery fetches public listing metadata only after you search; CV text goes only to the CareerPilot server for analysis and is not stored, unless you choose AI drafting, which sends your notes to Google Gemini.{" "}
                  {dataset
                    ? dataset.is_sample
                      ? `The ${dataset.jobs} roles are fictional samples.`
                      : `Jobs come from ${dataset.jobs.toLocaleString()} postings in a public dataset (${dataset.sources[0] ?? "source not recorded"}), not live vacancies.`
                    : ""}{" "}
                  Restoring the demo keeps custom jobs. Bookmarks, applications
                  and custom jobs are saved in local SQLite. Your builder draft
                  stays in this browser.
                </p>
                <button
                  className="link"
                  onClick={() => {
                    // Ask before resetting everything to demo data
                    if (
                      confirm(
                        "Replace your CV, saved jobs, learning progress and applications with demo data?",
                      )
                    ) {
                      edit(sample);
                      save([]);
                      setSource(null);
                      record({});
                      choose("Modern");
                      select("");
                      setPreferences({});
                      setMethod("hybrid");
                      setDiscoveryMode("live");
                      setLiveSummary(null);
                      configured(false);
                      for (const key of Object.keys(localStorage))
                        // Delete only the saved learning progress
                        if (key.startsWith("cp.learn."))
                          localStorage.removeItem(key);
                      location.hash = url(0);
                    }
                  }}
                >
                  Restore demo data
                </button>
              </section>
            </div>
          )}
          {page === 6 && <Preferences key={JSON.stringify(preferences)} value={preferences} onApply={applyPreferences} facets={facets}/>}
          {page === 8 && (
            <section>
              <div className="row">
                <h2>Application tracker</h2>
                <a className="link" href={url(3)}>
                  <Plus /> Find roles
                </a>
              </div>
              {missingWorkspaceIds.some(id=>records[id]) && <p className="missing-info">Some tracked postings are no longer in the imported dataset; their records are retained.</p>}
              <p>
                Update your stage, notes and follow-up dates. Tracking a role
                won’t submit an application. Your records stay available when search preferences change.
              </p>
              <div className="tabs">
                {["All", ...stages].map((g) => (
                  <button
                    className={group === g ? "on" : ""}
                    key={g}
                    onClick={() => stage(g)}
                  >
                    {g} (
                    {
                      tracked.filter(
                        (j) => g === "All" || records[j.id].stage === g,
                      ).length
                    }
                    )
                  </button>
                ))}
              </div>
              {tracked
                .filter((j) => group === "All" || records[j.id].stage === group)
                .map((j) => (
                  <div className="entry" key={j.id}>
                    <button onClick={() => show(j.id)}>
                      <Logo id={j.id} />
                      <span className="text-left">
                        <strong>{j.title}</strong>
                        <small>{j.label}</small>
                        {records[j.id].date && records[j.id].date <= new Date().toLocaleDateString("en-CA") && records[j.id].stage!=="Closed" && <small className="due-date">Follow-up due {records[j.id].date}</small>}
                      </span>
                    </button>
                    <label>
                      Stage
                      <select
                        value={records[j.id].stage}
                        onChange={(e) =>
                          update(j.id, { stage: e.target.value })
                        }
                      >
                        {stages.map((s) => (
                          <option key={s}>{s}</option>
                        ))}
                      </select>
                    </label>
                    <label>
                      Follow up
                      <input
                        type="date"
                        value={records[j.id].date}
                        onChange={(e) => update(j.id, { date: e.target.value })}
                      />
                    </label>
                    <label>
                      Notes
                      <input
                        value={records[j.id].note}
                        maxLength={10000}
                        placeholder="Add a note…"
                        onChange={(e) => update(j.id, { note: e.target.value })}
                      />
                    </label>
                    <button
                      className="icon"
                      aria-label={"Stop tracking " + j.title}
                      onClick={() => {
                        // Ask before removing an application
                        if (confirm("Remove this application and its notes?")) {
                          const copy = { ...records };
                          delete copy[j.id];
                          record(copy);
                        }
                      }}
                    >
                      <X />
                    </button>
                  </div>
                ))}
              {!tracked.some(
                (j) => group === "All" || records[j.id].stage === group,
              ) && <p>No applications at this stage yet.</p>}
            </section>
          )}
        </div>
      </main>
      {detail && (detail === "search" || detail === "add" || selected || custom.some(j=>j.id===detail)) && (
        <dialog
          key={detail}
          ref={(el) => {
            // Open the dialog if it is closed
            if (el && !el.open) el.showModal();
          }}
          onCancel={() => show("")}
          onClick={(e) => {
            // Close the dialog when the background is clicked
            if (e.target === e.currentTarget) show("");
          }}
        >
          <div className="modal">
            <div className="row">
              {selected ? (
                <Logo id={selected.id} />
              ) : (
                <h2>{detail === "add" ? "Compare a job" : "Quick search"}</h2>
              )}
              <button
                aria-label="Close"
                className="icon"
                onClick={() => show("")}
              >
                <X />
              </button>
            </div>
            {detail === "add" ? (
              <NewRole
                add={(j) => {
                  modify([j, ...custom]);
                  show(j.id);
                  filter("All locations");
                  search("");
                  limit(false);
                }}
              />
            ) : !selected && custom.some(j=>j.id===detail) ? <p role="status">{error ? "Unable to score imported job. "+error : "Comparing this posting against your CV…"}</p> : selected ? (
              <>
                <h2>{selected.title}</h2>
                <p>
                  {selected.label}
                  {!selected.id.startsWith("custom-") &&
                    (dataset?.is_sample
                      ? " · Fictional sample role"
                      : " · Historical dataset posting, not a live vacancy")}
                </p>
                {selected.id.startsWith("custom-live-") && <div className="live-snapshot-note"><strong>{selected.kind==="freelance"?"Freelance project":"Employment posting"} · {selected.source||"Public provider"}</strong><small>Saved listing snapshot{selected.fetched_at?" · "+new Date(selected.fetched_at).toLocaleString():""}. Availability may change; verify on the provider before applying.</small>{selected.published_at && <small>Provider {selected.date_kind==="updated"?"updated":"posted"}: {new Date(selected.published_at).toLocaleDateString()}</small>}{selected.salary_text&&<small>Provider compensation: {selected.salary_text}</small>}{selected.eligible_locations?.length ? <small>Reported eligible locations: {selected.eligible_locations.join(", ")}</small> : null}{selected.eligibility_note && <small>{selected.eligibility_note}</small>}{selected.timezone_restrictions?.length ? <small>Provider UTC offsets: {selected.timezone_restrictions.join(", ")}</small>:null}{publicUrl(selected.application_url) && <a className="primary" href={publicUrl(selected.application_url)} target="_blank" rel="noopener noreferrer">Open original listing <ArrowUpRight/></a>}{publicUrl(selected.source_url) && selected.source_url!==selected.application_url && <a className="link" href={publicUrl(selected.source_url)} target="_blank" rel="noopener noreferrer">Source attribution <ArrowUpRight/></a>}</div>}
                <div className="posting-facts"><span>Location <b>{selected.location}</b></span><span>Work arrangement <b>{selected.remote===true?"Remote":selected.remote===false?"Non-remote":"Unknown"}</b></span><span>Type <b>{selected.employment_type?.replaceAll("_"," ")||"Not stated"}</b></span><span>Level <b>{selected.experience_level||"Not stated"}</b></span></div>
                <h3>Posting description</h3><p className="description">{selected.description}</p>
                {selected.matches_filters===false && !selected.id.startsWith("custom-live-") && <p className="lab-tag">Outside current search preferences. Saved or imported for reference.</p>}
                {selected.unscored ? <p className="missing-info">No current CV match has been calculated. Create or upload a CV to score this posting.</p> : <>
                <h3>{selected.score}% match</h3>
                <p>
                  {selected.explanation ||
                    `40% skill score (${selected.skill_pct ?? selected.coverage_pct}%) + 60% text score (${selected.text_pct ?? selected.similarity_pct}%).`}{" "}
                  This score compares text and skills, not hiring likelihood.
                </p>
                {list.some(
                  (j) => j.cluster === selected.cluster && j.id !== selected.id,
                ) && (
                  <>
                    <h3>Related roles · K-Means</h3>
                    {list
                      .filter(
                        (j) =>
                          j.cluster === selected.cluster &&
                          j.id !== selected.id,
                      )
                      .slice(0, 3)
                      .map((j) => (
                        <button
                          key={j.id}
                          className="link"
                          onClick={() => show(j.id)}
                        >
                          {j.title}
                          <ChevronRight />
                        </button>
                      ))}
                  </>
                )}
                <p>
                  {selected.skills.length - selected.missing.length} of{" "}
                  {selected.skills.length} required skills in your CV
                </p>
                <div className="tags">
                  {selected.skills.map((s) => (
                    <span
                      className={selected.missing.includes(s) ? "missing" : ""}
                      key={s}
                    >
                      {selected.missing.includes(s) ? (
                        "Not detected · "
                      ) : (
                        <Check />
                      )}
                      {s}
                    </span>
                  ))}
                </div>
                </>}
                <div className="actions">
                  <button
                    className="primary"
                    onClick={() => {
                      // Ask before marking the job as applied
                      if (!records[selected.id] && !confirm("Mark this role as applied? CareerPilot will only record your status and will not submit an application.")) return;
                      // Start tracking the job if it is not tracked yet
                      if (!records[selected.id]) update(selected.id, {});
                      show("");
                      stage("All");
                      location.hash = url(8);
                    }}
                  >
                    {records[selected.id]
                      ? "Open tracker"
                      : "Mark as applied & track"}
                  </button>
                  <button
                    className="secondary"
                    onClick={() => bookmark(selected.id)}
                  >
                    {saved.includes(selected.id) ? "Unsave" : "Save job"}
                  </button>
                  {!selected.unscored && <a
                    className="link"
                    href={url(4)}
                    onClick={() => {
                      select(selected.id);
                      show("");
                    }}
                  >
                    Skill gap <ArrowRight />
                  </a>}
                  {selected.id.startsWith("custom-") && (
                    <button
                      className="link"
                      onClick={() => {
                        // Ask before removing the job
                        if (
                          confirm(
                            "Remove this job, its bookmark and tracking notes?",
                          )
                        ) {
                          modify(custom.filter((j) => j.id !== selected.id));
                          save(saved.filter((id) => id !== selected.id));
                          const copy = { ...records };
                          delete copy[selected.id];
                          record(copy);
                          // Clear the target if this job was selected
                          if (target === selected.id) select("");
                          filter("All locations");
                          show("");
                        }
                      }}
                    >
                      Remove job
                    </button>
                  )}
                </div>
              </>
            ) : (
              <>
                <input
                  autoFocus
                  ref={(el) => el?.focus()}
                  placeholder="Search jobs or pages"
                  value={term}
                  onChange={(e) => type(e.target.value)}
                />
                <div className="results">
                  {pages.map(
                    (p, i) =>
                      p.toLowerCase().includes(term.toLowerCase()) && nav(i),
                  )}
                  {list
                    .filter((j) => matches(j, term))
                    .map((j) => (
                      <button key={j.id} onClick={() => show(j.id)}>
                        <Logo id={j.id} />
                        {[j.title, j.label].filter(Boolean).join(" · ")}
                      </button>
                    ))}
                  {!pages.some((p) =>
                    p.toLowerCase().includes(term.toLowerCase()),
                  ) &&
                    !list.some((j) => matches(j, term)) && (
                      <p>No matching jobs or pages.</p>
                    )}
                </div>
              </>
            )}
          </div>
        </dialog>
      )}
    </div>
  );
}
const tasks: Record<string, string> = {
  "Next.js":
    "Build a job detail page with a dynamic route and a loading state.",
  "Node.js": "Create a small job search API with input validation.",
  GraphQL: "Query jobs and their required skills in a single request.",
  Docker: "Containerize your API and document how to start it.",
  Python: "Write a script to extract distinct skills from a CSV.",
  SQL: "Rank job openings by skill using a join and GROUP BY.",
  React: "Create a reusable job card with a bookmark toggle.",
  TypeScript: "Define typed job responses and handle invalid data.",
  JavaScript: "Filter a job list using search and location inputs.",
  HTML: "Build a semantic CV page with accessible headings.",
  CSS: "Make a CV layout that works on mobile and in print.",
  Git: "Publish a feature branch and review its diff.",
  "Tailwind CSS": "Rebuild a responsive dashboard with utility classes.",
  AWS: "Plan a static site deployment with S3 and CloudFront.",
  PyTorch: "Train and evaluate a simple text classifier.",
  FastAPI: "Create and test a typed endpoint for CV text.",
  Excel: "Summarize applications by stage with a pivot table.",
  Tableau: "Visualize job demand by city and skill.",
};
// A practice task with a checkbox for one skill
function Practice({ skill }: { skill: string }) {
  const [done, set] = useLocal("cp.learn." + skill, false);
  return (
    <label className="practice">
      <input
        type="checkbox"
        checked={done}
        onChange={(e) => set(e.target.checked)}
      />
      <span>
        <strong>{skill}</strong>
        <small>
          {tasks[skill] || "Build a small portfolio project using this skill."}
        </small>
      </span>
    </label>
  );
}
createRoot(document.getElementById("root")!).render(<Boot />);

// The form for adding your own job
function NewRole({ add }: { add: (job: Job) => void }) {
  const [description, describe] = useState(""),
    [skills, set] = useState("");
  const [detected,setDetected] = useState<{skills:{name:string}[]}>(), [extractError,setExtractError]=useState("");
  // Find skills in the job description while the user types
  useEffect(()=>{
    setDetected(undefined);setExtractError("");
    // Nothing to check
    if(!description.trim()) return;
    const controller=new AbortController();
    const timer=setTimeout(()=>request<{skills:{name:string}[]}>("skills/extract",{...json({text:description}),signal:controller.signal}).then(v=>{if(!controller.signal.aborted)setDetected(v)}).catch(e=>{if(!controller.signal.aborted)setExtractError(e.message)}),300);
    return ()=>{clearTimeout(timer);controller.abort()};
  },[description]);
  const required = splitSkills(mergeSkills("", splitSkills(skills)));
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        // Read one field of the form
        const field = (key: string) => String(form.get(key)).trim();
        // Company, role and skills are required
        if (!required.length || !field("company") || !field("role")) return;
        add({
          company: field("company"),
          title: field("role"),
          location: field("location") || "Unspecified",
          country: field("country") || undefined,
          remote: field("arrangement")==="remote" ? true : field("arrangement")==="nonremote" ? false : undefined,
          experience_level: field("level") || undefined,
          employment_type: field("type") || undefined,
          description,
          skills: required,
          id: "custom-" + crypto.randomUUID(),
        });
      }}
    >
      <label>
        Job title
        <input name="role" required pattern=".*\S.*" maxLength={80} />
      </label>
      <label>
        Company
        <input name="company" required pattern=".*\S.*" maxLength={60} />
      </label>
      <label>
        Location
        <input name="location" placeholder="Remote" maxLength={60} />
      </label>
      <div className="prefs-fields">
      <label>Country<input name="country" maxLength={80} placeholder="e.g. Pakistan"/></label>
      <label>Work arrangement<select name="arrangement"><option value="">Unknown</option><option value="remote">Remote</option><option value="nonremote">Non-remote</option></select></label>
      <label>Experience level<select name="level"><option value="">Unknown</option>{["internship","entry","associate","mid-senior","director","executive"].map(level=><option key={level}>{level}</option>)}</select></label>
      <label>Employment type<select name="type"><option value="">Unknown</option>{["full_time","part_time","contract","temporary","internship"].map(t=><option key={t} value={t}>{t.replaceAll("_"," ")}</option>)}</select></label>
      </div>
      <label>
        Job description
        <textarea
          rows={4}
          maxLength={16000}
          value={description}
          onChange={(e) => describe(e.target.value)}
          placeholder="Paste the job description here"
        />
      </label>
      <button
        className="link"
        type="button"
        disabled={!(detected?.skills || []).length}
        onClick={() => set(mergeSkills(skills, detected?.skills.map(s=>s.name) || []))}
      >
        Add detected skills ({(detected?.skills || []).length})
      </button>
      {extractError && <p role="alert">{extractError}</p>}
      <label>
        Required skills (comma-separated, up to 150)
        <textarea
          rows={2}
          required
          maxLength={3000}
          value={skills}
          onChange={(e) => set(e.target.value)}
          placeholder="React, SQL, Python"
        />
      </label>
      <button
        disabled={
          !required.length ||
          required.length > 150 ||
          skills.includes("|") ||
          description.length > 16000
        }
        className="primary"
      >
        Compare with my CV <ArrowRight />
      </button>
    </form>
  );
}

type LabRun = { method_used: string; note?: string | null; elapsed_ms: number; jobs: { id: string; title: string; match_pct: number }[] };
type LabComparison = { methods: Record<string, LabRun>; overlap_in_top_n: Record<string, number> };
type LabSimulation = { original_match_pct: number; simulated_match_pct: number; original_coverage_pct: number; simulated_coverage_pct: number; improvement_points: number; added_skills: string[]; remaining_missing_skills: string[] };
// Test new skills and compare the matching methods
function AILab({ text, jobId, title, missing, custom, filters, method }: { text: string; jobId: string; title: string; missing: string[]; custom: boolean; filters: JobPreferences; method: MatchMethod }) {
  const [chosen, choose] = useState<string[]>([]), [sim, setSim] = useState<LabSimulation>(), [comparison, setComparison] = useState<LabComparison>();
  const [busy, setBusy] = useState(""), [error, setError] = useState("");
  // Run the what-if skill simulation
  async function simulate() {
    setBusy("simulate"); setError(""); setSim(undefined);
    try { setSim(await request<LabSimulation>("recommendations/simulate", json({text, job_id: jobId, add_skills: chosen,method}))); }
    catch(e) { setError(e instanceof Error ? e.message : "Simulation failed."); }
    finally { setBusy(""); }
  }
  // Compare the three matching methods
  async function compare() {
    setBusy("compare"); setError(""); setComparison(undefined);
    try { setComparison(await request<LabComparison>("recommendations/compare", json({text, top_n: 5,filters}))); }
    catch(e) { setError(e instanceof Error ? e.message : "Comparison failed."); }
    finally { setBusy(""); }
  }
  return <section className="ai-lab" aria-label="AI matching laboratory">
    <div className="row"><h2>AI matching laboratory</h2><span className="lab-tag">LIVE MODEL OUTPUT</span></div>
    <p>Explore the actual backend ranking algorithms and test hypothetical learning outcomes. Match scores are not probabilities of getting hired.</p>
    <div className="split">
      <div className="lab-pane"><h3>What if I learn…</h3><p>Target: <strong>{title}</strong>. This experiment does not change or save your CV.</p>
      {custom ? <p>Simulation is available for dataset roles. Choose one from the target role list above.</p> : missing.length === 0 ? <p>All listed required skills are detected already.</p> : <>
        <div className="lab-choices">{missing.slice(0,20).map(skill => <label key={skill}><input type="checkbox" checked={chosen.includes(skill)} disabled={!!busy} onChange={e => { choose(e.target.checked ? [...chosen,skill] : chosen.filter(s=>s!==skill));setSim(undefined); }} /> {skill}</label>)}</div>
        <button className="primary" disabled={!chosen.length || !!busy} onClick={simulate}>{busy==="simulate" ? "Simulating…" : "Run what-if simulation"}</button></>}
      {sim && <div aria-live="polite" className="lab-outcome"><h3>{sim.improvement_points >= 0 ? "+" : ""}{sim.improvement_points.toFixed(2)} match points</h3><div>Required skill coverage <strong>{sim.original_coverage_pct}% → {sim.simulated_coverage_pct}%</strong></div><div>Blended match <strong>{sim.original_match_pct}% → {sim.simulated_match_pct}%</strong></div><p>Hypothetical added skills: {sim.added_skills.join(", ") || "None"}. Still missing: {sim.remaining_missing_skills.join(", ") || "None"}.</p></div>}
      </div>
      <div className="lab-pane"><h3>Compare algorithms</h3><p>Run TF-IDF cosine, skill-aware hybrid and optional MiniLM semantic matching against the same CV and current archive search preferences. The first semantic run may take a few seconds.</p>
      <button className="primary" disabled={!!busy || !text.trim()} onClick={compare}>{busy==="compare" ? "Comparing models…" : "Compare three methods"}</button>
      {comparison && <div aria-live="polite">{Object.entries(comparison.methods).map(([name,run]) => <div className="lab-run" key={name}><h3>{name.toUpperCase()} {run.method_used !== name && <small> (used {run.method_used})</small>}</h3>{run.note && <small>{run.note}</small>}<small>{run.elapsed_ms} ms</small><ol>{run.jobs.slice(0,3).map(j=><li key={j.id}>{j.title} <strong>{j.match_pct}%</strong></li>)}</ol></div>)}<p><strong>Shared roles among up to five results:</strong> {Object.entries(comparison.overlap_in_top_n).map(([name,count])=>`${name.replaceAll("_"," ")}: ${count} roles`).join(" · ")}</p></div>}
      </div>
    </div>
    {error && <p role="alert">{error}</p>}
  </section>;
}

type LabRoadmap = { target_role: string; estimated_total_hours: number; learning_sequence: { order:number; skill:string; estimated_hours:number; missing_prerequisites:string[]; reason:string }[]; milestones: { skill:string; level:string; title:string; description:string; effort_hours:number }[]; note:string };
// Create a learning roadmap and a cover letter
function CareerWorkshop({ text, jobId, title, missing, custom, description, company }: { text:string; jobId:string; title:string; missing:string[]; custom:boolean; description?:string; company?:string }) {
  const [roadmap,setRoadmap]=useState<LabRoadmap>(), [letter,setLetter]=useState(""), [tone,setTone]=useState("professional"), [busy,setBusy]=useState(""), [error,setError]=useState("");
  // Get a learning roadmap from the server
  async function plan() {
    setBusy("plan");setError("");setRoadmap(undefined);
    try { setRoadmap(await request<LabRoadmap>("roadmap/generate",json({text,...(custom?{target_role:title}:{job_id:jobId}),missing_skills:missing.slice(0,10),max_skills:6,save:false}))); }
    catch(e){setError(e instanceof Error ? e.message : "Roadmap failed.");} finally{setBusy("");}
  }
  // Get a cover letter draft from the server
  async function write() {
    setBusy("letter");setError("");setLetter("");
    try { const result=await request<{text:string;generated_by:string}>("ai/cover-letter",json({text,...(custom?{job_title:title,job_description:description,company}:{job_id:jobId}),tone,save:false,consent_external_ai:false}));setLetter(result.text); }
    catch(e){setError(e instanceof Error ? e.message : "Draft failed.");} finally{setBusy("");}
  }
  return <section className="ai-lab"><h2>Personalized career workshop</h2><p>Turn your analysis into a practical learning plan and an editable local cover-letter draft.</p><div className="split">
    <div className="lab-pane"><h3>Prerequisite-aware roadmap</h3><p>The backend orders skills using a dependency graph, then assigns learning milestones.</p><button className="primary" disabled={!!busy || !text.trim() || !missing.length} onClick={plan}>{busy==="plan"?"Generating…":"Generate learning roadmap"}</button>
    {!missing.length && <p>No missing skills were detected for this role.</p>}
    {roadmap && <div className="lab-outcome"><h3>{roadmap.estimated_total_hours} estimated hours</h3><p>Total includes skill practice and the capstone portfolio project.</p><p>{roadmap.note}</p>{roadmap.learning_sequence.map(step=><details key={step.skill} className="lab-run"><summary>{step.order}. {step.skill} · {step.estimated_hours}h</summary><p>{step.reason}</p>{step.missing_prerequisites.length>0&&<p>Learn first: {step.missing_prerequisites.join(", ")}</p>}{roadmap.milestones.filter(m=>m.skill===step.skill).map(m=><div key={m.level}><strong>{m.title} ({m.effort_hours}h)</strong><p>{m.description}</p></div>)}</details>)}{roadmap.milestones.filter(m=>m.level==="project").map(m=><div key={m.title}><strong>Portfolio project for {title} ({m.effort_hours}h)</strong><p>{m.description}</p></div>)}</div>}
    </div>
    <div className="lab-pane"><h3>Local cover-letter draft</h3><p>Uses the current CV and selected role. No external AI, submission, or storage. Review and edit the draft before using it.</p><label>Writing tone<select value={tone} disabled={!!busy} onChange={e=>{setTone(e.target.value);setLetter("");}}>{["professional","friendly","formal","confident"].map(t=><option key={t}>{t}</option>)}</select></label><button className="primary mt-5" disabled={!!busy || !text.trim()} onClick={write}>{busy==="letter"?"Drafting…":"Generate local draft"}</button>
    {letter && <><label className="mt-5">Editable draft<textarea rows={12} value={letter} onChange={e=>setLetter(e.target.value)} /></label><button className="secondary" onClick={()=>{const a=document.createElement("a");const u=URL.createObjectURL(new Blob([letter],{type:"text/plain;charset=utf-8"}));a.href=u;a.download="CareerPilot-cover-letter.txt";a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);}}>Download text draft</button></>}</div>
    </div>{error&&<p role="alert">{error}</p>}</section>;
}
