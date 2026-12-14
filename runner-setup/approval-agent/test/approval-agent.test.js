'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { assertReadOnlyMethod, evaluatePullRequest, handleWebhook } = require('../index');

test('owner review remains mandatory regardless of author or labels', () => {
  const result = evaluatePullRequest({
    number: 42,
    title: 'Workflow-only change',
    user: { login: 'Appel420' },
    labels: [{ name: 'safe-to-merge' }, { name: 'auto-approve' }],
  }, [{ filename: '.github/workflows/ci.yml' }]);
  assert.equal(result.decision, 'OWNER_REVIEW_REQUIRED');
  assert.equal(result.auto_approval, false);
  assert.equal(result.merge_authorized, false);
  assert.equal(result.deployment_authorized, false);
});

test('workflow-only changes are classified but never approved', () => {
  const result = evaluatePullRequest(
    { number: 7, title: 'CI changes', user: { login: 'maintainer' } },
    [{ filename: '.github/workflows/ci.yml' }, { filename: 'runner-setup/agent.js' }],
  );
  assert.equal(result.classification, 'WORKFLOW_OR_RUNNER_CONFIGURATION_ONLY');
  assert.equal(result.decision, 'OWNER_REVIEW_REQUIRED');
});

test('GitHub client permits only GET methods', () => {
  assert.doesNotThrow(() => assertReadOnlyMethod('GET'));
  for (const method of ['POST', 'PUT', 'PATCH', 'DELETE']) {
    assert.throws(() => assertReadOnlyMethod(method), /only GET requests are permitted/);
  }
});

test('webhook handler produces owner-review recommendations only', async () => {
  const result = await handleWebhook('pull_request', 'opened', {
    number: 3, title: 'Change', user: { login: 'someone' },
  });
  assert.equal(result.decision, 'OWNER_REVIEW_REQUIRED');
  assert.equal(result.auto_approval, false);
});
