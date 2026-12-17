'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { evaluatePR, shouldApprove, approvePR, handleWebhook } = require('../index');

const sample = overrides => ({
  number: 17,
  title: 'Example change',
  user: { login: 'contributor' },
  labels: [],
  ...overrides
});

test('ordinary pull request always requires human review', () => {
  const result = evaluatePR(sample());
  assert.equal(result.disposition, 'REQUIRES_HUMAN_REVIEW');
  assert.equal(result.requiresHumanReview, true);
  assert.equal(result.autoApproval, false);
});

test('approval-like labels cannot grant authority', () => {
  const result = evaluatePR(sample({ labels: [{ name: 'safe-to-merge' }] }));
  assert.equal(result.autoApproval, false);
  assert.match(result.reasons.join(' '), /informational only/);
});

test('author identity cannot grant authority', () => {
  const result = evaluatePR(sample({ user: { login: 'Appel420' } }));
  assert.equal(result.autoApproval, false);
  assert.match(result.reasons.join(' '), /not an authorization grant/);
});

test('legacy shouldApprove API is fail-closed', () => {
  assert.equal(shouldApprove(sample()), false);
});

test('approval operation is explicitly denied', () => {
  assert.throws(() => approvePR(17), /AUTHORITY_DENIED/);
});

test('invalid metadata cannot be approved', () => {
  const result = evaluatePR({ number: '17' });
  assert.equal(result.disposition, 'INVALID_INPUT');
  assert.equal(result.autoApproval, false);
});

test('webhook triage never authorizes approval', async () => {
  const result = await handleWebhook('pull_request', 'opened', sample());
  assert.equal(result.autoApproval, false);
  assert.equal(result.requiresHumanReview, true);
});
