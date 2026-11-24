import { useState, useRef, useEffect, useCallback } from "react";
import { askAssistant } from "../api";
import ChatMessage from "./ChatMessage";
import JourneyPanel from "./JourneyPanel";
import {
  fetchBulkPositions,
  fetchOrbitDetails,
  EntityOrbitDetails,
} from "../api";

/* ── Types ──────────────────────────────────────────────────────── */
interface Message {
  type: "user" | "assistant";
  content: string;
  queriesRun?: string[];
  incidentsRetrieved?: any[];
  provenance?: "DATABASE" | "RAG GROUNDED" | "TOOL RESULT" | "INFERENCE" | "INSUFFICIENT EVIDENCE";
}

interface Conversation {
  id: string;
  title: string;
  messages: Message[];
  createdAt: number;
}

/* ── Storage keys ───────────────────────────────────────────────── */
const CONVERSATIONS_KEY = "ephemeris_ai_conversations";
const ACTIVE_CONV_KEY = "ephemeris_ai_active_conversation";

/* ── Helpers ────────────────────────────────────────────────────── */
function generateId(): string {
  return Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
}

function loadConversations(): Conversation[] {
  try {
    const raw = localStorage.getItem(CONVERSATIONS_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) return parsed;
    }
  } catch {}
  return [];
}

function saveConversations(convs: Conversation[]) {
  try {
    localStorage.setItem(CONVERSATIONS_KEY, JSON.stringify(convs));
  } catch {}
}

/* ── Suggested queries — text only, no emojis ───────────────────── */
const SUGGESTED_QUERIES = [
  { label: "Recent Maneuvers", query: "Recent maneuvers" },
  { label: "ISS Status", query: "ISS status" },
  { label: "Active Alerts", query: "Any active alerts?" },
  { label: "Debris Fields", query: "Debris fields in orbit" },
  { label: "Open Cases", query: "What are the open cases?" },
  { label: "Conjunction Risks", query: "Any conjunction risks?" },
];

/* ── Resolve norad_id → entity_id, then fetch orbit details ─────── */
async function resolveOrbitByNorad(
  noradId: number
): Promise<{ entityId: number; orbit: EntityOrbitDetails } | null> {
  try {
    const positions = await fetchBulkPositions(
      undefined,
      5,
      String(noradId),
      "in_orbit"
    );
    const match = positions.find((p) => p.norad_id === noradId);
    if (!match) return null;
    const orbit = await fetchOrbitDetails(match.entity_id);
    return { entityId: match.entity_id, orbit };
  } catch {
    return null;
  }
}

