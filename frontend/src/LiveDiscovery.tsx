import { useEffect, useRef, useState } from "react";
import { ArrowDownRight, ArrowLeft, ArrowRight, ArrowUpRight, Bookmark, BriefcaseBusiness, Check, CircleAlert, Clock, ExternalLink, Globe, MapPin, RefreshCw, Search, SlidersHorizontal, X } from "lucide-react";
import { json, request, type JobPreferences } from "./api";
import "./live-discovery.css";

export type LiveJob = {
  id: string;
  title: string;
  company: string | null;
  location: string | null;
  country: string | null;
  eligible_locations?: string[] | null;
  eligibility_note?: string | null;
  timezone_restrictions?: number[] | null;
  score_note?: string | null;
  remote: boolean | null;
  employment_type: string | null;
  employment_types?: string[];
  experience_level: string | null;
  experience_levels?: string[];
  description: string;
  required: string[];
  matched: string[];
  missing: string[];
  coverage_pct: number | null;
  similarity_pct: number | null;
  match_pct: number | null;
  source: string;
  source_url: string | null;
  application_url: string | null;
  published_at: string | null;
  date_kind?: "published" | "updated" | string;
  fetched_at?: string | null;
  provider_status?: Provider["status"];
  provider_cache_age_seconds?: number | null;
  expires_at: string | null;
  salary_min: number | null;
  salary_max: number | null;
  currency: string | null;
  salary_period: string | null;
  salary_text?:string|null;
  kind: "employment" | "freelance";
  status: string | null;
};
type Provider = {
  name: string;
  status: "ok" | "cached" | "partial" | "unavailable" | "not_applicable";
  fetched_at: string | null;
  cache_age_seconds: number | null;
  fetched_count: number;
  provider_total_count?: number | null;
  eligible_count: number;
  truncated: boolean;
  message: string | null;
  source_url: string | null;
};
type Result = {
  jobs: LiveJob[];
  providers: Provider[];
  total_results: number;
  page: number;
  page_size: number;
  has_more: boolean;
  partial: boolean;
  notice: string | null;
  score_note?: string | null;
  integrations?: {name:string;status:string;url?:string|null;reason?:string|null;last_search_status?:string|null}[];
};
type Filters = {
  title: string;
  country: string;
  kind: "employment" | "freelance";
  remote: "" | "remote" | "non_remote";
  employment_type: string;
  experience_level: string;
};
type SearchRequest = { filters: Filters; useCv: boolean; text: string };
type Props = {
  preferences: JobPreferences;
  text: string;
  saved: string[];
  onSave: (job: LiveJob) => void;
  onCompare: (job: LiveJob) => void;
  onSummary?: (value: { count:number; partial:boolean; title?:string; country?:string; kind:"employment"|"freelance"; fetchedAt?:string }) => void;
  onPreferences?: (p: JobPreferences) => void;
  onTrack?: (job: LiveJob) => boolean;
};

