'use strict';

const path = require('node:path');
const fs = require('node:fs');
const crypto = require('node:crypto');
const { spawn } = require('node:child_process');
const WebSocket = require('ws');
const { createSovereigntyPipeline } = require('../backend/integration/sovereignty_pipeline');
const { loadCanonicalState } = require('../backend/state/canonical_state');
const { verifyOwnerSession } = require('../backend/integration/session_proof');
const { loadPolicy, decideProvider, writePolicy } = require('../backend/integration/provider_policy');

const STATE_PATH = process.env.SOVEREIGN_STATE_PATH || path.resolve('state/canonical.json');
const SCAR_PATH = process.env.SCAR_PATH || path.resolve('AUDIT/devassist420-device.jsonl');
const PYTHON_WS_URL = process.env.SOVEREIGN_PYTHON_WS_URL || 'ws://127.0.0.1:9897';
const AUTH_TTL_MS = 60 * 1000;
const MAX_TEXT = 10000;
const authorizations = new Map();

const AGREEMENT = Object.freeze({
  protocol: 'devassist420-live-v2',
  authorization_issuer: 'GateOne',
  authorization_profile: 'Genesis-v3/BLAKE3-512/ML-DSA-87',
  local_tool_execution: 'BLOCKED_UNTIL_PRODUCTION_ADAPTER_BOUND',
  authority: 'human-owner',
  orchestrator: 'DevAssist420',
  orchestrator_is_root: false,
  memory: 'permission-only',
  network: 'loopback-only',
  default_decision: 'DENY',
  inference_transport: 'python-websocket-9897',
  provider_policy: 'server-authoritative-v1.1.0'
});

function json(res, status, value) {
  res.statusCode = status;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  res.end(JSON.stringify(value));
}


function stableJson(value) {
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return '[' + value.map((item) => item === undefined ? 'null' : stableJson(item)).join(',') + ']';
  const keys = Object.keys(value).filter((key) => value[key] !== undefined).sort();
  return '{' + keys.map((key) => JSON.stringify(key) + ':' + stableJson(value[key])).join(',') + '}';
}

function sameJson(left, right) {
  return stableJson(left) === stableJson(right);
}

