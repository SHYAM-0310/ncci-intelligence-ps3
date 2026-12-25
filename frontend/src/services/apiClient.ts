import type {
  ActiveRuleBundleResponse,
  ClaimProcessRequestPayload,
  ClaimProcessResponse,
  CustomRuleDetail,
  CustomRuleListResponse,
  CustomRulePayload,
  CustomRuleStatus,
  CustomRuleType,
  CustomRuleVersion,
  CustomRuleVersionHistoryResponse,
  HealthResponse,
  OverlaySnapshot,
  ParseResponse,
  PublicationsListResponse,
  RuleCategory,
  RuleVersionsResponse,
  SimulationClaim,
  SimulationResponse,
  ValidationResponse,
} from "../types/api";

// Empty string in Vite dev mode uses the same-origin proxy to http://127.0.0.1:8000.
// In production (e.g., Vercel), set VITE_API_URL to your deployed backend origin.
export const API_BASE_URL = (
  import.meta.env.VITE_API_URL ||
  import.meta.env.VITE_API_BASE_URL ||
  ""
).replace(/\/$/, "");
export const DEFAULT_TIMEOUT_MS = 15_000;

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  timeoutMs: number = DEFAULT_TIMEOUT_MS
): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers: {
        Accept: "application/json",
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.headers ?? {}),
      },
      signal: controller.signal,
    });

    const text = await res.text();
    let parsed: unknown = null;
    try {
      parsed = text ? JSON.parse(text) : null;
    } catch {
      parsed = null;
    }

    if (!res.ok) {
      let detail = `HTTP ${res.status} error`;
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        const rawDetail = (parsed as { detail: unknown }).detail;
        detail = typeof rawDetail === "string" ? rawDetail : JSON.stringify(rawDetail);
      }
      throw new ApiError(res.status, detail);
    }
    return parsed as T;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError(0, "Request timed out while contacting the backend API.");
    }
    throw new ApiError(
      0,
      `Unable to reach the backend API (${API_BASE_URL || "http://localhost:8000"}). Confirm the FastAPI server is running.`
    );
  } finally {
    window.clearTimeout(timer);
  }
}

export const apiClient = {
  getHealth: () => request<HealthResponse>("/health"),

  // Distinguishes HTTP 503 { status: "unavailable", active_bundle_available: false }
  // (backend live, no CMS Parquets loaded) from true network/server outages.
  getHealthStatus: async (): Promise<{ health: HealthResponse; httpStatus: number }> => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), DEFAULT_TIMEOUT_MS);
    try {
      const res = await fetch(`${API_BASE_URL}/health`, {
        headers: { Accept: "application/json" },
        signal: controller.signal,
      });
      const text = await res.text();
      let parsed: unknown = null;
      try {
        parsed = text ? JSON.parse(text) : null;
      } catch {
        parsed = null;
      }
      if (parsed && typeof parsed === "object" && "status" in parsed && "active_bundle_available" in parsed) {
        return { health: parsed as HealthResponse, httpStatus: res.status };
      }
      throw new ApiError(res.status, `HTTP ${res.status} error`);
    } catch (err) {
      if (err instanceof ApiError) throw err;
      if (err instanceof DOMException && err.name === "AbortError") {
        throw new ApiError(0, "Request timed out while contacting the backend API.");
      }
      throw new ApiError(
        0,
        `Unable to reach the backend API (${API_BASE_URL || "http://localhost:8000"}). Confirm the FastAPI server is running.`
      );
    } finally {
      window.clearTimeout(timer);
    }
  },

  // CMS Rule Reference (strictly read-only)
  getCmsActive: () => request<ActiveRuleBundleResponse>("/api/v1/rules/active"),
  getCmsVersions: () => request<RuleVersionsResponse>("/api/v1/rules/versions"),

  // Live Claim Adjudication
  processClaim: (payload: ClaimProcessRequestPayload) =>
    request<ClaimProcessResponse>(
      "/api/v1/claims/process",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      30_000
    ),

  // Custom Rule Editor
  parseRule: (instruction: string, author: string) =>
    request<ParseResponse>("/api/v1/custom-rules/parse", {
      method: "POST",
      body: JSON.stringify({ instruction, author }),
    }),

  createDraft: (params: {
    rule_type: CustomRuleType;
    payload: CustomRulePayload;
    author: string;
    plain_language_text?: string | null;
    change_note?: string | null;
    rule_key?: string;
    version_id?: string;
  }) =>
    request<CustomRuleVersion>("/api/v1/custom-rules/drafts", {
      method: "POST",
      body: JSON.stringify(params),
    }),

  listCustomRules: (filters?: {
    rule_type?: CustomRuleType | "";
    status?: CustomRuleStatus | "";
    quarter?: string;
    procedure_code?: string;
    offset?: number;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (filters?.rule_type) qs.set("rule_type", filters.rule_type);
    if (filters?.status) qs.set("status", filters.status);
    if (filters?.quarter) qs.set("quarter", filters.quarter);
    if (filters?.procedure_code) qs.set("procedure_code", filters.procedure_code);
    if (filters?.offset !== undefined) qs.set("offset", String(filters.offset));
    if (filters?.limit !== undefined) qs.set("limit", String(filters.limit));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<CustomRuleListResponse>(`/api/v1/custom-rules${suffix}`);
  },

  getCustomRule: (ruleId: string) =>
    request<CustomRuleDetail>(`/api/v1/custom-rules/${encodeURIComponent(ruleId)}`),

  getRuleVersions: (ruleId: string) =>
    request<CustomRuleVersionHistoryResponse>(
      `/api/v1/custom-rules/${encodeURIComponent(ruleId)}/versions`
    ),

  validateRule: (ruleId: string) =>
    request<ValidationResponse>(
      `/api/v1/custom-rules/${encodeURIComponent(ruleId)}/validate`,
      { method: "POST" }
    ),

  simulateRule: (
    ruleId: string,
    params: {
      category: RuleCategory;
      claims: SimulationClaim[];
      simulation_quarter?: string | null;
      actor?: string;
    }
  ) =>
    request<SimulationResponse>(
      `/api/v1/custom-rules/${encodeURIComponent(ruleId)}/simulate`,
      {
        method: "POST",
        body: JSON.stringify(params),
      },
      30_000
    ),

  approveRule: (
    ruleId: string,
    params: { version_id: string; approver: string; confirmed: boolean; approval_note?: string }
  ) =>
    request<CustomRuleVersion>(
      `/api/v1/custom-rules/${encodeURIComponent(ruleId)}/approve`,
      {
        method: "POST",
        body: JSON.stringify(params),
      }
    ),

  publishRule: (
    ruleId: string,
    params: { version_id: string; publisher: string; confirmed: boolean; publish_note?: string }
  ) =>
    request<{ rule_key: string; published_rule_version_id: string; overlay_snapshot: OverlaySnapshot }>(
      `/api/v1/custom-rules/${encodeURIComponent(ruleId)}/publish`,
      {
        method: "POST",
        body: JSON.stringify(params),
      }
    ),

  listPublications: () =>
    request<PublicationsListResponse>("/api/v1/custom-rules/publications"),

  getActivePublication: () =>
    request<OverlaySnapshot>("/api/v1/custom-rules/publications/active"),

  rollbackPublication: (
    snapshotId: string,
    params: { actor: string; reason: string; confirmed: boolean }
  ) =>
    request<OverlaySnapshot>(
      `/api/v1/custom-rules/publications/${encodeURIComponent(snapshotId)}/rollback`,
      {
        method: "POST",
        body: JSON.stringify(params),
      }
    ),
};
