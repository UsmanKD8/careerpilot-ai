import { useEffect, useState } from "react";
export const sample = {
  name: "Sara Ahmed",
  title: "AI Engineer",
  email: "sara.ahmed@example.com",
  website: "sara-ahmed.example.com",
  location: "Karachi, Pakistan",
  summary: "AI engineer with experience in building, evaluating and deploying machine learning and natural language processing applications. Skilled in Python, PyTorch and scikit-learn, with practical work on retrieval-augmented generation, model APIs and data pipelines. Interested in reliable AI products that solve real user problems.",
  skills: "Python, Machine Learning, Deep Learning, NLP, PyTorch, TensorFlow, Scikit-learn, Pandas, NumPy, SQL, FastAPI, Docker, Git, AWS, LLM, RAG, Computer Vision, Data Analysis",
  experience: "AI Engineer | Example AI Labs | Jul 2025 - Present\n- Built a document question-answering system with Python, FastAPI and retrieval-augmented generation for 12,000 documents.\n- Improved intent classification accuracy from 81% to 90% by cleaning the training data and fine-tuning a PyTorch model.\n- Deployed 3 model APIs with Docker on AWS and added automated tests for each release.\n\nMachine Learning Intern | Example Analytics | Jan 2025 - Jun 2025\n- Developed a customer churn model with Scikit-learn and Pandas on 50,000 records.\n- Automated a weekly SQL report and reduced preparation time from 4 hours to 30 minutes.",
  education: "BS Artificial Intelligence | Example University | 2021 - 2025\nRelevant coursework: Machine learning, deep learning, natural language processing, computer vision, databases and statistics.",
  projects: "Urdu Sentiment Analyzer | Python, PyTorch, NLP | 2025\n- Trained a text classification model on 20,000 Urdu reviews and reached an F1 score of 0.87.\n- Created a small web demo with FastAPI.\n\nPlant Disease Detector | TensorFlow, Computer Vision | 2024\n- Designed an image classifier for 10 leaf diseases and tested it on 2,000 images.",
};
/** The earlier example (Alex Morgan), still saved in some browsers. */
export const isOldSample = (p: { email?: string; summary?: string } | null) =>
  p?.email === "alex.morgan@example.com" && !!p.summary?.startsWith("Software development student interested in building accessible");
