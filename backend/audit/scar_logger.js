'use strict';

/**
 * SCAR Evidence Logger — append-only local JSONL ledger.
 *
 * New events are BLAKE3-512. Historical entries without hash_algorithm are
 * verified as legacy SHA-256 and are never rewritten. The first BLAKE3 event
 * links explicitly to the prior legacy hash; subsequent writes remain BLAKE3.
 * Hash linkage detects modification; it is not a signature or authorization.
 */

const fs = require('fs');
const path = require('path');
const { blake3 } = require('@noble/hashes/blake3.js');

const SCAR_REASON = Object.freeze({
  INVALID: 'INVALID',
  APPENDED: 'APPENDED',
  READ: 'READ',
  CHAIN_OK: 'CHAIN_OK',
  CHAIN_BROKEN: 'CHAIN_BROKEN'
});
const LEGACY_HASH_ALGORITHM = 'SHA-256';
const SCAR_HASH_ALGORITHM = 'BLAKE3-512';
const LEGACY_GENESIS_HASH = '0'.repeat(64);
const BLAKE3_GENESIS_HASH = '0'.repeat(128);

function sha256Hex(text) {
  // Verification-only compatibility for historical entries.
  const crypto = require('node:crypto');
  return crypto.createHash('sha256').update(text, 'utf8').digest('hex');
}

function canonicalJson(value) {
  if (value === null || typeof value !== 'object') {
    const encoded = JSON.stringify(value);
    if (encoded === undefined) throw new Error('SCAR value is not JSON serializable');
    return encoded;
  }
  if (Array.isArray(value)) {
    return '[' + value.map((item) => item === undefined ? 'null' : canonicalJson(item)).join(',') + ']';
  }
  const keys = Object.keys(value).filter((key) => value[key] !== undefined).sort();
  return '{' + keys.map((key) => JSON.stringify(key) + ':' + canonicalJson(value[key])).join(',') + '}';
}

function blake3Hex(text) {
  return Buffer.from(blake3(Buffer.from(text, 'utf8'), { dkLen: 64 })).toString('hex');
}

function canonicalLegacyEntryBody(entry) {
  const body = {
    action: entry.action,
    participant: entry.participant,
    policy: entry.policy,
    prev_hash: entry.prev_hash,
    result: entry.result,
    timestamp: entry.timestamp
  };
  if (entry.details !== undefined) body.details = entry.details;
  return JSON.stringify(body);
}

function canonicalBLAKE3EntryBody(entry) {
  const body = {
    action: entry.action,
    hash_algorithm: entry.hash_algorithm,
    participant: entry.participant,
    policy: entry.policy,
    prev_hash: entry.prev_hash,
    prev_hash_algorithm: entry.prev_hash_algorithm,
    result: entry.result,
    timestamp: entry.timestamp
  };
  if (entry.details !== undefined) body.details = entry.details;
  return canonicalJson(body);
}

