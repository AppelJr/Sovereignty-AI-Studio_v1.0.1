'use strict';

/**
 * Step 14 — Integration Wiring
 *
 * canonical state -> identity -> authority/policy -> DevAssist420
 * -> inference router -> ULPA -> SCAR.
 *
 * ULPA records every terminal pipeline decision. SCAR is mandatory; an
 * evidence append failure stops the protected workflow. The orchestrator
 * remains distinct from root authority.
 */

const crypto = require('crypto');
const { loadCanonicalState } = require('../state/canonical_state');
const {
  createIdentityRegistry,
  createOwnerIdentity,
  createParticipantIdentity
} = require('../identity/identity_adapter');
const { createExecutionPolicy } = require('../policy/execution_policy');
const { createDevAssistRouter } = require('../coordination/devassist_router');
const { createInferenceRouter } = require('../inference/router');
const { createScarLogger } = require('../audit/scar_logger');
const { createUlpaRecord } = require('../audit/ulpa');

function modelAttribution(execution) {
  const result = execution && execution.result && typeof execution.result === 'object'
    ? execution.result : {};
  if (result.invocation_status === 'INVOKED' &&
      typeof result.provider_id === 'string' && typeof result.model_id === 'string') {
    return {
      provider_id: result.provider_id,
      model_id: result.model_id,
      version: typeof result.model_version === 'string' ? result.model_version : null,
      invocation_status: 'INVOKED'
    };
  }
  if (execution && (execution.route === 'external' || result.path === 'external')) {
    const invoked = result.invocation_attempted === true &&
      typeof result.model_id === 'string' && result.model_id.length > 0;
    return {
      provider_id: 'xai',
      model_id: invoked ? result.model_id : null,
      version: typeof result.model_version === 'string' ? result.model_version : null,
      invocation_status: invoked ? 'INVOKED' : 'NOT_INVOKED'
    };
  }
  return {
    provider_id: 'local',
    model_id: null,
    version: null,
    invocation_status: 'NOT_INVOKED'
  };
}

function createSovereigntyPipeline(options) {
  if (!options || typeof options.statePath !== 'string' || !options.statePath) {
    throw new Error('statePath required');
  }
  if (typeof options.scarPath !== 'string' || !options.scarPath) {
    throw new Error('scarPath required');
  }

  const scar = createScarLogger(options.scarPath);
  const registry = createIdentityRegistry();
  const policy = createExecutionPolicy(options.resources);

  if (options.ownerId) {
    registry.register(createOwnerIdentity(options.ownerId));
  }
  for (const participant of options.participants || []) {
    registry.register(createParticipantIdentity(participant));
  }

  const devassist = createDevAssistRouter({
    identityRegistry: registry,
    policy,
    orchestratorId: options.orchestratorId || 'DevAssist420'
  });
  const inference = createInferenceRouter(options.inference);

  function record(event) {
    const actor = event.participant || 'system';
    const action = event.action || 'integration_decision';
    const outcome = event.result || 'UNKNOWN';
    const details = event.details || {};
    const model = event.model || modelAttribution(details.execution);
    const ulpa = createUlpaRecord({
      audit_id: crypto.randomUUID(),
      occurred_at: new Date().toISOString(),
      stage: event.stage || 'pipeline',
      operation: action,
      outcome,
      actor_id: actor,
      task_id: event.task_id || null,
      model,
      enumerations: [{
        category: 'pipeline_stage',
        identifier: event.stage || 'pipeline',
        count: 1,
        unit: 'stage',
        model
      }, {
        category: 'pipeline_outcome',
        identifier: outcome,
        count: 1,
        unit: 'decision',
        model
      }],
      resources: details.resources || {},
      waste: details.waste || []
    });

    const evidence = scar.append({
      participant: actor,
      action,
      policy: event.policy || 'sovereignty-v1',
      result: outcome,
      details: { ...details, ulpa }
    });
    if (!evidence || evidence.ok !== true) {
      throw new Error('ULPA/SCAR evidence append failed; protected workflow stopped');
    }
    return { evidence, ulpa };
  }

  async function execute(request, payload, stateOptions) {
    const canonical = loadCanonicalState(options.statePath, stateOptions);
    if (!canonical.allowed) {
      const audit = record({
        participant: request && request.requester_id || 'unknown',
        action: request && request.action || 'unknown',
        stage: 'canonical_state',
        result: 'DENY',
        task_id: request && request.task_id,
        details: { reason: canonical.reason, threat: canonical.threat === true }
      });
      return {
        ok: false,
        stage: 'canonical_state',
        reason: canonical.reason,
        route: 'deny',
        threat: true,
        evidence: audit.evidence,
        ulpa: audit.ulpa
      };
    }

    const route = devassist.route(canonical, request);
    if (route.route === 'deny') {
      const audit = record({
        participant: request.requester_id,
        action: request.action,
        stage: 'routing',
        result: 'DENY',
        task_id: request.task_id,
        details: { reason: route.reason, policy_reason: route.policy_reason }
      });
      return {
        ok: false, stage: 'routing', route: route.route, reason: route.reason,
        threat: route.threat === true, evidence: audit.evidence, ulpa: audit.ulpa
      };
    }

    const execution = await inference.execute(route, payload);
    const outcome = execution.ok ? 'ALLOW' : 'FAIL';
    const audit = record({
      participant: request.requester_id,
      action: request.action,
      stage: 'inference',
      result: outcome,
      task_id: request.task_id,
      details: {
        route: route.route,
        inference_reason: execution.reason,
        provider_involved: execution.provider_involved === true,
        provider_invocation_attempted: execution.provider_invocation_attempted === true
      },
      model: modelAttribution(execution)
    });

    return {
      ok: execution.ok,
      stage: 'inference',
      route: route.route,
      execution,
      evidence: audit.evidence,
      ulpa: audit.ulpa
    };
  }

  return Object.freeze({ execute, record, scar, registry, policy, devassist, inference });
}

module.exports = { createSovereigntyPipeline, modelAttribution };
