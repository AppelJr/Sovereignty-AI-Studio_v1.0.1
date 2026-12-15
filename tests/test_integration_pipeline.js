'use strict';

const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const {
  createSovereigntyPipeline
} = require('../backend/integration/sovereignty_pipeline');
const { buildCanonicalState, writeCanonicalState } = require('../backend/state/canonical_state');
const { createScarLogger } = require('../backend/audit/scar_logger');

async function main() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'sovereignty-pipeline-'));
  const statePath = path.join(root, 'state.json');
  const scarPath = path.join(root, 'scar.log');
  const ownerId = 'owner-test';
  writeCanonicalState(statePath, buildCanonicalState({ owner_id: ownerId }));
  const pipeline = createSovereigntyPipeline({
    statePath,
    scarPath,
    ownerId,
    participants: []
  });

  const denied = await pipeline.execute({
    requester_id: 'unknown',
    action: 'read',
    task_id: 'task-denied'
  }, { prompt: 'private prompt' });
  assert.strictEqual(denied.ok, false);
  assert.strictEqual(denied.stage, 'routing');
  assert.strictEqual(denied.reason, 'IDENTITY_NOT_REGISTERED');

  const ownerMutation = await pipeline.execute({
    requester_id: ownerId,
    action: 'mutate_policy',
    task_id: 'task-owner-policy'
  }, { prompt: 'owner-authorized policy mutation' });

  // Policy authorization and provider execution are distinct. The route is
  // authorized, but the default xAI adapter has no credentials/configuration.
  assert.strictEqual(ownerMutation.ok, false);
  assert.strictEqual(ownerMutation.stage, 'inference');
  assert.strictEqual(ownerMutation.route, 'external');
  assert.strictEqual(ownerMutation.execution.reason, 'EXTERNAL_FAIL');
  assert.strictEqual(ownerMutation.execution.result.reason, 'PROVIDER_NOT_CONFIGURED');
  assert.strictEqual(ownerMutation.execution.provider_invocation_attempted, false);
  assert.strictEqual(ownerMutation.execution.provider_involved, false);

  const snapshot = pipeline.scar.readAll();
  assert.strictEqual(snapshot.ok, true);
  const entries = snapshot.entries;
  assert.ok(entries.length >= 2);
  const lastEntry = entries[entries.length - 1];
  assert.strictEqual(lastEntry.details.ulpa.schema, 'sovereignty.ulpa.event.v1.1');
  assert.strictEqual(lastEntry.details.ulpa.model.provider_id, 'pipeline');
  assert.strictEqual(lastEntry.details.ulpa.model.model_id, null);
  assert.strictEqual(lastEntry.details.ulpa.model.invocation_status, 'NOT_INVOKED');
  assert.strictEqual(lastEntry.details.provider_invocation_attempted, false);
  assert.strictEqual(pipeline.scar.verifyChain().ok, true);

  const providerScarPath = path.join(root, 'provider-scar.log');
  const providerPipeline = createSovereigntyPipeline({
    statePath,
    scarPath: providerScarPath,
    ownerId,
    xai: {
      enabled: true,
      api_key: 'test-secret-never-persist',
      base_url: 'https://api.x.ai',
      model: 'grok-test-model',
      network_policy: {
        mode: 'ONLINE',
        allow_external: true,
        allowed_hosts: ['api.x.ai']
      },
      fetch_impl: async () => ({
        ok: true,
        status: 200,
        json: async () => ({
          choices: [{ message: { content: 'mocked provider response' } }],
          usage: { prompt_tokens: 4, completion_tokens: 6 }
        })
      })
    }
  });
  const providerResult = await providerPipeline.execute({
    requester_id: ownerId,
    action: 'mutate_policy',
    task_id: 'task-provider-pipeline'
  }, {
    prompt: 'sensitive provider prompt',
    task_id: 'task-provider-pipeline'
  });
  assert.strictEqual(providerResult.ok, true);
  assert.strictEqual(providerResult.execution.provider_invocation_attempted, true);
  assert.strictEqual(providerResult.execution.provider_involved, true);
  assert.strictEqual(providerResult.execution.result.output.text, 'mocked provider response');
  const providerSnapshot = providerPipeline.scar.readAll();
  assert.strictEqual(providerSnapshot.ok, true);
  const providerEvents = providerSnapshot.entries.filter(entry => entry.action === 'provider_invocation');
  assert.strictEqual(providerEvents.length, 1);
  const providerEvent = providerEvents[0];
  assert.ok(providerEvent);
  const providerUlpa = providerEvent.details.ulpa;
  assert.strictEqual(providerUlpa.stage, 'provider_invocation');
  assert.match(providerUlpa.question_ref, /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i);
  assert.strictEqual(providerUlpa.model.provider_id, 'xai');
  assert.strictEqual(providerUlpa.model.model_id, 'grok-test-model');
  assert.strictEqual(providerUlpa.model.invocation_status, 'INVOKED');
  assert.strictEqual(providerUlpa.resources.input_tokens, 4);
  assert.strictEqual(providerUlpa.resources.output_tokens, 6);
  const providerLedgerText = fs.readFileSync(providerScarPath, 'utf8');
  assert.strictEqual(providerLedgerText.includes('sensitive provider prompt'), false);
  assert.strictEqual(providerLedgerText.includes('mocked provider response'), false);
  assert.strictEqual(providerLedgerText.includes('test-secret-never-persist'), false);
  assert.strictEqual(providerPipeline.scar.verifyChain().ok, true);

  const invalidState = await pipeline.execute({
    requester_id: ownerId,
    action: 'read',
    task_id: 'task-invalid-state'
  }, { prompt: 'must not execute' }, { reject: true });
  assert.strictEqual(invalidState.ok, false);
  assert.strictEqual(invalidState.stage, 'canonical_state');
  assert.strictEqual(invalidState.threat, true);
  assert.strictEqual(pipeline.scar.verifyChain(), true);

  const runtimeScarPath = path.join(root, 'runtime-scar.log');
  const runtimeScar = createScarLogger(runtimeScarPath);
  const runtimeEvidence = runtimeScar.append({
    participant: 'device:test',
    action: 'runtime_observation',
    policy: 'sovereignty-v1',
    result: 'OBSERVED',
    details: { source: 'test', content_commitment: 'test-commitment-only' }
  });
  assert.strictEqual(runtimeEvidence.ok, true);
  assert.strictEqual(runtimeScar.verifyChain().ok, true);

  fs.rmSync(root, { recursive: true, force: true });
  console.log('PASS pipeline separates policy authorization from provider execution');
  console.log('PASS unconfigured provider is NOT_INVOKED, not a fabricated success');
  console.log('PASS pipeline ULPA attribution and SCAR hash chain');
  console.log('PASS runtime observation is separate from pipeline authorization');
}

main().catch(error => {
  process.stderr.write(`FAIL integration pipeline: ${error.message}\n`);
  process.exitCode = 1;
});
