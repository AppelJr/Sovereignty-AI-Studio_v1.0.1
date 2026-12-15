'use strict';

const { randomUUID } = require('node:crypto');

const PROVIDER_REASON = Object.freeze({
  NOT_CONFIGURED: 'PROVIDER_NOT_CONFIGURED',
  INVALID_INPUT: 'INVALID_INPUT',
  NETWORK_DISABLED: 'NETWORK_DISABLED',
  ULPA_RECORDER_REQUIRED: 'ULPA_RECORDER_REQUIRED',
  ULPA_RECORD_FAILED: 'ULPA_RECORD_FAILED',
  AUTH_FAILED: 'PROVIDER_AUTH_FAILED',
  RATE_LIMITED: 'PROVIDER_RATE_LIMITED',
  TIMEOUT: 'PROVIDER_TIMEOUT',
  UNAVAILABLE: 'PROVIDER_UNAVAILABLE',
  RESPONSE_INVALID: 'PROVIDER_RESPONSE_INVALID'
});

function createXaiAdapter(config) {
  const cfg = config || {};
  const enabled = cfg.enabled === true;
  const apiKey = typeof cfg.api_key === 'string' ? cfg.api_key.trim() : '';
  const model = typeof cfg.model === 'string' ? cfg.model.trim() : '';
  const baseUrl = typeof cfg.base_url === 'string' ? cfg.base_url : '';
  const timeoutMs = Number.isSafeInteger(cfg.timeout_ms) && cfg.timeout_ms >= 1000 && cfg.timeout_ms <= 120000
    ? cfg.timeout_ms : 30000;
  const maxTokens = Number.isSafeInteger(cfg.max_tokens) && cfg.max_tokens >= 1 && cfg.max_tokens <= 8192
    ? cfg.max_tokens : 1024;
  const temperature = typeof cfg.temperature === 'number' && Number.isFinite(cfg.temperature) &&
    cfg.temperature >= 0 && cfg.temperature <= 2 ? cfg.temperature : 0;
  const usageRecorder = typeof cfg.usage_recorder === 'function' ? cfg.usage_recorder : null;
  const fetchImpl = typeof cfg.fetch_impl === 'function' ? cfg.fetch_impl :
    (typeof globalThis.fetch === 'function' ? globalThis.fetch.bind(globalThis) : null);

  let endpoint = null;
  let endpointHost = null;
  try {
    const parsed = new URL(baseUrl);
    if (parsed.protocol === 'https:' && !parsed.username && !parsed.password && !parsed.search && !parsed.hash) {
      endpoint = new URL('/v1/chat/completions', parsed);
      endpointHost = parsed.hostname.toLowerCase();
    }
  } catch {
    endpoint = null;
  }

  const policy = cfg.network_policy && typeof cfg.network_policy === 'object'
    ? cfg.network_policy : {};
  const allowedHosts = new Set(Array.isArray(policy.allowed_hosts)
    ? policy.allowed_hosts.filter(x => typeof x === 'string').map(x => x.toLowerCase()) : []);
  const networkAllowed = Boolean(
    policy.mode === 'ONLINE' &&
    policy.allow_external === true &&
    endpointHost &&
    allowedHosts.has(endpointHost)
  );

  function isConfigured() {
    return enabled && apiKey.length > 0 && model.length > 0 &&
      Boolean(endpoint) && networkAllowed && Boolean(usageRecorder) && Boolean(fetchImpl);
  }

  function failure(reason, extra = {}) {
    const attempted = extra.invocation_attempted === true;
    return {
      ok: false,
      reason,
      threat: false,
      output: null,
      path: 'external',
      provider_id: 'xai',
      model_id: attempted ? model : null,
      model_version: null,
      invocation_attempted: attempted,
      invocation_status: attempted ? 'INVOKED' : 'NOT_INVOKED',
      ...extra
    };
  }

  async function call(job) {
    if (!job || typeof job.action !== 'string' || job.authorized !== true ||
        typeof job.prompt !== 'string' || job.prompt.trim().length === 0 ||
        job.prompt.length > 100000) {
      return failure(PROVIDER_REASON.INVALID_INPUT, { threat: true });
    }
    if (!enabled || !apiKey || !model || !endpoint) {
      return failure(PROVIDER_REASON.NOT_CONFIGURED);
    }
    if (!networkAllowed) {
      return failure(PROVIDER_REASON.NETWORK_DISABLED);
    }
    if (!usageRecorder) {
      return failure(PROVIDER_REASON.ULPA_RECORDER_REQUIRED);
    }
    if (!fetchImpl) {
      return failure(PROVIDER_REASON.UNAVAILABLE);
    }

    // Always generate the opaque reference locally; never trust caller-supplied text as a reference.
    const questionRef = randomUUID();
    const actorId = typeof job.actor === 'string' && job.actor ? job.actor : 'provider-router';
    const taskId = typeof job.task_id === 'string' && job.task_id ? job.task_id : null;
    let result = failure(PROVIDER_REASON.UNAVAILABLE);
    let attempted = false;
    let inputTokens = null;
    let outputTokens = null;
    let usageStatus = 'UNVERIFIABLE';
    let outcome = 'FAILED';

    try {
      attempted = true;
      const response = await fetchImpl(endpoint.toString(), {
        method: 'POST',
        headers: {
          Accept: 'application/json',
          'Content-Type': 'application/json',
          Authorization: `Bearer ${apiKey}`
        },
        body: JSON.stringify({
          model,
          messages: [{ role: 'user', content: job.prompt }],
          max_tokens: maxTokens,
          temperature
        }),
        signal: AbortSignal.timeout(timeoutMs)
      });

      if (!response || typeof response.ok !== 'boolean') {
        result = failure(PROVIDER_REASON.RESPONSE_INVALID, { question_ref: questionRef, invocation_attempted: true });
      } else if (response.status === 401 || response.status === 403) {
        result = failure(PROVIDER_REASON.AUTH_FAILED, { question_ref: questionRef, invocation_attempted: true });
      } else if (response.status === 429) {
        result = failure(PROVIDER_REASON.RATE_LIMITED, { question_ref: questionRef, invocation_attempted: true });
      } else if (!response.ok) {
        result = failure(PROVIDER_REASON.UNAVAILABLE, {
          question_ref: questionRef,
          http_status: Number.isInteger(response.status) ? response.status : null,
          invocation_attempted: true
        });
      } else {
        let data;
        try {
          data = await response.json();
        } catch {
          data = null;
        }
        const text = data && data.choices && data.choices[0] &&
          data.choices[0].message && data.choices[0].message.content;
        if (typeof text !== 'string') {
          result = failure(PROVIDER_REASON.RESPONSE_INVALID, { question_ref: questionRef, invocation_attempted: true });
        } else {
          const usage = data.usage && typeof data.usage === 'object' ? data.usage : {};
          const inValue = Number.isSafeInteger(usage.prompt_tokens) ? usage.prompt_tokens :
            (Number.isSafeInteger(usage.input_tokens) ? usage.input_tokens : null);
          const outValue = Number.isSafeInteger(usage.completion_tokens) ? usage.completion_tokens :
            (Number.isSafeInteger(usage.output_tokens) ? usage.output_tokens : null);
          inputTokens = inValue;
          outputTokens = outValue;
          if (inputTokens !== null && outputTokens !== null && inputTokens >= 0 && outputTokens >= 0) {
            usageStatus = 'VERIFIED';
          }
          outcome = 'SUCCEEDED';
          result = {
            ok: true,
            reason: 'PROVIDER_RESPONSE_RECEIVED',
            threat: false,
            path: 'external',
            provider: 'xAI',
            model,
            question_ref: questionRef,
            provider_id: 'xai',
            model_id: model,
            model_version: null,
            invocation_attempted: true,
            invocation_status: 'INVOKED',
            output: { text },
            usage: { input_tokens: inputTokens, output_tokens: outputTokens },
            usage_status: usageStatus
          };
        }
      }
    } catch (error) {
      const timedOut = error && (error.name === 'TimeoutError' || error.name === 'AbortError');
      result = failure(timedOut ? PROVIDER_REASON.TIMEOUT : PROVIDER_REASON.UNAVAILABLE, {
        question_ref: questionRef,
        invocation_attempted: true
      });
    } finally {
      if (attempted) {
        const receipt = Object.freeze({
          provider: 'xAI',
          model,
          actor_id: actorId,
          task_id: taskId,
          question_ref: questionRef,
          invocation_attempted: true,
          invocation_status: 'INVOKED',
          input_tokens: inputTokens,
          output_tokens: outputTokens,
          status: usageStatus,
          outcome
        });
        try {
          const recorded = await usageRecorder(receipt);
          const accepted = recorded === true || (recorded && recorded.ok === true);
          if (!accepted) {
            result = failure(PROVIDER_REASON.ULPA_RECORD_FAILED, {
              question_ref: questionRef,
              usage_status: 'UNVERIFIABLE',
              invocation_attempted: true
            });
          }
        } catch {
          result = failure(PROVIDER_REASON.ULPA_RECORD_FAILED, {
            question_ref: questionRef,
            usage_status: 'UNVERIFIABLE',
            invocation_attempted: true
          });
        }
      }
    }

    return result;
  }

  return Object.freeze({ call, isConfigured, PROVIDER_REASON });
}

module.exports = { PROVIDER_REASON, createXaiAdapter };
