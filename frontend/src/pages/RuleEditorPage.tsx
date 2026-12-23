import { useState } from "react";
import type { NavPage } from "../components/Layout";
import { LineageStepper, type LineageStep } from "../components/LineageStepper";
import { StatusBadge } from "../components/StatusBadge";
import { apiClient, ApiError } from "../services/apiClient";
import type {
  CustomRuleType,
  CustomRuleVersion,
  ParseResponse,
  RuleCategory,
} from "../types/api";

interface RuleEditorPageProps {
  onRuleCreated: (ruleKey: string) => void;
  onNotify: (kind: "success" | "error" | "info", message: string) => void;
  onNavigate: (page: NavPage) => void;
}

const PRESETS = [
  {
    tag: "PTP",
    cls: "ptp",
    label: "Block Z1001 with Z1002 in practitioner (2027_Q1, mod ind 0)",
    text: "Block procedure Z1001 with Z1002 in practitioner for 2027_Q1 modifier indicator 0 effective 2027-01-01",
  },
  {
    tag: "MUE",
    cls: "mue",
    label: "Limit Z9001 to 3 units MAI 1 in practitioner (2027_Q1)",
    text: "Limit procedure Z9001 to 3 units MAI 1 in practitioner for 2027_Q1 effective 2027-01-01",
  },
  {
    tag: "TEST",
    cls: "test",
    label: "Ambiguous instruction check",
    text: "Limit this procedure to a few units.",
  },
];

