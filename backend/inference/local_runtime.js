'use strict';

const LOCAL_REASON = Object.freeze({
  INVALID_INPUT: 'INVALID_INPUT',
  NOT_CONFIGURED: 'LOCAL_RUNTIME_NOT_CONFIGURED',
  EXECUTION_FAILED: 'LOCAL_RUNTIME_FAILED'
});

/**
 * Invoke an explicitly injected local inference runtime.
 * No echo/mock response is produced when a real runtime is absent.
 */
async function executeLocal(job, runtime) {
  if (!job || typeof job.action !== 'string' || typeof job.actor !== 'string') {
    return { ok: false, reason: LOCAL_REASON.INVALID_INPUT, threat: true, output: null, path: 'local' };
  }
  if (typeof runtime !== 'function') {
    return { ok: false, reason: LOCAL_REASON.NOT_CONFIGURED, threat: false, output: null, path: 'local' };
  }
  try {
    const result = await runtime(Object.freeze({
      action: job.action,
      actor: job.actor,
      prompt: job.prompt
    }));
    if (!result || result.ok !== true || !Object.prototype.hasOwnProperty.call(result, 'output')) {
      return { ok: false, reason: LOCAL_REASON.EXECUTION_FAILED, threat: false, output: null, path: 'local' };
    }
    return {
      ok: true,
      reason: 'LOCAL_RUNTIME_EXECUTED',
      threat: false,
      path: 'local',
      output: result.output
    };
  } catch {
    return { ok: false, reason: LOCAL_REASON.EXECUTION_FAILED, threat: false, output: null, path: 'local' };
  }
}

module.exports = { LOCAL_REASON, executeLocal };
