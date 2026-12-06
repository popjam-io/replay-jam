export interface Session {
  id: string;
  title: string;
  url: string;
  started_at: string;
  duration_ms: number;
  active_ms: number;
  event_count: number;
  viewport: { width: number; height: number };
  status:
    | "recording"
    | "ready"
    | "queued"
    | "reviewing"
    | "reviewed"
    | "failed";
  is_demo: boolean;
  viewed: boolean;
  finding_count: number;
  error: string | null;
}
export interface Finding {
  id: string;
  session_id: string;
  kind: string;
  severity: "blocks_task" | "slows_task" | "cosmetic";
  title: string;
  what_happened: string;
  t_start_ms: number;
  t_end_ms: number;
  route: string;
  evidence: { type: "event" | "frame"; ref: string; note: string }[];
  repro_steps: string[];
  suggested_issue: { title: string; body: string } | null;
  human_verdict: "useful" | "incorrect" | null;
}
export interface Report {
  summary: string;
  outcome: string;
  journey: { t_ms: number; route: string; action: string }[];
  confidence: string;
  confidence_reason: string;
  coverage: { frames_shown: number; limits: string[] };
  model: string;
  cost_usd: number | null;
  duration_ms: number;
  is_demo: boolean;
}
export interface Job {
  id: string;
  session_id: string;
  status: "queued" | "running" | "completed" | "failed";
  stage: string;
  error: string | null;
  attempts: number;
  created_at: string;
  completed_at: string | null;
  cost_usd: number | null;
}
export interface SessionDetail extends Session {
  report: Report | null;
  findings: Finding[];
  job: Job | null;
  timeline: { t_ms: number; kind: string; text: string }[];
}
export interface ReplayEvent {
  type: number;
  timestamp: number;
  data?: unknown;
}
export interface EventData {
  events: ReplayEvent[];
  origin_ms: number;
  gaps: (
    | {
        start_ms?: number;
        end_ms?: number | null;
        from_ms?: number;
        to_ms?: number | null;
      }
    | [number, number]
  )[];
}
export interface Config {
  project: {
    id: string;
    name: string;
    capture_key: string;
    allowed_origins: string[];
  };
  model: string;
  model_configured: boolean;
  retention_days: number;
  daily_review_limit: number;
  public_url: string;
  demo_mode: boolean;
}
export type ConfigPatch = {
  name?: string;
  allowed_origins?: string[];
  retention_days?: number;
  daily_review_limit?: number;
};
export interface FixtureManifest {
  sessions: { session: Session; detail: SessionDetail; events: EventData }[];
}