function verifyGateOneReceipt(receipt, binding) {
  const rootValue = process.env.GATEONE_REPO_ROOT;
  const python = process.env.GATEONE_PYTHON || process.env.SOVEREIGN_PYTHON_EXECUTABLE || '/usr/bin/python3';
  const scriptValue = process.env.GATEONE_RECEIPT_VERIFIER_PATH;
  const timeoutMs = Math.min(Math.max(Number(process.env.GATEONE_VERIFY_TIMEOUT_MS) || 5000, 1000), 30000);
  if (!rootValue) return Promise.reject(new Error('GATEONE_VERIFIER_NOT_CONFIGURED'));
  for (const key of ['GATEONE_MLDSA87_PUBLIC_KEY_B64', 'GATEONE_TRUST_DB_PATH', 'OQS_INSTALL_PATH']) {
    if (!process.env[key]) return Promise.reject(new Error('GATEONE_VERIFIER_NOT_CONFIGURED'));
  }

  let root;
  let script;
  try {
    root = fs.realpathSync(path.resolve(rootValue));
    const candidate = scriptValue
      ? (path.isAbsolute(scriptValue) ? scriptValue : path.resolve(root, scriptValue))
      : path.join(root, 'scripts', 'verify_authorization_receipt.py');
    const stat = fs.lstatSync(candidate);
    if (!stat.isFile() || stat.isSymbolicLink()) throw new Error('verifier is not a regular file');
    script = fs.realpathSync(candidate);
    const relative = path.relative(root, script);
    if (!relative || relative.startsWith('..') || path.isAbsolute(relative)) throw new Error('verifier path escaped GateOne root');
  } catch {
    return Promise.reject(new Error('GATEONE_VERIFIER_NOT_CONFIGURED'));
  }

  const inputObject = {
    receipt,
    task_envelope: binding.task_envelope,
    task_payload: binding.task_payload,
    expected_task_id: binding.expected_task_id,
    expected_task_digest: binding.expected_task_digest,
    expected_capability_id: binding.expected_capability_id,
    expected_audience: binding.expected_audience
  };
  let input;
  try { input = Buffer.from(JSON.stringify(inputObject), 'utf8'); }
  catch { return Promise.reject(new Error('GATEONE_INPUT_INVALID')); }
  if (input.length > 131072) return Promise.reject(new Error('GATEONE_INPUT_TOO_LARGE'));

  const env = { ...process.env };
  delete env.PYTHONPATH;
  env.PYTHONPATH = [path.join(root, 'src'), root].join(path.delimiter);
  return new Promise((resolve, reject) => {
    let settled = false;
    let stdout = Buffer.alloc(0);
    let stderrBytes = 0;
    const child = spawn(python, [script], {
      cwd: root, env, shell: false, windowsHide: true,
      stdio: ['pipe', 'pipe', 'pipe']
    });
    const finish = (error, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      if (error) reject(error);
      else resolve(value);
    };
    const timer = setTimeout(() => {
      child.kill('SIGKILL');
      finish(new Error('GATEONE_VERIFIER_TIMEOUT'));
    }, timeoutMs);
    if (typeof timer.unref === 'function') timer.unref();
    child.stdout.on('data', (chunk) => {
      stdout = Buffer.concat([stdout, chunk]);
      if (stdout.length > 16384) {
        child.kill('SIGKILL');
        finish(new Error('GATEONE_VERIFIER_OUTPUT_INVALID'));
      }
    });
    child.stderr.on('data', (chunk) => {
      stderrBytes += chunk.length;
      if (stderrBytes > 16384) {
        child.kill('SIGKILL');
        finish(new Error('GATEONE_VERIFIER_OUTPUT_INVALID'));
      }
    });
    child.on('error', () => finish(new Error('GATEONE_VERIFIER_UNAVAILABLE')));
    child.on('close', (code) => {
      if (settled) return;
      let result;
      try { result = JSON.parse(stdout.toString('utf8')); }
      catch { finish(new Error('GATEONE_VERIFIER_OUTPUT_INVALID')); return; }
      if (code !== 0 || result?.ok !== true || !result.claims || typeof result.claims !== 'object') {
        finish(new Error(typeof result?.reason_code === 'string' ? result.reason_code : 'GATEONE_RECEIPT_INVALID'));
        return;
      }
      finish(null, result.claims);
    });
    child.stdin.on('error', () => {});
    child.stdin.end(input);
  });
}

