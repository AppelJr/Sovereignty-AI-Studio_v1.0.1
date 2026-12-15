'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');

const { writeCanonicalState, buildCanonicalState, loadCanonicalState } =
  require('../backend/state/canonical_state');
const { createOwnerIdentity, createIdentityRegistry } =
  require('../backend/identity/identity_adapter');
const { createExecutionPolicy } = require('../backend/policy/execution_policy');
const { createDevAssistRouter, ROUTE } =
  require('../backend/coordination/devassist_router');
const { createXaiAdapter, PROVIDER_REASON } =
  require('../backend/inference/xai_adapter');
const { createInferenceRouter, INFERENCE_REASON } =
  require('../backend/inference/router');
const { LOCAL_REASON } = require('../backend/inference/local_runtime');

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'inference-router-'));
const stateFile = path.join(tmpRoot, 'state.json');
writeCanonicalState(stateFile, buildCanonicalState({ owner_id: 'owner-test' }));
const canonicalOk = loadCanonicalState(stateFile);
const registry = createIdentityRegistry();
registry.register(createOwnerIdentity('owner-test'));

const da = createDevAssistRouter({
  identityRegistry: registry,
  policy: createExecutionPolicy()
});

function externalRoute() {
  return da.route(canonicalOk, {
    requester_id: 'owner-test',
    action: 'provider_call'
  });
}

function localRoute() {
  return da.route(canonicalOk, {
    requester_id: 'owner-test',
    action: 'read'
  });
}

function xaiConfig(overrides = {}) {
  return {
    enabled: true,
    api_key: 'test-secret-never-log',
    base_url: 'https://api.x.ai',
    model: 'grok-test-model',
    network_policy: {
      mode: 'ONLINE',
      allow_external: true,
      allowed_hosts: ['api.x.ai']
    },
    usage_recorder: async () => ({ ok: true }),
    fetch_impl: async () => ({
      ok: true,
      status: 200,
      json: async () => ({
        choices: [{ message: { content: 'provider response' } }],
        usage: { prompt_tokens: 3, completion_tokens: 5 }
      })
    }),
    ...overrides
  };
}

test('missing route is rejected', async () => {
  const router = createInferenceRouter();
  const result = await router.execute(null);
  assert.equal(result.ok, false);
  assert.equal(result.reason, INFERENCE_REASON.NO_ROUTE);
  assert.equal(result.threat, true);
});

test('policy denial never reaches the provider', async () => {
  const router = createInferenceRouter({
    xai: createXaiAdapter(xaiConfig({ fetch_impl: async () => {
      throw new Error('fetch must not be called');
    } }))
  });
  const denied = da.route(canonicalOk, { requester_id: 'unknown-actor', action: 'provider_call' });
  const result = await router.execute(denied);
  assert.equal(result.ok, false);
  assert.equal(result.reason, INFERENCE_REASON.DENIED);
});

test('resource wait does not execute local or external work', async () => {
  const constrained = createDevAssistRouter({
    identityRegistry: registry,
    policy: createExecutionPolicy({ disk_ok: false })
  });
  const route = constrained.route(canonicalOk, {
    requester_id: 'owner-test',
    action: 'read'
  });
  const router = createInferenceRouter({
    local_runtime: async () => { throw new Error('runtime must not execute'); }
  });
  const result = await router.execute(route, { prompt: 'private prompt' });
  assert.equal(result.ok, false);
  assert.equal(result.reason, INFERENCE_REASON.RESOURCE_WAIT);
  assert.equal(result.authorized, true);
});

test('local route does not fabricate an echo response when no model runtime exists', async () => {
  const router = createInferenceRouter();
  const result = await router.execute(localRoute(), { prompt: 'do not echo this' });
  assert.equal(result.ok, false);
  assert.equal(result.reason, INFERENCE_REASON.LOCAL_FAIL);
  assert.equal(result.result.reason, LOCAL_REASON.NOT_CONFIGURED);
  assert.equal(result.result.output, null);
  assert.equal(Object.hasOwn(result.result, 'echo'), false);
});

test('local route calls only an injected local runtime', async () => {
  const router = createInferenceRouter({
    local_runtime: async job => ({
      ok: true,
      output: { runtime: 'injected-test-runtime', action: job.action }
    })
  });
  const result = await router.execute(localRoute(), { prompt: 'private prompt' });
  assert.equal(result.ok, true);
  assert.equal(result.reason, INFERENCE_REASON.LOCAL_OK);
  assert.equal(result.provider_involved, false);
  assert.deepEqual(result.result.output, {
    runtime: 'injected-test-runtime',
    action: 'read'
  });
});

test('external route without configuration fails closed', async () => {
  const router = createInferenceRouter({
    xai: createXaiAdapter({ enabled: false })
  });
  const result = await router.execute(externalRoute(), { prompt: 'request' });
  assert.equal(result.ok, false);
  assert.equal(result.reason, INFERENCE_REASON.EXTERNAL_FAIL);
  assert.equal(result.result.reason, PROVIDER_REASON.NOT_CONFIGURED);
});

