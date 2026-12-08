/** The Ephemeris mark (+ optional wordmark), one component for every top bar and page. */
export default function BrandMark({ size = 20, withWordmark = false }: { size?: number; withWordmark?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2 text-white">
      <img src="/logo2-mark.png" alt="" style={{ height: size, width: "auto" }} />
      {withWordmark && <span className="text-[15px] font-medium tracking-tight">Ephemeris</span>}
    </span>
  );
}
