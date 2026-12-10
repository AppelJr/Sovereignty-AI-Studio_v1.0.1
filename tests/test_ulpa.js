'use strict';
const assert = require('assert');
const { createUlpaRecord, verifyUlpaRecord, WASTE_CATEGORIES } = require('../backend/audit/ulpa');
const base = {
  audit_id: 'ulpa-test-1', occurred_at: '2026-12-10T12:00:00.000Z',
  stage: 'inference', operation: 'route_execution', outcome: 'PROVIDER_NOT_CONFIGURED',
  actor_id: 'owner:test', task_id: 'task:test',
  model: { provider_id: 'xai', model_id: null, version: null, invocation_status: 'NOT_INVOKED' },
  enumerations: [{ category: 'pipeline_stage', identifier: 'inference', count: 1, unit: 'stage' }],
  resources: { duration_ms: 2, network_bytes: 0 },
  waste: [{ category: 'unnecessary_model_invocation', state: 'AVOIDED', quantity: 1, unit: 'call' }]
};
const record = createUlpaRecord(base);
assert.strictEqual(record.waste.length, WASTE_CATEGORIES.length);
assert.strictEqual(record.model.model_id, null);
assert.strictEqual(record.model.invocation_status, 'NOT_INVOKED');
assert.strictEqual(record.waste.find(x => x.category === 'context_overrun').state, 'NOT_MEASURED');
assert.strictEqual(record.waste.find(x => x.category === 'context_overrun').quantity, null);
assert.strictEqual(verifyUlpaRecord(record), true);
const tampered = { ...record, outcome: 'FABRICATED_SUCCESS' };
assert.strictEqual(verifyUlpaRecord(tampered), false);
assert.throws(() => createUlpaRecord({ ...base, model: { provider_id: 'openai', model_id: null, invocation_status: 'INVOKED' } }), /requires an explicit/);
assert.throws(() => createUlpaRecord({ ...base, model: { provider_id: 'none', model_id: null, invocation_status: 'NOT_INVOKED' }, resources: { input_tokens: -1 } }), /non-negative/);
assert.throws(() => createUlpaRecord({ ...base, waste: [{ category: 'idle_compute', state: 'NOT_MEASURED', quantity: 0 }] }), /null quantity/);
console.log('PASS ULPA explicit model attribution');
console.log('PASS ULPA waste inventory is complete and unknown is not zero');
console.log('PASS ULPA tamper detection and invalid measurement rejection');
