import { useState, useEffect, useRef } from "react";

interface ChatMessageProps {
  type: "user" | "assistant";
  content: string;
  queriesRun?: string[];
  incidentsRetrieved?: any[];
  provenance?: "DATABASE" | "RAG GROUNDED" | "TOOL RESULT" | "INFERENCE" | "INSUFFICIENT EVIDENCE";
  isLatest?: boolean;
  onObjectClick?: (noradId: number, name: string) => void;
}

/* ── Typewriter hook ─────────────────────────────────────────────── */
function useTypewriter(text: string, enabled: boolean, speed = 8) {
  const [displayed, setDisplayed] = useState(enabled ? "" : text);
  const [isDone, setIsDone] = useState(!enabled);
  const idx = useRef(0);

  useEffect(() => {
    if (!enabled) {
      setDisplayed(text);
      setIsDone(true);
      return;
    }
    idx.current = 0;
    setDisplayed("");
    setIsDone(false);

    let raf: number;
    const step = () => {
      const next = Math.min(idx.current + speed, text.length);
      setDisplayed(text.slice(0, next));
      idx.current = next;
      if (next < text.length) {
        raf = requestAnimationFrame(step);
      } else {
        setIsDone(true);
      }
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [text, enabled, speed]);

  return { displayed, isDone };
}

/* ── GFM Table parser ────────────────────────────────────────────── */
interface ParsedTable {
  headers: string[];
  rows: string[][];
}

function parseGfmTable(block: string): ParsedTable | null {
  const lines = block.trim().split("\n").map((l) => l.trim());
  if (lines.length < 3) return null;

  // Check separator line (second line must be |---|---|)
  const sepLine = lines[1];
  if (!/^\|?[\s\-:|]+(\|[\s\-:|]+)*\|?$/.test(sepLine)) return null;

  const parseRow = (line: string): string[] =>
    line
      .replace(/^\|/, "")
      .replace(/\|$/, "")
      .split("|")
      .map((c) => c.trim());

  const headers = parseRow(lines[0]);
  const rows = lines.slice(2).filter(Boolean).map(parseRow);

  if (headers.length < 2) return null;
  return { headers, rows };
}

/* ── Inline markdown renderer (bold, code, links, NORAD) ─────────── */
function renderInline(text: string): React.ReactNode[] {
  // Process: **bold**, `code`, plain text
  const parts: React.ReactNode[] = [];
  const re = /(\*\*(.+?)\*\*|`([^`]+)`)/g;
  let last = 0;
  let match;
  let key = 0;

  while ((match = re.exec(text)) !== null) {
    if (match.index > last) {
      parts.push(text.slice(last, match.index));
    }
    if (match[2] !== undefined) {
      parts.push(<strong key={key++} className="text-white font-semibold">{match[2]}</strong>);
    } else if (match[3] !== undefined) {
      parts.push(
        <code key={key++} className="bg-white/8 px-1 py-0.5 rounded text-[11px] text-white/70 font-mono">
          {match[3]}
        </code>
      );
    }
    last = re.lastIndex;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

/* ── Block-level markdown renderer ──────────────────────────────── */
interface RendererProps {
  text: string;
  onObjectClick?: (noradId: number, name: string) => void;
}

function MarkdownRenderer({ text, onObjectClick }: RendererProps) {
  const blocks = splitIntoBlocks(text);

  return (
    <div className="select-text space-y-2">
      {blocks.map((block, i) => (
        <BlockRenderer key={i} block={block} onObjectClick={onObjectClick} />
      ))}
    </div>
  );
}

// Split text into semantic blocks (table, heading, list, code fence, paragraph)
function splitIntoBlocks(text: string): string[] {
  const lines = text.split("\n");
  const blocks: string[] = [];
  let current: string[] = [];
  let inFence = false;
  let inTable = false;

  const flush = () => {
    if (current.length > 0) {
      blocks.push(current.join("\n"));
      current = [];
    }
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];

    // Code fences
    if (line.trim().startsWith("```")) {
      if (!inFence) {
        flush();
        inFence = true;
        current.push(line);
      } else {
        inFence = false;
        current.push(line);
        flush();
      }
      continue;
    }
    if (inFence) {
      current.push(line);
      continue;
    }

    // GFM table detection: line starts with | and next line is separator
    const looksLikeTableRow = /^\|/.test(line.trim()) || (line.includes("|") && !line.startsWith("#"));
    const nextIsSep = i + 1 < lines.length && /^\|?[\s\-:|]+(\|[\s\-:|]+)*\|?$/.test(lines[i + 1]?.trim());

    if (!inTable && looksLikeTableRow && nextIsSep) {
      flush();
      inTable = true;
      current.push(line);
      continue;
    }
    if (inTable) {
      if (looksLikeTableRow || /^\|?[\s\-:|]+(\|[\s\-:|]+)*\|?$/.test(line.trim())) {
        current.push(line);
        continue;
      } else {
        inTable = false;
        flush();
      }
    }

    // Headings, list items — each is its own block
    if (/^#{1,6}\s/.test(line) || /^[-*]\s/.test(line) || /^\d+\.\s/.test(line)) {
      if (current.length > 0 && !current[current.length - 1].match(/^[-*\d]/)) {
        flush();
      }
      current.push(line);
      continue;
    }

    // Blank line = block boundary
    if (line.trim() === "") {
      flush();
      continue;
    }

    current.push(line);
  }
  flush();
  return blocks.filter(Boolean);
}