async function verifyGateOneTask(body, session, expected, verifier = verifyGateOneReceipt) {
  const taskId = body && body.task_id;
  const taskDigest = body && body.task_digest;
  const envelope = body && body.task_envelope;
  const payload = body && body.task_payload;
  const receipt = body && body.gateone_receipt;
  if (!receipt || !envelope || !payload) throw new Error('GATEONE_AUTHORIZATION_REQUIRED');
  if (typeof taskId !== 'string' || !taskId ||
      typeof taskDigest !== 'string' || !/^[0-9a-f]{128}$/.test(taskDigest)) {
    throw new Error('GENESIS_TASK_DIGEST_INVALID');
  }
  if (envelope.schema_version !== 'sovereignty.genesis.task-envelope.v3' ||
      envelope.hash_algorithm !== 'BLAKE3-512' ||
      envelope.signature_algorithm !== 'ML-DSA-87' ||
      envelope.envelope_id !== taskId || envelope.digest !== taskDigest ||
      envelope.actor !== session.identity_id ||
      envelope.intent !== expected.operation || envelope.target !== expected.target ||
      !envelope.constraints || !Array.isArray(envelope.constraints.scope) ||
      envelope.constraints.scope.length !== 1 || envelope.constraints.scope[0] !== expected.scope) {
    throw new Error('GENESIS_TASK_ENVELOPE_BINDING_INVALID');
  }
  const payloadKeys = ['capability_id', 'input', 'operation', 'scope', 'target'];
  if (Object.keys(payload).sort().join('|') !== payloadKeys.join('|') ||
      payload.operation !== expected.operation || payload.target !== expected.target ||
      payload.capability_id !== expected.capabilityId || payload.scope !== expected.scope ||
      !sameJson(payload.input, expected.input)) {
    throw new Error('GENESIS_TASK_PAYLOAD_BINDING_INVALID');
  }
  const claims = await verifier(receipt, {
    task_envelope: envelope,
    task_payload: payload,
    expected_task_id: taskId,
    expected_task_digest: taskDigest,
    expected_capability_id: expected.capabilityId,
    expected_audience: 'devassist420'
  });
  const expiry = claims && typeof claims.expires_at_utc === 'string'
    ? Date.parse(claims.expires_at_utc) : NaN;
  const expectedScopes = [expected.scope];
  if (!claims || claims.signature_verified !== true ||
      claims.hash_algorithm !== 'BLAKE3-512' ||
      claims.signature_algorithm !== 'ML-DSA-87' ||
      claims.issuer !== 'gateone' || claims.decision !== 'ALLOW' ||
      claims.task_id !== taskId || claims.task_digest !== taskDigest ||
      claims.capability !== expected.capabilityId ||
      claims.identity_id !== session.identity_id ||
      !Array.isArray(claims.scopes) ||
      !sameJson(claims.scopes, expectedScopes) ||
      typeof claims.authorization_id !== 'string' || !claims.authorization_id ||
      !Number.isFinite(expiry) || expiry <= Date.now()) {
    throw new Error('GATEONE_RECEIPT_BINDING_INVALID');
  }
  return Object.freeze({
    authorization_id: claims.authorization_id,
    task_id: taskId,
    task_digest: taskDigest,
    capability_id: expected.capabilityId,
    identity_id: session.identity_id,
    scopes: Object.freeze(expectedScopes),
    expires_at_ms: expiry,
    hash_algorithm: claims.hash_algorithm,
    signature_algorithm: claims.signature_algorithm,
    audience: 'devassist420'
  });
}

function normalize(body, ownerId, sessionId) {
  if (!body || typeof body !== 'object' || Array.isArray(body)) throw new Error('REQUEST_OBJECT_REQUIRED');
  const text = typeof body.text === 'string' ? body.text.trim() : '';
  if (!text) throw new Error('TEXT_REQUIRED');
  if (text.length > MAX_TEXT) throw new Error('TEXT_TOO_LONG');
  const provider = typeof body.provider === 'string' ? body.provider.trim().toLowerCase() : 'local';
  return {
    requester_id: ownerId,
    action: typeof body.action === 'string' && body.action.trim() ? body.action.trim() : 'chat',
    prefer: body.prefer === 'external' ? 'external' : 'local',
    provider,
    required_permission: typeof body.required_permission === 'string' ? body.required_permission.trim() || undefined : 'ai.inference',
    text,
    request_id: typeof body.request_id === 'string' && body.request_id ? body.request_id : crypto.randomUUID(),
    session_id: sessionId
  };
}

function pipeline(ownerId) {
  return createSovereigntyPipeline({
    statePath: STATE_PATH, scarPath: SCAR_PATH,
    ownerId, orchestratorId: 'DevAssist420', participants: []
  });
}

function authenticate(proof, canonical, capability = 'ai.inference') {
  if (!canonical.allowed || !canonical.state) throw new Error(canonical.reason || 'CANONICAL_STATE_BLOCKED');
  return verifyOwnerSession(proof, canonical.state.owner_id, capability);
}

function verifiedPipeline(ownerId) {
  const p = pipeline(ownerId);
  const chain = p.scar.verifyChain();
  if (!chain.ok) throw new Error('SCAR_CHAIN_INVALID');
  return p;
}

function recordVerified(p, event) {
  const chain = p.scar.verifyChain();
  if (!chain.ok) throw new Error('SCAR_CHAIN_INVALID');
  const recorded = p.record(event);
  // Pipeline.record returns { evidence, ulpa }; callers at this boundary
  // consume the SCAR receipt, whose contract is { ok, reason, hash }.
  // Return the receipt rather than the wrapper so successful appends are
  // not misclassified as persistence failures.
  if (recorded && recorded.evidence) return recorded.evidence;
  return recorded;
}

