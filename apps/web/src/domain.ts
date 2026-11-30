export type Principal = { id: string; email: string; role: string; is_demo?: boolean; demo_group_id?: string | null }
export type VoiceProvider = "deepgram" | "wispr_flow"

export type Capabilities = {
  schema_version: number
  intake: { languages: string[]; categories: string[]; location_sources: string[]; preference_languages: string[]; communication: string[] }
  evidence: { media_types: string[]; max_bytes: number }
  voice: { simulation: { available: boolean; audio_processed: boolean; language: string }; text: { available: boolean }; live_voice: { available: boolean; reason?: string | null; provider?: VoiceProvider | null; model?: string | null; audio_processed?: boolean; max_audio_bytes?: number; requires_consent?: string[] }; local_voice: { available: boolean }; speech_output?: { available: boolean; provider?: string | null; languages?: string[] } }
  vision: { keyless_available: boolean; gemini_configured: boolean; live_verified: boolean }
  semantic_matching?: {
    same_report?: { available: boolean; provider: string | null; vision_model: string | null; judge_model: string | null; requires_consent: string[] }
    provider: string
    text: { available: boolean; provider?: string | null; model?: string | null; requires_consent?: string[]; reason?: string | null }
    image: { available: boolean; provider?: string | null; model?: string | null; requires_consent?: string[]; reason?: string | null }
    auto_merge: boolean
    explicit_confirmation_required: boolean
  }
  routing: { mode: string; jurisdiction_verified: boolean }
  events: { transport: string; sse: boolean }
  jobs: { active: string[]; terminal: string[] }
  maps: { geocoder: boolean; public_geojson: boolean; style_url?: string; default_center?: { latitude: number; longitude: number; zoom: number } }
  rti?: {
    available: boolean
    profile: string
    portal_label: string
    portal_url: string
    jurisdiction: string
    direct_submit: boolean
    limitations: string[]
    agui?: {
      available: boolean
      agent_id: string
      endpoint_path: string
      fills_form: boolean
      files_on_portal: boolean
    }
  }
  submission?: { available: boolean; provider?: string | null; requires_consent?: string[]; reason?: string | null }
  external_submission: boolean
  auth: { demo_login: boolean; access_token_seconds: number; refresh_transport: string }
}

export type RtiHandoff = {
  schema_version: number
  case_id: string
  portal_url: string
  portal_label: string
  jurisdiction: string
  application_text: string
  filed: boolean
  government_reference: null
  mode: string
  direct_submit: boolean
  limitations: string[]
}

export type RtiPacketResponse = {
  packet: {
    schema_version: number
    case_id: string
    description: string
    category: string | null
    location: string | null
    latitude: number | null
    longitude: number | null
    events: Array<{ created_at: string; kind: string; detail: string }>
    tasks: Array<{ agency: string; action: string; status: string }>
    assessments: Array<{ outcome: string; explanation: string }>
    case_reference?: string
    subject?: string
    place?: string
    coordinates?: string
    background?: string
    public_authority?: string
    information_sought?: string
    chronology?: string
    department_tasks?: string
    resolution_notes?: string
    citizen_declaration?: string
    application_text?: string
    filed?: boolean
    government_reference?: null
  }
  portal_url: string
  portal_label: string
  agui: {
    available: boolean
    agent_id: string
    endpoint_path: string
    fills_form: boolean
    files_on_portal: boolean
  }
}

export type RtiFormState = {
  case_reference: string
  subject: string
  place: string
  coordinates: string
  category: string
  background: string
  public_authority: string
  information_sought: string
  chronology: string
  department_tasks: string
  resolution_notes: string
  citizen_declaration: string
  application_text: string
  portal_url: string
  portal_label: string
  filed: boolean
  government_reference: null
}

export type Policy = {
  version: string
  purposes: string[]
  memory_keys: string[]
  conversation_storage: string
  optional_personal_memory: string
  data_access?: string
  external_processing: string
  evidence: string
}

