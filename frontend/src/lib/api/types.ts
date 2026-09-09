/** Types mirroring the backend v1 schemas (see docs/API_SPEC.md). */

export interface PageMeta {
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
}

export interface Page<T> {
  data: T[];
  meta: PageMeta;
}

// -- Companies --------------------------------------------------------------

export type CompanyPriority = "dream" | "high" | "normal" | "low";
export type CompanyStatus =
  | "discovered"
  | "researching"
  | "researched"
  | "contact_pending"
  | "ready"
  | "in_outreach"
  | "engaged"
  | "paused"
  | "closed";

export interface CompanyCounts {
  jobs: number;
  internships: number;
  contacts: number;
  contacts_with_email: number;
}

export interface Company {
  id: string;
  name: string;
  slug: string;
  domain: string | null;
  website: string | null;
  careers_url: string | null;
  linkedin_url: string | null;
  location: string | null;
  hq_country: string | null;
  size_bucket: string | null;
  funding_stage: string;
  ai_domains: string[];
  hiring_status: string;
  has_internships: boolean | null;
  discovery_score: number | null;
  priority: CompanyPriority;
  status: CompanyStatus;
  cooldown_until: string | null;
  queue_paused: boolean;
  first_source_key: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
  counts: CompanyCounts | null;
}

// -- Contacts --------------------------------------------------------------

export type RoleCategory =
  | "founder"
  | "co_founder"
  | "cto"
  | "vp_engineering"
  | "head_engineering"
  | "engineering_manager"
  | "ai_lead"
  | "ml_lead"
  | "hiring_manager"
  | "recruiter"
  | "other";

export type EmailStatus = "unknown" | "guessed" | "verified" | "risky" | "bounced";
export type ReviewStatus = "ok" | "review_required" | "cleared";

export interface EmailCandidate {
  email: string;
  provider: string;
  confidence: number;
  verification_method: string;
  verification_status: string;
  verified_at?: string | null;
  provenance?: string | null;
  is_role_account?: boolean;
}

export interface ProvenanceEntry {
  source_key: string;
  url?: string | null;
  note?: string | null;
  confidence?: number;
  seen_at?: string;
}

export interface Contact {
  id: string;
  company_id: string;
  full_name: string;
  first_name: string | null;
  last_name: string | null;
  role_title: string | null;
  role_category: RoleCategory;
  seniority: string;
  is_decision_maker: boolean;
  linkedin_url: string | null;
  github_url: string | null;
  email: string | null;
  email_source: string | null;
  email_status: EmailStatus;
  email_confidence: number | null;
  email_verified_at: string | null;
  email_verification_method: string | null;
  email_candidates: EmailCandidate[];
  provenance: ProvenanceEntry[];
  discovery_source: string | null;
  review_status: ReviewStatus;
  discovery_score: number | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

// -- Jobs ----------------------------------------------------------------------

export interface Job {
  id: string;
  company_id: string;
  title: string;
  url: string;
  ats_provider: string | null;
  ats_job_id: string | null;
  location: string | null;
  is_remote: boolean | null;
  employment_type: string | null;
  is_internship: boolean;
  is_early_career: boolean;
  description: string | null;
  posted_at: string | null;
  discovered_at: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export const AI_DOMAINS = [
  "llm",
  "rag",
  "nlp",
  "cv",
  "speech",
  "robotics",
  "ml-infra",
  "ml-platform",
  "agents",
  "search",
  "recommendation",
  "generative-media",
  "autonomous-driving",
  "bioml",
  "other",
] as const;

export const SIZE_BUCKETS = ["1-10", "11-50", "51-200", "201-500", "501-1000", "1000+"] as const;
export const FUNDING_STAGES = [
  "pre-seed",
  "seed",
  "series-a",
  "series-b",
  "series-c+",
  "public",
  "bootstrapped",
  "unknown",
] as const;
export const HIRING_STATUSES = ["actively-hiring", "some-roles", "no-roles", "unknown"] as const;
export const COMPANY_PRIORITIES: CompanyPriority[] = ["dream", "high", "normal", "low"];
export const COMPANY_STATUSES: CompanyStatus[] = [
  "discovered",
  "researching",
  "researched",
  "contact_pending",
  "ready",
  "in_outreach",
  "engaged",
  "paused",
  "closed",
];
export const ROLE_CATEGORIES: RoleCategory[] = [
  "founder",
  "co_founder",
  "cto",
  "vp_engineering",
  "head_engineering",
  "engineering_manager",
  "ai_lead",
  "ml_lead",
  "hiring_manager",
  "recruiter",
  "other",
];
export const EMAIL_STATUSES: EmailStatus[] = ["unknown", "guessed", "verified", "risky", "bounced"];
export const REVIEW_STATUSES: ReviewStatus[] = ["ok", "review_required", "cleared"];
export const EMPLOYMENT_TYPES = [
  "full-time",
  "part-time",
  "internship",
  "contract",
  "temporary",
  "other",
] as const;
export const JOB_STATUSES = ["open", "closed", "unknown"] as const;