function probePythonWebSocket(timeoutMs = 2000) {
  return new Promise((resolve) => {
    let settled = false;
    const ws = new WebSocket(PYTHON_WS_URL);
    const finish = (online, detail, inference = null) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      try { ws.close(); } catch {}
      resolve({ online, detail, inference });
    };
    const timer = setTimeout(() => finish(false, 'PYTHON_WS_TIMEOUT'), timeoutMs);
    ws.once('open', () => ws.send(JSON.stringify({ type: 'status' })));
    ws.on('message', raw => {
      if (settled) return;
      try {
        const message = JSON.parse(String(raw));
        // Ignore the bridge's initial handshake_ack and wait for the requested status_response.
        if (message.type !== 'status_response') return;
        finish(true, 'status_received', message.inference || {
          configured: false, loaded: false, ready: false, providers: {}
        });
      } catch {
        finish(false, 'PYTHON_STATUS_RESPONSE_INVALID');
      }
    });
    ws.once('error', error => finish(false, error && error.message ? error.message : 'PYTHON_WS_ERROR'));
    ws.once('close', () => {
      if (!settled) finish(false, 'PYTHON_WS_CLOSED_BEFORE_STATUS');
    });
  });
}

async function authorize(body, proof, verifier = verifyGateOneReceipt) {
  const canonical = loadCanonicalState(STATE_PATH);
  const session = authenticate(proof, canonical, 'ai.inference');
  const request = normalize(body, session.identity_id, session.session_id);
  if (request.required_permission !== 'ai.inference') {
    return { state: 'DENY', reason: 'INFERENCE_CAPABILITY_MISMATCH', request, agreement: AGREEMENT };
  }
  const providerDecision = decideProvider(request.provider);
  if (providerDecision.decision !== 'ALLOW') {
    const p = verifiedPipeline(session.identity_id);
    const evidence = recordVerified(p, {
      participant: session.identity_id, action: request.action, result: 'DENY',
      details: { reason: providerDecision.reason, provider: request.provider, policy_version: providerDecision.policy_version || null }
    });
    return { state: 'DENY', reason: providerDecision.reason, request, evidence, agreement: AGREEMENT };
  }
  if (request.prefer === 'external' || request.provider !== 'local') {
    return { state: 'DENY', reason: 'PROVIDER_ADAPTER_NOT_CONNECTED_TO_CANONICAL_EXECUTION_PATH', request, provider_policy: providerDecision, agreement: AGREEMENT };
  }

  const gateone = await verifyGateOneTask(body, session, {
    operation: 'ai.inference',
    target: 'devassist420://inference',
    capabilityId: 'ai.inference',
    scope: 'ai.inference',
    input: {
      request_id: request.request_id,
      action: request.action,
      prefer: request.prefer,
      provider: request.provider,
      required_permission: request.required_permission,
      text: request.text
    }
  }, verifier);

  const p = verifiedPipeline(session.identity_id);
  const route = p.devassist420.route(canonical, request);
  const evidence = recordVerified(p, {
    participant: session.identity_id, action: request.action,
    result: route.route === 'deny' ? 'DENY' : 'ALLOW',
    details: {
      route: route.route, reason: route.reason, policy_reason: route.policy_reason,
      session_id: session.session_id, gateone_authorization_id: gateone.authorization_id,
      gateone_task_id: gateone.task_id, gateone_task_digest: gateone.task_digest,
      gateone_hash_algorithm: gateone.hash_algorithm,
      gateone_signature_algorithm: gateone.signature_algorithm,
      gateone_audience: gateone.audience
    }
  });
  if (!evidence || evidence.ok !== true) return { state: 'DENY', reason: 'SCAR_PERSISTENCE_FAILED', request, agreement: AGREEMENT };
  if (route.route !== 'local') return { state: route.route === 'resource_wait' ? 'REQUIRE_APPROVAL' : 'DENY', reason: route.reason, request, evidence, agreement: AGREEMENT };

  const authorization = {
    state: 'AUTHORIZED',
    capability_id: crypto.randomUUID(),
    epoch: Date.now(),
    session_id: session.session_id,
    identity_id: session.identity_id,
    request_id: request.request_id,
    expires_at: Math.min(Date.now() + AUTH_TTL_MS, session.expires_at * 1000, gateone.expires_at_ms),
    gateone_authorization_id: gateone.authorization_id,
    gateone_task_id: gateone.task_id,
    gateone_task_digest: gateone.task_digest,
    gateone_capability_id: gateone.capability_id,
    gateone_expires_at: gateone.expires_at_ms,
    route: 'local',
    request,
    provider_policy: providerDecision,
    evidence,
    agreement: AGREEMENT
  };
  authorizations.set(authorization.capability_id, authorization);
  return authorization;
}

