/**
 * The Ephemeris logo: the owner's complete logo (white "EPHEMERIS" lettering on a transparent background,
 * from devloper/logo.png), exported at 1x and 2x into public/brand/. It already contains the name, so it is
 * shown alone. One component for every top bar and page; `height` is the rendered height in CSS px.
 */
const W_PER_H = 579 / 64;

export default function BrandMark({ height = 14 }: { height?: number }) {
  return (
    <img src="/brand/ephemeris-logo.png" srcSet="/brand/ephemeris-logo.png 1x, /brand/ephemeris-logo@2x.png 2x"
         alt="Ephemeris" height={height} width={Math.round(height * W_PER_H)}
         style={{ height, width: "auto", display: "block" }} decoding="async" />
  );
}
