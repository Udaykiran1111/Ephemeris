// Everything shown on /developer, in one place. Keep to these facts only.
// The e-mail address is stored in parts and joined in the browser (pages/Developer.tsx), so it never appears
// as one plain string in the page source or the bundle.

export const developer = {
  name: "Uday Kiran",
  tagline: "Builder of Ephemeris",
  bio:
    "I'm a student developer and the builder of Ephemeris, a planning pre-check that screens launch trajectories " +
    "against the public satellite catalogue and says plainly what it cannot see. I care about honest tools: clear " +
    "limits, labelled data, and no invented certainty.",
  photo: {
    src: "/developer/uday-kiran.webp",            // 480 x 480 WebP, served from our own origin
    alt: "Uday Kiran, the builder of Ephemeris: black-and-white portrait in a dark suit and white shirt",
  },
  links: [
    { kind: "portfolio", label: "Portfolio", href: "https://uday-kiran-tau.vercel.app/" },
    { kind: "github", label: "GitHub", href: "https://github.com/Udaykiran1111" },
    { kind: "linkedin", label: "LinkedIn", href: "https://www.linkedin.com/in/uday-kiran-vattikuti/" },
  ] as const,
  emailParts: { user: ["vattikuti", "uday", "kiran11"], domain: ["gmail", "com"] },
  disclaimer: "Independent project, not affiliated with any space agency or operator. Not for safety-of-life use.",
};

export function assembleEmail(p = developer.emailParts): string {
  return p.user.join("") + String.fromCharCode(64) + p.domain.join(".");
}