async function executeLocalTool(body, proof, verifier = verifyGateOneReceipt) {
  const canonical = loadCanonicalState(STATE_PATH);
  let session;
  try {
    session = authenticate(proof, canonical, 'local.tool.execute');
  } catch (error) {
    const auditIdentity = canonical.allowed && canonical.state && canonical.state.owner_id
      ? canonical.state.owner_id : 'system';
    try {
      const p = verifiedPipeline(auditIdentity);
      const evidence = recordVerified(p, {
        participant: 'unauthenticated-request',
        action: 'local_tool_execute',
        result: 'DENY',
        details: {
          reason: error.message, capability: 'local.tool.execute', authorization: 'DENY',
          canonical_state_valid: canonical.allowed === true, memory_loaded: false,
          network_accessed: false, files_changed: [], dispatcher_started: false
        }
      });
      return { state: 'DENY', reason: error.message, evidence, execution_performed: false };
    } catch (auditError) {
      return { state: 'DENY', reason: 'SCAR_DENIAL_RECORD_FAILED', detail: auditError.message, execution_performed: false };
    }
  }

  const tool = typeof body.tool === 'string' ? body.tool.trim() : '';
  if (!/^[a-zA-Z0-9_.-]{1,80}$/.test(tool)) {
    return { state: 'DENY', reason: 'TOOL_ID_INVALID', execution_performed: false };
  }
  const args = body.args && typeof body.args === 'object' && !Array.isArray(body.args) ? body.args : {};
  const requestId = typeof body.request_id === 'string' && body.request_id.length <= 128
    ? body.request_id : '';
  if (!requestId) return { state: 'DENY', reason: 'REQUEST_ID_REQUIRED', execution_performed: false };

  let gateone;
  try {
    gateone = await verifyGateOneTask(body, session, {
      operation: 'local.tool.execute',
      target: 'devassist420://local-tool/' + tool,
      capabilityId: 'local.tool.execute',
      scope: 'local.tool.execute',
      input: { tool, args, request_id: requestId }
    }, verifier);
  } catch (error) {
    try {
      const p = verifiedPipeline(session.identity_id);
      const evidence = recordVerified(p, {
        participant: session.identity_id,
        action: 'local_tool_execute',
        result: 'DENY',
        details: {
          reason: error.message, capability: 'local.tool.execute',
          request_id: requestId, tool, dispatcher_started: false,
          execution_performed: false, gateone_verification: 'DENY',
          memory_loaded: false, network_accessed: false, files_changed: []
        }
      });
      return { state: 'DENY', reason: error.message, evidence, execution_performed: false };
    } catch (auditError) {
      return { state: 'DENY', reason: 'SCAR_PERSISTENCE_FAILED', detail: auditError.message, execution_performed: false };
    }
  }

  // The checked-in dispatcher is a test-only /bin/echo fixture, not a
  // production tool adapter. Do not execute it or report it as real work.
  try {
    const p = verifiedPipeline(session.identity_id);
    const evidence = recordVerified(p, {
      participant: session.identity_id,
      action: 'local_tool_execute',
      result: 'DENY',
      details: {
        request_id: requestId, tool,
        gateone_authorization_id: gateone.authorization_id,
        gateone_task_id: gateone.task_id,
        gateone_task_digest: gateone.task_digest,
        gateone_hash_algorithm: gateone.hash_algorithm,
        gateone_signature_algorithm: gateone.signature_algorithm,
        reason: 'PRODUCTION_TOOL_ADAPTER_NOT_BOUND',
        dispatcher_started: false, execution_performed: false,
        memory_loaded: false, network_accessed: false, files_changed: []
      }
    });
    if (!evidence || evidence.ok !== true) return { state: 'DENY', reason: 'SCAR_PERSISTENCE_FAILED', execution_performed: false };
    return {
      state: 'BLOCKED',
      reason: 'PRODUCTION_TOOL_ADAPTER_NOT_BOUND',
      execution_performed: false,
      gateone_authorization_id: gateone.authorization_id,
      evidence,
      agreement: AGREEMENT
    };
  } catch (error) {
    return { state: 'DENY', reason: error.message, execution_performed: false };
  }
}

