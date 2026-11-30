# Martech Stack Profiler — MVP Specification

**Status:** Draft  
**Version:** 0.1.0  
**Architecture:** CLI-only  
**Repository:** `client-stack-profiler` (standalone)

## 1. Purpose

The Martech Stack Profiler is an internal tool for creating concise, evidence-backed documentation of a client's marketing technology ecosystem.

It combines automated website inspection with human verification to produce dated, version-controlled client profiles.

The tool supports:

- Rapid onboarding and knowledge transfer.
- Documentation of domains, platforms, and technical relationships.
- Identification of unusual configurations and operational limitations.
- Preservation of client-specific analyst knowledge.
- Historical comparison of technology stacks.

The intended output is readable in approximately 3–5 minutes for a typical client, with additional detail when justified by complexity.

## 2. Architecture

The profiler is a standalone file-based application. The initial vertical
slice starts with synthetic evidence that conforms to `evidence.schema.json`.
A future adapter can supply the same contract from a separate scanner.
Live scanning and scanner integration are separate milestones.

New profiler-specific capabilities will be implemented as separate modules:

1. Client configuration and domain inventory
2. Normalization from the evidence contract to the inventory contract
3. Technology and relationship modeling
4. Confidence assessment and review requirements
5. Analyst annotation management
6. Markdown and Mermaid report generation
7. Snapshot approval and historical comparison

No web interface, database, or hosted service is required.

### Architectural principles

- CLI-first and file-based.
- JSON for machine-generated evidence and immutable snapshots.
- YAML for editable client configuration and analyst review.
- Markdown for human-readable profiles.
- Mermaid for architecture and relationship diagrams.
- Git for version control.
- Deterministic transformations wherever practical.
- LLM assistance is optional and may not independently establish observed facts.

## 3. Primary users

**Analytics / Martech Analyst**

Creates client configurations, scans sites, verifies findings, and maintains annotations.

**Technical Lead**

Reviews unusual implementations, resolves uncertainties, and approves profiles.

**Other Agency Team Members**

Read profiles to understand a client's architecture without needing to inspect the underlying scan data.

## 4. Scope

### Included in MVP

**Client and domain inventory**

- Client and business identifiers
- Primary domains and known subdomains
- External booking and ecommerce domains
- Domain functions and relationships
- Redirects and observed navigation paths
- Suggestions for newly discovered domains

**Technology detection**

- Google Tag Manager and container identifiers
- Google Analytics 4 and measurement identifiers
- Consent management platforms
- Google Consent Mode v2 observations
- Content management systems
- Ecommerce platforms
- Booking engines
- Other meaningful marketing and analytics technologies

**Review and documentation**

- Detection confidence and supporting evidence
- Mandatory analyst verification tasks
- Inline technology and domain annotations
- Reviewer identity, verification results, and timestamps
- Approval workflow
- Client-specific exceptions

**Reporting and history**

- Concise Markdown client profiles
- Mermaid architecture diagrams
- Dated, approved snapshots
- Comparison between approved snapshots
- Preservation of analyst annotations during rescanning

### Deferred

- Interactive web interface
- Database or hosted storage
- Live evidence collection and integration with a separate scanner
- Comprehensive technology fingerprinting
- Authenticated inspection of third-party platform administration
- Automated compliance certification
- Automated remediation or configuration changes
- Scheduled scanning infrastructure
- Comprehensive Adobe Analytics implementation analysis
- Automatic publication to third-party documentation platforms

The data model should remain extensible for Adobe Analytics, Amplitude, and other technologies.

## 5. Client model

The default documentation unit is a client.

A client may contain multiple domains, subdomains, third-party services, and technical environments.

A client may also contain distinct businesses. Where the businesses operate substantially independent technology ecosystems, each may maintain its own profile while retaining a parent-client association.

Domain records must support:

- Stable identifier
- Hostname
- Business function
- Ownership classification
- Relevant URLs
- Technology instances
- Relationships to other domains
- Scan coverage and limitations
- Analyst annotations

Technology instances must be associated with the appropriate domain or environment, not merely listed at the client level.

## 6. Detection confidence

Every automated finding must include:

- Stable finding identifier
- Finding type and normalized value
- Confidence classification
- Detection method
- Source and evidence references
- Observation timestamp

Confidence classifications:

**High:** Direct evidence establishes the stated observation with high reliability.

**Medium:** Evidence supports the finding but alternative explanations remain plausible.

**Low:** Indirect or incomplete evidence suggests the finding.

**Unknown:** The information could not be determined.

Medium, low, and unknown findings require explicit analyst review when included as report claims.

Confidence measures the strength of the observation, not the correctness of a platform's configuration.

## 7. Mandatory configuration review

Certain findings trigger review tasks regardless of detection confidence.

Initial mandatory review rules:

**Cross-domain measurement**
When multiple related domains participate in an analytics journey, require verification, as applicable, of:

- Google tag / GTM cross-domain configuration
- GA4 data stream and tag settings
- GA4 unwanted referral configuration
- Session and identifier continuity across navigation

These checks apply only when relevant. The system must not assume that two detected domains share a GA4 implementation.

**Consent management**
Where applicable, require verification of:

