import StubPage from "./StubPage";

export default function About() {
  return (
    <StubPage title="About Ephemeris">
      <p>
        Ephemeris tracks real satellites and orbital debris from public TLE
        data, detects anomalous behavior with literal, traceable thresholds,
        and lets an analyst investigate and document flagged events.
      </p>
      <p>
        Every claim on the platform traces to a real feed and a documented
        method — no fabricated confidence scores, no invented incidents.
      </p>
      <p>
        Built as an open, honestly-scoped alternative to closed commercial
        space situational awareness platforms, using only free, public data
        sources: CelesTrak, NASA, and The Space Devs' Launch Library.
      </p>
    </StubPage>
  );
}
