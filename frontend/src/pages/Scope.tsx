import { OPEN_ACCESS } from "../lib/authMode";
import { Link } from "react-router-dom";
import StubPage from "./StubPage";

/** "What this is and isn't": the scope statement linked from the landing page and every footer. Static. */
export default function Scope() {
  return (
    <StubPage title="What Ephemeris is — and isn't">
      <h2 className="text-white font-semibold text-base">What it is</h2>
      <ul className="list-disc pl-5 space-y-2">
        <li>
          A <strong className="text-white">planning pre-check</strong>. You supply a trajectory (states or an OEM
          file) or a launch window, and Ephemeris compares it against the public satellite catalogue at the times you
          supplied, to show which catalogued objects pass near it.
        </li>
        <li>
          <strong className="text-white">TLE-based.</strong> The catalogue is the public general-perturbations element
          sets (TLE/OMM) published by CelesTrak. These are accurate to roughly kilometres, and get less accurate the
          further you are from each set's epoch.
        </li>
        <li>
          A monitoring and investigation tool for analysts: rule-based alerts with literal thresholds, cases and
          reports, and an assistant that answers only from Ephemeris's own records.
        </li>
        {OPEN_ACCESS && (
          <li>
            Open to anyone, without accounts. Your cases, saved screens and sweeps, and the alerts you acknowledge or
            close are personal to your browser: acknowledging an alert does not change it for anyone else.
          </li>
        )}
      </ul>

      <h2 className="text-white font-semibold text-base pt-2">What it is not</h2>
      <ul className="list-disc pl-5 space-y-2">
        <li>
          <strong className="text-white">Not operational.</strong> It is not a conjunction-assessment or
          collision-avoidance service, and it does not recommend manoeuvres.
        </li>
        <li>
          <strong className="text-white">No collision probability.</strong> Ephemeris reports miss distances
          between sampled positions. It does not compute a probability of collision (Pc), because public element sets
          carry no covariance.
        </li>
        <li>
          <strong className="text-white">Not for safety-of-life use.</strong> Do not use any output to protect people,
          crewed vehicles or launch safety.
        </li>
        <li>
          Not a complete picture: objects that are not in the public catalogue, and anything that happens between
          the sample times you supplied, are not seen.
        </li>
      </ul>

      <h2 className="text-white font-semibold text-base pt-2">The three screening results</h2>
      <ul className="list-disc pl-5 space-y-2">
        <li>
          <strong className="text-white">CLOSE_APPROACH</strong>: an object whose element set is current (14 days old
          or less) passes inside the screening radius at a supplied time.
        </li>
        <li>
          <strong className="text-white">CANNOT_SCREEN</strong>: the data cannot support a verdict. This happens when:
          <ul className="list-[circle] pl-5 mt-1 space-y-1">
            <li>the catalogue ingestion is stale; or</li>
            <li>
              an object that can reach your altitude band is unresolved: its element set is more than 14 days old, its
              epoch is after the screen, it is unreadable, or it fails to propagate; or
            </li>
            <li>the screen itself failed.</li>
          </ul>
          Unresolved objects are still checked, and their approaches are listed separately as low confidence.
          CANNOT_SCREEN is not a pass: treat it as "no answer".
        </li>
        <li>
          <strong className="text-white">CLEAR</strong>: no qualifying encounter in the available catalogue, at this
          sampling resolution. It is not a statement that the launch time is free of risk, and not an approval to launch.
        </li>
      </ul>

      <h2 className="text-white font-semibold text-base pt-2">For a real conjunction assessment</h2>
      <p>
        Spacecraft operators should contact 18 SDS (the U.S. Space Force squadron that provides conjunction
        assessment) through{" "}
        <a className="underline hover:text-white" href="https://www.space-track.org" target="_blank" rel="noreferrer">
          Space-Track.org
        </a>
        . 18 SDS provides conjunction data messages based on more accurate data. Every Ephemeris screening result and
        export carries this warning.
      </p>

      <p className="pt-2">
        See also: <Link className="underline hover:text-white" to="/terms">Terms and disclaimer</Link> ·{" "}
        <Link className="underline hover:text-white" to="/privacy">Privacy</Link>
      </p>
    </StubPage>
  );
}