function BlockRenderer({ block, onObjectClick }: { block: string; onObjectClick?: (noradId: number, name: string) => void }) {
  const trimmed = block.trim();

  // Code fence
  if (trimmed.startsWith("```")) {
    const inner = trimmed.replace(/^```[^\n]*\n?/, "").replace(/```$/, "");
    return (
      <pre className="bg-white/[0.04] border border-white/10 px-3 py-2.5 rounded text-[11px] text-white/65 font-mono overflow-x-auto my-1 select-text">
        <code>{inner}</code>
      </pre>
    );
  }

  // GFM Table
  const table = parseGfmTable(trimmed);
  if (table) {
    const noradColIdx = table.headers.findIndex((h) =>
      /norad/i.test(h)
    );
    const nameColIdx = table.headers.findIndex((h) =>
      /^(object|name|satellite|sat)$/i.test(h)
    );
    const hasViewAction = noradColIdx >= 0 && onObjectClick;

    return (
      <div className="border border-white/10 rounded-lg overflow-hidden bg-black my-1">
        <table className="w-full text-[11px]">
          <thead className="bg-white/[0.04] border-b border-white/10">
            <tr>
              {table.headers.map((h, i) => (
                <th key={i} className="px-3 py-2 text-left text-white/35 font-bold uppercase tracking-wider text-[9px]">
                  {h}
                </th>
              ))}
              {hasViewAction && (
                <th className="px-3 py-2 text-right text-white/35 font-bold uppercase tracking-wider text-[9px]">
                  Action
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row, ri) => {
              const rawNorad = noradColIdx >= 0 ? row[noradColIdx] : "";
              const noradId = parseInt((rawNorad || "").replace(/\D/g, ""));
              const objectName =
                nameColIdx >= 0
                  ? row[nameColIdx]
                  : rawNorad
                  ? `NORAD ${noradId}`
                  : "";

              return (
                <tr
                  key={ri}
                  className="border-b border-white/5 hover:bg-white/[0.03] transition-colors"
                >
                  {row.map((cell, ci) => (
                    <td key={ci} className="px-3 py-2 text-white/65 select-text">
                      {renderInline(cell)}
                    </td>
                  ))}
                  {hasViewAction && (
                    <td className="px-3 py-2 text-right">
                      <button
                        className="text-white text-[9px] uppercase font-bold tracking-wider border border-white/20 px-2 py-1 rounded hover:bg-white/10 transition"
                        onClick={(e) => {
                          e.stopPropagation();
                          if (!isNaN(noradId) && noradId > 0 && onObjectClick) {
                            onObjectClick(noradId, objectName);
                          }
                        }}
                      >
                        View
                      </button>
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    );
  }

  // Heading
  const headingMatch = trimmed.match(/^(#{1,6})\s+(.+)/);
  if (headingMatch) {
    const level = headingMatch[1].length;
    const content = renderInline(headingMatch[2]);
    const cls = [
      "text-white font-bold text-base mb-1 select-text",
      "text-white font-bold text-sm mb-1 select-text",
      "text-white/80 font-semibold text-[13px] mb-0.5 select-text",
    ][Math.min(level - 1, 2)];
    return <div className={cls}>{content}</div>;
  }

  // Unordered list
  if (/^[-*]\s/.test(trimmed)) {
    const items = trimmed
      .split("\n")
      .filter((l) => /^[-*]\s/.test(l.trim()))
      .map((l) => l.trim().replace(/^[-*]\s/, ""));
    return (
      <ul className="list-disc list-inside space-y-0.5 my-1 select-text">
        {items.map((item, i) => (
          <li key={i} className="text-white/70">
            {renderInline(item)}
          </li>
        ))}
      </ul>
    );
  }

  // Ordered list
  if (/^\d+\.\s/.test(trimmed)) {
    const items = trimmed
      .split("\n")
      .filter((l) => /^\d+\.\s/.test(l.trim()))
      .map((l) => l.trim().replace(/^\d+\.\s/, ""));
    return (
      <ol className="list-decimal list-inside space-y-0.5 my-1 select-text">
        {items.map((item, i) => (
          <li key={i} className="text-white/70">
            {renderInline(item)}
          </li>
        ))}
      </ol>
    );
  }

  // Paragraph (default)
  const paragraphLines = trimmed.split("\n").filter(Boolean);
  return (
    <p className="text-white/75 leading-relaxed select-text">
      {paragraphLines.map((line, i) => (
        <span key={i}>
          {renderInline(line)}
          {i < paragraphLines.length - 1 && <br />}
        </span>
      ))}
    </p>
  );
}

/* ── Main component ──────────────────────────────────────────────── */
export default function ChatMessage({
  type, content, queriesRun, incidentsRetrieved, provenance, isLatest, onObjectClick,
}: ChatMessageProps) {
  const isAI = type === "assistant";
  const { displayed, isDone } = useTypewriter(content, !!(isLatest && isAI));
  const [showCitations, setShowCitations] = useState(false);
  const [copied, setCopied] = useState(false);

  const hasCitations =
    isAI &&
    ((queriesRun && queriesRun.length > 0) ||
      (incidentsRetrieved && incidentsRetrieved.length > 0));

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      /* no-op */
    }
  };

  // Provenance badge — monochrome
  const provColors: Record<string, string> = {
    DATABASE: "text-white/55 border-white/18 bg-white/[0.04]",
    "RAG GROUNDED": "text-white/55 border-white/18 bg-white/[0.04]",
    "TOOL RESULT": "text-white/55 border-white/18 bg-white/[0.04]",
    INFERENCE: "text-white/35 border-white/12 bg-white/[0.02]",
    "INSUFFICIENT EVIDENCE": "text-white/25 border-white/8 bg-white/[0.01]",
  };
  const provClass =
    provColors[provenance || "DATABASE"] || provColors["DATABASE"];

  return (
    <div className={`group flex gap-3 ${isAI ? "justify-start" : "justify-end"} w-full`}>
      <div className={`flex flex-col gap-1.5 ${isAI ? "max-w-[85%]" : "max-w-[70%]"}`}>
        {/* Header label */}
        <div
          className={`flex items-center gap-2 text-[9px] uppercase tracking-wider font-bold ${
            isAI ? "" : "justify-end"
          }`}
        >
          {isAI ? (
            <>
              <span className="text-white/28">EPH INTELLIGENCE</span>
              <span className={`px-1.5 py-0.5 rounded border text-[8px] ${provClass}`}>
                {provenance || "DATABASE"}
              </span>
            </>
          ) : (
            <span className="text-white/22">ANALYST</span>
          )}
        </div>

        {/* Message body */}
        <div
          className={`relative rounded-lg px-4 py-3 leading-relaxed ${
            isAI
              ? "bg-black border border-white/10 text-white/80"
              : "bg-white/[0.05] border border-white/10 text-white"
          }`}
          style={{ fontSize: "14px", lineHeight: "1.7" }}
        >
          <div className="ai-msg-content">
            {isAI ? (
              <MarkdownRenderer text={displayed} onObjectClick={onObjectClick} />
            ) : (
              <p className="select-text">{displayed}</p>
            )}
          </div>

          {/* Blinking cursor during typewriter */}
          {isLatest && isAI && !isDone && (
            <span className="inline-block w-[2px] h-[14px] bg-white/70 ml-0.5 animate-pulse align-text-bottom" />
          )}

          {/* Copy button on hover */}
          <button
            onClick={(e) => {
              e.stopPropagation();
              handleCopy();
            }}
            className="absolute top-2 right-2 opacity-0 group-hover:opacity-100 transition-opacity p-1 rounded bg-white/5 hover:bg-white/10 text-white/35 hover:text-white"
            title="Copy to clipboard"
          >
            {copied ? (
              <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
              </svg>
            ) : (
              <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 5H6a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2v-1M8 5a2 2 0 002 2h2a2 2 0 002-2M8 5a2 2 0 012-2h2a2 2 0 012 2m0 0h2a2 2 0 012 2v3m2 4H10m0 0l3-3m-3 3l3 3" />
              </svg>
            )}
          </button>
        </div>

        {/* Grounding citations (collapsible) */}
        {hasCitations && isDone && (
          <div className="mt-1">
            <button
              onClick={() => setShowCitations(!showCitations)}
              className="flex items-center gap-1.5 text-[9px] text-white/28 hover:text-white/55 uppercase tracking-wider font-bold transition"
            >
              <span>{showCitations ? "▾" : "▸"}</span>
              <span>Grounding Sources</span>
              <span className="text-white/18">
                ({queriesRun?.length || 0} queries, {incidentsRetrieved?.length || 0} docs)
              </span>
            </button>

            {showCitations && (
              <div className="mt-2 space-y-2 border border-white/8 rounded-lg bg-black p-3 text-[10px]">
                {queriesRun && queriesRun.length > 0 && (
                  <div>
                    <div className="text-white/28 uppercase font-bold tracking-wider text-[8px] mb-1">
                      Executed Queries
                    </div>
                    {queriesRun.map((q, i) => (
                      <pre
                        key={i}
                        className="bg-white/[0.03] border border-white/8 px-2 py-1.5 rounded text-[9px] text-white/45 font-mono overflow-x-auto mb-1 select-text"
                      >
                        {q}
                      </pre>
                    ))}
                  </div>
                )}
                {incidentsRetrieved && incidentsRetrieved.length > 0 && (
                  <div>
                    <div className="text-white/28 uppercase font-bold tracking-wider text-[8px] mb-1">
                      Retrieved Documents
                    </div>
                    {incidentsRetrieved.map((doc, i) => (
                      <div
                        key={i}
                        className="bg-white/[0.02] border border-white/8 p-2 rounded mb-1 select-text"
                      >
                        <div className="text-white/38 font-bold text-[9px]">
                          {doc.id || `Doc #${i + 1}`}
                        </div>
                        <div className="text-white/28 mt-0.5 leading-normal">
                          {doc.page_content || doc.content || doc.text}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