function createScarLogger(logPath) {
  if (typeof logPath !== 'string' || !logPath || !path.isAbsolute(logPath)) {
    throw new Error('logPath must be a non-empty absolute path');
  }

  function ensureDir() {
    fs.mkdirSync(path.dirname(logPath), { recursive: true, mode: 0o700 });
    try {
      if (fs.lstatSync(logPath).isSymbolicLink()) throw new Error('SCAR symlink path refused');
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
  }

  function readAll() {
    let raw;
    try {
      const st = fs.lstatSync(logPath);
      if (st.isSymbolicLink() || !st.isFile()) {
        return { ok: false, reason: SCAR_REASON.CHAIN_BROKEN, entries: [], threat: true };
      }
      raw = fs.readFileSync(logPath, 'utf8');
    } catch (error) {
      if (error.code === 'ENOENT') return { ok: true, reason: SCAR_REASON.READ, entries: [] };
      throw error;
    }
    if (raw.length === 0) return { ok: true, reason: SCAR_REASON.READ, entries: [] };
    if (!raw.endsWith('\n')) {
      return { ok: false, reason: SCAR_REASON.CHAIN_BROKEN, entries: [], threat: true };
    }
    const lines = raw.slice(0, -1).split('\n');
    if (lines.some((line) => line.length === 0)) {
      return { ok: false, reason: SCAR_REASON.CHAIN_BROKEN, entries: [], threat: true };
    }
    const entries = [];
    for (const line of lines) {
      try {
        const entry = JSON.parse(line);
        if (!entry || typeof entry !== 'object' || Array.isArray(entry)) throw new Error('record must be object');
        entries.push(entry);
      } catch {
        return { ok: false, reason: SCAR_REASON.CHAIN_BROKEN, entries: [], threat: true };
      }
    }
    return { ok: true, reason: SCAR_REASON.READ, entries };
  }

  function verifyChain() {
    const snap = readAll();
    if (!snap.ok) return snap;
    let prev = null;
    let prevAlgorithm = null;
    let sawBLAKE3 = false;
    let legacyCount = 0;
    let blake3Count = 0;

    for (const entry of snap.entries) {
      const algorithm = entry.hash_algorithm || LEGACY_HASH_ALGORITHM;
      if (algorithm === LEGACY_HASH_ALGORITHM) {
        if (sawBLAKE3) {
          return { ok: false, reason: SCAR_REASON.CHAIN_BROKEN, threat: true };
        }
        const expectedPrev = prev === null ? LEGACY_GENESIS_HASH : prev;
        if (entry.prev_hash !== expectedPrev ||
            typeof entry.hash !== 'string' ||
            !/^[0-9a-f]{64}$/.test(entry.hash) ||
            sha256Hex(canonicalLegacyEntryBody(entry)) !== entry.hash) {
          return { ok: false, reason: SCAR_REASON.CHAIN_BROKEN, threat: true };
        }
        prev = entry.hash;
        prevAlgorithm = LEGACY_HASH_ALGORITHM;
        legacyCount += 1;
        continue;
      }

      if (algorithm !== SCAR_HASH_ALGORITHM) {
        return { ok: false, reason: SCAR_REASON.CHAIN_BROKEN, threat: true };
      }
      const expectedPrev = prev === null ? BLAKE3_GENESIS_HASH : prev;
      const expectedPrevAlgorithm = prev === null ? SCAR_HASH_ALGORITHM : prevAlgorithm;
      if (entry.prev_hash !== expectedPrev ||
          entry.prev_hash_algorithm !== expectedPrevAlgorithm ||
          typeof entry.hash !== 'string' ||
          !/^[0-9a-f]{128}$/.test(entry.hash) ||
          blake3Hex(canonicalBLAKE3EntryBody(entry)) !== entry.hash) {
        return { ok: false, reason: SCAR_REASON.CHAIN_BROKEN, threat: true };
      }
      prev = entry.hash;
      prevAlgorithm = SCAR_HASH_ALGORITHM;
      sawBLAKE3 = true;
      blake3Count += 1;
    }

    return {
      ok: true,
      reason: SCAR_REASON.CHAIN_OK,
      count: snap.entries.length,
      legacy_entries_count: legacyCount,
      blake3_entries_count: blake3Count,
      write_hash_algorithm: SCAR_HASH_ALGORITHM,
      threat: false
    };
  }

  function append(ev) {
    if (!ev || typeof ev !== 'object' || Array.isArray(ev) ||
        typeof ev.participant !== 'string' || !ev.participant ||
        typeof ev.action !== 'string' || !ev.action ||
        typeof ev.policy !== 'string' || !ev.policy ||
        typeof ev.result !== 'string' || !ev.result) {
      return { ok: false, reason: SCAR_REASON.INVALID, threat: true };
    }

    ensureDir();
    const verified = verifyChain();
    if (!verified.ok) {
      return { ok: false, reason: SCAR_REASON.CHAIN_BROKEN, threat: true };
    }
    const snap = readAll();
    const previous = snap.entries.length ? snap.entries[snap.entries.length - 1] : null;
    const prev_hash = previous ? previous.hash : BLAKE3_GENESIS_HASH;
    const prev_hash_algorithm = previous
      ? (previous.hash_algorithm || LEGACY_HASH_ALGORITHM)
      : SCAR_HASH_ALGORITHM;
    const entry = {
      timestamp: Date.now(),
      participant: ev.participant,
      action: ev.action,
      policy: ev.policy,
      result: ev.result,
      hash_algorithm: SCAR_HASH_ALGORITHM,
      prev_hash_algorithm,
      prev_hash
    };
    if (ev.details !== undefined) entry.details = ev.details;
    entry.hash = blake3Hex(canonicalBLAKE3EntryBody(entry));

    const flags = fs.constants.O_WRONLY | fs.constants.O_APPEND |
      fs.constants.O_CREAT | (fs.constants.O_NOFOLLOW || 0);
    const fd = fs.openSync(logPath, flags, 0o600);
    try {
      if (!fs.fstatSync(fd).isFile()) throw new Error('SCAR ledger is not a regular file');
      fs.writeFileSync(fd, JSON.stringify(entry) + '\n', { encoding: 'utf8' });
      fs.fsyncSync(fd);
    } finally {
      fs.closeSync(fd);
    }
    return {
      ok: true,
      reason: SCAR_REASON.APPENDED,
      hash: entry.hash,
      hash_algorithm: SCAR_HASH_ALGORITHM,
      prev_hash,
      prev_hash_algorithm,
      threat: false
    };
  }

  return Object.freeze({ append, readAll, verifyChain, path: logPath, SCAR_REASON });
}

module.exports = { SCAR_REASON, createScarLogger, SCAR_HASH_ALGORITHM };
