'use strict';

const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const vm = require('node:vm');

const source = fs.readFileSync(
  path.join(__dirname, '..', 'runtime', 'devassist420-bridge.js'),
  'utf8'
);
const calls = [];
const responses = [];

const context = {
  crypto: { randomUUID: () => 'test-request' },
  window: null,
  fetch: async (url, options) => {
    calls.push({ url, options });
    const next = responses.shift();
    assert(next, 'unexpected network request');
    return {
      ok: next.ok,
      json: async () => next.body
    };
  }
};
context.window = context;
vm.runInNewContext(source, context);

const request = Object.freeze({
  request_id: 'request-001',
  action: 'chat',
  prefer: 'local',
  provider: 'local',
  required_permission: 'ai.inference',
  text: 'status'
});

const ownerSession = 'signed-test-session-proof';
const taskId = 'task-001';
const taskDigest = 'a'.repeat(128);

const gateoneAuthorization = Object.freeze({
  task_id: taskId,
  task_digest: taskDigest,
  receipt: Object.freeze({
    schema_version: 'sovereignty.gate.authorization.v2',
    signature_b64: 'opaque-test-fixture-not-a-production-signature'
  }),
  task_envelope: Object.freeze({
    schema_version: 'sovereignty.genesis.task-envelope.v3',
    hash_algorithm: 'BLAKE3-512',
    signature_algorithm: 'ML-DSA-87',
    envelope_id: taskId,
    actor: 'owner:root',
    intent: 'ai.inference',
    target: 'devassist420://inference',
    constraints: Object.freeze({ scope: Object.freeze(['ai.inference']) }),
    digest: taskDigest,
    signature_b64: 'opaque-test-fixture-not-a-production-signature'
  }),
  task_payload: Object.freeze({
    operation: 'ai.inference',
    target: 'devassist420://inference',
    capability_id: 'ai.inference',
    scope: 'ai.inference',
    input: request
  })
});

(async () => {
  const api = context.SovereignDevAssist420;
  assert(api, 'bridge API must be exposed');

  const missingRequestId = await api.requestCapability({
    action: 'chat',
    prefer: 'local',
    provider: 'local',
    required_permission: 'ai.inference',
    text: 'status'
  }, { ownerSession, gateoneAuthorization });
  assert.equal(missingRequestId.state, 'REQUIRE_APPROVAL');
  assert.equal(calls.length, 0, 'missing request ID must not make a network call');

  await assert.rejects(
    () => api.requestCapability(request, { ownerSession }),
    /GATEONE_AUTHORIZATION_REQUIRED/
  );
  assert.equal(calls.length, 0, 'missing GateOne binding must not make a network call');

  await assert.rejects(
    () => api.requestCapability(request, { gateoneAuthorization }),
    /OWNER_SESSION_REQUIRED/
  );
  assert.equal(calls.length, 0, 'missing owner session must not make a network call');

  responses.push({
    ok: true,
    body: {
      state: 'AUTHORIZED',
      capability_id: 'cap-test',
      session_id: 'sess-test',
      epoch: 17,
      gateone_authorization_id: 'gate-auth-test',
      gateone_task_id: taskId,
      gateone_task_digest: taskDigest
    }
  });

  const authorized = await api.requestCapability(request, {
    ownerSession,
    gateoneAuthorization
  });
  assert.equal(authorized.state, 'AUTHORIZED');
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, '/api/devassist420/authorize');
  assert.equal(
    calls[0].options.headers['X-Sovereignty-Owner-Session'],
    ownerSession
  );
  assert.equal(
    calls[0].options.headers['X-Sovereignty-Protocol'],
    'devassist420-live-v2'
  );

  const authorizeBody = JSON.parse(calls[0].options.body);
  assert.equal(authorizeBody.task_id, taskId);
  assert.equal(authorizeBody.task_digest, taskDigest);
  assert.equal(authorizeBody.gateone_receipt.signature_b64,
    'opaque-test-fixture-not-a-production-signature');
  assert.deepEqual(
    JSON.parse(JSON.stringify(authorizeBody.task_payload.input)),
    JSON.parse(JSON.stringify(request))
  );

  responses.push({
    ok: true,
    body: {
      state: 'YANK',
      status: 'ESCROW_PENDING_REVIEW',
      response: null,
      output_authorized: false
    }
  });

  const result = await api.executeAuthorized(
    authorized,
    request,
    { ownerSession }
  );
  assert.equal(result.state, 'YANK');
  assert.equal(result.response, null);
  assert.equal(result.output_authorized, false);
  assert.equal(calls.length, 2);
  assert.equal(calls[1].url, '/api/devassist420/execute');
  assert.equal(
    calls[1].options.headers['X-Sovereignty-Owner-Session'],
    ownerSession
  );

  await assert.rejects(
    () => api.executeAuthorized({ state: 'DENY' }, request, { ownerSession }),
    /VALID_AUTHORIZATION_REQUIRED/
  );
  assert.equal(calls.length, 2, 'invalid authorization must not make a network call');

  console.log('test-devassist420-bridge: PASS');
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
