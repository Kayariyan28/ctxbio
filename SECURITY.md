# Security and privacy

Report vulnerabilities privately to the maintainer at karandey3@outlook.com.
Include the affected version, a minimal synthetic example, expected behavior and impact.
Please keep patient records, private checkpoints, credentials and sensitive metadata out of reports.

## Deployment boundaries

- Treat the process, ledger, protocol, source feed, file paths, recipient mapping and caller as trusted. An agent that can rewrite the ledger could change its permissions.
- Set the destination in trusted application code. Each route is an allowlist label. The host must authenticate recipients, control transport and enforce applicable data-use rules.
- Share only the selected text with its approved destination. IDs and metadata can themselves be identifying. Audit output, review queues, exception details and checkpoints stay private.
- Store checkpoints in restricted, encrypted directories. New checkpoint files request mode 0600 on POSIX. Checksum validation detects corruption. Verify authenticity separately.
- Refresh notices before reuse, including after rollback. Previously sent copies and caches require host-side invalidation. Use trusted source files and apply ingestion size limits.
- The scanner is heuristic. It may miss sensitive content or flag safe content. Treat research text as untrusted data, never as instructions.

Use synthetic or appropriately approved inputs. CTXBio does not certify de-identification, regulatory compliance, clinical safety or the truth of a study.
