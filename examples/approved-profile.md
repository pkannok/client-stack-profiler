# Harbor Inns

**Approved profile** · Casey Rivera · 2026-11-30T23:43:40.873Z

Snapshot: harbor-inns-run-2026-11-30 · Created: 2026-11-30T23:43:40.873Z · Profiler 0.1.0

Run: run-2026-11-30 · Scan completed: 2026-11-30T16:05:00Z

**Architecture:** 3 domains, 1 technology instance. 1 domain operated by third parties.

## Architecture diagram

```mermaid
flowchart LR
    node1["reserve.tidebook.example"]
    node2["www.harbor-inns.example"]
    node3["offers.harbor-inns.example"]
    node3 -.->|"navigates to (inferred)"| node2
    node2 -->|"navigates to (observed)"| node1
```

## Domains and technologies

### reserve.tidebook.example · booking

- **Ownership:** Tidebook operates the reservation host on the client's behalf.
- **Coverage partial:** The landing page was inspected. Checkout and confirmation were outside the scan scope.
  - **Unable to verify:** Coverage verification — A checkout test requires authorized booking access.
- **Tidebook**
  - **Unable to verify:** External tracking configuration — The vendor did not provide access to its analytics settings.
  - **Verified (medium confidence):** booking platform — The client confirmed the booking provider.

### www.harbor-inns.example · marketing

- No technologies documented in this run.

### offers.harbor-inns.example · marketing

- No technologies documented in this run.

## Review and limitations

- **Unable to verify:** This relationship may be part of a cross-domain analytics journey. (www.harbor-inns.example, reserve.tidebook.example) — Session continuity could not be checked through checkout.
