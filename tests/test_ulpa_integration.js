'use strict';

const assert = require('node:assert/strict');
const http = require('node:http');
const { randomUUID } = require('node:crypto');
const { createUlpaClient } = require('../backend/audit/ulpa_client');
const { createInferenceRouter } = require('../backend/inference/router');

function event(overrides = {}) {
  return {
    event_id: randomUUID(),
    observed_at: new Date().toISOString(),
    invocation_ref: randomUUID(),
    question_ref: randomUUID(),
    provider: 'xAI',
    model: 'exact-model-id',
    event_type: 'PROVIDER_INVOCATION',
    invocation_status: 'PASS',
    evidence_status: 'UNVERIFIABLE',
    ...overrides
  };
}

async function main() {
  const token = 'ulpa-integration-test-' + 'x'.repeat(40);
  let captured = null;
  const api = http.createServer((req, res) => {
    let body = '';
    req.setEncoding('utf8');
    req.on('data', chunk => { body += chunk; });
    req.on('end', () => {
      captured = { path: req.url, authorization: req.headers.authorization, body: JSON.parse(body) };
      res.writeHead(201, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ state: 'RECORDED_UNVERIFIED', invocation_ref: captured.body.invocation_ref }));
    });
  });
  await new Promise(resolve => api.listen(0, '127.0.0.1', resolve));
  const client = createUlpaClient({ host: '127.0.0.1', port: api.address().port, token });
  const sourceEvent = event();
  const receipt = await client.record(sourceEvent);
  assert.equal(receipt.state, 'RECORDED_UNVERIFIED');
  assert.equal(captured.path, '/v1/invocations');
  assert.equal(captured.authorization, 'Bearer ' + token);
  assert.equal(captured.body.invocation_ref, sourceEvent.invocation_ref);
  assert.equal(Object.hasOwn(captured.body, 'prompt'), false);
  assert.throws(() => client.record(event({ prompt: 'never transmit' })), /UNKNOWN_FIELDS/);
  assert.throws(() => client.record(event({
    evidence_status: 'VERIFIED',
    evidence_granularity: 'INVOCATION',
    measurement_source: 'provider',
    evidence_ref: 'opaque-evidence-reference'
  })), /MUST_REMAIN_UNVERIFIED/);
  await new Promise(resolve => api.close(resolve));

  const route = {
    route: 'external', allowed: true, authorized: true,
    action: 'provider_call', actor: 'Appel420'
  };

  let recorded = 0;
  const audited = createInferenceRouter({
    xai: { call: async () => ({ ok: true, provider_invoked: true, audit_event: sourceEvent }) },
    ulpaClient: { record: async value => { recorded += 1; assert.equal(value, sourceEvent); return { state: 'RECORDED_UNVERIFIED' }; } }
  });
  assert.equal(audited.execute(route).reason, 'ULPA_ASYNC_AUDIT_REQUIRED');
  const result = await audited.executeAudited(route, { prompt: 'secret prompt never goes to ULPA' });
  assert.equal(result.ok, true);
  assert.equal(result.ulpa_receipt.state, 'RECORDED_UNVERIFIED');
  assert.equal(recorded, 1);

  const broken = createInferenceRouter({
    xai: { call: async () => ({ ok: true, provider_invoked: true, audit_event: sourceEvent }) },
    ulpaClient: { record: async () => { throw new Error('ledger unavailable'); } }
  });
  const denied = await broken.executeAudited(route);
  assert.equal(denied.ok, false);
  assert.equal(denied.reason, 'ULPA_AUDIT_APPEND_FAILED');
  assert.equal(denied.quarantine, true);

  const missingEvent = createInferenceRouter({
    xai: { call: async () => ({ ok: true, provider_invoked: true }) },
    ulpaClient: { record: async () => ({ state: 'RECORDED_UNVERIFIED' }) }
  });
  const missing = await missingEvent.executeAudited(route);
  assert.equal(missing.reason, 'ULPA_INVOCATION_EVENT_REQUIRED');
  assert.equal(missing.quarantine, true);

  const noClient = createInferenceRouter({
    xai: { call: async () => ({ ok: true, provider_invoked: true, audit_event: sourceEvent }) }
  });
  const noClientResult = await noClient.executeAudited(route);
  assert.equal(noClientResult.reason, 'ULPA_CLIENT_REQUIRED');
  assert.equal(noClientResult.quarantine, true);

  const falseSuccess = createInferenceRouter({
    xai: { call: async () => ({ ok: true, provider_invoked: false }) },
    ulpaClient: { record: async () => ({ state: 'RECORDED_UNVERIFIED' }) }
  });
  const falseSuccessResult = await falseSuccess.executeAudited(route);
  assert.equal(falseSuccessResult.reason, 'PROVIDER_SUCCESS_WITHOUT_INVOCATION_EVIDENCE');
  assert.equal(falseSuccessResult.quarantine, true);

  const stub = createInferenceRouter({
    xai: { call: () => ({ ok: false, provider_invoked: false, reason: 'CALL_NOT_IMPLEMENTED' }) },
    ulpaClient: { record: async () => { throw new Error('must not be called'); } }
  });
  const noCall = await stub.executeAudited(route);
  assert.equal(noCall.ok, false);
  assert.equal(noCall.provider_involved, false);
  console.log('PASS ULPA client sends allowlisted metadata only with server-held bearer token');
  console.log('PASS VERIFIED claims and content-bearing fields are rejected before transmission');
  console.log('PASS external inference requires awaited ULPA append and quarantines append failure');
  console.log('PASS non-invoked provider stub creates no invocation record');
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