export type Consent = { id: string; purpose: string; granted: boolean; policy_version: string; created_at: string }
export type Preferences = { language: string; communication: string; slow_speech: boolean; supported_intake_languages: string[] }
export type Memory = { id: string; key: string; value: string; expires_at: number | null }
export type NotificationItem = { id: string; case_id: string | null; kind?: string | null; message: string; created_at: string; read_at: string | null }

export type DataExportIndex = {
  schema_version: number
  account: { id: string; email: string; role: string; preferences: { language: string; communication: string; accessibility: unknown } | null }
  sections: string[]
  complete_archive: boolean
  limitations: string[]
}

export type DataExportPage = { section: string; items: Record<string, unknown>[]; next_cursor: string | null }

export type DeletionJob = { job_id: string; status: string; conversation_deleted: boolean; completed_at?: string | null }

export type Clarification = { type?: string; field?: string; question?: string; permitted_actions?: string[]; interruption_id?: string } | null

export type Conversation = {
  id: string
  mode: string
  language?: string
  state: { pending?: string; question?: string; category?: string; category_inferred?: boolean; heard_location?: string; description?: string; location?: string; _workflow_revision?: number }
  revision: number
  draft_id: string | null
  case_id?: string | null
  clarification?: Clarification
  messages?: { role: string; content: string }[]
}

export type ConversationSummary = { id: string; language: string; draft_id: string | null; case_id: string | null; revision: number; pending?: string; question?: string; status?: string }

export type RoutingTask = { key: string; agency: string; action: string; depends_on: string | null; status?: string; id?: string; assigned_to?: string | null }
export type RoutingPreview = {
  mode?: string
  source?: string
  ruleset_id?: string
  rules_version?: string
  rules_hash?: string
  jurisdiction?: string
  jurisdiction_verified?: boolean
  review_required?: boolean
  candidates?: { rule_id: string; agency: string; reason: string; source_ids?: string[]; official_channels?: string[]; uncertainty?: string | null }[]
  dependencies?: { task: string; prerequisite: string; reason: string }[]
  tasks?: RoutingTask[]
  limitations?: string[]
  sources?: { id: string; title: string; publisher: string; url: string; accessed_on: string; evidence: string }[]
}

export type Draft = {
  id: string
  category: string
  description: string
  location: string
  latitude: number | null
  longitude: number | null
  location_source: string | null
  location_uncertainty_m: number | null
  public_issue: boolean
  version: number
  confirmed_version: number | null
  routing_preview: RoutingPreview | null
  evidence_ids: string[]
}

