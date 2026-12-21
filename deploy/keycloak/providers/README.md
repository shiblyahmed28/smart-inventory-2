# Keycloak providers (pinned)

| File | Source | SHA-256 |
|---|---|---|
| `email-otp-authenticator-v1.8.1-kc-26.8.1.jar` | https://github.com/for-keycloak/email-otp-authenticator/releases/tag/v1.8.1 (Unlicense) | see `SHA256SUMS` |

The Docker build verifies `SHA256SUMS` and fails on a mismatch. To upgrade: download the new jar from the release page,
review the release notes, update `SHA256SUMS`, the Dockerfile `COPY` line and `docs/DECISIONS.md` (D-029).