async function execute(body, proof) {
  const canonical = loadCanonicalState(STATE_PATH);
  const session = authenticate(proof, canonical, 'ai.inference');
  const request = normalize(body.request || body, session.identity_id, session.session_id);
  const auth = authorizations.get(body.capability_id);
  if (!auth || auth.expires_at <= Date.now() || auth.gateone_expires_at <= Date.now()) return { state: 'DENY', reason: 'AUTHORIZATION_EXPIRED_OR_UNKNOWN', agreement: AGREEMENT };
  if (auth.session_id !== session.session_id || auth.identity_id !== session.identity_id ||
      auth.session_id !== body.session_id || auth.epoch !== body.epoch ||
      auth.request_id !== request.request_id || !sameJson(auth.request, request) ||
      auth.gateone_authorization_id !== body.gateone_authorization_id ||
      auth.gateone_task_id !== body.task_id || auth.gateone_task_digest !== body.task_digest) {
    return { state: 'DENY', reason: 'AUTHORIZATION_BINDING_MISMATCH', agreement: AGREEMENT };
  }
  authorizations.delete(body.capability_id);
  const p = verifiedPipeline(session.identity_id);
  // A local model response is only a candidate. This device route has no
  // connected three-lane Council, Heavy Judge, or release verifier, so it
  // must not return candidate text or record an authorized ALLOW.
  const evidence = recordVerified(p, {
    participant: session.identity_id,
    action: request.action,
    result: 'YANK',
    details: {
      route: 'local-candidate-withheld',
      reason: 'GOVERNED_CHAIN_NOT_CONNECTED',
      request_id: request.request_id,
      session_id: session.session_id,
      gateone_authorization_id: auth.gateone_authorization_id,
      gateone_task_id: auth.gateone_task_id,
      gateone_task_digest: auth.gateone_task_digest,
      gateone_hash_algorithm: 'BLAKE3-512',
      gateone_signature_algorithm: 'ML-DSA-87',
      council_state: 'NOT_CONNECTED',
      heavy_judge_state: 'NOT_CONNECTED',
      release_verifier_state: 'NOT_CONNECTED',
      output_authorized: false
    }
  });
  if (!evidence || evidence.ok !== true) {
    return { state: 'DENY', reason: 'SCAR_PERSISTENCE_FAILED', output_authorized: false, agreement: AGREEMENT };
  }
  return {
    state: 'YANK',
    status: 'ESCROW_PENDING_REVIEW',
    action: 'YANK',
    reason: 'GOVERNED_CHAIN_NOT_CONNECTED',
    response: null,
    output_authorized: false,
    escrow_required: true,
    request_id: request.request_id,
    evidence,
    agreement: AGREEMENT
  };
}

async function handle(body, proof) {
  const authorization = await authorize(body, proof);
  if (authorization.state !== 'AUTHORIZED') return authorization;
  return execute({
    request: authorization.request,
    capability_id: authorization.capability_id,
    session_id: authorization.session_id,
    epoch: authorization.epoch,
    gateone_authorization_id: authorization.gateone_authorization_id,
    task_id: authorization.gateone_task_id,
    task_digest: authorization.gateone_task_digest
  }, proof);
}