export type CaseSummary = { id: string; status: string; description: string; category: string | null; location: string | null; latitude: number | null; longitude: number | null }
export type CaseDetail = {
  id: string
  status: string
  description: string
  external_submission: boolean
  dimensions?: { lifecycle: string; administrative_outcome: string; evidence_assessment: string; citizen_verification: string; escalation: string; physical_resolution_established: boolean; latest_check_cited?: boolean | null }
  draft_id?: string | null
  evidence_ids?: string[]
  work_evidence?: { id: string; task_id: string; description: string; media_type: string; width?: number; height?: number }[]
  routing_snapshot: RoutingPreview | null
  issue: { id: string; category: string; location: string; latitude: number | null; longitude: number | null; location_source: string | null; location_uncertainty_m: number | null; public_issue: boolean } | null
  tasks: RoutingTask[]
}
export type TimelineEvent = { id?: string; kind: string; detail: string; subject_id?: string | null; created_at: string }
export type ResolutionChecks = {
  physical_resolution_established?: boolean
  incomplete_task_ids?: string[]
  blocked_task_ids?: string[]
  evidence_attached?: boolean
  work_action_recorded?: boolean
  evidence_ids?: string[]
  work_event_ids?: string[]
  work_evidence_ids?: string[]
}
export type Resolution = {
  outcome: string
  version: number
  source_hash?: string | null
  rules_version?: string | null
  explanation: string
  official_response: string
  evidence_ids: string[]
  checks_at_assessment: ResolutionChecks
  dimensions?: { lifecycle: string; administrative_outcome: string; evidence_assessment: string; citizen_verification: string; escalation: string; physical_resolution_established: boolean; latest_check_cited?: boolean | null }
}
export type ResolutionVersion = { id: string; version: number; response_id?: string; official_response?: string | null; outcome: string; explanation: string; checks?: ResolutionChecks; source_hash?: string | null; rules_version?: string | null; created_at: string }
export type CitizenDecision = { id: string; assessment_id: string; assessment_version: number; decision: string; comment: string; created_at: string }
export type EscalationSummary = { id: string; version: number; content_hash: string; approved: boolean; sent: boolean }
export type Escalation = EscalationSummary & { content: string; source_manifest?: Record<string, unknown> | null }
export type PhotoCapture = {
  latitude?: number
  longitude?: number
  altitude_m?: number
  heading_degrees?: number
  heading_reference?: string
  horizontal_accuracy_m?: number
  captured_at?: string
  camera_make?: string
  camera_model?: string
}
export type EvidenceMeta = { id: string; media_type: string; width: number; height: number; sha256: string; capture?: PhotoCapture | null }
export type Job = { id: string; target_id: string; status: string; result_reference: string | null; error_code: string | null }
export type Assessment = Record<string, unknown> & { id?: string }
export type VoiceSession = { id: string; conversation_id: string; mode: string; status: string; expires_at: number; audio_processed: boolean }
export type Scenario = { id: string; label: string; turns: string[] }
export type OfficerTask = { id: string; case_id: string; agency: string; action: string; status: string }
export type DirectoryEntry = { id: string; email: string; role: string }
export type Related = { candidates: { issue_id: string; category: string; relationship: string; distance_band_m: number | null; explanation: string; location_precision: string; semantic_score?: number; semantic_provider?: string }[]; limitations: string[]; truncated?: boolean; semantic?: { available: boolean; text_allowed: boolean; image_allowed: boolean; provider: string }; likely_same?: import("./features/report/sameReport").LikelySame | null }
export type AnalyticsCount = { value: string; count: number }
export type AnalyticsScope = { role: string; visibility: string; case_count: number }
export type AnalyticsOverview = {
  scope: AnalyticsScope
  counts: {
    cases: number
    tasks: number
    citizen_evidence: number
    work_evidence: number
    escalation_dossiers: number
    confirmed_issue_links: number
  }
  limitations: string[]
}
export type AnalyticsCategories = { scope: AnalyticsScope; categories: AnalyticsCount[]; limitations: string[] }
export type AnalyticsDependencies = {
  scope: AnalyticsScope
  tasks_by_status: AnalyticsCount[]
  dependency_edges: number
  blocked_tasks: number
  simulated: boolean
  jurisdiction_verified: boolean
  limitations: string[]
}
export type AnalyticsRecurrence = {
  scope: AnalyticsScope
  confirmed_links: AnalyticsCount[]
  inferred_recurrence: boolean
  merged: boolean
  limitations: string[]
}
export type AnalyticsNeglect = {
  scope: AnalyticsScope
  score_available: boolean
  score: number | null
  stored_indicators: {
    open_cases: number
    oldest_open_case_age_days: number | null
    unassigned_tasks: number
    awaiting_citizen_verification: number
  }
  limitations: string[]
}
export type PublicIssueCollection = {
  type: "FeatureCollection"
  features: { type: "Feature"; id: string; geometry: { type: "Point"; coordinates: [number, number] }; properties: { category: string; location_precision: string; location_uncertainty_m: number } }[]
  next_cursor: string | null
  limitations: string[]
}

export function latestGranted(records: Consent[], purpose: string): boolean {
  return records.find((record) => record.purpose === purpose)?.granted === true
}

export function strings(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : []
}

/** GET /api/v1/cases/overview — one row per case for the citizen home page. */
export type CaseOverview = CaseSummary & {
  created_at?: string
  updated_at?: string
  dimensions?: CaseDetail["dimensions"]
  open_tasks?: { id: string; key: string; action: string; agency: string; status: string; depends_on: string | null }[]
  agencies?: string[]
  latest_decision?: { decision: string; comment: string; assessment_version: number; created_at: string } | null
  next_step?: string
}
