// Access mode, fixed at build time (must match the API's AUTH_MODE, backend/identity.py).
//   open  (default for production builds): no sign-in; the API identifies each browser by a random cookie id,
//         and saved screens, sweeps, cases and alert marks belong to that browser only.
//   login (default for the dev server): the owner's local accounts.
// Override with VITE_AUTH_MODE=open|login.
const flag = (import.meta.env.VITE_AUTH_MODE as string | undefined)?.toLowerCase();
export const AUTH_MODE: "open" | "login" = flag === "open" || flag === "login" ? flag : import.meta.env.PROD ? "open" : "login";
export const OPEN_ACCESS = AUTH_MODE === "open";
