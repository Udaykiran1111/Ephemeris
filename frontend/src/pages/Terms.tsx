import { OPEN_ACCESS } from "../lib/authMode";
import { Link } from "react-router-dom";
import StubPage from "./StubPage";

/** Terms of use and disclaimer. Static. */
export default function Terms() {
  return (
    <StubPage title="Terms and disclaimer">
      <p>By using this site you accept these terms. If you do not accept them, do not use the site.</p>

      <h2 className="text-white font-semibold text-base pt-2">Disclaimer</h2>
      <ul className="list-disc pl-5 space-y-2">
        <li>
          Ephemeris is provided <strong className="text-white">"as is", without warranty of any kind</strong>: not of
          accuracy, completeness, availability or fitness for any purpose.
        </li>
        <li>
          It is a planning pre-check based on public element sets. It is{" "}
          <strong className="text-white">not</strong> a conjunction-assessment or collision-avoidance service. It
          computes no collision probability, and it is{" "}
          <strong className="text-white">not for safety-of-life use</strong> (see{" "}
          <Link className="underline hover:text-white" to="/scope">What this is and isn't</Link>).
        </li>
        <li>
          You alone are responsible for any decision you make with its output. To the extent the law allows, the
          operator is not liable for any loss or damage arising from the site or its output.
        </li>
        <li>
          For conjunction assessment, spacecraft operators should contact 18 SDS (U.S. Space Force) through
          Space-Track.org.
        </li>
      </ul>

      <h2 className="text-white font-semibold text-base pt-2">{OPEN_ACCESS ? "Acceptable use" : "Accounts and acceptable use"}</h2>
      <ul className="list-disc pl-5 space-y-2">
        {OPEN_ACCESS ? (
          <li>
            No account is needed. What you save is kept for your browser only (see Privacy). There is no way to
            recover it from another browser or after clearing cookies, so export anything you need to keep.
          </li>
        ) : (
          <li>
            There is no public sign-up. The operator issues analyst accounts. Each account is personal: do not share
            it, and keep the password private.
          </li>
        )}
        <li>
          Do not try to get around the rate limits, the login lockout or any access control. Do not overload the
          service, and do not scrape it automatically.
        </li>
        <li>Upload only trajectories you have the right to use. Do not upload secrets or personal data.</li>
        <li>The operator may suspend an account, block an address or limit use at any time, for example to protect the service.</li>
        <li>
          Heavy features are shared by everyone: at most one sweep runs and one waits at a time, so you may be asked
          to try again in a minute.
        </li>
      </ul>

      <h2 className="text-white font-semibold text-base pt-2">Data and availability</h2>
      <ul className="list-disc pl-5 space-y-2">
        <li>
          Orbital data: public element sets and catalogue data from CelesTrak. Landing-page imagery: NASA's
          Astronomy Picture of the Day. These sources keep their own terms.
        </li>
        <li>
          The site runs on free-tier hosting. It may be slow, interrupted, changed or shut down at any time, without
          notice.
        </li>
      </ul>

      <p className="pt-2">
        How your data is handled: <Link className="underline hover:text-white" to="/privacy">Privacy</Link>.
      </p>
    </StubPage>
  );
}