async function updateProviderPolicy(body, proof, verifier = verifyGateOneReceipt) {
  const canonical = loadCanonicalState(STATE_PATH);
  const session = authenticate(proof, canonical, 'provider.policy.write');
  const gateone = await verifyGateOneTask(body, session, {
    operation: 'provider.policy.write',
    target: 'devassist420://provider-policy',
    capabilityId: 'provider.policy.write',
    scope: 'provider.policy.write',
    input: { policy: body.policy }
  }, verifier);
  const p = verifiedPipeline(session.identity_id);
  const policy = writePolicy(body.policy);
  const evidence = recordVerified(p, {
    participant: session.identity_id,
    action: 'provider_policy_update',
    result: 'ALLOW',
    details: {
      policy_version: policy.policy_version,
      storage: 'server-authoritative',
      gateone_authorization_id: gateone.authorization_id,
      gateone_task_id: gateone.task_id,
      gateone_task_digest: gateone.task_digest,
      gateone_hash_algorithm: gateone.hash_algorithm,
      gateone_signature_algorithm: gateone.signature_algorithm
    }
  });
  if (!evidence || evidence.ok !== true) throw new Error('SCAR_PERSISTENCE_FAILED');
  return { state: 'UPDATED', policy, gateone_authorization_id: gateone.authorization_id, evidence };
}

function gateOneVerifierStatus() {
  const required = [
    "GATEONE_REPO_ROOT",
    "GATEONE_MLDSA87_PUBLIC_KEY_B64",
    "GATEONE_TRUST_DB_PATH",
    "OQS_INSTALL_PATH"
  ];
  const missing = required.filter(name => !process.env[name]);
  if (missing.length) return { state: "NOT_CONFIGURED", missing };
  try {
    const root = fs.realpathSync(path.resolve(process.env.GATEONE_REPO_ROOT));
    const candidate = process.env.GATEONE_RECEIPT_VERIFIER_PATH
      ? (path.isAbsolute(process.env.GATEONE_RECEIPT_VERIFIER_PATH)
          ? process.env.GATEONE_RECEIPT_VERIFIER_PATH
          : path.resolve(root, process.env.GATEONE_RECEIPT_VERIFIER_PATH))
      : path.join(root, "scripts", "verify_authorization_receipt.py");
    const stat = fs.lstatSync(candidate);
    if (!stat.isFile() || stat.isSymbolicLink()) {
      return { state: "NOT_CONFIGURED", reason: "VERIFIER_FILE_INVALID" };
    }
    const script = fs.realpathSync(candidate);
    const relative = path.relative(root, script);
    if (!relative || relative.startsWith("..") || path.isAbsolute(relative)) {
      return { state: "NOT_CONFIGURED", reason: "VERIFIER_PATH_OUTSIDE_GATEONE_ROOT" };
    }
  } catch {
    return { state: "NOT_CONFIGURED", reason: "VERIFIER_PATH_INVALID" };
  }
  return { state: "CONFIGURED_NOT_VERIFIED" };
}

