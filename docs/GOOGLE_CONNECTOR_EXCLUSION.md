# Google YouTube connector exclusion

**Status:** Proposed in the isolated AppelJr fork PR; not a production-remediation receipt.

## Observed defect

The `Collaboration` baseline at
`054cdd3205640fe2b1f91fa48d0b9b6adef78547` contained a YouTube Data API v3
connector. The Compose service passed `YOUTUBE_API_KEY` and
`YOUTUBE_STREAM_ID` to `platform_agent`; the agent instantiated the connector
when both values were present. The connector made requests to Google's
`www.googleapis.com/youtube/v3` endpoint.

The provider policy already marked Google as blocked, but the platform-agent
path used the Judge resource-lock API rather than the provider-lane
authorization contract. A resource lock is not provider authorization.

## Isolated remediation in this PR

- Remove YouTube credential injection from `docker-compose.yml`.
- Remove the YouTube registration branch from `platform_manager.py`.
- Remove the YouTube key from `.env.example`.
- Delete `platform_connectors/youtube.py`.
- Add regression tests that pin these exclusions and the existing Google
  default-deny policy.

No other platform connector is removed or changed by this patch.

## Explicit limits

This patch isolates and removes the identified Google YouTube runtime path.
It does **not** establish that all remaining platform connectors are governed
by Gate provider-lane authorization. The current Judge resource-lock check
must not be represented as a substitute for verified Gate authorization.
A separate, explicitly scoped change is still required to route every
outbound platform adapter through the provider-lane contract and to verify
the Gate proof at the dispatch boundary.

This repository change does not inspect production secret stores, revoke
credentials, inspect deployed environment variables, establish historical
egress, or prove that no other Google integration exists outside the
inspected runtime path. No deployment or production state change is implied.
