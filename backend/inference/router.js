'use strict';

const { ROUTE } = require('../coordination/devassist_router');
const { executeLocal } = require('./local_runtime');
const { createXaiAdapter } = require('./xai_adapter');

const INFERENCE_REASON = Object.freeze({
  NO_ROUTE: 'NO_ROUTE',
  DENIED: 'DENIED',
  RESOURCE_WAIT: 'RESOURCE_WAIT',
  LOCAL_OK: 'LOCAL_OK',
  LOCAL_FAIL: 'LOCAL_FAIL',
  EXTERNAL_FAIL: 'EXTERNAL_FAIL',
  EXTERNAL_OK: 'EXTERNAL_OK',
  INVALID: 'INVALID'
});

function createInferenceRouter(deps) {
  const options = deps || {};
  const xai = options.xai || createXaiAdapter({ enabled: false });
  const localRuntime = typeof options.local_runtime === 'function' ? options.local_runtime : null;

  async function execute(routeResult, payload) {
    if (!routeResult || typeof routeResult.route !== 'string') {
      return { ok: false, reason: INFERENCE_REASON.NO_ROUTE, threat: true, result: null };
    }
    if (routeResult.route === ROUTE.DENY || routeResult.allowed !== true) {
      return {
        ok: false,
        reason: INFERENCE_REASON.DENIED,
        threat: routeResult.threat === true,
        result: null,
        route: ROUTE.DENY
      };
    }
    if (routeResult.route === ROUTE.RESOURCE_WAIT) {
      return {
        ok: false,
        reason: INFERENCE_REASON.RESOURCE_WAIT,
        threat: false,
        result: null,
        route: ROUTE.RESOURCE_WAIT,
        authorized: true
      };
    }

    const job = {
      action: routeResult.action || 'infer',
      actor: routeResult.actor || 'unknown',
      authorized: routeResult.allowed === true,
      prompt: payload && payload.prompt,
      question_ref: payload && payload.question_ref,
      task_id: payload && payload.task_id
    };

    if (routeResult.route === ROUTE.LOCAL) {
      const local = await executeLocal(job, localRuntime);
      return {
        ok: local.ok,
        reason: local.ok ? INFERENCE_REASON.LOCAL_OK : INFERENCE_REASON.LOCAL_FAIL,
        threat: local.threat === true,
        result: local,
        route: ROUTE.LOCAL,
        provider_involved: false,
        provider_invocation_attempted: false,
        inference_path_entered: true
      };
    }

    if (routeResult.route === ROUTE.EXTERNAL) {
      const ext = await xai.call(job);
      return {
        ok: ext.ok,
        reason: ext.ok ? INFERENCE_REASON.EXTERNAL_OK : INFERENCE_REASON.EXTERNAL_FAIL,
        threat: ext.threat === true,
        result: ext,
        route: ROUTE.EXTERNAL,
        provider_involved: ext.invocation_attempted === true,
        provider_invocation_attempted: ext.invocation_attempted === true,
        inference_path_entered: true,
        local_still_available: Boolean(localRuntime)
      };
    }

    return { ok: false, reason: INFERENCE_REASON.INVALID, threat: true, result: null };
  }

  return Object.freeze({ execute, INFERENCE_REASON });
}

module.exports = { INFERENCE_REASON, createInferenceRouter };