const countries = ["Pakistan", "United States", "United Kingdom", "Canada", "United Arab Emirates", "Saudi Arabia", "Germany", "Australia", "India", "Singapore", "Netherlands", "France", "Spain", "Sweden", "United Kingdom", "Ireland", "New Zealand", "Japan", "Poland", "Brazil", "South Africa"];
const levels = [["", "Any seniority"], ["internship", "Internship"], ["entry", "Entry level"], ["associate", "Associate"], ["mid-senior", "Mid / senior level"], ["director", "Director"], ["executive", "Executive"]];
const types = [["", "Any contract type"], ["full_time", "Full-time"], ["part_time", "Part-time"], ["contract", "Contract"], ["temporary", "Temporary"], ["internship", "Internship"], ["volunteer", "Volunteer"], ["other", "Other"]];
const manualPlatforms = [
  { name: "LinkedIn", url: "https://www.linkedin.com/jobs/", note: "Browse current roles on the platform." },
  { name: "Facebook", url: "https://www.facebook.com/groups/feed/", note: "Browse job and local community groups." },
  { name: "Upwork", url: "https://www.upwork.com/nx/search/jobs/", note: "Browse client projects and freelance work." },
  { name: "Fiverr", url: "https://www.fiverr.com/", note: "Service marketplace; not a feed of client vacancies." },
  { name: "Freelancer", url: "https://www.freelancer.com/jobs/", note: "Manually browse client projects." },
  { name: "Indeed", url: "https://www.indeed.com/", note: "Browse current job openings from the official search page." },
  { name: "The Muse", url: "https://www.themuse.com/search", note: "Manual job search only; not licensed here for automated AI aggregation." },
];
// Build a search link for an external job site
function manualLink(platform:typeof manualPlatforms[number], filters:Filters) {
  const keyword=filters.title.trim(), country=filters.country.trim();
  // Link for LinkedIn
  if(platform.name==="LinkedIn") {const url=new URL("https://www.linkedin.com/jobs/search/");if(keyword)url.searchParams.set("keywords",keyword);if(country)url.searchParams.set("location",country);return url.href;}
  // Link for Upwork
  if(platform.name==="Upwork" && keyword){const url=new URL(platform.url);url.searchParams.set("q",keyword);return url.href;}
  // Link for Facebook
  if(platform.name==="Facebook" && (keyword||country)){const url=new URL("https://www.facebook.com/search/groups/");url.searchParams.set("q",[keyword,country,"jobs"].filter(Boolean).join(" "));return url.href;}
  // Link for Indeed
  if(platform.name==="Indeed"){const url=new URL("https://www.indeed.com/jobs");if(keyword)url.searchParams.set("q",keyword);if(country)url.searchParams.set("l",country);return url.href;}
  return platform.url;
}
// Fill the filters from the saved preferences
function fromPreferences(p: JobPreferences): Filters {
  return { title: p.title ?? "", country: p.country ?? "", kind: "employment", remote: p.remote === true ? "remote" : p.remote === false ? "non_remote" : "", employment_type: p.employment_type ?? "", experience_level: p.experience_level ?? "" };
}
// Allow only safe web links
function safeUrl(value: string | null | undefined) {
  // No link was given
  if (!value) return undefined;
  try {
    const url = new URL(value);
    return (url.protocol === "http:" || url.protocol === "https:") && !url.username && !url.password ? value : undefined;
  } catch { return undefined; }
}
// Turn a code like "full_time" into readable text
function label(value: string | null | undefined) {
  return (value || "").trim().replace(/[_-]+/g, " ").replace(/\b\w/g, c => c.toUpperCase());
}
// Add missing fetch details to each job
function enrichResult(result:Result): Result {
  return {...result, jobs:result.jobs.map(job=>{ const provider=result.providers.find(p=>p.name.toLowerCase()===job.source.toLowerCase()); return {...job,fetched_at:job.fetched_at ?? provider?.fetched_at,provider_status:provider?.status,provider_cache_age_seconds:provider?.cache_age_seconds}; })};
}
// Show a date in a readable format
function date(value?: string | null) {
  // No date was given
  if (!value) return "Not supplied";
  const d = new Date(value);
  return Number.isFinite(d.getTime()) ? d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "Not supplied";
}
// Show how old the results are
function freshness(seconds?: number | null) {
  // The age is unknown
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return "";
  // Under one minute
  if (seconds < 60) return "less than a minute old";
  // Under one hour
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min old`;
  // Under one day
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h old`;
  return `${Math.floor(seconds / 86400)} d old`;
}
// Show the salary range of a job
function salary(job: LiveJob) {
  // No numeric salary was given
  if (job.salary_min == null && job.salary_max == null) return job.salary_text ? "Provider compensation: "+job.salary_text : null;
  // Format a number with its currency
  const fmt = (v: number) => {
    try { return new Intl.NumberFormat(undefined, { style: job.currency ? "currency" : "decimal", currency: job.currency || undefined, maximumFractionDigits: 0 }).format(v); }
    catch { return String(v) + (job.currency ? ` ${job.currency}` : ""); }
  };
  const min = job.salary_min != null ? fmt(job.salary_min) : "";
  const max = job.salary_max != null ? fmt(job.salary_max) : "";
  return (min && max && min !== max ? `${min} – ${max}` : min || max) + (job.salary_period ? ` / ${job.salary_period}` : "");
}
// Show the allowed time zones
function timezoneList(value?:number[]|null) { return value?.map(v=>typeof v==="number" ? "UTC"+(v>=0?"+":"")+v : String(v)).join(", ") || ""; }
// Show the match score
function score(job: LiveJob) {
  return job.match_pct != null && Number.isFinite(job.match_pct) ? `${job.match_pct.toFixed(1)}%` : "Not scored";
}
// Check whether a job has expired
function expiryPassed(job: LiveJob) {
  const expiry = job.expires_at ? new Date(job.expires_at).getTime() : NaN;
  return Number.isFinite(expiry) && expiry < Date.now();
}
// Build the search request from the filters
function filteredRequest(s: SearchRequest, page: number) {
  const f = s.filters;
  return { title: f.title.trim() || undefined, country: f.country.trim() || undefined,
    kind: f.kind, remote: f.remote ? f.remote === "remote" : undefined,
    experience_level: f.experience_level || undefined, employment_type: f.employment_type || undefined,
    page, page_size: 12, text: s.useCv && s.text.trim() ? s.text : undefined };
}
const providerNames: Record<Provider["status"], string> = {
  ok: "Fetched", cached: "Cached", partial: "Partial", unavailable: "Unavailable", not_applicable: "Not applicable",
};
// Show the status of one job source
function ProviderCard({ provider }: { provider: Provider }) {
  const href = safeUrl(provider.source_url);
  return <article className="live-provider">
    <div className="live-provider-title"><strong>{provider.name}</strong><span className={`live-status live-status-${provider.status}`}>{providerNames[provider.status] ?? provider.status}</span></div>
    <div className="live-provider-count"><b>{provider.eligible_count.toLocaleString()}</b> eligible / {provider.fetched_count.toLocaleString()} fetched</div>{provider.provider_total_count != null && <small>{provider.provider_total_count.toLocaleString()} provider-reported total before local eligibility/deduplication; not included separately in the matched count.</small>}
    <small>{provider.fetched_at ? <>Last fetched {date(provider.fetched_at)}{freshness(provider.cache_age_seconds) ? ` · ${freshness(provider.cache_age_seconds)}` : ""}</> : "No successful refresh recorded"}</small>
    {provider.truncated && <small>Provider limit reached; more postings may exist.</small>}
    {provider.message && <p>{provider.message}</p>}
    {href && <a className="link" href={href} target="_blank" rel="noopener noreferrer">Provider website <ArrowUpRight /></a>}
  </article>;
}
// Show the full details of a job
function JobDetail({ job, saved, onClose, onSave, onCompare, onTrack }: { job: LiveJob; saved: boolean; onClose: () => void; onSave: () => void; onCompare: () => void; onTrack?: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  // Open the dialog when it appears and close it when removed
  useEffect(() => { const dialog = ref.current; if (dialog && !dialog.open) dialog.showModal(); return () => { if (dialog?.open) dialog.close(); }; }, []);
  const url = safeUrl(job.application_url), source = safeUrl(job.source_url), expired = expiryPassed(job);
  return <dialog ref={ref} className="live-detail" onCancel={e => { e.preventDefault(); onClose(); }} onClick={e => { if (e.target === e.currentTarget) onClose(); }} aria-labelledby="live-detail-title">
    <div className="live-detail-inner">
      <div className="live-detail-top"><span className="live-kicker">Provider listing · {job.source}</span><button className="icon" autoFocus aria-label="Close listing" onClick={onClose}><X /></button></div>
      <h2 id="live-detail-title">{job.title}</h2>
      <p className="live-company">{[job.company, job.location || job.country].filter(Boolean).join(" · ") || "Employer/location not supplied"}</p>
      <div className="live-meta"><span>{job.remote === true ? "Remote" : job.remote === false ? "Non-remote" : "Arrangement unspecified"}</span>{(job.employment_types?.length ? job.employment_types : job.employment_type ? [job.employment_type] : []).map(v=><span key={v}>{label(v)}</span>)}{(job.experience_levels?.length ? job.experience_levels : job.experience_level ? [job.experience_level] : []).map(v=><span key={v}>{label(v)}</span>)}<span>{job.kind === "freelance" ? "Freelance" : "Employment"}</span>{salary(job) && <span>{salary(job)}</span>}</div>
      <dl className="live-facts"><div><dt>{job.date_kind === "updated" ? "Last updated by provider" : "Published by provider"}</dt><dd>{date(job.published_at)}</dd></div><div><dt>Reported expiry</dt><dd>{date(job.expires_at)}</dd></div><div><dt>Fetched</dt><dd>{date(job.fetched_at)}{job.provider_status === "cached" ? " · Cached" : ""}{freshness(job.provider_cache_age_seconds) ? " · " + freshness(job.provider_cache_age_seconds) : ""}</dd></div><div><dt>Provider status</dt><dd>{job.status ? label(job.status) : "Not supplied"}</dd></div><div><dt>Eligible locations</dt><dd>{(Array.isArray(job.eligible_locations) ? job.eligible_locations.join(", ") : job.eligible_locations) || "Not supplied; confirm eligibility on source"}</dd></div>{timezoneList(job.timezone_restrictions) && <div><dt>Timezone restrictions</dt><dd>{timezoneList(job.timezone_restrictions)}</dd></div>}</dl>{job.eligibility_note && <div className="live-alert live-info"><CircleAlert /> {job.eligibility_note}</div>}
      {expired && <div className="live-alert"><CircleAlert /> Reported expiry has passed. Verify availability before applying.</div>}
      <div className="live-score-detail">
        <div><span>Local CV similarity score</span><strong>{score(job)}</strong></div>
        <div className="live-score-bars">
          {job.coverage_pct != null && <label>Skill coverage <b>{job.coverage_pct}%</b><progress value={job.coverage_pct} max={100} /></label>}
          {job.similarity_pct != null && <label>Text similarity <b>{job.similarity_pct}%</b><progress value={job.similarity_pct} max={100} /></label>}
        </div>
        <small>Computed from the CV and listing text. This is not a hiring probability.{job.score_note && <> {job.score_note}</>}</small>
      </div>
      {(job.matched.length > 0 || job.missing.length > 0 || job.required.length > 0) && <div className="live-skill-detail">
        {job.matched.length > 0 && <><h3>Skills detected in your CV</h3><div className="live-meta">{job.matched.map(s => <span className="live-match-chip" key={s}><Check />{s}</span>)}</div></>}
        {job.missing.length > 0 && <><h3>Skills not detected</h3><div className="live-meta">{job.missing.map(s => <span key={s}>{s}</span>)}</div></>}
        {job.matched.length === 0 && job.missing.length === 0 && <><h3>Detected listing skills</h3><div className="live-meta">{job.required.map(s => <span key={s}>{s}</span>)}</div></>}
      </div>}
      <h3>Listing description</h3>
      <div className="live-description">{job.description || "The provider has not supplied a full description. Check the source."}</div>
      <div className="live-detail-actions">
        <button className="secondary" onClick={onSave}><Bookmark className={saved ? "live-bookmarked" : ""} />{saved ? "Saved / remove" : "Save snapshot"}</button>
        <button className="secondary" onClick={onCompare}><ArrowDownRight />Compare</button>{onTrack && <button className="secondary" onClick={onTrack}><Check />Mark as applied &amp; track</button>}
        {url && <a className="primary" href={url} target="_blank" rel="noopener noreferrer">Open application link <ExternalLink /></a>}
        {!url && source && <a className="primary" href={source} target="_blank" rel="noopener noreferrer">Open source listing <ExternalLink /></a>}
        {url && source && url !== source && <a className="link" href={source} target="_blank" rel="noopener noreferrer">Original source <ArrowUpRight /></a>}
      </div>
      <small>Links come from the provider. An application link may lead to a platform or aggregator, not directly to the employer. Nothing is submitted here.</small>
    </div>
  </dialog>;
}
// The main live job search screen
export function LiveDiscovery({ preferences, text, saved, onSave, onCompare, onSummary, onPreferences, onTrack }: Props) {
  const [filters, setFilters] = useState<Filters>(() => fromPreferences(preferences));
  const [useCv, setUseCv] = useState(true);
  const [result, setResult] = useState<Result>();
  const [activeSearch, setActiveSearch] = useState<SearchRequest>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<LiveJob>();
  const [showProviders, setShowProviders] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  // Cancel the running search when leaving the page
  useEffect(() => () => abortRef.current?.abort(), []);
  // Update one search filter
  const update = <K extends keyof Filters>(key: K, value: Filters[K]) => setFilters(old => ({ ...old, [key]: value }));
  // Search live jobs through the server
  async function search(s: SearchRequest, page = 1) {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setBusy(true);
    setError("");
    setActiveSearch(s);
    setResult(undefined);
    try {
      const response = await request<Result>("live-jobs/search", { ...json(filteredRequest(s, page)), signal: controller.signal });
      // Show the results if this search was not cancelled
      if (!controller.signal.aborted) { setResult(enrichResult(response)); onSummary?.({ count:response.total_results, partial:response.partial, title:s.filters.title.trim()||undefined, country:s.filters.country.trim()||undefined, kind:s.filters.kind, fetchedAt:response.providers.map(p=>p.fetched_at).filter((p):p is string=>!!p).sort().at(-1) }); }
    } catch (e) {
      // Show the error if this search was not cancelled
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : "Search failed. Please try again.");
    } finally {
      // Stop the loading state if this search was not cancelled
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  // Save the preferences and start the search
  function startSearch() { onPreferences?.({ ...preferences, title:filters.title.trim()||undefined, country:filters.country.trim()||undefined, remote:filters.remote ? filters.remote==="remote" : undefined, employment_type:filters.employment_type||undefined, experience_level:filters.experience_level||undefined }); void search({ filters: { ...filters }, useCv, text }); }
  const active = activeSearch?.filters;
  const count = result?.total_results ?? 0;
  const searchLabel = [active?.title || "Any role", active?.country || "Any country", active?.kind === "freelance" ? "Freelance" : "Employment", active?.remote === "remote" ? "Remote only" : active?.remote === "non_remote" ? "Non-remote only" : ""].filter(Boolean).join(" / ");
  const dirty = activeSearch && (JSON.stringify(activeSearch.filters) !== JSON.stringify(filters) || activeSearch.useCv !== useCv || (useCv && activeSearch.text !== text));
  return <div className="live-discovery">
    <div className="live-banner"><div><div className="live-kicker"><Globe /> Current-provider discovery</div><h2>Find work beyond the historical dataset</h2><p>Choose a role, market and arrangement. Search configured public sources, review actual provider listings and compare them with your CV.</p></div><div className="live-privacy"><Check /> CV text is processed on the CareerPilot server and not stored</div></div>
    <form className="live-search" onSubmit={e => { e.preventDefault(); startSearch(); }}>
      <div className="live-kind" role="group" aria-label="Work type">
        <button type="button" aria-pressed={filters.kind === "employment"} onClick={() => update("kind", "employment")}><BriefcaseBusiness /> Employment</button>
        <button type="button" aria-pressed={filters.kind === "freelance"} onClick={() => update("kind", "freelance")}><Globe /> Freelance / contract listings</button>
      </div>
      {filters.kind === "freelance" && <p className="live-freelance-note">Freelance / contract listings, not marketplace gigs. Sources may include public project postings; marketplace links below are separate and not counted.</p>}
      <div className="live-main-filters">
        <label>Role or title<input value={filters.title} onChange={e => update("title", e.target.value)} placeholder="e.g. Python Developer" maxLength={120} /></label>
        <label>Country<input value={filters.country} onChange={e => update("country", e.target.value)} placeholder="Any country" list="live-countries" maxLength={100} /></label>
        <datalist id="live-countries">{[...new Set(countries)].map(c => <option value={c} key={c} />)}</datalist>
        <label>Work arrangement<select value={filters.remote} onChange={e => update("remote", e.target.value as Filters["remote"])}><option value="">Any arrangement</option><option value="remote">Remote only</option><option value="non_remote">Non-remote only</option></select></label>
        <label>Seniority<select value={filters.experience_level} onChange={e => update("experience_level", e.target.value)}>{levels.map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label>
        <label>Contract type<select value={filters.employment_type} onChange={e => update("employment_type", e.target.value)}>{types.map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label>
      </div>
      <div className="live-search-bottom"><div><label className="live-check"><input type="checkbox" checked={useCv} onChange={e => setUseCv(e.target.checked)} /> Rank against my CV</label><small>Job providers receive search filters only, never your CV. Filtering may exclude postings with unknown metadata.</small></div>
      <div className="live-search-actions"><button type="button" className="link" onClick={() => setFilters(fromPreferences(preferences))}>Use saved preferences</button><button className="primary" type="submit" disabled={busy}><Search /> {busy ? "Searching…" : "Search current postings"}</button></div></div>
    </form>
    {busy && <div className="live-loading" role="status"><RefreshCw className="live-spin" /><div><strong>Searching current-provider listings</strong><small>Providers may be slow or unavailable; all returned results will show their source and refresh status.</small></div><button className="secondary" onClick={() => { abortRef.current?.abort(); setBusy(false); }}>Cancel</button></div>}
    {error && !busy && <div className="live-alert" role="alert"><CircleAlert /><div><strong>Could not complete search</strong><p>{error}</p></div><button className="secondary" onClick={startSearch}>Retry</button></div>}
    {!activeSearch && !busy && <div className="live-empty"><Globe /><h3>Search current public listings</h3><p>No external search runs automatically. Enter your preferences and press Search to retrieve available postings.</p></div>}
    {result && !busy && <>
      <div className="live-results-head"><div><span className="live-kicker">{searchLabel}</span><h2>{result.partial ? "At least " : ""}{count.toLocaleString()} fetched {count === 1 ? "match" : "matches"}</h2><p>Unique eligible results from this provider fetch, not the total jobs available worldwide.</p></div><button className="secondary" onClick={startSearch}><RefreshCw /> Refresh</button></div>
      {dirty && <div className="live-alert"><CircleAlert /><div>Filters have changed. Search again to update the results.</div></div>}
      {(result.partial || result.notice) && <div className={`live-alert${result.partial ? "" : " live-info"}`}><CircleAlert /><div><strong>{result.partial ? "Partial coverage — results are a lower bound" : "Source coverage"}</strong><p>{result.notice || "Some providers were unavailable, limited or not applicable."}</p></div></div>}
      {result.providers.length > 0 && <div className="live-provider-panel"><button className="live-provider-toggle" aria-expanded={showProviders} onClick={() => setShowProviders(!showProviders)}><span><SlidersHorizontal /> Provider coverage <small>{result.providers.filter(p=>["ok","cached","partial"].includes(p.status)).length} responded · {result.providers.filter(p=>p.status==="unavailable").length} unavailable</small></span><span>{showProviders ? "Hide details" : "Show details"}</span></button>{showProviders && <div className="live-providers-grid">{result.providers.map((p, i) => <ProviderCard key={`${p.name}-${i}`} provider={p} />)}</div>}</div>}
      {result.score_note && <p className="live-result-note">{result.score_note}</p>}
      {result.jobs.length ? <div className="live-jobs-grid">{result.jobs.map(job => <article className="live-job" key={job.id}>
        <div className="live-job-head"><span className="live-kicker">{job.source}{job.provider_status === "cached" ? " · Cached" : ""}</span><button className="icon" aria-label={saved.includes(job.id) ? `Remove saved ${job.title}` : `Save ${job.title}`} onClick={() => onSave(job)}><Bookmark className={saved.includes(job.id) ? "live-bookmarked" : ""} /></button></div>
        <button className="live-job-title" onClick={() => setSelected(job)}><h3>{job.title}</h3><ArrowUpRight /></button>
        <p className="live-company">{job.company || "Employer not supplied"}</p>
        <p className="live-location"><MapPin />{job.location || job.country || "Location not supplied"}</p>
        <div className="live-meta">{job.remote === true && <span>Remote</span>}{job.remote === false && <span>Non-remote</span>}{(job.employment_types?.length ? job.employment_types : job.employment_type ? [job.employment_type] : []).map(v=><span key={v}>{label(v)}</span>)}{(job.experience_levels?.length ? job.experience_levels : job.experience_level ? [job.experience_level] : []).map(v=><span key={v}>{label(v)}</span>)}{job.kind === "freelance" && <span>Freelance</span>}</div>
        {job.eligibility_note && <small className="live-eligibility-note">{job.eligibility_note}</small>}{timezoneList(job.timezone_restrictions) && <small className="live-eligibility-note">Timezone: {timezoneList(job.timezone_restrictions)}</small>}{salary(job) && <p className="live-salary">{salary(job)}</p>}
        <p className="live-job-description">{job.description || "Description not supplied."}</p>
        <div className="live-job-footer"><div><strong className="live-match-badge">{score(job)}</strong><small>{job.match_pct == null ? "No CV score" : "Local CV match"}</small></div><button className="link" onClick={() => setSelected(job)}>Inspect listing <ArrowRight /></button></div>
        <small className="live-posted"><Clock />{job.published_at ? `${job.date_kind === "updated" ? "Updated" : "Published"} ${date(job.published_at)}` : "Publication/update date not supplied"}{expiryPassed(job) ? " · Reported expiry passed" : ""}</small>
      </article>)}</div> : <div className="live-empty"><Search /><h3>{result.partial ? "No matches returned from available sources" : "No eligible results in this fetch"}</h3><p>Try a broader title, another country, or fewer filters. This does not mean there are no jobs in that market.</p></div>}
      <div className="live-pagination"><button className="secondary" disabled={result.page <= 1} onClick={() => activeSearch && search(activeSearch, result.page - 1)}><ArrowLeft /> Previous</button><small>Page {result.page}{result.total_results > 0 && ` · showing ${(result.page - 1) * result.page_size + 1}–${(result.page - 1) * result.page_size + result.jobs.length} of ${result.total_results}`}</small><button className="secondary" disabled={!result.has_more} onClick={() => activeSearch && search(activeSearch, result.page + 1)}>Next <ArrowRight /></button></div>
    </>}
    {result?.integrations?.length ? <div className="live-manual"><h3>Integration registry</h3><p>These statuses identify the available source integrations and documentation. A registered integration is not a guarantee of a successful fetch.</p><div>{result.integrations.map((integration,i)=>{const href=safeUrl(integration.url);const info=<span><strong>{integration.name}</strong><small>{label(integration.status)}{integration.last_search_status ? " · Last search: "+label(integration.last_search_status) : ""}</small>{integration.reason && <small>{integration.reason}</small>}</span>;return href ? <a key={i} href={href} target="_blank" rel="noopener noreferrer">{info}<ExternalLink /></a> : <article className="live-registry-entry" key={i}>{info}</article>})}</div></div> : null}
    <div className="live-manual"><h3>More platforms to browse manually</h3><p>These are official platform links only. They are not integrated, searched or included in the result counts. Sign in and review listings yourself.</p><div>{manualPlatforms.map(p => <a key={p.name} href={manualLink(p,filters)} target="_blank" rel="noopener noreferrer"><span><strong>{p.name}</strong><small>{p.note}</small></span><ExternalLink /></a>)}</div></div>
    {selected && <JobDetail job={selected} saved={saved.includes(selected.id)} onClose={() => setSelected(undefined)} onSave={() => onSave(selected)} onCompare={() => { onCompare(selected); setSelected(undefined); }} onTrack={onTrack ? () => { if(onTrack(selected)) setSelected(undefined); } : undefined} />}
  </div>;
}