test('external route requires explicit network allow-list and ULPA recorder', async () => {
  let fetchCalls = 0;
  const noNetwork = createXaiAdapter(xaiConfig({
    network_policy: { mode: 'OFFLINE', allow_external: false, allowed_hosts: [] },
    fetch_impl: async () => { fetchCalls += 1; }
  }));
  const blocked = await noNetwork.call({
    action: 'provider_call',
    actor: 'owner-test',
    authorized: true,
    prompt: 'request'
  });
  assert.equal(blocked.reason, PROVIDER_REASON.NETWORK_DISABLED);
  assert.equal(fetchCalls, 0);

  const noRecorder = createXaiAdapter(xaiConfig({ usage_recorder: null }));
  const unaccounted = await noRecorder.call({
    action: 'provider_call',
    actor: 'owner-test',
    authorized: true,
    prompt: 'request'
  });
  assert.equal(unaccounted.reason, PROVIDER_REASON.ULPA_RECORDER_REQUIRED);
  assert.equal(fetchCalls, 0);
});

test('xAI HTTP call returns provider content and records token-only ULPA receipt once', async () => {
  const receipts = [];
  let request;
  const adapter = createXaiAdapter(xaiConfig({
    usage_recorder: async receipt => {
      receipts.push(receipt);
      return { ok: true };
    },
    fetch_impl: async (url, init) => {
      request = { url, init };
      return {
        ok: true,
        status: 200,
        json: async () => ({
          choices: [{ message: { content: 'verified provider output' } }],
          usage: { prompt_tokens: 11, completion_tokens: 7 }
        })
      };
    }
  }));

  const result = await adapter.call({
    action: 'provider_call',
    actor: 'owner-test',
    authorized: true,
    prompt: 'sensitive prompt text',
    task_id: 'task-provider-1',
    question_ref: 'sensitive-prompt-text-should-not-be-used'
  });

  assert.equal(result.ok, true);
  assert.equal(result.output.text, 'verified provider output');
  assert.equal(result.usage_status, 'VERIFIED');
  assert.equal(result.invocation_attempted, true);
  assert.equal(result.invocation_status, 'INVOKED');
  assert.equal(result.provider_id, 'xai');
  assert.equal(result.model_id, 'grok-test-model');
  assert.deepEqual(result.usage, { input_tokens: 11, output_tokens: 7 });
  assert.equal(request.url, 'https://api.x.ai/v1/chat/completions');
  assert.equal(request.init.method, 'POST');
  assert.equal(request.init.headers.Authorization, 'Bearer test-secret-never-log');
  assert.equal(receipts.length, 1);
  assert.equal(receipts[0].provider, 'xAI');
  assert.equal(receipts[0].input_tokens, 11);
  assert.equal(receipts[0].output_tokens, 7);
  assert.match(receipts[0].question_ref, /^[0-9a-f-]{36}$/i);
  assert.notEqual(receipts[0].question_ref, 'sensitive-prompt-text-should-not-be-used');
  assert.equal(receipts[0].actor_id, 'owner-test');
  assert.equal(receipts[0].task_id, 'task-provider-1');
  assert.equal(receipts[0].invocation_attempted, true);
  assert.equal(receipts[0].invocation_status, 'INVOKED');
  assert.equal(Object.hasOwn(receipts[0], 'prompt'), false);
  assert.equal(Object.hasOwn(receipts[0], 'response'), false);
  assert.equal(JSON.stringify(receipts).includes('sensitive prompt text'), false);
  assert.equal(JSON.stringify(receipts).includes('test-secret-never-log'), false);
});

test('router marks provider involvement only after a real HTTP invocation', async () => {
  const adapter = createXaiAdapter(xaiConfig());
  const router = createInferenceRouter({ xai: adapter });
  const result = await router.execute(externalRoute(), {
    prompt: 'router integration test',
    task_id: 'task-router-invocation'
  });
  assert.equal(result.ok, true);
  assert.equal(result.inference_path_entered, true);
  assert.equal(result.provider_invocation_attempted, true);
  assert.equal(result.provider_involved, true);
  assert.equal(result.result.invocation_status, 'INVOKED');
});

test('provider rate limit is typed and still emits one unverifiable usage receipt', async () => {
  const receipts = [];
  const adapter = createXaiAdapter(xaiConfig({
    usage_recorder: async receipt => {
      receipts.push(receipt);
      return true;
    },
    fetch_impl: async () => ({ ok: false, status: 429 })
  }));
  const result = await adapter.call({
    action: 'provider_call',
    actor: 'owner-test',
    authorized: true,
    prompt: 'request'
  });
  assert.equal(result.ok, false);
  assert.equal(result.reason, PROVIDER_REASON.RATE_LIMITED);
  assert.equal(result.invocation_attempted, true);
  assert.equal(result.invocation_status, 'INVOKED');
  assert.equal(receipts.length, 1);
  assert.equal(receipts[0].status, 'UNVERIFIABLE');
  assert.equal(receipts[0].outcome, 'FAILED');
});

test('successful provider response is not reported successful if ULPA recording fails', async () => {
  const adapter = createXaiAdapter(xaiConfig({
    usage_recorder: async () => false
  }));
  const result = await adapter.call({
    action: 'provider_call',
    actor: 'owner-test',
    authorized: true,
    prompt: 'request'
  });
  assert.equal(result.ok, false);
  assert.equal(result.reason, PROVIDER_REASON.ULPA_RECORD_FAILED);
  assert.equal(result.output, null);
});

test('invalid provider input is rejected before network invocation', async () => {
  let fetchCalls = 0;
  const adapter = createXaiAdapter(xaiConfig({
    fetch_impl: async () => { fetchCalls += 1; }
  }));
  const result = await adapter.call({
    action: 'provider_call',
    actor: 'owner-test',
    authorized: false,
    prompt: 'request'
  });
  assert.equal(result.reason, PROVIDER_REASON.INVALID_INPUT);
  assert.equal(fetchCalls, 0);
});

test.after(() => {
  fs.rmSync(tmpRoot, { recursive: true, force: true });
});
