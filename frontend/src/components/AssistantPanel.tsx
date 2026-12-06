import { useState, useRef, useEffect } from "react";
import { askAssistant, assistantQuotaNote } from "../api";

interface Message {
  type: "user" | "assistant";
  content: string;
  queriesRun?: string[];
  quotaNote?: string | null;
  incidentsRetrieved?: any[];
  provenance?: "DATABASE" | "RAG GROUNDED" | "TOOL RESULT" | "INFERENCE" | "INSUFFICIENT EVIDENCE";
}

const STORAGE_KEY = "ephemeris_ai_chat_history";

const INITIAL_MESSAGES: Message[] = [
  {
    type: "assistant",
    content: "EPHEMERIS INTELLIGENCE TERMINAL ONLINE.\nQuery PostgreSQL registries, Chroma RAG vector databases, and orbital telemetry records.",
    provenance: "DATABASE",
  },
];

const SUGGESTED_QUERIES = [
  "Any active alerts?",
  "ISS status",
  "Debris fields in orbit",
  "Recent maneuvers",
];

export default function AssistantPanel({
  suggestions = SUGGESTED_QUERIES,
  heightClass = "h-[58vh]",
  bare = false,
}: { suggestions?: string[]; heightClass?: string; bare?: boolean } = {}) {
  const [messages, setMessages] = useState<Message[]>(() => {
    try {
      const saved = sessionStorage.getItem(STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved);
        if (Array.isArray(parsed) && parsed.length > 0) return parsed;
      }
    } catch (err) {
      console.error("Failed to load chat history", err);
    }
    return INITIAL_MESSAGES;
  });

  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [expandedIndex, setExpandedIndex] = useState<number | null>(null);

  const bottomRef = useRef<HTMLDivElement>(null);

  // Save conversation to sessionStorage
  useEffect(() => {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(messages));
    } catch (err) {
      console.error("Failed to save chat history", err);
    }
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  async function triggerSearch(queryText: string) {
    if (!queryText.trim() || loading) return;

    setMessages((prev) => [...prev, { type: "user", content: queryText }]);
    setLoading(true);

    try {
      const response = await askAssistant(queryText);
      
      let prov: Message["provenance"] = "DATABASE";
      if (
        response.grounded === false ||
        response.answer.startsWith("Not found in Ephemeris records") ||
        response.answer.includes("Insufficient evidence") ||
        response.answer.includes("cannot be established")
      ) {
        prov = "INSUFFICIENT EVIDENCE";
      } else if (response.incidents_retrieved && response.incidents_retrieved.length > 0) {
        prov = "RAG GROUNDED";
      } else if (response.queries_run && response.queries_run.length > 0) {
        prov = "TOOL RESULT";
      }

      setMessages((prev) => [
        ...prev,
        {
          type: "assistant",
          content: response.answer,
          queriesRun: response.queries_run,
          quotaNote: assistantQuotaNote(response.assistant_quota),
          incidentsRetrieved: response.incidents_retrieved,
          provenance: prov,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          type: "assistant",
          content: "SYSTEM ERROR: Direct pipeline feedback offline. Ensure your API keys are registered in the environment configuration.",
          provenance: "INSUFFICIENT EVIDENCE",
        },
      ]);
    } finally {
      setLoading(false);
    }
  }

  async function handleSend(e: React.FormEvent) {
    e.preventDefault();
    if (!input.trim() || loading) return;
    const query = input;
    setInput("");
    await triggerSearch(query);
  }

  const handleClearHistory = () => {
    setMessages(INITIAL_MESSAGES);
    sessionStorage.removeItem(STORAGE_KEY);
  };

  return (
    <div className={`flex flex-col ${heightClass} text-[11px] font-mono select-none ${bare ? "" : "bg-[#050505] border border-white/10 rounded-sm p-4"}`}>
      
      {/* Monochrome Console Header */}
      <div className={`${bare ? "hidden" : "flex"} justify-between items-center mb-3 pb-2 border-b border-white/10 text-gray-300`}>
        <div className="flex items-center gap-2">
          <span className="font-bold tracking-wider text-white">EPH // INTELLIGENCE TERMINAL</span>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[9px] text-gray-300 bg-white/5 border border-white/15 px-1.5 py-0.5 rounded tracking-wide uppercase font-bold">
            RAG GROUNDED
          </span>
          <button
            onClick={handleClearHistory}
            className="text-[9px] text-gray-500 hover:text-gray-300 uppercase tracking-wider underline ml-2"
          >
            Clear History
          </button>
        </div>
      </div>

      {/* Message History */}
      <div className="flex-grow overflow-y-auto space-y-3.5 pr-1 mb-3 flex flex-col no-scrollbar">
        {messages.map((m, i) => {
          const isAI = m.type === "assistant";
          const hasDetails =
            isAI &&
            ((m.queriesRun && m.queriesRun.length > 0) ||
              (m.incidentsRetrieved && m.incidentsRetrieved.length > 0));

          return (
            <div
              key={i}
              className={`flex flex-col space-y-1 ${isAI ? "self-start w-[88%]" : "self-end w-[85%] items-end"}`}
            >
              {/* Header Badge */}
              <div className="text-[8.5px] uppercase tracking-wider text-gray-500 flex items-center gap-1.5 px-0.5 font-bold">
                {isAI ? (
                  <>
                    <span className="bg-white/10 text-white px-1.5 py-0.5 rounded-sm border border-white/15">
                      SYS_INTELLIGENCE
                    </span>
                    <span className="text-gray-400">| {m.provenance || "DATABASE"}</span>
                    {m.quotaNote && <span className="text-amber-300 normal-case tracking-normal" title={m.quotaNote}>| offline (limit)</span>}
                  </>
                ) : (
                  <>
                    <span className="bg-white/10 text-gray-200 px-1.5 py-0.5 rounded-sm border border-white/15">
                      ANALYST
                    </span>
                  </>
                )}
              </div>

              {/* Message Content */}
              <div
                className={`p-3 rounded-sm leading-relaxed whitespace-pre-line border ${
                  isAI
                    ? "bg-[#0a0a0a] border-white/10 text-gray-200 font-sans font-light"
                    : "bg-[#141414] border-white/20 text-white font-sans font-light"
                }`}
              >
                {m.content}
              </div>
              {isAI && m.quotaNote && <div className="text-[10px] text-amber-200 px-0.5">{m.quotaNote}</div>}

              {/* Citations inspector */}
              {hasDetails && (
                <div className="w-full bg-black border border-white/10 rounded-sm p-2 mt-1">
                  <button
                    onClick={() => setExpandedIndex(expandedIndex === i ? null : i)}
                    className="text-[8.5px] text-gray-400 hover:text-white uppercase flex items-center gap-1.5 transition font-bold"
                  >
                    <span>{expandedIndex === i ? "[-] HIDE CITATIONS" : "[+] VIEW GROUNDING SOURCES"}</span>
                    <span className="text-gray-500">
                      ({m.queriesRun?.length || 0} Query | {m.incidentsRetrieved?.length || 0} Doc)
                    </span>
                  </button>

                  {expandedIndex === i && (
                    <div className="space-y-3 mt-2 border-t border-white/10 pt-2 text-[9.5px]">
                      {m.queriesRun && m.queriesRun.length > 0 && (
                        <div>
                          <div className="text-[8px] text-gray-500 uppercase font-bold mb-1 tracking-wider">
                            SQL EXECUTION AUDIT:
                          </div>
                          <div className="space-y-1">
                            {m.queriesRun.map((q, idx) => (
                              <pre
                                key={idx}
                                className="bg-[#050505] p-2 overflow-x-auto text-[8.5px] text-gray-300 border border-white/10 rounded-sm font-mono"
                              >
                                {q}
                              </pre>
                            ))}
                          </div>
                        </div>
                      )}

                      {m.incidentsRetrieved && m.incidentsRetrieved.length > 0 && (
                        <div>
                          <div className="text-[8px] text-gray-500 uppercase font-bold mb-1 tracking-wider">
                            VECTOR RETRIEVED FEEDS:
                          </div>
                          <div className="space-y-1.5">
                            {m.incidentsRetrieved.map((doc, idx) => (
                              <div
                                key={idx}
                                className="bg-[#080808] border border-white/10 p-2 rounded-sm space-y-1 leading-snug"
                              >
                                <div className="text-[8.5px] text-gray-300 font-bold flex justify-between">
                                  <span>ID: #{doc.id ?? idx} ({doc.metadata?.title || "Operational Record"})</span>
                                </div>
                                <p className="text-[8.5px] text-gray-400 font-light font-sans leading-normal">
                                  {doc.page_content || doc.content || doc.text}
                                </p>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}

        {loading && (
          <div className="flex flex-col space-y-1 text-gray-400 self-start w-[85%]">
            <div className="text-[8.5px] uppercase tracking-wider text-gray-500 px-0.5">SYS_INTELLIGENCE</div>
            <div className="bg-[#0a0a0a] border border-white/10 p-3 rounded-sm text-gray-400 font-sans font-light">
              Executing tool calls & verifying grounding evidence...
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Query Suggestions */}
      <div className="flex flex-wrap gap-1.5 mb-2 select-none">
        {suggestions.map((q) => (
          <button
            key={q}
            type="button"
            onClick={() => triggerSearch(q)}
            disabled={loading}
            className="px-2 py-0.5 rounded bg-white/5 hover:bg-white/10 text-gray-300 border border-white/15 text-[8.5px] uppercase tracking-wider font-bold transition disabled:opacity-40"
          >
            {q}
          </button>
        ))}
      </div>

      {/* Input Bar */}
      <form onSubmit={handleSend} className="flex gap-2">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={loading}
          placeholder="Ask system database (e.g. active alerts, ISS status, maneuvers)..."
          className="flex-grow bg-black border border-white/15 rounded px-2.5 py-1.5 text-white focus:outline-none focus:border-white/40 disabled:opacity-40 text-[11px]"
        />
        <button
          type="submit"
          disabled={loading || !input.trim()}
          className="bg-white/10 border border-white/20 disabled:border-white/5 text-white disabled:text-gray-600 px-3 hover:bg-white/20 uppercase font-bold text-[9.5px] tracking-wider rounded transition"
        >
          SEND
        </button>
      </form>
    </div>
  );
}