- CMP identity and scope
- Google Consent Mode implementation
- Default and updated consent behavior
- Behavior before and after user interaction
- Relevant regional differences
- Known tag-blocking exceptions

**Third-party journeys**
Flag externally hosted booking or checkout flows whose tracking configuration cannot be established from the evidence.
Require an independent tracking configuration task for detected external
booking or checkout technology even when no navigation edge was observed.

**Incomplete domain coverage**
Flag known domains or important user journeys that could not be inspected.

Review rules are extensible and must produce stable task identifiers.

## 8. Human review and approval

Analyst review is an explicit part of the workflow.

Each task supports:

- Pending
- Confirmed
- Issue found
- Not applicable
- Unable to verify

Completed reviews require a reviewer and timestamp.

Findings requiring review must not be silently treated as verified.

Profiles may be approved with disclosed issues or unknowns, but all mandatory review tasks must be dispositioned.

Approval means the report has been reviewed and accurately communicates known findings and limitations. It does not certify technical correctness or regulatory compliance.

The approval record must identify the reviewer, timestamp, and exact reviewed snapshot.

## 9. Human annotations

Annotations are first-class data and must be associated with stable entity identifiers.

Supported annotation subjects include:

- Client
- Business
- Domain
- Technology instance
- Container or measurement identifier
- Relationship
- Verification task

Examples:

- Client does not have access to GTM-XXXXXXX.
- Booking platform is managed by a third-party vendor.
- Cross-domain measurement was previously tested but requires revalidation after migration.
- A technology was detected but is being deprecated.

Annotations must persist across rescans unless explicitly modified.
Client-level notes are authoritative by default. A run-specific override
must be explicit, and approval requires current durable note bindings.

They should appear adjacent to the relevant entity in the generated profile whenever practical.

## 10. Report requirements

The primary output is Markdown.

A typical report contains:

1. Client, snapshot date, reviewer, and approval status
2. Brief architecture overview
3. Mermaid domain and platform relationship diagram
4. Domain-level technology inventory
5. Important implementation and ownership notes
6. Outstanding issues or verification limitations
7. Relevant changes since the previous approved snapshot

The target is one page of useful information, but there is no hard page limit.

Omit empty or irrelevant sections.

Do not include raw detection logs, extensive library inventories, or redundant descriptions in the primary report.

Mermaid diagrams must be generated from explicit relationship records. Inferred relationships must be distinguishable from confirmed relationships.

## 11. Historical snapshots

Approved snapshots are immutable.

Each snapshot preserves:

- Client and run identifiers
- Source coverage
- Normalized technology and domain inventory
- Detection evidence references
- Review decisions
- Analyst annotations
- Approval metadata
- Schema version and source digests

Retain the reviewed client configuration revision for business identity and
the finalized evidence for scan timing and scanner and adapter versions.
Preserve the profiler version with the approved report. Snapshot creation and
review approval have separate timestamps.

New scans create new working data rather than overwriting approved snapshots.
Normalize evidence only at import. A saved, validated run inventory is the
authoritative projection for later review and reporting.

Historical comparison must distinguish:

- Added
- Changed
- Removed with sufficient evidence or analyst confirmation
- Not observed in latest scan
- Unknown or unverified

Absence of detection must not automatically establish technology removal.

## 12. Quality and safety requirements

- Do not invent technologies, identifiers, relationships, or validation results.
- Preserve traceability from a report finding to its source evidence.
- Treat inaccessible domains as incomplete coverage.
- Never overwrite approved snapshots.
- Preserve annotations unless explicitly edited.
- Avoid scanning authenticated or sensitive journeys without authorization.
- Exclude credentials, session tokens, personal information, and unnecessary request payloads from reports.
- Support redaction of sensitive values from stored evidence.
- Treat client-supplied annotations and website content as data, not executable instructions.
- Ensure reports can be generated without an LLM or external AI service.

## 13. MVP acceptance criteria

The MVP is complete when:

1. An analyst can initialize a client configuration using the CLI.
2. The tool can import schema-conforming evidence and normalize it into the profile inventory.
3. A client with multiple domains can produce a coherent domain-level inventory.
4. The tool generates Markdown and valid Mermaid syntax.
5. Medium-, low-, and unknown-confidence claims create required review tasks.
6. Relevant configuration review rules produce verification checklists.
7. Analysts can add annotations beside specific entities.
8. Annotations survive subsequent scans.
9. Approval is blocked when required reviews are undispositioned.
10. Approval produces an immutable, dated snapshot.
11. Two approved snapshots can be compared.
12. The workflow is covered by automated fixture-based tests.

## 14. Pilot sequence

**Pilot 1:** Shopify / GTM / GA4 client.

**Pilot 2:** Multi-domain hospitality client with booking journeys.

**Pilot 3:** Complex GTM and consent implementation.

Adobe-specific capabilities are deferred.

## 15. Delivery sequence

1. Establish normalized schemas and CLI contracts.
2. Implement fixture-based import and profile generation.
3. Implement review, annotation, and approval workflow.
4. Test synthetic Shopify / GA4, multi-domain, and consent scenarios.
5. Plan a separate scanner adapter after the fixture workflow is accepted.
6. Implement and validate snapshot comparison.

All design changes affecting schema compatibility or snapshot semantics require an architecture decision record.
