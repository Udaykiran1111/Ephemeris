import { Link } from "react-router-dom";
import StubPage from "./StubPage";
import { OPEN_ACCESS } from "../lib/authMode";

/** What is recorded, where and for how long. Static; keep in step with backend audit calls and deploy/. */
export default function Privacy() {
  return (
    <StubPage title="Privacy">
      {OPEN_ACCESS ? (
        <>
      <p>
        Ephemeris has no accounts, no sign-in, no advertising, no analytics and no tracking cookies.
      </p>

      <h2 className="text-white font-semibold text-base pt-2">What is stored about you</h2>
      <p>
        Your browser gets one random identifier (128 random bits) in a cookie that scripts cannot read
        (HttpOnly, Secure, SameSite=Lax), kept for up to 180 days. It holds no personal data. The server stores only
        a one-way hash of it, next to the things you choose to save:
      </p>
      <ul className="list-disc pl-5 space-y-1">
        <li>saved Plan items: uploaded trajectories, screens and sweeps;</li>
        <li>cases you create, with their notes;</li>
        <li>your own acknowledge and close marks on alerts (other visitors never see them).</li>
      </ul>
      <p>
        Nothing else is stored about you: no name, no e-mail, no log of what you do. Only your browser can list, open
        or change these items. If you clear your cookies, they can no longer be reached from your browser. Stored
        trajectories cannot be changed afterwards: each is identified by a fingerprint (SHA-256) of the file.
      </p>

        </>
      ) : (
        <>
      <p>
        Ephemeris has no advertising, analytics or tracking cookies. After you log in, your session token is kept in
        your browser's local storage until you log out or it expires.
      </p>

      <h2 className="text-white font-semibold text-base pt-2">Your account</h2>
      <p>
        For your account Ephemeris keeps: the username, a bcrypt hash of the password (never the password itself),
        the role, the creation time and who created the account, the count of failed logins and any lockout time,
        and whether the account is disabled.
      </p>

      <h2 className="text-white font-semibold text-base pt-2">The audit log</h2>
      <p>
        Actions taken while logged in are recorded so that every finding can be traced. Each entry holds your
        username, the action, what it applied to (for example an alert or case number), a few details, and the time.
        Logged actions:
      </p>
      <ul className="list-disc pl-5 space-y-1">
        <li>logins;</li>
        <li>alert status changes;</li>
        <li>creating, changing and deleting cases;</li>
        <li>generating reports and PDF exports;</li>
        <li>correlation look-ups;</li>
        <li>starting and saving Plan screens and sweeps;</li>
        <li>
          assistant questions. <strong className="text-white">The full question text</strong> is stored, with the
          database queries it ran.
        </li>
      </ul>
      <p>
        The audit log does not hold passwords or IP addresses. It is kept for as long as the service runs, and only
        the operator can read it.
      </p>

      <h2 className="text-white font-semibold text-base pt-2">What you upload</h2>
      <p>
        Trajectories and screens you save are stored with your username. Saved screens and sweeps are personal:
        other analysts cannot list, open or export them. Stored trajectories cannot be changed
        afterwards: each is identified by a fingerprint (SHA-256) of the file.
      </p>

        </>
      )}

      <h2 className="text-white font-semibold text-base pt-2">Server logs and limits</h2>
      <ul className="list-disc pl-5 space-y-2">
        <li>
          The web server logs each request: the IP address, time, path, browser user agent and response code. These
          logs rotate by size (at most 50 MB per service) and usually cover a few days.
        </li>
        <li>
          Rate-limit counters hold IP addresses (and, without accounts, the hashed browser identifier) in memory, for
          at most one hour. They are lost on every restart.
        </li>
      </ul>

      <h2 className="text-white font-semibold text-base pt-2">Third parties</h2>
      <ul className="list-disc pl-5 space-y-2">
        <li>
          <strong className="text-white">Assistant:</strong> when it uses the language model, your question and the
          Ephemeris records it looks up are sent to Google's Gemini API, under Google's terms. A daily per-user (or per-browser) count
          of model requests is kept, to apply the usage caps. When it answers from the offline records, nothing
          leaves the server.
        </li>
        <li>
          Your browser loads a few images directly from other sites, which therefore see your IP address: the
          landing-page picture from NASA (apod.nasa.gov) and an Earth texture from cdn.jsdelivr.net.
        </li>
      </ul>

      <h2 className="text-white font-semibold text-base pt-2">Backups</h2>
      <p>
        The database is backed up every night, encrypted, and kept for up to four weeks (7 daily and 4 weekly
        copies). Anything deleted therefore stays in the backups for up to four weeks.
      </p>

      <p className="pt-2">
        See also: <Link className="underline hover:text-white" to="/scope">What this is and isn't</Link> ·{" "}
        <Link className="underline hover:text-white" to="/terms">Terms and disclaimer</Link>
      </p>
    </StubPage>
  );
}