export function RuleEditorPage({ onRuleCreated, onNotify, onNavigate }: RuleEditorPageProps) {
  const [instruction, setInstruction] = useState("");
  const [author, setAuthor] = useState("analyst_1");
  const [parseResult, setParseResult] = useState<ParseResponse | null>(null);
  const [parsing, setParsing] = useState(false);

  const [ruleType, setRuleType] = useState<CustomRuleType>("PTP_CUSTOM");
  const [category, setCategory] = useState<RuleCategory>("practitioner");
  const [quarter, setQuarter] = useState("2027_Q1");
  const [effectiveDate, setEffectiveDate] = useState("2027-01-01");
  const [deletionDate, setDeletionDate] = useState("");
  const [rationale, setRationale] = useState("");
  const [changeNote, setChangeNote] = useState("");

  const [column1, setColumn1] = useState("");
  const [column2, setColumn2] = useState("");
  const [modInd, setModInd] = useState<"0" | "1" | "9">("0");

  const [procCode, setProcCode] = useState("");
  const [mueValue, setMueValue] = useState("3");
  const [maiCode, setMaiCode] = useState<1 | 2 | 3>(1);

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<CustomRuleVersion | null>(null);

  const applyParsedFields = (res: ParseResponse) => {
    const f = res.parsed_payload ?? res.extracted_fields;
    if (res.rule_type) setRuleType(res.rule_type);
    if (typeof f.category === "string") setCategory(f.category as RuleCategory);
    if (typeof f.quarter === "string") setQuarter(f.quarter);
    if (typeof f.effective_date === "string") setEffectiveDate(f.effective_date);
    if (typeof f.deletion_date === "string") setDeletionDate(f.deletion_date);
    else setDeletionDate("");
    if (typeof f.rationale === "string") setRationale(f.rationale);

    if (res.rule_type === "PTP_CUSTOM") {
      if (typeof f.column_1 === "string") setColumn1(f.column_1);
      if (typeof f.column_2 === "string") setColumn2(f.column_2);
      if (f.modifier_indicator === "0" || f.modifier_indicator === "1" || f.modifier_indicator === "9") {
        setModInd(f.modifier_indicator);
      }
    } else if (res.rule_type === "MUE_CUSTOM") {
      if (typeof f.procedure_code === "string") setProcCode(f.procedure_code);
      if (typeof f.mue_value === "number") setMueValue(String(f.mue_value));
      if (f.mai_code === 1 || f.mai_code === 2 || f.mai_code === 3) setMaiCode(f.mai_code);
    }
  };

  const handleParse = async () => {
    setError(null);
    setCreated(null);
    if (!instruction.trim()) {
      setError("Enter a plain-language instruction before parsing.");
      return;
    }
    setParsing(true);
    try {
      const res = await apiClient.parseRule(instruction.trim(), author.trim() || "analyst_1");
      setParseResult(res);
      applyParsedFields(res);
      onNotify(res.status === "PARSED" ? "info" : "error", `Parser returned ${res.status}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to parse instruction.");
    } finally {
      setParsing(false);
    }
  };

  const handleCreateDraft = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setCreated(null);

    if (!author.trim() || !rationale.trim()) {
      setError("Author and rationale are required to create a draft rule.");
      return;
    }
    if (ruleType === "PTP_CUSTOM" && category === "dme") {
      setError("CMS does not publish PTP edits for DME. Choose practitioner or hospital.");
      return;
    }

    const payload =
      ruleType === "PTP_CUSTOM"
        ? {
            column_1: column1.trim().toUpperCase(),
            column_2: column2.trim().toUpperCase(),
            modifier_indicator: modInd,
            category: category === "dme" ? "practitioner" : category,
            quarter: quarter.trim(),
            effective_date: effectiveDate.trim(),
            deletion_date: deletionDate.trim() || null,
            rationale: rationale.trim(),
          }
        : {
            procedure_code: procCode.trim().toUpperCase(),
            mue_value: Number(mueValue),
            mai_code: maiCode,
            category,
            quarter: quarter.trim(),
            effective_date: effectiveDate.trim(),
            deletion_date: deletionDate.trim() || null,
            rationale: rationale.trim(),
          };

    setSaving(true);
    try {
      const rec = await apiClient.createDraft({
        rule_type: ruleType,
        payload,
        author: author.trim(),
        plain_language_text: instruction.trim() || null,
        change_note: changeNote.trim() || "Created via NCCI Intelligence Rule Studio",
      });
      setCreated(rec);
      onRuleCreated(rec.rule_key);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to save draft.");
    } finally {
      setSaving(false);
    }
  };

  const steps: LineageStep[] = [
    { id: "nl", label: "1. Natural Language", state: instruction.trim() ? "done" : "active" },
    { id: "parse", label: "2. Parse", state: parseResult ? "done" : instruction.trim() ? "active" : "pending" },
    { id: "struct", label: "3. Structured Rule", state: created ? "done" : parseResult?.status === "PARSED" ? "active" : "pending" },
    { id: "save", label: "4. Save Draft", state: created ? "done" : "pending" },
    { id: "val", label: "5. Validate", state: "pending" },
  ];

  const confidencePct = parseResult ? Math.round(parseResult.confidence * 100) : 0;
  const modLabel = modInd === "0" ? "No Bypass" : modInd === "1" ? "Modifier Bypass" : "Not Applicable";

  return (
    <div>
      <div className="lineage-stepper-bar">
        <LineageStepper steps={steps} ariaLabel="Rule Studio authoring steps" />
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {created && (
        <div className="alert alert-success">
          Created immutable draft <strong className="mono">{created.rule_key}</strong> (version{" "}
          <strong className="mono">{created.version_id}</strong>, <StatusBadge value={created.status} />).
          <div className="btn-row" style={{ marginTop: 8 }}>
            <button type="button" className="btn btn-primary" onClick={() => onNavigate("validation")}>
              Proceed to Validation Center
            </button>
            <button type="button" className="btn" onClick={() => onNavigate("library")}>
              View in Rule Library
            </button>
          </div>
        </div>
      )}

      {/* Connected Full-Height Split-Screen Workstation */}
      <div className="studio-workbench">
        {/* LEFT PANE: Natural-Language Instruction Console */}
        <div className="studio-pane studio-pane-left">
          <div className="studio-pane-header">
            <span className="studio-pane-title">Instruction</span>
            <span className="badge badge-muted">Deterministic Parser · No Auto-Save</span>
          </div>

          <div className="section-overline">Scenario Presets</div>
          <div className="preset-list">
            {PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                className="preset-row"
                onClick={() => setInstruction(p.text)}
              >
                <span className={`preset-tag ${p.cls}`}>[{p.tag}]</span>
                <span>{p.label}</span>
              </button>
            ))}
          </div>

          <div className="field" style={{ flex: 1 }}>
            <label htmlFor="nl-input">Plain-language rule statement</label>
            <textarea
              id="nl-input"
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
              placeholder="Example: Block procedure Z1001 with Z1002 in practitioner for 2027_Q1 modifier indicator 0 effective 2027-01-01"
              style={{ minHeight: 156, fontSize: 13.5 }}
            />
          </div>

          <div className="btn-row">
            <button type="button" className="btn btn-primary" onClick={() => void handleParse()} disabled={parsing}>
              {parsing ? "Parsing…" : "Parse Instruction"}
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => {
                setInstruction("");
                setParseResult(null);
              }}
            >
              Clear
            </button>
          </div>

          {parseResult && (
            <div className="confidence-block">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <span style={{ fontSize: 12, fontWeight: 600, color: parseResult.status === "PARSED" ? "var(--teal)" : "var(--amber)" }}>
                  {confidencePct}% Match · {parseResult.status}
                  {parseResult.rule_type ? ` as ${parseResult.rule_type}` : ""}
                </span>
                <StatusBadge value={parseResult.status} />
              </div>
              <div className="confidence-track">
                <div
                  className={`confidence-fill${parseResult.status !== "PARSED" ? " warn" : ""}`}
                  style={{ width: `${confidencePct}%` }}
                />
              </div>
              <div
                className={`alert ${
                  parseResult.status === "PARSED"
                    ? "alert-info"
                    : parseResult.status === "NEEDS_CLARIFICATION"
                    ? "alert-warning"
                    : "alert-error"
                }`}
                style={{ marginTop: 10, marginBottom: 0 }}
              >
                {parseResult.explanation}
                {parseResult.missing_fields.length > 0 && (
                  <div style={{ marginTop: 6 }}>
                    <strong>Missing fields:</strong> <span className="mono">{parseResult.missing_fields.join(", ")}</span>
                  </div>
                )}
                {parseResult.ambiguities.length > 0 && (
                  <div style={{ marginTop: 6 }}>
                    <strong>Ambiguities:</strong> {parseResult.ambiguities.join(" ")}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* RIGHT PANE: Structured Rule Inspector */}
        <form className="studio-pane studio-pane-right" onSubmit={(e) => void handleCreateDraft(e)}>
          <div className="studio-pane-header">
            <span className="studio-pane-title">Structured Rule Inspector</span>
            <span className="badge badge-info">{ruleType}</span>
          </div>

          {/* Signature Rule Lineage Visual Diagram */}
          <div className="rule-preview-diagram" aria-label="Rule lineage visual preview">
            <div className="rule-preview-nodes">
              {ruleType === "PTP_CUSTOM" ? (
                <>
                  <span className="code-node">{column1.trim().toUpperCase() || "COL 1"}</span>
                  <span className="code-arrow" aria-hidden="true">→</span>
                  <span className="code-node">{column2.trim().toUpperCase() || "COL 2"}</span>
                </>
              ) : (
                <>
                  <span className="code-node">{procCode.trim().toUpperCase() || "HCPCS"}</span>
                  <span className="code-arrow" aria-hidden="true">≤</span>
                  <span className="code-node">{mueValue || "0"} units</span>
                </>
              )}
            </div>
            <div className="rule-preview-meta">
              {ruleType === "PTP_CUSTOM" ? (
                <span className="meta-chip">Mod Ind: {modInd} ({modLabel})</span>
              ) : (
                <span className="meta-chip">MAI {maiCode}</span>
              )}
              <span className="meta-chip">{category}</span>
              <span className="meta-chip mono">{quarter || "Quarter"}</span>
            </div>
          </div>

          <div className="form-section">
            <div className="section-overline">Identity &amp; Scope</div>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="rule-type">Rule Type</label>
                <select id="rule-type" value={ruleType} onChange={(e) => setRuleType(e.target.value as CustomRuleType)}>
                  <option value="PTP_CUSTOM">PTP_CUSTOM</option>
                  <option value="MUE_CUSTOM">MUE_CUSTOM</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="category">Category</label>
                <select id="category" value={category} onChange={(e) => setCategory(e.target.value as RuleCategory)}>
                  <option value="practitioner">practitioner</option>
                  <option value="hospital">hospital</option>
                  {ruleType === "MUE_CUSTOM" && <option value="dme">dme</option>}
                </select>
              </div>
              <div className="field">
                <label htmlFor="quarter">Quarter</label>
                <input id="quarter" className="mono" value={quarter} onChange={(e) => setQuarter(e.target.value)} placeholder="2027_Q1" />
              </div>
              <div className="field">
                <label htmlFor="author">Author</label>
                <input id="author" value={author} onChange={(e) => setAuthor(e.target.value)} />
              </div>
            </div>
          </div>

          <div className="form-section">
            <div className="section-overline">{ruleType === "PTP_CUSTOM" ? "Procedure Pair & Modifier" : "Procedure & Unit Limit"}</div>
            <div className="form-grid">
              {ruleType === "PTP_CUSTOM" ? (
                <>
                  <div className="field">
                    <label htmlFor="col1">Column 1 Code</label>
                    <input id="col1" className="mono" value={column1} onChange={(e) => setColumn1(e.target.value)} placeholder="Z1001" required />
                  </div>
                  <div className="field">
                    <label htmlFor="col2">Column 2 Code</label>
                    <input id="col2" className="mono" value={column2} onChange={(e) => setColumn2(e.target.value)} placeholder="Z1002" required />
                  </div>
                  <div className="field" style={{ gridColumn: "1 / -1" }}>
                    <label htmlFor="modind">Modifier Indicator</label>
                    <select id="modind" value={modInd} onChange={(e) => setModInd(e.target.value as "0" | "1" | "9")}>
                      <option value="0">0 — No bypass allowed</option>
                      <option value="1">1 — NCCI modifier may bypass</option>
                      <option value="9">9 — Not applicable</option>
                    </select>
                  </div>
                </>
              ) : (
                <>
                  <div className="field">
                    <label htmlFor="proc">Procedure Code</label>
                    <input id="proc" className="mono" value={procCode} onChange={(e) => setProcCode(e.target.value)} placeholder="Z9001" required />
                  </div>
                  <div className="field">
                    <label htmlFor="mueval">MUE Value (Units)</label>
                    <input id="mueval" className="mono" type="number" min={0} value={mueValue} onChange={(e) => setMueValue(e.target.value)} required />
                  </div>
                  <div className="field" style={{ gridColumn: "1 / -1" }}>
                    <label htmlFor="mai">MAI Code</label>
                    <select id="mai" value={maiCode} onChange={(e) => setMaiCode(Number(e.target.value) as 1 | 2 | 3)}>
                      <option value={1}>1 — Line Edit</option>
                      <option value={2}>2 — DOS Policy Edit</option>
                      <option value={3}>3 — DOS Clinical Edit</option>
                    </select>
                  </div>
                </>
              )}
            </div>
          </div>

          <div className="form-section">
            <div className="section-overline">Effective Window</div>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="eff">Effective Date</label>
                <input id="eff" className="mono" value={effectiveDate} onChange={(e) => setEffectiveDate(e.target.value)} required />
              </div>
              <div className="field">
                <label htmlFor="del">Deletion Date (optional)</label>
                <input id="del" className="mono" value={deletionDate} onChange={(e) => setDeletionDate(e.target.value)} placeholder="Optional" />
              </div>
            </div>
          </div>

          <div className="form-section">
            <div className="section-overline">Rationale &amp; Notes</div>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="rationale">Rationale (required)</label>
                <input id="rationale" value={rationale} onChange={(e) => setRationale(e.target.value)} placeholder="Clinical / payment integrity reason" required />
              </div>
              <div className="field">
                <label htmlFor="note">Change Note (optional)</label>
                <input id="note" value={changeNote} onChange={(e) => setChangeNote(e.target.value)} placeholder="Draft creation note" />
              </div>
            </div>
          </div>

          <div className="studio-footer">
            <span className="muted" style={{ fontSize: 11.5 }}>Stored as append-only DRAFT — never auto-published.</span>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Saving Draft…" : "Confirm & Save Draft"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
