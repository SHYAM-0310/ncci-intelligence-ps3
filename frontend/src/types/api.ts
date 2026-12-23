export type CustomRuleType = "PTP_CUSTOM" | "MUE_CUSTOM";

export type CustomRuleStatus =
  | "DRAFT"
  | "VALIDATED"
  | "SIMULATED"
  | "APPROVED"
  | "PUBLISHED"
  | "ROLLED_BACK"
  | "REJECTED";

export type RuleCategory = "practitioner" | "hospital" | "dme";

export interface PTPCustomPayload {
  column_1: string;
  column_2: string;
  modifier_indicator: "0" | "1" | "9";
  category: "practitioner" | "hospital";
  quarter: string;
  effective_date: string;
  deletion_date: string | null;
  rationale: string;
}

export interface MUECustomPayload {
  procedure_code: string;
  mue_value: number;
  mai_code: 1 | 2 | 3;
  category: RuleCategory;
  quarter: string;
  effective_date: string;
  deletion_date: string | null;
  rationale: string;
}

export type CustomRulePayload = PTPCustomPayload | MUECustomPayload;

export interface CustomRuleVersion {
  version_id: string;
  rule_key: string;
  parent_version_id: string | null;
  version_number: number;
  rule_type: CustomRuleType;
  status: CustomRuleStatus;
  author: string;
  created_at_utc: string;
  quarter: string;
  category: string;
  payload: CustomRulePayload;
  plain_language_text: string | null;
  change_note: string | null;
  payload_sha256: string;
  provenance: string;
}

export interface CustomRuleDetail {
  rule_key: string;
  rule_type: CustomRuleType;
  created_at_utc: string;
  current_version: CustomRuleVersion;
}

export interface CustomRuleListResponse {
  total: number;
  offset: number;
  limit: number;
  items: CustomRuleVersion[];
}

export interface CustomRuleVersionHistoryResponse {
  rule_key: string;
  total: number;
  versions: CustomRuleVersion[];
}

export interface ParseResponse {
  status: "PARSED" | "NEEDS_CLARIFICATION" | "UNSUPPORTED";
  rule_type: CustomRuleType | null;
  extracted_fields: Record<string, unknown>;
  missing_fields: string[];
  ambiguities: string[];
  explanation: string;
  has_draft: boolean;
  confidence: number;
  parsed_payload: Record<string, unknown> | null;
}

export interface ConflictFinding {
  conflict_type: string;
  severity: "BLOCKER" | "WARNING" | "INFO";
  message: string;
  existing_rule_source: string;
  existing_rule_ref: string;
  details: Record<string, unknown>;
}

export interface ValidationResponse {
  rule_key: string;
  version_id: string;
  validation_status: "VALID" | "VALID_WITH_WARNINGS" | "INVALID";
  is_valid: boolean;
  schema_errors: string[];
  exact_duplicates: ConflictFinding[];
  conflicts: ConflictFinding[];
  warnings: ConflictFinding[];
  checked_cms_snapshot_id: string | null;
  historical_data_available: boolean;
  summary: string;
}

export interface SimulationClaimLine {
  claim_line_id: string;
  procedure_code: string | null;
  units?: number | null;
  modifier_1?: string | null;
  beneficiary_id?: string | null;
  provider_id?: string | null;
}

export interface SimulationClaim {
  claim_id: string;
  date_of_service: string;
  category: RuleCategory;
  beneficiary_id?: string | null;
  provider_id?: string | null;
  lines: SimulationClaimLine[];
}

export interface SimulationClaimSummary {
  claim_id: string | null;
  baseline_status: string;
  proposed_status: string;
  unchanged_cms_edits: number;
  custom_new_edits: number;
  custom_new_unresolved: number;
  validation_issues?: string[];
  custom_findings?: Array<{
    rule_id: string;
    outcome: string;
    affected_line_ids: string[];
    provenance: string;
  }>;
}

