import { useEffect } from "react";

interface ConfirmModalProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  confirmVariant?: "primary" | "danger" | "success";
  actorLabel: string;
  actorValue: string;
  onActorChange: (val: string) => void;
  noteLabel?: string;
  noteValue?: string;
  onNoteChange?: (val: string) => void;
  busy?: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}

export function ConfirmModal({
  open,
  title,
  description,
  confirmLabel,
  confirmVariant = "primary",
  actorLabel,
  actorValue,
  onActorChange,
  noteLabel,
  noteValue = "",
  onNoteChange,
  busy = false,
  onCancel,
  onConfirm,
}: ConfirmModalProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busy) onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, busy, onCancel]);

  if (!open) return null;

  const btnCls =
    confirmVariant === "danger"
      ? "btn btn-danger"
      : confirmVariant === "success"
      ? "btn btn-forest"
      : "btn btn-primary";

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onCancel();
      }}
    >
      <div className="modal">
        <h3 id="modal-title">{title}</h3>
        <p>{description}</p>
        <div className="field" style={{ marginBottom: 12 }}>
          <label htmlFor="modal-actor">{actorLabel}</label>
          <input
            id="modal-actor"
            value={actorValue}
            onChange={(e) => onActorChange(e.target.value)}
            placeholder="e.g. reviewer_1"
            autoFocus
          />
        </div>
        {noteLabel && onNoteChange && (
          <div className="field" style={{ marginBottom: 14 }}>
            <label htmlFor="modal-note">{noteLabel}</label>
            <input
              id="modal-note"
              value={noteValue}
              onChange={(e) => onNoteChange(e.target.value)}
              placeholder="Audit note"
            />
          </div>
        )}
        <div className="btn-row" style={{ justifyContent: "flex-end", marginTop: 18 }}>
          <button type="button" className="btn" onClick={onCancel} disabled={busy}>
            Cancel
          </button>
          <button type="button" className={btnCls} onClick={onConfirm} disabled={busy}>
            {busy ? "Processing…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
