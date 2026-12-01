# Federated provider lanes

Each provider is an independent lane. A lane has its own provider ID, connector ID,
identity ID, credential reference, policy scope, jurisdiction, model allow-list,
capabilities, resource scopes, and enablement switch.

## Admission contract

1. Select an explicit provider ID and model ID. There is no implicit provider fallback.
2. The model and requested resource scope must be allow-listed on that lane.
3. GateOne must return an exact `ALLOW` receipt bound to actor, approval, scope,
   provider ID, and model ID.
4. The policy evaluator must return an exact `ALLOW` decision bound to the lane's
   policy scope and jurisdiction.
5. SCAR must report durable storage, verify its chain before admission, return an
   integrity receipt after append, and verify the chain again.
6. Only then does the router return a route-admission record. This module does not
   resolve secrets, instantiate provider SDKs, make network requests, or execute
   inference.

Any missing dependency, mismatch, or verifier error denies the route. Provider
responses remain untrusted proposals and cannot authorize actions.

## Credential boundary

Configuration contains secret references only, never secret material. Supported
reference schemes are `device-keychain://` and `sovereign-secret://`. A deployment
must resolve each reference inside that provider's credential boundary. Never pass
one provider's resolved credential to another connector.

## Extending providers

Add a unique provider ID and a connector implementation that conforms to the
deployment's connector contract. Custom IDs must use `custom-` and set
`custom: true`. Custom lanes pass through the same identity, credential,
policy, jurisdiction, GateOne, and SCAR admission checks as built-in lanes.

## Current integration boundary

This package establishes registry validation and route admission. It deliberately
does not claim that provider SDK connectors, live credentials, GateOne transport,
durable SCAR storage, or production deployment have been wired by this change.
Those adapters must be supplied by their owning runtime components and exercised
in deployment integration tests before a lane is enabled for live inference.