/* ── Main Component ─────────────────────────────────────────────── */
export default function AiFullLayout() {
  const [conversations, setConversations] = useState<Conversation[]>(loadConversations);
  const [activeConvId, setActiveConvId] = useState<string | null>(() => {
    return localStorage.getItem(ACTIVE_CONV_KEY) || null;
  });
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [showSidebar, setShowSidebar] = useState(true);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // Detail panel state
  const [detailEntity, setDetailEntity] = useState<{ noradId: number; name: string } | null>(null);
  const [detailOrbit, setDetailOrbit] = useState<EntityOrbitDetails | null>(null);
  const [detailEntityId, setDetailEntityId] = useState<number | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Get active conversation
  const activeConv = conversations.find((c) => c.id === activeConvId) || null;
  const messages = activeConv?.messages || [];

  // Persist conversations
  useEffect(() => {
    saveConversations(conversations);
  }, [conversations]);

  useEffect(() => {
    if (activeConvId) localStorage.setItem(ACTIVE_CONV_KEY, activeConvId);
  }, [activeConvId]);

  // Auto-scroll
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  // Focus input
  useEffect(() => {
    inputRef.current?.focus();
  }, [activeConvId]);

  // Fetch entity details when an object is clicked — direct resolution
  useEffect(() => {
    if (!detailEntity) {
      setDetailOrbit(null);
      setDetailEntityId(null);
      return;
    }
    setDetailOrbit(null);
    setDetailEntityId(null);
    setDetailLoading(true);

    resolveOrbitByNorad(detailEntity.noradId)
      .then((result) => {
        if (result) {
          setDetailEntityId(result.entityId);
          setDetailOrbit(result.orbit);
        }
      })
      .catch(console.error)
      .finally(() => setDetailLoading(false));
  }, [detailEntity]);

  /* ── New conversation ─────────────────────────────────────────── */
  const createNewConversation = useCallback(() => {
    const newConv: Conversation = {
      id: generateId(),
      title: "New Query",
      messages: [],
      createdAt: Date.now(),
    };
    setConversations((prev) => [newConv, ...prev]);
    setActiveConvId(newConv.id);
    setDetailEntity(null);
    setInput("");
  }, []);

  /* ── Send message ─────────────────────────────────────────────── */
  const sendMessage = useCallback(async (queryText: string) => {
    if (!queryText.trim() || loading) return;

    let convId = activeConvId;
    if (!convId) {
      const newConv: Conversation = {
        id: generateId(),
        title: queryText.slice(0, 50),
        messages: [],
        createdAt: Date.now(),
      };
      setConversations((prev) => [newConv, ...prev]);
      setActiveConvId(newConv.id);
      convId = newConv.id;
    }

    const userMsg: Message = { type: "user", content: queryText };

    setConversations((prev) =>
      prev.map((c) => {
        if (c.id !== convId) return c;
        const updated = { ...c, messages: [...c.messages, userMsg] };
        if (c.messages.length === 0) updated.title = queryText.slice(0, 50);
        return updated;
      })
    );

    setLoading(true);
    setInput("");

    try {
      const response = await askAssistant(queryText);

      let prov: Message["provenance"] = "DATABASE";
      if (response.answer.includes("Insufficient evidence") || response.answer.includes("cannot be established")) {
        prov = "INSUFFICIENT EVIDENCE";
      } else if (response.incidents_retrieved && response.incidents_retrieved.length > 0) {
        prov = "RAG GROUNDED";
      } else if (response.queries_run && response.queries_run.length > 0) {
        prov = "TOOL RESULT";
      }

      const aiMsg: Message = {
        type: "assistant",
        content: response.answer,
        queriesRun: response.queries_run,
        incidentsRetrieved: response.incidents_retrieved,
        provenance: prov,
      };

      setConversations((prev) =>
        prev.map((c) => c.id === convId ? { ...c, messages: [...c.messages, aiMsg] } : c)
      );
    } catch {
      const errMsg: Message = {
        type: "assistant",
        content: "System Error: Pipeline feedback offline. Ensure API keys are registered.",
        provenance: "INSUFFICIENT EVIDENCE",
      };
      setConversations((prev) =>
        prev.map((c) => c.id === convId ? { ...c, messages: [...c.messages, errMsg] } : c)
      );
    } finally {
      setLoading(false);
    }
  }, [activeConvId, loading]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    sendMessage(input);
  };

  const handleObjectClick = (noradId: number, name: string) => {
    setDetailEntity({ noradId, name });
  };

  const deleteConversation = (convId: string) => {
    setConversations((prev) => prev.filter((c) => c.id !== convId));
    if (activeConvId === convId) {
      setActiveConvId(null);
      setDetailEntity(null);
    }
  };

  /* ── Empty state ──────────────────────────────────────────────── */
  const EmptyState = () => (
    <div className="flex-grow flex flex-col items-center justify-center px-8">
      {/* Suggested queries grid */}
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 max-w-lg w-full mb-6">
        {SUGGESTED_QUERIES.map((sq) => (
          <button
            key={sq.query}
            onClick={() => sendMessage(sq.query)}
            disabled={loading}
            className="px-3.5 py-3 rounded-lg border border-white/10 bg-black hover:bg-white/5 hover:border-white/20 text-left transition-all disabled:opacity-40"
          >
            <span className="text-[11px] text-white/60 hover:text-white/90 font-medium tracking-wide">
              {sq.label}
            </span>
          </button>
        ))}
      </div>

      {/* Search bar */}
      <form onSubmit={handleSubmit} className="w-full max-w-xl">
        <div className="relative">
          <input
            ref={inputRef}
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={loading}
            placeholder="Ask about orbital data, alerts, maneuvers, debris..."
            className="w-full bg-black border border-white/15 rounded-xl px-5 py-3.5 text-white text-base placeholder-white/25 focus:outline-none focus:border-white/[0.35] focus:ring-1 focus:ring-white/15 transition-all disabled:opacity-40 select-text"
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="absolute right-2 top-1/2 -translate-y-1/2 p-2 rounded-lg bg-white/10 hover:bg-white/20 text-white disabled:opacity-30 transition"
          >
            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" /></svg>
          </button>
        </div>
      </form>
    </div>
  );

  /* ── Render ────────────────────────────────────────────────────── */
  return (
    <div className="flex h-full w-full bg-transparent">

      {/* ── LEFT: Chat History Sidebar ─────────────────────────── */}
      {showSidebar && (
        <aside className="w-[240px] border-r border-white/[0.08] bg-black/30 flex flex-col shrink-0">
          {/* Header */}
          <div className="p-3 border-b border-white/[0.08] flex items-center justify-between">
            <span className="text-[10px] text-white/40 uppercase tracking-widest font-bold">Conversations</span>
            <button
              onClick={createNewConversation}
              className="p-1.5 rounded-md hover:bg-white/[0.08] text-white/40 hover:text-white transition"
              title="New conversation"
            >
              <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 4v16m8-8H4" /></svg>
            </button>
          </div>

          {/* Conversation list */}
          <div className="flex-grow overflow-y-auto no-scrollbar">
            {conversations.length === 0 ? (
              <div className="p-4 text-center text-white/25 text-[11px]">No conversations yet</div>
            ) : (
              conversations.map((conv) => (
                <div
                  key={conv.id}
                  className={`group flex items-center justify-between px-3 py-2.5 cursor-pointer border-b border-white/[0.04] transition-colors ${
                    conv.id === activeConvId
                      ? "bg-white/[0.06] border-l-2 border-l-white"
                      : "hover:bg-white/[0.04] border-l-2 border-l-transparent"
                  }`}
                  onClick={() => { setActiveConvId(conv.id); setDetailEntity(null); }}
                >
                  <div className="overflow-hidden flex-grow min-w-0">
                    <div className={`text-[11.5px] font-medium truncate ${conv.id === activeConvId ? "text-white" : "text-white/50"}`}>
                      {conv.title}
                    </div>
                    <div className="text-[9px] text-white/25 mt-0.5">
                      {new Date(conv.createdAt).toLocaleDateString()} · {conv.messages.length} msgs
                    </div>
                  </div>
                  <button
                    onClick={(e) => { e.stopPropagation(); deleteConversation(conv.id); }}
                    className="opacity-0 group-hover:opacity-100 p-1 rounded hover:bg-white/10 text-white/30 hover:text-white transition ml-1 shrink-0"
                    title="Delete"
                  >
                    <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" /></svg>
                  </button>
                </div>
              ))
            )}
          </div>

          {/* Footer */}
          <div className="p-3 border-t border-white/[0.08] text-[9px] text-white/20 text-center uppercase tracking-wider">
            EPH INTELLIGENCE v2.1
          </div>
        </aside>
      )}

      {/* ── CENTER: Chat Area ─────────────────────────────────── */}
      <div className="flex-grow flex flex-col min-w-0 relative">
        {/* Sidebar toggle */}
        <div className="absolute top-3 left-3 z-10">
          <button
            onClick={() => setShowSidebar(!showSidebar)}
            className="p-1.5 rounded-md bg-white/5 hover:bg-white/10 text-white/40 hover:text-white transition"
            title={showSidebar ? "Hide sidebar" : "Show sidebar"}
          >
            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 12h16M4 18h16" /></svg>
          </button>
        </div>

        {messages.length === 0 && !loading ? (
          <EmptyState />
        ) : (
          <>
            {/* Messages */}
            <div className="flex-grow overflow-y-auto px-6 py-6 space-y-5 no-scrollbar">
              {messages.map((m, i) => (
                <ChatMessage
                  key={i}
                  type={m.type}
                  content={m.content}
                  queriesRun={m.queriesRun}
                  incidentsRetrieved={m.incidentsRetrieved}
                  provenance={m.provenance}
                  isLatest={i === messages.length - 1 && !loading}
                  onObjectClick={handleObjectClick}
                />
              ))}

              {/* Loading indicator */}
              {loading && (
                <div className="flex gap-3 justify-start w-full">
                  <div className="max-w-[85%] flex flex-col gap-1.5">
                    <div className="text-[9px] text-white/30 uppercase tracking-wider font-bold">EPH INTELLIGENCE</div>
                    <div className="bg-black border border-white/10 rounded-lg px-4 py-3 text-white/40 text-[13px]">
                      <div className="flex items-center gap-2">
                        <div className="flex gap-1">
                          <span className="w-1.5 h-1.5 bg-white rounded-full animate-bounce" style={{ animationDelay: "0ms" }} />
                          <span className="w-1.5 h-1.5 bg-white rounded-full animate-bounce" style={{ animationDelay: "150ms" }} />
                          <span className="w-1.5 h-1.5 bg-white rounded-full animate-bounce" style={{ animationDelay: "300ms" }} />
                        </div>
                        <span className="text-[11px] text-white/30">Executing tool calls &amp; verifying grounding evidence...</span>
                      </div>
                    </div>
                  </div>
                </div>
              )}

              <div ref={bottomRef} />
            </div>

            {/* Suggested chips */}
            <div className="px-6 pb-2 flex flex-wrap gap-1.5">
              {SUGGESTED_QUERIES.slice(0, 4).map((sq) => (
                <button
                  key={sq.query}
                  onClick={() => sendMessage(sq.query)}
                  disabled={loading}
                  className="px-2.5 py-1 rounded-md bg-black border border-white/10 hover:bg-white/5 hover:border-white/20 text-[10px] text-white/40 hover:text-white uppercase tracking-wider font-bold transition disabled:opacity-30"
                >
                  {sq.label}
                </button>
              ))}
            </div>

            {/* Input bar */}
            <div className="px-6 pb-5">
              <form onSubmit={handleSubmit} className="relative">
                <input
                  ref={inputRef}
                  type="text"
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  disabled={loading}
                  placeholder="Ask about orbital data, alerts, maneuvers, debris..."
                  className="w-full bg-black border border-white/15 rounded-xl px-5 py-3 text-white text-base placeholder-white/25 focus:outline-none focus:border-white/[0.35] focus:ring-1 focus:ring-white/15 transition-all disabled:opacity-40 select-text"
                />
                <button
                  type="submit"
                  disabled={loading || !input.trim()}
                  className="absolute right-2 top-1/2 -translate-y-1/2 p-2 rounded-lg bg-white/10 hover:bg-white/20 text-white disabled:opacity-30 transition"
                >
                  <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 7l5 5m0 0l-5 5m5-5H6" /></svg>
                </button>
              </form>
            </div>
          </>
        )}
      </div>

      {/* ── RIGHT: Detail Panel ───────────────────────────────── */}
      {detailEntity && (
        <aside className="w-[360px] border-l border-white/[0.08] bg-black/30 flex flex-col shrink-0 overflow-y-auto panel-scroll">
          {/* Header */}
          <div className="p-4 border-b border-white/[0.08] flex items-center justify-between">
            <div>
              <div className="text-[9px] text-white/40 uppercase tracking-widest font-bold">Object Details</div>
              <h3 className="text-white text-sm font-bold mt-1">{detailEntity.name}</h3>
              <p className="text-[10px] text-white/30 mt-0.5">NORAD #{detailEntity.noradId}</p>
            </div>
            <button
              onClick={() => setDetailEntity(null)}
              className="p-1.5 rounded-md hover:bg-white/[0.08] text-white/40 hover:text-white transition"
            >
              <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" /></svg>
            </button>
          </div>

          {/* Orbit data or loading */}
          {detailLoading ? (
            <div className="flex items-center justify-center p-8">
              <div className="flex items-center gap-2 text-white/30 text-[11px]">
                <div className="flex gap-1">
                  <span className="w-1.5 h-1.5 bg-white/50 rounded-full animate-bounce" style={{ animationDelay: "0ms" }} />
                  <span className="w-1.5 h-1.5 bg-white/50 rounded-full animate-bounce" style={{ animationDelay: "150ms" }} />
                  <span className="w-1.5 h-1.5 bg-white/50 rounded-full animate-bounce" style={{ animationDelay: "300ms" }} />
                </div>
                <span>Loading orbital data...</span>
              </div>
            </div>
          ) : detailOrbit ? (
            <div className="p-4 space-y-4">
              {/* Quick stats */}
              <div className="grid grid-cols-2 gap-2">
                <div className="bg-white/[0.03] border border-white/[0.08] rounded-lg p-3">
                  <div className="text-[8px] text-white/30 uppercase tracking-wider font-bold">Altitude</div>
                  <div className="text-lg font-bold text-white mt-1 font-mono">{detailOrbit.dynamic_state?.altitude_km?.toFixed(0) || "—"} <span className="text-[10px] text-white/30">km</span></div>
                </div>
                <div className="bg-white/[0.03] border border-white/[0.08] rounded-lg p-3">
                  <div className="text-[8px] text-white/30 uppercase tracking-wider font-bold">Velocity</div>
                  <div className="text-lg font-bold text-white mt-1 font-mono">{detailOrbit.dynamic_state?.velocity_km_s?.toFixed(2) || "—"} <span className="text-[10px] text-white/30">km/s</span></div>
                </div>
                <div className="bg-white/[0.03] border border-white/[0.08] rounded-lg p-3">
                  <div className="text-[8px] text-white/30 uppercase tracking-wider font-bold">Perigee</div>
                  <div className="text-base font-bold text-white mt-1 font-mono">{detailOrbit.perigee_km?.toFixed(1) || "—"} <span className="text-[10px] text-white/30">km</span></div>
                </div>
                <div className="bg-white/[0.03] border border-white/[0.08] rounded-lg p-3">
                  <div className="text-[8px] text-white/30 uppercase tracking-wider font-bold">Apogee</div>
                  <div className="text-base font-bold text-white mt-1 font-mono">{detailOrbit.apogee_km?.toFixed(1) || "—"} <span className="text-[10px] text-white/30">km</span></div>
                </div>
              </div>

              {/* Orbital parameters */}
              <div className="bg-white/[0.02] border border-white/[0.08] rounded-lg p-3 space-y-2">
                <div className="text-[9px] text-white/30 uppercase tracking-wider font-bold mb-2">Orbital Parameters</div>
                {[
                  { label: "Inclination", value: `${detailOrbit.inclination_deg?.toFixed(2)}°` },
                  { label: "Eccentricity", value: detailOrbit.eccentricity?.toFixed(6) },
                  { label: "Period", value: `${detailOrbit.period_min?.toFixed(1)} min` },
                  { label: "Mean Motion", value: `${detailOrbit.mean_motion_rev_day?.toFixed(4)} rev/day` },
                  { label: "Orbit Class", value: detailOrbit.orbit_class },
                  { label: "Object Type", value: detailOrbit.object_type },
                  { label: "Country", value: detailOrbit.country || "—" },
                  { label: "Launch Date", value: detailOrbit.launch_date || "—" },
                ].map((item) => (
                  <div key={item.label} className="flex justify-between items-center text-[11px]">
                    <span className="text-white/40">{item.label}</span>
                    <span className="text-white/80 font-mono">{item.value || "—"}</span>
                  </div>
                ))}
              </div>

              {/* TLE age */}
              <div className={`text-[10px] px-3 py-2 rounded-lg border ${
                detailOrbit.tle_age_hours < 24
                  ? "bg-white/5 border-white/20 text-white/70"
                  : detailOrbit.tle_age_hours < 72
                  ? "bg-white/5 border-white/15 text-white/50"
                  : "bg-white/[0.03] border-white/10 text-white/30"
              }`}>
                TLE Age: {detailOrbit.tle_age_hours?.toFixed(1)} hours
              </div>

              {/* Nearby entities */}
              {detailOrbit.nearby_entities && detailOrbit.nearby_entities.length > 0 && (
                <div>
                  <div className="text-[9px] text-white/30 uppercase tracking-wider font-bold mb-2">
                    Nearby Objects ({detailOrbit.nearby_entities.length})
                  </div>
                  <div className="space-y-1">
                    {detailOrbit.nearby_entities.slice(0, 5).map((ne) => (
                      <div
                        key={ne.entity_id}
                        className="flex justify-between items-center text-[10px] px-2 py-1.5 bg-white/[0.02] rounded border border-white/5 cursor-pointer hover:bg-white/[0.05] transition"
                        onClick={() => setDetailEntity({ noradId: ne.norad_id, name: ne.name })}
                      >
                        <span className="text-white/60 truncate">{ne.name}</span>
                        <span className="text-white/30 font-mono shrink-0 ml-2">{ne.distance_km?.toFixed(1)} km</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Journey panel */}
              {detailEntityId && (
                <div className="border-t border-white/[0.08] pt-4 mt-2">
                  <JourneyPanel entityId={detailEntityId} />
                </div>
              )}
            </div>
          ) : (
            <div className="flex items-center justify-center p-8">
              <p className="text-white/25 text-[11px] text-center">Could not load orbital data for NORAD #{detailEntity.noradId}.</p>
            </div>
          )}
        </aside>
      )}
    </div>
  );
}
