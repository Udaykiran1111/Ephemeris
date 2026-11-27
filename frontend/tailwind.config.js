/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        // Pure monochrome, SpaceX-style. No blue anywhere -- white is the
        // only "accent," exactly like spacex.com uses white-on-black with
        // zero color accents in its UI chrome.
        ink: "var(--bg-void, #000000)",
        panel: "#0a0a0a",
        edge: "#262626",
        surface: "#141414",
        white: "#ffffff",
        muted: "#8a8a8a",
        dim: "#525252",
        // Reserved strictly for genuine anomaly/danger states -- never
        // used as a general UI color.
        danger: "#c23b3b",
        // Object-type colours are NOT defined here: the one source is src/lib/objectColors.ts
        // (tests/test_ui_object_colors.py fails if a second definition appears).
      },
      fontFamily: {
        // Condensed, bold, uppercase-friendly using San Francisco system fonts
        display: ["var(--font-display)"],
        sans: ["var(--font-body)"],
        mono: ["var(--font-body)"],
      },
    },
  },
  plugins: [],
};
