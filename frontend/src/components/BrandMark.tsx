/**
 * The Ephemeris mark + optional wordmark (S5.5), one component for every top bar and page.
 * Mark: original drawing (a planet, a tilted orbit passing in front of it, one tracked object), inline SVG so it is
 * crisp at any size; the gaps are a mask, so it is transparent on any background. Wordmark: Inter 600 (SIL OFL 1.1,
 * already self-hosted); no owner font file was found, so none is bundled.
 */
import { useId } from "react";

export function Mark({ size = 20, title }: { size?: number; title?: string }) {
  const id = useId().replace(/:/g, "");
  const orbitFront = "M29.5 16A13.5 5 0 0 1 2.5 16";
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" role={title ? "img" : undefined} aria-hidden={title ? undefined : true}
         aria-label={title} className="shrink-0 block">
      <defs>
        <mask id={`${id}m`} maskUnits="userSpaceOnUse" x="0" y="0" width="32" height="32">
          <rect width="32" height="32" fill="#fff" />
          <path d={orbitFront} transform="rotate(-28 16 16)" fill="none" stroke="#000" strokeWidth="4" strokeLinecap="round" />
          <circle cx="27.9" cy="9.65" r="3.3" fill="#000" />
        </mask>
      </defs>
      <g fill="currentColor">
        <path d="M2.5 16A13.5 5 0 0 1 29.5 16" transform="rotate(-28 16 16)" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" mask={`url(#${id}m)`} />
        <circle cx="16" cy="16" r="6.3" mask={`url(#${id}m)`} />
        <path d={orbitFront} transform="rotate(-28 16 16)" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
        <circle cx="27.9" cy="9.65" r="2.2" />
      </g>
    </svg>
  );
}

export default function BrandMark({ size = 20, withWordmark = false }: { size?: number; withWordmark?: boolean }) {
  return (
    <span className="inline-flex items-center text-white" style={{ gap: Math.round(size * 0.42) }}>
      <Mark size={size} title={withWordmark ? undefined : "Ephemeris"} />
      {withWordmark && (
        <span style={{ fontFamily: "var(--font-ui, 'Inter Variable', Inter, system-ui, sans-serif)", fontSize: Math.round(size * 0.8),
                       fontWeight: 600, letterSpacing: "-0.012em", lineHeight: 1 }}>Ephemeris</span>
      )}
    </span>
  );
}