export interface SimulationResponse {
  simulation_id: string;
  rule_key: string;
  version_id: string;
  cms_snapshot_id: string;
  quarter: string;
  category: string;
  claims_evaluated: number;
  lines_evaluated: number;
  failed_claims: number;
  baseline_counts: Record<string, number>;
  proposed_counts: Record<string, number>;
  newly_detected_edits: number;
  removed_edits: number;
  unchanged_edits: number;
  changed_outcomes: number;
  newly_unresolved_evaluations: number;
  affected_claims: number;
  affected_lines: number;
  per_claim_summaries: SimulationClaimSummary[];
  warnings: string[];
  limitations: string[];
  is_simulated: boolean;
  simulated_at_utc: string;
  duration_ms: number;
}

export interface OverlaySnapshot {
  snapshot_id: string;
  version: number;
  parent_snapshot_id: string | null;
  quarter_scope: string[];
  rule_count: number;
  version_ids: string[];
  content_sha256: string;
  published_at_utc: string;
  published_by: string;
  event_type: "INITIAL_EMPTY" | "PUBLISHED" | "ROLLED_BACK";
  restored_from_snapshot_id: string | null;
  note: string | null;
  provenance: string;
}

export interface PublicationsListResponse {
  total: number;
  publications: OverlaySnapshot[];
}

export interface HealthResponse {
  status: "ok" | "unavailable";
  service: string;
  active_bundle_available: boolean;
  active_snapshot_id: string | null;
  loaded_quarters: string[];
}

export interface TableMetadataResponse {
  rule_type: "ptp" | "mue";
  quarter: string;
  category: string;
  version: string | null;
  row_count: number;
  active_row_count: number;
  deleted_row_count: number;
  duplicate_exact_row_count: number;
  table_file: string;
  parquet_sha256: string;
  completeness_status: string;
}

export interface RuleVersionsResponse {
  active_snapshot_id: string;
  loaded_at_utc: string;
  loaded_quarters: string[];
  quarter_windows: Record<string, [string, string]>;
  total_ptp_rows: number;
  total_mue_rows: number;
  ptp_tables: TableMetadataResponse[];
  mue_tables: TableMetadataResponse[];
  unavailable_historical_eras: string[];
}

export interface ActiveRuleBundleResponse {
  snapshot_id: string;
  activated_at_utc: string;
  loaded_at_utc: string;
  loaded_quarters: string[];
  quarter_windows: Record<string, [string, string]>;
  total_ptp_rows: number;
  total_mue_rows: number;
  ptp_versions: Record<string, string | null>;
  mue_versions: Record<string, string | null>;
  unavailable_historical_eras: string[];
}

export interface ClaimLineInput {
  claim_line_id: string;
  procedure_code: string | null;
  units?: number | null;
  modifier_1?: string | null;
}

export interface ClaimProcessRequestPayload {
  claim_id: string;
  date_of_service: string;
  category: RuleCategory;
  beneficiary_id?: string | null;
  provider_id?: string | null;
  lines: ClaimLineInput[];
  apply_custom_overlay: boolean;
}

export interface CustomFinding {
  edit_type: "CUSTOM_PTP" | "CUSTOM_MUE" | string;
  rule_key: string;
  version_id: string;
  rule_id: string;
  claim_id?: string | null;
  affected_line_ids: string[];
  procedure_codes: string[];
  modifier_indicator?: string;
  mue_value?: number;
  mai_code?: number;
  reported_units?: number | null;
  aggregated_units?: number;
  outcome: string;
  provenance: string;
  payload_sha256: string;
  rationale?: string;
  overlay_snapshot_id?: string;
  overlay_version?: number;
}

export interface ClaimProcessResponse {
  snapshot_id: string;
  claim_id: string | null;
  date_of_service: string | null;
  selected_quarter: string | null;
  resolution_mode: string | null;
  category: RuleCategory;
  input_line_count: number;
  processing_status: string;
  validation_issues: string[];
  ptp_report: Record<string, unknown> | null;
  mue_report: Record<string, unknown> | null;
  explanation_report: Record<string, unknown> | null;
  summary_counts: Record<string, number>;
  is_simulated: boolean;
  limitation_note: string | null;
  elapsed_ms: number;
  custom_overlay_applied: boolean;
  custom_overlay_snapshot_id: string | null;
  custom_overlay_version: number | null;
  custom_findings: CustomFinding[];
  custom_finding_counts: Record<string, number>;
}
