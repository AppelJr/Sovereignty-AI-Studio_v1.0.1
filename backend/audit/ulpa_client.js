'use strict';

const http = require('node:http');

const ALLOWED = new Set([
  'schema_version', 'event_id', 'observed_at', 'invocation_ref', 'question_ref',
  'provider', 'model', 'event_type', 'invocation_status', 'evidence_status',
  'input_tokens', 'output_tokens', 'cached_input_tokens', 'discarded_tokens',
  'correction_tokens', 'reply_count', 'retry_count', 'cost_microunits', 'currency',
  'measurement_source', 'evidence_ref', 'evidence_granularity',
  'billing_evidence_kind', 'billing_evidence_ref'
]);
const STATUSES = new Set(['PASS', 'FAIL', 'QUARANTINE', 'UNVERIFIABLE', 'PENDING', 'NOT_RUN']);
const EVIDENCE = new Set(['PENDING', 'UNVERIFIABLE', 'NOT_APPLICABLE']);

function createUlpaClient(config = {}) {
  const host = config.host || process.env.ULPA_API_HOST || '127.0.0.1';
  const port = Number(config.port || process.env.ULPA_API_PORT || 9896);
  const token = config.token || process.env.ULPA_API_TOKEN || '';
  if (!['127.0.0.1', '::1', 'localhost'].includes(host)) throw new Error('ULPA_API_LOOPBACK_ONLY');
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('ULPA_API_PORT_INVALID');
  if (Buffer.byteLength(token) < 32) throw new Error('ULPA_API_TOKEN_REQUIRED');

  function validate(event) {
    if (!event || typeof event !== 'object' || Array.isArray(event)) throw new TypeError('ULPA_EVENT_OBJECT_REQUIRED');
    const unknown = Object.keys(event).filter(key => !ALLOWED.has(key));
    if (unknown.length) throw new TypeError('ULPA_EVENT_UNKNOWN_FIELDS: ' + unknown.sort().join(','));
    for (const key of ['event_id','observed_at','invocation_ref','question_ref','provider','model','event_type','invocation_status','evidence_status']) {
      if (typeof event[key] !== 'string' || !event[key].trim()) throw new TypeError('ULPA_EVENT_REQUIRED_FIELD: ' + key);
    }
    if (!STATUSES.has(event.invocation_status)) throw new TypeError('ULPA_INVOCATION_STATUS_INVALID');
    if (!EVIDENCE.has(event.evidence_status)) throw new TypeError('ULPA_EVIDENCE_MUST_REMAIN_UNVERIFIED');
    for (const key of ['input_tokens','output_tokens','cached_input_tokens','discarded_tokens','correction_tokens','reply_count','retry_count','cost_microunits']) {
      const value = event[key];
      if (value !== undefined && value !== null && (!Number.isSafeInteger(value) || value < 0)) {
        throw new TypeError('ULPA_NUMERIC_FIELD_INVALID: ' + key);
      }
    }
    return JSON.stringify(event);
  }

  function record(event) {
    const body = validate(event);
    return new Promise((resolve, reject) => {
      const req = http.request({
        hostname: host,
        port,
        method: 'POST',
        path: '/v1/invocations',
        headers: {
          Authorization: 'Bearer ' + token,
          'Content-Type': 'application/json',
          Accept: 'application/json',
          'Content-Length': Buffer.byteLength(body)
        },
        timeout: 5000
      }, res => {
        let raw = '';
        res.setEncoding('utf8');
        res.on('data', chunk => {
          raw += chunk;
          if (Buffer.byteLength(raw, 'utf8') > 32768) res.destroy(new Error('ULPA_RESPONSE_TOO_LARGE'));
        });
        res.on('end', () => {
          let receipt;
          try { receipt = JSON.parse(raw || '{}'); }
          catch { reject(new Error('ULPA_RESPONSE_INVALID_JSON')); return; }
          if (res.statusCode !== 201 || receipt.state !== 'RECORDED_UNVERIFIED') {
            reject(new Error('ULPA_APPEND_REJECTED: ' + (receipt.reason || receipt.state || res.statusCode)));
            return;
          }
          resolve(receipt);
        });
      });
      req.on('timeout', () => req.destroy(new Error('ULPA_REQUEST_TIMEOUT')));
      req.on('error', reject);
      req.end(body);
    });
  }

  return Object.freeze({ record });
}

module.exports = { createUlpaClient };
