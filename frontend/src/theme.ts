// theme.ts — shared style tokens for the Launch // Plan tab and its components.
//
// Design constraints (explicit, do not deviate):
//   - Background: black / near-black only. No blue, purple, teal, or gradient accents.
//   - Text: white (primary) / gray scale (secondary). No colored body text.
//   - The ONLY accent colors permitted are white (emphasis) and a single muted red
//     for critical states (HIGH risk conjunction, REJECTED plan). Nothing else.
//   - Font: Inter, self-hosted (see fonts.css) so it renders identically on every
//     device — not a system-font stack. See SWAP_IN_GUIDE.md for why this is Inter
//     and not Apple's San Francisco font (short version: SF Pro's license doesn't
//     permit embedding it as a web font for non-Apple devices, and a system-font
//     stack can't guarantee "the same everywhere" anyway — it only resolves to SF
//     Pro on Apple hardware). Monospace is used only for tabular numeric telemetry
//     readouts (altitude/velocity/time), matching how real flight telemetry
//     displays are set — never for labels or paragraph text.
//
// tailwind.config must point font-sans at Inter (see SWAP_IN_GUIDE.md):
//   theme.fontFamily.sans = ['Inter', '-apple-system', 'BlinkMacSystemFont', 'system-ui', 'sans-serif']
// and fonts.css must be imported once globally for the Inter @font-face/@import to load.

export const panel = "bg-black border border-white/10 rounded-md";
export const panelHeader = "flex items-center justify-between px-4 py-3 border-b border-white/10";
export const sectionTitle = "text-sm font-semibold tracking-wide text-white uppercase";
export const subtleLabel = "text-xs font-medium text-gray-500 uppercase tracking-wide";
export const bodyText = "text-sm text-gray-300";
export const mutedText = "text-xs text-gray-500";

export const input =
  "w-full bg-black border border-white/15 rounded-md px-3 py-2 text-sm text-white placeholder-gray-600 focus:outline-none focus:border-white/40 transition-colors disabled:opacity-40 disabled:cursor-not-allowed";
export const select = input;

export const buttonPrimary =
  "w-full bg-white text-black font-semibold py-2.5 rounded-md text-sm tracking-wide hover:bg-gray-200 disabled:bg-white/20 disabled:text-gray-500 transition-colors";
export const buttonSecondary =
  "bg-white/5 hover:bg-white/10 disabled:bg-white/[0.02] disabled:text-gray-600 border border-white/15 text-white font-medium py-2 rounded-md text-sm transition-colors";
export const buttonGhost =
  "border border-white/15 hover:border-white/40 text-gray-300 hover:text-white font-medium rounded-md text-sm transition-colors";

export const badgeNeutral = "text-gray-300 bg-white/5 border-white/15";
export const badgeCritical = "text-red-400 bg-red-950/40 border-red-900/50";
export const badgeOk = "text-white bg-white/10 border-white/25";

export const mono = "font-mono tabular-nums";

export function statusBadgeClass(status: "ACCEPTABLE" | "REJECTED"): string {
  return status === "ACCEPTABLE" ? badgeOk : badgeCritical;
}

export function screeningOutcomeBadgeClass(outcome: "CLEAR" | "CLOSE_APPROACH" | "CANNOT_SCREEN"): string {
  if (outcome === "CANNOT_SCREEN") return badgeCritical;
  if (outcome === "CLOSE_APPROACH") return "text-gray-200 bg-white/10 border-white/30";
  return badgeOk;
}

export function riskBadgeClass(risk: "none" | "low" | "medium" | "high"): string {
  if (risk === "high") return badgeCritical;
  if (risk === "medium") return "text-gray-200 bg-white/10 border-white/30";
  return badgeNeutral;
}

// Trajectory confidence (V2 three-tier model): deliberately NOT color-coded
// (that's reserved for actual risk — see riskBadgeClass/statusBadgeClass
// above). Confidence is communicated by intensity and border style only —
// solid/bright for high trust, dashed/dim for low trust — so it reads as a
// distinct visual language from risk rather than competing with it.
export function confidenceBadgeClass(confidence: "validated" | "provided" | "approximate"): string {
  if (confidence === "validated") return "text-white bg-white/10 border-white/40";
  if (confidence === "provided") return "text-gray-300 bg-white/5 border-white/25 border-dashed";
  return "text-gray-500 bg-white/[0.03] border-white/10 border-dashed";
}

export function confidenceLabel(confidence: "validated" | "provided" | "approximate"): string {
  if (confidence === "validated") return "Validated";
  if (confidence === "provided") return "Provided";
  return "Approximate";
}
