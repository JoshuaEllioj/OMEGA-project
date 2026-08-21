export type Status = {
  product: string;
  version: string;
  onboarding_complete: boolean;
  local_only: boolean;
  hardware: { cuda: boolean; gpu: string | null; vram_mb: number; driver: string | null };
  model: { available: boolean; installed: boolean; provider: string; model: string; error?: string };
  model_job: { state: string; progress: number; status: string };
  approved_roots: string[];
  skill_count: number;
  goal_count: number;
};

export type Message = { id: string; ts: number; role: "user" | "assistant"; content: string; metadata: Record<string, unknown> };
export type PermissionRequest = { id: string; tool: string; arguments: Record<string, unknown>; scopes: string[]; high_impact: boolean };
export type ChatResult = { text: string; task_id: string; cortex_calls: number; permission_request?: PermissionRequest; learned_skill?: string };
export type Skill = { id: string; version: number; description: string; status: string; state_label: string; reliability_percent: number; uses: number; last_used?: number; tools: string[]; permissions: string[]; inputs: Record<string, unknown>; dependencies?: { name?: string; version?: string; skill_id?: string }[]; assumptions?: { key: string; equals?: unknown; required?: boolean }[]; reality_contract?: Record<string, unknown>; composition?: { expansion?: string[]; source?: string }; portability?: { mode?: string }; tests?: unknown[] };
export type Goal = { id: string; title: string; state: string; next_action: string; deadline?: string; blocked_reason: string; updated_at: number; desired_state?: Record<string, unknown>; current_state?: Record<string, unknown>; dependencies?: Record<string, unknown>[]; assumptions?: { key: string; equals?: unknown }[]; triggers?: Record<string, unknown>[] };
export type Activity = { id: string; ts: number; kind: string; title: string; detail: Record<string, unknown>; status: string };
export type Permission = { scope: string; granted: number; standing: number; updated_at: number };
export type Opportunity = { id: string; workflow: string; mode: string; target: string; score: number; confidence: number; evidence: Record<string, unknown>; status: string };
export type Today = { goals: Goal[]; next_actions: Goal[]; needs_attention: Skill[]; opportunities: Opportunity[]; recent_growth: Activity[]; work_insights: { enabled: boolean; mode: string; can_execute: boolean } };
