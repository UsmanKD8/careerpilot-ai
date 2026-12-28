import { useState } from "react";
import { Globe2, MapPin, Search, SlidersHorizontal, Check, X } from "lucide-react";
import type { Facets, JobPreferences } from "./api";

// Describe the preferences in one short line
export function preferenceLabel(p: JobPreferences) {
  return [p.country || "Worldwide archive", p.location, p.title, p.category, p.experience_level, p.employment_type, p.remote === true ? "Remote only" : p.remote === false ? "Explicitly non-remote" : ""].filter(Boolean).join(" · ");
}
const locations = ["Pakistan", "United States", "United Kingdom", "Canada", "United Arab Emirates", "Saudi Arabia", "Germany", "Australia", "India", "Singapore"];
// Turn a code into readable text
const pretty = (s:string) => s.replaceAll("_", " ").replace(/(^|\s|-)\w/g, c => c.toUpperCase());
// A dropdown that shows a count for each option
function FacetSelect({label, value, options, onChange}: {label:string;value?:string;options:{value:string;count:number}[];onChange:(s:string)=>void}) {
  return <label>{label}<select value={value || ""} onChange={e=>onChange(e.target.value)}><option value="">Any</option>{value && !options.some(o=>o.value===value) && <option value={value}>{pretty(value)}</option>}{options.map(o=><option key={o.value} value={o.value}>{pretty(o.value)} ({o.count.toLocaleString()})</option>)}</select></label>
}
// The job preferences form
export function Preferences({value, onApply, facets, first=false}: {value: JobPreferences;onApply:(v:JobPreferences)=>void;facets?:Facets;first?:boolean}) {
  const [draft, setDraft] = useState(value), [advanced, setAdvanced] = useState(false);
  // Update one preference
  const set = (key:keyof JobPreferences, val:string|boolean|undefined) => setDraft(old=>({...old,[key]:val}));
  const countryOptions=Array.from(new Set([...locations,...(facets?.countries.map(o=>o.value)||[])])).sort();
  const enteredCountry=draft.country?.trim().toLowerCase()||"";
  const canonical=({"us":"united states","usa":"united states","u.s.":"united states","uk":"united kingdom","uae":"united arab emirates"} as Record<string,string>)[enteredCountry]||enteredCountry;
  const known=facets?.countries.find(c=>c.value.toLowerCase()===canonical);
  // Remove empty values before saving
  const normalize = (draft:JobPreferences) => Object.fromEntries(Object.entries(draft).map(([key,val])=>[key,typeof val==="string"?val.trim():val]).filter(([,value])=>value!=="" && value!==undefined)) as JobPreferences;
  const changed=JSON.stringify(normalize(draft))!==JSON.stringify(normalize(value));
  return <section className="preferences-card">
    <div className="prefs-header"><div className="prefs-symbol"><Globe2/></div><div className="grow"><span className="eyebrow">CAREER SEARCH</span><h2>{first?"Where do you want to work?":"Search preferences"}</h2><p>Tell us what role and destination you want. Matching runs against eligible postings in our local archive, not a live job board.</p></div></div>
    <form onSubmit={e=>{e.preventDefault();const next=normalize(draft);setDraft(next);onApply(next)}}>
      <div className="prefs-fields">
        <label>Target job title <span className="optional">optional</span><div className="pref-input"><Search/><input value={draft.title||""} onChange={e=>set("title",e.target.value)} placeholder="e.g. Python Developer" maxLength={100}/></div></label>
        <label>Preferred country <span className="optional">optional</span><div className="pref-input"><Globe2/><input list="career-country-list" value={draft.country||""} onChange={e=>set("country",e.target.value)} placeholder="Any country" maxLength={100}/></div><datalist id="career-country-list">{countryOptions.map(country=><option value={country} key={country}>{facets?.countries.find(c=>c.value===country)?.count.toLocaleString() || "Not confirmed in archive"}</option>)}</datalist>{draft.country?.trim() && facets && <small className="country-hint">{known ? known.count.toLocaleString()+" archived postings in this country, before other filters." : "No confirmed archive coverage for this country. You can still add your own current job."}</small>}</label>
        <label>City or region <span className="optional">optional</span><div className="pref-input"><MapPin/><input value={draft.location||""} onChange={e=>set("location",e.target.value)} placeholder="e.g. Karachi or New York" maxLength={100}/></div></label>
        <label>Work arrangement<select value={draft.remote===true?"remote":draft.remote===false?"nonremote":""} onChange={e=>set("remote",e.target.value==="remote"?true:e.target.value==="nonremote"?false:undefined)}><option value="">Any / unknown</option><option value="remote">Explicitly remote</option><option value="nonremote">Explicitly non-remote</option></select></label>
      </div>
      <button type="button" className="link prefs-advanced" onClick={()=>setAdvanced(!advanced)} aria-expanded={advanced}><SlidersHorizontal/> {advanced?"Hide additional filters":"Additional filters (seniority, job type, field)"}</button>
      {(advanced || !!draft.category || !!draft.experience_level || !!draft.employment_type) && <div className="prefs-fields more"><FacetSelect label="Experience level" value={draft.experience_level} onChange={v=>set("experience_level",v)} options={facets?.experience_levels||[]}/><FacetSelect label="Employment type" value={draft.employment_type} onChange={v=>set("employment_type",v)} options={facets?.employment_types||[]}/><FacetSelect label="Job field" value={draft.category} onChange={v=>set("category",v)} options={facets?.categories||[]}/></div>}
      {facets && <details className="coverage-details"><summary>Archive coverage and limits</summary><p>{facets.total_jobs.toLocaleString()} historical postings. {facets.countries.slice(0,6).map(o=>o.value+" ("+o.count.toLocaleString()+")").join(" · ")}. Unknown country: {facets.unknown_country.toLocaleString()}. Remote arrangement unknown: {facets.remote.unknown.toLocaleString()}. Archived metadata may be incomplete or conflict with posting titles/descriptions. Country and remote filters use posting metadata only; they don't establish work authorization, visa sponsorship, or remote eligibility from your country.</p></details>}
      <div className="prefs-actions"><button className="primary" type="submit"><Check/> {first?"Set my preferences":"Apply & rank jobs"}</button><button type="button" className="secondary" disabled={!changed && !Object.keys(value).length} onClick={()=>{setDraft({});onApply({})}}><X/> Clear filters</button>{!changed && !first && <small>Preferences are saved on this browser.</small>}</div>
    </form>
  </section>
}
