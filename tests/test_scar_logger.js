'use strict';

/**
 * SCAR Evidence — legacy compatibility and BLAKE3-512 write contract.
 */

const fs = require('fs');
const path = require('path');
const os = require('os');
const crypto = require('node:crypto');
const assert = require('assert');
const { createScarLogger, SCAR_REASON, SCAR_HASH_ALGORITHM } = require('../backend/audit/scar_logger');

const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'scar-'));
let failures = 0;

function check(name, fn) {
  try {
    fn();
    console.log('PASS  ' + name);
  } catch (err) {
    failures += 1;
    console.error('FAIL  ' + name);
    console.error('      ' + (err && err.message ? err.message : err));
  }
}

function legacyEntry() {
  const entry = {
    timestamp: 1760000000000,
    participant: 'legacy-owner',
    action: 'legacy_event',
    policy: 'legacy-policy',
    result: 'ALLOW',
    prev_hash: '0'.repeat(64)
  };
  const body = {
    action: entry.action,
    participant: entry.participant,
    policy: entry.policy,
    prev_hash: entry.prev_hash,
    result: entry.result,
    timestamp: entry.timestamp
  };
  entry.hash = crypto.createHash('sha256').update(JSON.stringify(body), 'utf8').digest('hex');
  return entry;
}

const logPath = path.join(tmpRoot, 'scar.log');

check('append missing participant → INVALID', () => {
  const scar = createScarLogger(logPath);
  const r = scar.append({ action: 'test', policy: 'p1', result: 'DENY' });
  assert.strictEqual(r.ok, false);
  assert.strictEqual(r.reason, SCAR_REASON.INVALID);
  assert.strictEqual(r.threat, true);
});

check('append missing action → INVALID', () => {
  const scar = createScarLogger(path.join(tmpRoot, 'scar2.log'));
  const r = scar.append({ participant: 'Appel420', policy: 'p1', result: 'ALLOW' });
  assert.strictEqual(r.ok, false);
  assert.strictEqual(r.reason, SCAR_REASON.INVALID);
});

check('public API has no truncate/delete/overwrite', () => {
  const scar = createScarLogger(path.join(tmpRoot, 'scar3.log'));
  assert.strictEqual(typeof scar.append, 'function');
  assert.strictEqual(typeof scar.readAll, 'function');
  assert.strictEqual(typeof scar.verifyChain, 'function');
  assert.strictEqual(scar.truncate, undefined);
  assert.strictEqual(scar.delete, undefined);
  assert.strictEqual(scar.overwrite, undefined);
  assert.strictEqual(scar.clear, undefined);
});

check('tampered BLAKE3 entry breaks chain verification', () => {
  const p = path.join(tmpRoot, 'scar-tamper.log');
  const scar = createScarLogger(p);
  assert.strictEqual(scar.append({
    participant: 'Appel420',
    action: 'route',
    policy: 'execution_policy',
    result: 'ALLOW'
  }).ok, true);
  const raw = fs.readFileSync(p, 'utf8');
  const entry = JSON.parse(raw.trim());
  entry.result = 'TAMPERED';
  fs.writeFileSync(p, JSON.stringify(entry) + '\n');
  const v = scar.verifyChain();
  assert.strictEqual(v.ok, false);
  assert.strictEqual(v.reason, SCAR_REASON.CHAIN_BROKEN);
  assert.strictEqual(v.threat, true);
});

