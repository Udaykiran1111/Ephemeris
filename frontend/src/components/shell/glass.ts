/** Shared surface for floating panels in the Step 8b shell (layout pattern only; no external assets).
 *  UI Batch 1: black glass with a hairline border and a light blur. The surface itself is the
 *  `.glass-surface` class in index.css (components layer, so Tailwind utilities such as `border-t-0`
 *  still override it): rgba(0,0,0,.62), blur 10 px, 1 px border at 10 % white, 0.5 px on high-DPI screens.
 */
export const GLASS = "glass-surface shadow-[0_10px_40px_rgba(0,0,0,0.55)]";

export const PANEL = `${GLASS} rounded-2xl`;
