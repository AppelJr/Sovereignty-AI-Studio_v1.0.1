'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { verifyGateOneTask } = require('../node-bridge/devassist420-handler');

const session = { identity_id: 'owner:root' };
const expected = {
  operation: 'ai.inference',
  target: 'devassist420://inference',
  capabilityId: 'ai.inference',
  scope: 'ai.inference',
  input: {
    request_id: 'request-001',
    action: 'chat',
    prefer: 'local',
    provider: 'local',
    required_permission: 'ai.inference',
    text: 'status'
  }
};

function makeBody() {
  const taskId = 'task-001';
  const taskDigest = 'a'.repeat(128);
  return {
    task_id: taskId,
    task_digest: taskDigest,
    gateone_receipt: { schema_version: 'sovereignty.gate.authorization.v2', signature_b64: 'opaque-test-fixture' },
    task_envelope: {
      schema_version: 'sovereignty.genesis.task-envelope.v3',
      hash_algorithm: 'BLAKE3-512',
      signature_algorithm: 'ML-DSA-87',
      envelope_id: taskId,
      ts: '2026-12-25T00:00:00Z',
      actor: session.identity_id,
      intent: expected.operation,
      target: expected.target,
      constraints: {
        scope: [expected.scope],
        payload_digest: 'b'.repeat(128),
        expires_at: '2026-12-25T01:00:00Z',
        policy_epoch: 'epoch-1'
      },
      parent_hash: 'c'.repeat(128),
      approval_id: 'approval-001',
      digest: taskDigest,
      signature_b64: 'opaque-test-signature'
    },
    task_payload: {
      operation: expected.operation,
      target: expected.target,
      capability_id: expected.capabilityId,
      scope: expected.scope,
      input: JSON.parse(JSON.stringify(expected.input))
    }
  };
}

function claims(body, overrides = {}) {
  return {
    signature_verified: true,
    hash_algorithm: 'BLAKE3-512',
    signature_algorithm: 'ML-DSA-87',
    issuer: 'gateone',
    decision: 'ALLOW',
    task_id: body.task_id,
    task_digest: body.task_digest,
    capability: expected.capabilityId,
    authorization_id: 'gate-auth-001',
    identity_id: session.identity_id,
    scopes: [expected.scope],
    expires_at_utc: new Date(Date.now() + 60_000).toISOString(),
    ...overrides
  };
}

test('accepts a task-bound Genesis v3 BLAKE3-512 / ML-DSA-87 GateOne receipt', async () => {
  const body = makeBody();
  let verifierCalls = 0;
  const result = await verifyGateOneTask(body, session, expected, async (receipt, binding) => {
    verifierCalls += 1;
    assert.deepEqual(receipt, body.gateone_receipt);
    assert.equal(binding.expected_task_id, body.task_id);
    assert.equal(binding.expected_task_digest, body.task_digest);
    assert.equal(binding.expected_capability_id, expected.capabilityId);
    assert.equal(binding.expected_audience, 'devassist420');
    return claims(body);
  });
  assert.equal(verifierCalls, 1);
  assert.equal(result.authorization_id, 'gate-auth-001');
  assert.equal(result.hash_algorithm, 'BLAKE3-512');
  assert.equal(result.signature_algorithm, 'ML-DSA-87');
});

test('rejects SHA-256-sized task digests before calling GateOne verifier', async () => {
  const body = makeBody();
  body.task_digest = 'a'.repeat(64);
  let verifierCalled = false;
  await assert.rejects(
    verifyGateOneTask(body, session, expected, async () => { verifierCalled = true; return {}; }),
    /GENESIS_TASK_DIGEST_INVALID/
  );
  assert.equal(verifierCalled, false);
});

test('rejects task-payload substitution before GateOne verifier', async () => {
  const body = makeBody();
  body.task_payload.input.text = 'different request';
  let verifierCalled = false;
  await assert.rejects(
    verifyGateOneTask(body, session, expected, async () => { verifierCalled = true; return {}; }),
    /GENESIS_TASK_PAYLOAD_BINDING_INVALID/
  );
  assert.equal(verifierCalled, false);
});

test('rejects a task envelope attributed to a different owner', async () => {
  const body = makeBody();
  body.task_envelope.actor = 'owner:other';
  await assert.rejects(
    verifyGateOneTask(body, session, expected, async () => claims(body)),
    /GENESIS_TASK_ENVELOPE_BINDING_INVALID/
  );
});

test('rejects GateOne algorithm or issuer drift', async () => {
  const body = makeBody();
  await assert.rejects(
    verifyGateOneTask(body, session, expected, async () => claims(body, { hash_algorithm: 'SHA-256' })),
    /GATEONE_RECEIPT_BINDING_INVALID/
  );
  await assert.rejects(
    verifyGateOneTask(body, session, expected, async () => claims(body, { issuer: 'other' })),
    /GATEONE_RECEIPT_BINDING_INVALID/
  );
});

test('rejects expired GateOne authorization', async () => {
  const body = makeBody();
  await assert.rejects(
    verifyGateOneTask(body, session, expected, async () => claims(body, { expires_at_utc: '2000-01-01T00:00:00Z' })),
    /GATEONE_RECEIPT_BINDING_INVALID/
  );
});

test('rejects scope widening', async () => {
  const body = makeBody();
  body.task_envelope.constraints.scope = ['ai.inference', 'local.tool.execute'];
  await assert.rejects(
    verifyGateOneTask(body, session, expected, async () => claims(body)),
    /GENESIS_TASK_ENVELOPE_BINDING_INVALID/
  );
});