async function status() {
  const python = await probePythonWebSocket();
  const canonical = loadCanonicalState(STATE_PATH);
  let scar;
  let policy;
  try { scar = pipeline(canonical.state && canonical.state.owner_id || 'system').scar.verifyChain(); } catch { scar = { ok: false, reason: 'SCAR_UNAVAILABLE' }; }
  try { policy = loadPolicy(); } catch (error) { policy = null; }
  const inference = python.inference || { configured: false, loaded: false, ready: false, providers: {} };
  const gateOneVerifier = gateOneVerifierStatus();
  const governedPipeline = { state: 'UNWIRED', ready: false, output_authorized: false };
  const scarDetails = scar && scar.ok ? {
    state: 'VALID', reason: scar.reason,
    write_hash_algorithm: scar.write_hash_algorithm || 'BLAKE3-512',
    legacy_entries_count: scar.legacy_entries_count || 0,
    blake3_entries_count: scar.blake3_entries_count || 0
  } : { state: 'BROKEN', reason: scar && scar.reason };
  const ready = python.online && canonical.allowed && !!scar && scar.ok && !!policy && inference.ready === true && gateOneVerifier.state === 'CONFIGURED_NOT_VERIFIED' && governedPipeline.ready === true;
  return {
    status: ready ? 'ready' : 'degraded',
    service: 'DevAssist420',
    state_path: STATE_PATH,
    canonical_state: { state: canonical.allowed ? 'VALID' : 'BLOCKED', allowed: canonical.allowed === true, reason: canonical.reason, threat: canonical.threat === true },
    python: { state: python.online ? 'ONLINE' : 'OFFLINE', transport: 'websocket', detail: python.detail },
    inference: {
      state: inference.ready ? 'READY' : inference.configured ? 'MODEL_CONFIGURED_NOT_LOADED' : 'UNAVAILABLE',
      configured: inference.configured === true,
      loaded: inference.loaded === true,
      providers: inference.providers || {}
    },
    governed_pipeline: governedPipeline,
    gateone_verifier: gateOneVerifier,
    provider_policy: { state: policy ? 'VALID' : 'BLOCKED', version: policy && policy.policy_version || null, authority: 'server' },
    scar: scarDetails,
    readiness: { ready, blockers: [
      ...(!canonical.allowed ? [canonical.reason || 'CANONICAL_STATE_BLOCKED'] : []),
      ...(!python.online ? [python.detail || 'PYTHON_WEBSOCKET_OFFLINE'] : []),
      ...(python.online && !inference.ready ? [inference.configured ? 'LOCAL_MODEL_NOT_LOADED' : 'LOCAL_MODEL_UNAVAILABLE'] : []),
      ...(gateOneVerifier.state !== 'CONFIGURED_NOT_VERIFIED' ? ['SIGNATURE_VERIFIER_NOT_CONFIGURED'] : []),
      ...(!governedPipeline.ready ? ['GOVERNED_CHAIN_NOT_CONNECTED'] : []),
      ...(!scar || !scar.ok ? ['SCAR_CHAIN_INVALID'] : []),
      ...(!policy ? ['PROVIDER_POLICY_INVALID'] : [])
    ] },
    agreement: AGREEMENT
  };
}

function route(req, res) {
  const url = new URL(req.url, 'http://127.0.0.1');
  if (req.method === 'GET' && url.pathname === '/api/devassist420/status') {
    status().then(value => json(res, 200, value)).catch(error => json(res, 503, { status: 'error', service: 'DevAssist420', reason: error.message, agreement: AGREEMENT }));
    return true;
  }
  if (req.method === 'GET' && url.pathname === '/api/devassist420/provider-policy') {
    try { return json(res, 200, { state: 'READ_ONLY_POLICY', policy: loadPolicy() }); }
    catch (error) { return json(res, 503, { state: 'DENY', reason: error.message }); }
  }
  if (req.method === 'GET' && url.pathname === '/api/devassist420/agreement') return json(res, 200, AGREEMENT);
  const allowedPaths = [
    '/api/devassist420/authorize',
    '/api/devassist420/execute',
    '/api/devassist420/tools/execute',
    '/api/devassist420/message','/api/devassist420/provider-policy'
  ];
  if (req.method !== 'POST' || !allowedPaths.includes(url.pathname)) return false;
  let raw = '';
  req.setEncoding('utf8');
  req.on('data', chunk => { raw += chunk; if (raw.length > 65536) req.destroy(); });
  req.on('end', async () => {
    try {
      const body = JSON.parse(raw || '{}');
      const proof = req.headers['x-sovereignty-owner-session'];
      let result;
      if (url.pathname === '/api/devassist420/provider-policy') result = await updateProviderPolicy(body, proof);
      else if (url.pathname.endsWith('/authorize')) result = await authorize(body, proof);
      else if (url.pathname === '/api/devassist420/tools/execute') result = await executeLocalTool(body, proof);
      else if (url.pathname.endsWith('/execute')) result = await execute(body, proof);
      else result = await handle(body, proof);
      const statusCode = result.state === 'DENY' || result.state === 'BLOCKED' ? 403 : 200;
      json(res, statusCode, result);
    } catch (error) {
      const unavailable = /GATEONE_VERIFIER_(NOT_CONFIGURED|UNAVAILABLE|TIMEOUT)/.test(error.message);
      json(res, unavailable ? 503 : 403, { state: 'DENY', reason: error.message, agreement: AGREEMENT });
    }
  });
  return true;
}

module.exports = { route, authorize, execute, executeLocalTool, handle, status, verifyGateOneReceipt, verifyGateOneTask, AGREEMENT };
