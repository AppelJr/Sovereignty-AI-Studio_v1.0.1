# Approval Agent — Read-only PR Triage

This package is a **read-only triage utility**. It can list open pull requests and emit a structured recommendation that human review is required.

## Authority boundary

- It never approves, merges, closes, dismisses, labels, or requests changes on a pull request.
- Author identity, labels such as `safe-to-merge`, and workflow-only diffs are informational; none grants authority.
- The compatibility function `approvePR()` always throws `AUTHORITY_DENIED`.
- GitHub API access is GET-only. An optional `GITHUB_TOKEN` is used only for read requests.
- A human owner/reviewer makes every approval and merge decision.

## Run

```sh
npm test
GITHUB_REPO=AppelJr/Sovereignty-AI-Studio_v1.0.1 npm start
```

Optional settings:

- `GITHUB_TOKEN`: read-only token for authenticated GitHub API reads.
- `GITHUB_REPO`: repository in `owner/name` form.
- `POLL_INTERVAL_MS`: polling interval; minimum 60000 milliseconds, default 300000.

## Verification

The tests exercise the authority boundary and decision function with Node.js's built-in test runner. They do not claim that GitHub API connectivity, live repository permissions, or a production deployment has been verified.
