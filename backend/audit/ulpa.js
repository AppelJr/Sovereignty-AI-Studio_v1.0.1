'use strict';
const crypto = require('crypto');
const SCHEMA = 'sovereignty.ulpa.event.v1.1';
const WASTE_CATEGORIES = Object.freeze([
  'duplicate_work','unnecessary_model_invocation','context_overrun','retry_exhaustion',
  'idle_compute','network_egress','unbounded_output','failed_dispatch','stale_artifact',
  'duplicate_storage','unauthorized_execution','evidence_gap','dependency_drift',
  'license_provenance_gap','test_coverage_gap'
]);
const WASTE_STATES = new Set(['MEASURED','AVOIDED','NOT_MEASURED','NOT_APPLICABLE']);
const INVOCATION_STATES = new Set(['INVOKED','NOT_INVOKED','UNKNOWN']);
function sha3(value) { return crypto.createHash('sha3-512').update(value, 'utf8').digest('hex'); }
function requiredString(value, field) {
  if (typeof value !== 'string' || value.trim() !== value || value.length === 0) throw new TypeError(field + ' must be a non-empty canonical string');
  return value;
}
function modelAttribution(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new TypeError('model attribution is required');
  const invocation_status = requiredString(value.invocation_status, 'model.invocation_status');
  if (!INVOCATION_STATES.has(invocation_status)) throw new TypeError('invalid model invocation_status');
  const provider_id = requiredString(value.provider_id, 'model.provider_id');
  const model_id = value.model_id === null ? null : requiredString(value.model_id, 'model.model_id');
  const version = value.version === undefined || value.version === null ? null : requiredString(value.version, 'model.version');
  if (invocation_status === 'INVOKED' && (!model_id || provider_id === 'none')) throw new TypeError('an invoked model requires an explicit provider_id and model_id');
  if (invocation_status === 'NOT_INVOKED' && model_id !== null) throw new TypeError('NOT_INVOKED records must not claim a model_id');
  return Object.freeze({ provider_id, model_id, version, invocation_status });
}
function normalizeEnumeration(item, fallbackModel) {
  if (!item || typeof item !== 'object' || Array.isArray(item)) throw new TypeError('each enumeration must be an object');
  const model = modelAttribution(item.model || fallbackModel);
  const count = item.count === undefined ? null : item.count;
  if (count !== null && (!Number.isFinite(count) || count < 0)) throw new TypeError('enumeration count must be a non-negative finite number or null');
  return {
    category: requiredString(item.category, 'enumeration.category'),
    identifier: requiredString(item.identifier, 'enumeration.identifier'),
    count,
    unit: item.unit === undefined ? null : requiredString(item.unit, 'enumeration.unit'),
    source: item.source === undefined ? 'pipeline' : requiredString(item.source, 'enumeration.source'),
    model
  };
}
function normalizeWaste(item) {
  if (!item || typeof item !== 'object' || Array.isArray(item)) throw new TypeError('each waste assessment must be an object');
  const category = requiredString(item.category, 'waste.category');
  if (!WASTE_CATEGORIES.includes(category)) throw new TypeError('unknown waste category: ' + category);
  const state = requiredString(item.state, 'waste.state');
  if (!WASTE_STATES.has(state)) throw new TypeError('invalid waste state');
  const quantity = item.quantity === undefined ? null : item.quantity;
  if (quantity !== null && (!Number.isFinite(quantity) || quantity < 0)) throw new TypeError('waste quantity must be non-negative or null');
  if (state === 'NOT_MEASURED' && quantity !== null) throw new TypeError('NOT_MEASURED waste must have null quantity');
  return {
    category, state, quantity,
    unit: item.unit === undefined ? null : requiredString(item.unit, 'waste.unit'),
    evidence_ref: item.evidence_ref === undefined ? null : requiredString(item.evidence_ref, 'waste.evidence_ref')
  };
}
function normalizeResources(value) {
  const source = value || {};
  const fields = ['duration_ms','input_tokens','output_tokens','input_bytes','output_bytes','network_bytes','storage_bytes','memory_bytes'];
  const result = {};
  for (const field of fields) {
    const amount = source[field] === undefined ? null : source[field];
    if (amount !== null && (!Number.isFinite(amount) || amount < 0)) throw new TypeError('resources.' + field + ' must be non-negative or null');
    result[field] = amount;
  }
  return result;
}
function createUlpaRecord(input) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) throw new TypeError('ULPA input must be an object');
  const model = modelAttribution(input.model);
  const enumerations = (input.enumerations || []).map(item => normalizeEnumeration(item, model));
  const suppliedWaste = input.waste || [];
  const wasteByCategory = new Map(suppliedWaste.map(item => { const normalized = normalizeWaste(item); return [normalized.category, normalized]; }));
  if (wasteByCategory.size !== suppliedWaste.length) throw new TypeError('duplicate waste categories');
  const waste = WASTE_CATEGORIES.map(category => wasteByCategory.get(category) || ({
    category, state: 'NOT_MEASURED', quantity: null, unit: null, evidence_ref: null
  }));
  const question_ref = input.question_ref === undefined || input.question_ref === null
    ? null : requiredString(input.question_ref, 'question_ref');
  if (input.stage === 'provider_invocation') {
    if (!question_ref || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(question_ref)) {
      throw new TypeError('provider invocation requires an opaque UUID question_ref');
    }
    if (model.invocation_status !== 'INVOKED') {
      throw new TypeError('provider invocation record requires INVOKED model attribution');
    }
  }
  const body = {
    schema: SCHEMA,
    audit_id: requiredString(input.audit_id, 'audit_id'),
    occurred_at: requiredString(input.occurred_at, 'occurred_at'),
    stage: requiredString(input.stage, 'stage'),
    operation: requiredString(input.operation, 'operation'),
    outcome: requiredString(input.outcome, 'outcome'),
    actor_id: requiredString(input.actor_id, 'actor_id'),
    task_id: input.task_id === undefined || input.task_id === null ? null : requiredString(input.task_id, 'task_id'),
    question_ref,
    model, enumerations, resources: normalizeResources(input.resources), waste
  };
  body.record_hash = sha3(SCHEMA + '\0' + JSON.stringify(body));
  return Object.freeze(body);
}
function verifyUlpaRecord(record) {
  if (!record || typeof record !== 'object' || typeof record.record_hash !== 'string') return false;
  const body = { ...record }; delete body.record_hash;
  return record.record_hash === sha3(SCHEMA + '\0' + JSON.stringify(body));
}
function createUlpaAudit() {
  return Object.freeze({ create: createUlpaRecord, verify: verifyUlpaRecord, categories: WASTE_CATEGORIES, schema: SCHEMA });
}
module.exports = { SCHEMA, WASTE_CATEGORIES, createUlpaRecord, verifyUlpaRecord, createUlpaAudit };
