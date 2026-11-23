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
        // Object-type colors on the globe -- distinct, no blue.
        payload: "#f2f2f2",
        rocketbody: "#e8873a",
        debris: "#c23b3b",
        unknownobj: "#6b6b6b",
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