export type Entry = { id: string; title: string; subtitle: string; date: string; description: string };
export type Profile = Omit<typeof sample, "phone" | "website"> & {
  phone?: string;
  linkedin?: string;
  website?: string;
  entries?: { experience: Entry[]; education: Entry[]; projects: Entry[] };
};
export type MatchMethod = "hybrid" | "tfidf" | "semantic";
export type JobPreferences = {
  country?: string;
  location?: string;
  title?: string;
  category?: string;
  experience_level?: string;
  employment_type?: string;
  remote?: boolean;
};
export type Facets = {
  countries: {value:string;count:number}[];
  categories: {value:string;count:number}[];
  experience_levels: {value:string;count:number}[];
  employment_types: {value:string;count:number}[];
  remote: {remote:number;non_remote:number;unknown:number};
  unknown_country:number;
  total_jobs:number;
};
const defaultFilters: JobPreferences = {};
export type Job = {
  id: string;
  title: string;
  company: string;
  location: string;
  description: string;
  skills: string[];
  country?: string;
  remote?: boolean;
  experience_level?: string;
  employment_type?: string;
  category?: string;
  source?: string | null;
  source_url?: string | null;
  application_url?: string | null;
  published_at?: string | null;
  date_kind?: "published"|"updated"|null;
  expires_at?: string | null;
  fetched_at?: string | null;
  kind?: "employment" | "freelance" | null;
  salary_min?: number | null;
  salary_max?: number | null;
  currency?: string | null;
  salary_period?: string | null;
  salary_text?:string|null;
  eligible_locations?: string[];
  eligibility_note?:string|null;
  timezone_restrictions?:number[];
};
export type Ranked = {
  id: string;
  title: string;
  description: string;
  required: string[];
  matched: string[];
  missing: string[];
  cluster: number | null;
  unscored?: boolean;
  company?: string | null;
  location?: string | null;
  category?: string | null;
  explanation?: string;
  country?: string | null;
  remote?: boolean | null;
  experience_level?: string | null;
  employment_type?: string | null;
  source?: string | null;
  source_url?: string | null;
  application_url?: string | null;
  published_at?: string | null;
  date_kind?: "published"|"updated"|null;
  expires_at?: string | null;
  fetched_at?: string | null;
  kind?: "employment" | "freelance" | null;
  salary_min?: number | null;
  salary_max?: number | null;
  currency?: string | null;
  salary_period?: string | null;
  salary_text?:string|null;
  eligible_locations?: string[];
  eligibility_note?:string|null;
  timezone_restrictions?:number[];

  matches_filters?: boolean;
  is_recommendation?: boolean;
  coverage_pct: number;
  similarity_pct: number;
  skill_pct?: number;
  text_pct?: number;
  semantic_pct?: number;
  method?: MatchMethod;
  match_pct: number;
};
export type WorkspaceMetadata = {jobs: Omit<Ranked,"matched"|"missing"|"coverage_pct"|"similarity_pct"|"match_pct">[]; missing_ids:string[]};
// Convert saved jobs to the list format used on screen
export function metadataRows(meta:WorkspaceMetadata): Ranked[] {
  return meta.jobs.map(j=>({...j,matched:[],missing:[],coverage_pct:0,similarity_pct:0,match_pct:0,unscored:true,is_recommendation:false}));
}
type Report = {
  skills: string[];
  score: number;
  breakdown: Record<string, { points: number; maximum: number }>;
  suggestions: string[];
  jobs: Ranked[];
  total_jobs?: number;
  candidate_jobs?: number;
  candidate_custom_jobs?: number;
  score_label?: string;
  method_used?:MatchMethod;
  note?:string|null;
  strengths?: string[];
  weaknesses?: string[];
  missing_information?: string[];
  negated_skills?: string[];
  skill_details?: {name:string;type:string;category:string;evidence:string}[];
  improvement_priorities?: { category: string; points_available?: number; actions?: string[] }[];
};
export type Status = {
  dataset: { jobs: number; is_sample: boolean; sources: string[] };
  generative_ai?: { configured: boolean };
};
/** Checks with full points, out of all checks in the breakdown. */
// Get the score checks from the report
export function checks(report: Report) {
  const all = Object.values(report.breakdown);
  return {
    passed: all.filter((c) => c.points >= c.maximum).length,
    total: all.length,
  };
}
// Send a request to the server and return JSON
export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch("/api/" + path, { cache: "no-store", ...init });
  // The server returned an error
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw Error(
      typeof body.detail === "string"
        ? body.detail
        : body.detail?.[0]?.msg ||
            "Server error. Please retry in a moment.",
    );
  }
  return response.json();
}
// Prepare a JSON request body
export function json(body: unknown, method = "POST") {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}
// Send a CV file to the server and get its text
export async function extract(file: File) {
  // Reject files over 5 MB
  if (file.size > 5 * 1024 * 1024) throw Error("Choose a file under 5 MB.");
  return (
    await request<{ text: string }>("extract", {
      method: "POST",
      headers: { "X-Filename": encodeURIComponent(file.name) },
      body: file,
    })
  ).text;
}
// Analyze the CV again whenever it changes
export function useAnalysis(text: string, custom: Job[], filters: JobPreferences = defaultFilters, metadata:Ranked[] = [], method:MatchMethod="hybrid") {
  const [result, set] = useState<{
    text: string;
    custom: Job[];
    filters: JobPreferences;
    method: MatchMethod;
    report: Report;
  }>();
  const [error, warn] = useState("");
  const [retry, reload] = useState(0);
  // Run the analysis when the CV, jobs or filters change
  useEffect(() => {
    const controller = new AbortController();
    warn("");
    // Nothing to analyze
    if (!text.trim()) return;
    // Wait briefly so we do not send a request for every key press
    const timer = setTimeout(() => {
      request<Report>("analyze", {
        ...json({ text, custom, filters, method }),
        signal: controller.signal,
      })
        .then((report) => {
          // Save the report if this request is still current
          if (!controller.signal.aborted) set({ text, custom, filters, method, report });
        })
        .catch((e) => {
          // Show the error if this request is still current
          if (!controller.signal.aborted) warn(e.message);
        });
    }, 240);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [text, custom, filters, method, retry]);
  const current = result?.text === text && result.custom === custom && result.filters === filters && result.method === method;
  const report = current ? result.report : null;
  // Prepare the jobs for display
  const mapJobs = (rows: Ranked[]) => rows.map((j) => {
    const role = custom.find((r) => r.id === j.id);
    const company = role?.company || j.company || "",
      place = role?.location || j.location || "";
    return {
      ...j,
      skills: j.required,
      score: j.match_pct,
      company,
      location: place || "Unspecified",
      // One line under the title: company and place for custom jobs, place and field for dataset jobs.
      label: [company, place, role ? "" : j.category]
        .filter(Boolean)
        .join(" · "),
    };
  });
  const list = mapJobs(report?.jobs || []);
  const stableList = mapJobs(text.trim() ? (result?.report.jobs || []) : []);
  const metadataList = mapJobs(metadata);
  return { report, list, stableList, metadataList, error, retry: () => reload((n) => n + 1) };
}