check('new events use raw BLAKE3-512 digests and maintain append order', () => {
  const p = path.join(tmpRoot, 'scar-ok.log');
  const scar = createScarLogger(p);
  const a = scar.append({
    participant: 'Appel420',
    action: 'canonical_state_load',
    policy: 'R-013',
    result: 'ALLOW'
  });
  assert.strictEqual(a.ok, true);
  assert.strictEqual(a.reason, SCAR_REASON.APPENDED);
  assert.strictEqual(a.hash_algorithm, SCAR_HASH_ALGORITHM);
  assert.strictEqual(a.hash.length, 128);
  assert.match(a.hash, /^[0-9a-f]{128}$/);
  assert.strictEqual(a.prev_hash, '0'.repeat(128));
  assert.strictEqual(a.prev_hash_algorithm, SCAR_HASH_ALGORITHM);

  const b = scar.append({
    participant: 'DevAssist420',
    action: 'route',
    policy: 'execution_policy',
    result: 'LOCAL',
    details: { path: 'local' }
  });
  assert.strictEqual(b.ok, true);
  assert.strictEqual(b.prev_hash, a.hash);
  assert.strictEqual(b.prev_hash_algorithm, SCAR_HASH_ALGORITHM);

  const v = scar.verifyChain();
  assert.strictEqual(v.ok, true);
  assert.strictEqual(v.reason, SCAR_REASON.CHAIN_OK);
  assert.strictEqual(v.count, 2);
  assert.strictEqual(v.blake3_entries_count, 2);
  assert.strictEqual(v.write_hash_algorithm, SCAR_HASH_ALGORITHM);
});

check('legacy SHA-256 history verifies and is continued by BLAKE3 without rewriting', () => {
  const p = path.join(tmpRoot, 'scar-legacy.log');
  const old = legacyEntry();
  fs.writeFileSync(p, JSON.stringify(old) + '\n', { mode: 0o600 });
  const scar = createScarLogger(p);

  const before = scar.verifyChain();
  assert.strictEqual(before.ok, true);
  assert.strictEqual(before.legacy_entries_count, 1);
  assert.strictEqual(before.blake3_entries_count, 0);

  const next = scar.append({
    participant: 'DevAssist420',
    action: 'gateone_authorized_operation',
    policy: 'gateone-v2',
    result: 'ALLOW'
  });
  assert.strictEqual(next.ok, true);
  assert.strictEqual(next.hash_algorithm, SCAR_HASH_ALGORITHM);
  assert.strictEqual(next.hash.length, 128);
  assert.strictEqual(next.prev_hash, old.hash);
  assert.strictEqual(next.prev_hash_algorithm, 'SHA-256');

  const after = scar.verifyChain();
  assert.strictEqual(after.ok, true);
  assert.strictEqual(after.legacy_entries_count, 1);
  assert.strictEqual(after.blake3_entries_count, 1);
  const entries = scar.readAll().entries;
  assert.deepStrictEqual(entries[0], old);
  assert.strictEqual(entries[1].hash_algorithm, SCAR_HASH_ALGORITHM);
});

check('legacy SHA-256 cannot resume after a BLAKE3 event', () => {
  const p = path.join(tmpRoot, 'scar-no-downgrade.log');
  const scar = createScarLogger(p);
  assert.strictEqual(scar.append({
    participant: 'DevAssist420',
    action: 'new_event',
    policy: 'p',
    result: 'ALLOW'
  }).ok, true);
  const entries = scar.readAll().entries;
  const old = legacyEntry();
  old.prev_hash = entries[0].hash;
  const body = {
    action: old.action,
    participant: old.participant,
    policy: old.policy,
    prev_hash: old.prev_hash,
    result: old.result,
    timestamp: old.timestamp
  };
  old.hash = crypto.createHash('sha256').update(JSON.stringify(body), 'utf8').digest('hex');
  fs.appendFileSync(p, JSON.stringify(old) + '\n');
  const v = scar.verifyChain();
  assert.strictEqual(v.ok, false);
  assert.strictEqual(v.reason, SCAR_REASON.CHAIN_BROKEN);
});

check('readAll returns append order', () => {
  const p = path.join(tmpRoot, 'scar-order.log');
  const scar = createScarLogger(p);
  scar.append({ participant: 'A', action: 'a1', policy: 'p', result: 'DENY' });
  scar.append({ participant: 'B', action: 'a2', policy: 'p', result: 'ALLOW' });
  const all = scar.readAll();
  assert.strictEqual(all.entries.length, 2);
  assert.strictEqual(all.entries[0].participant, 'A');
  assert.strictEqual(all.entries[1].participant, 'B');
});

try {
  fs.rmSync(tmpRoot, { recursive: true, force: true });
} catch {
  // ignore
}

if (failures > 0) {
  console.error('\n' + failures + ' failure(s)');
  process.exit(1);
}
console.log('\nAll SCAR evidence gate tests passed.');
process.exit(0);
