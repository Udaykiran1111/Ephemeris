# EPHEMERIS architecture and audit knowledge base

Created 18 October 2026 (Asia/Kolkata) from the checked-out workspace. This folder intentionally uses the requested name **`arectretrue`**.

## Purpose

This is a read-only architecture and scientific-credibility baseline. It explains the system that exists today, the intended trustworthy launch-corridor design, the function of each major subsystem, audit evidence, defects, test results, and cleanup recommendations. No production source, database record, threshold, dependency, or user file was changed or removed during this work.

## Documents

| File | Use it for |
|---|---|
| [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) | Names, responsibilities, actual data flow, and the target OEM-based design. |
| [AUDIT_REPORT.md](AUDIT_REPORT.md) | Evidence-backed baseline, component verdicts, defects, scientific findings, and repair order. |
| [TEST_EVIDENCE.md](TEST_EVIDENCE.md) | Commands actually run, outcomes, and checks blocked by infrastructure. |
| [REPOSITORY_HYGIENE_REPORT.md](REPOSITORY_HYGIENE_REPORT.md) | File/test inventory, safe-cleanup assessment, and no-delete decision. |
| [ephemrisreport.md](ephemrisreport.md) | End-to-end handoff, knowledge graph, edit ledger, live Phase 2B stop point, and safe continuation order. |

## Executive verdict

**PARTIAL — useful prototype, not ready to present as an operational launch-safety or scientifically verified screening system.**

The repository has real CelesTrak ingestion code, PostgreSQL/PostGIS schema, actual `sgp4` use, a FastAPI API, and a built React frontend. But the intended primary workflow—customer CCSDS OEM ingestion and transparent corridor screening—is not implemented. The present Plan UI is primarily a launch-vehicle simulation product; its supplied-trajectory path accepts raw JSON only. Its jobs and run history are process-local, screen samples are not refined between points, and an empty/unavailable catalog is not represented as “Cannot screen.”

The next safe engineering phase should begin with the P0/P1 repairs in the audit report, after preserving this baseline and approving an implementation plan.

## Important reading rule

Claims marked **verified** were observed in source or an executed check. Claims marked **not testable** were deliberately not inferred: Docker Desktop and PostgreSQL were unavailable, the workspace is not a Git repository, and no formal project test runner is configured.
