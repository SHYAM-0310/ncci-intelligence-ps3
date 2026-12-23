import { useEffect, useRef, useState } from "react";

interface CopyableMonoProps {
  value: string;
  display?: string;
  label?: string;
  className?: string;
}

/**
 * Accessible inline copy-to-clipboard control for technical identifiers
 * (snapshot IDs, SHA-256 digests, version IDs).
 */
export function CopyableMono({
  value,
  display,
  label = "Copy identifier",
  className = "",
}: CopyableMonoProps) {
  const [copied, setCopied] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, []);

  const handleCopy = async () => {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(value);
      } else {
        const ta = document.createElement("textarea");
        ta.value = value;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      setCopied(true);
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
      timerRef.current = window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <span className={`copyable-mono ${className}`.trim()}>
      <span className="mono copyable-mono-text" title={value}>
        {display ?? value}
      </span>
      <button
        type="button"
        className={`copy-btn${copied ? " copied" : ""}`}
        onClick={() => void handleCopy()}
        aria-label={copied ? `${label}: copied to clipboard` : label}
        title={copied ? "Copied" : label}
      >
        {copied ? (
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
            <path d="M2.2 6.4L4.8 9L9.8 3.2" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        ) : (
          <svg width="12" height="12" viewBox="0 0 14 14" fill="none" aria-hidden="true">
            <rect x="4.5" y="4.5" width="7.5" height="7.5" rx="1.2" stroke="currentColor" strokeWidth="1.2" />
            <path d="M9.5 4.5V2.8C9.5 2.36 9.14 2 8.7 2H2.8C2.36 2 2 2.36 2 2.8V8.7C2 9.14 2.36 9.5 2.8 9.5H4.5" stroke="currentColor" strokeWidth="1.2" />
          </svg>
        )}
        <span className="sr-only" aria-live="polite">
          {copied ? "Copied to clipboard" : ""}
        </span>
      </button>
    </span>
  );
}
