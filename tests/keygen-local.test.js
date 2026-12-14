'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const script = path.join(__dirname, '..', 'scripts', 'keygen-local.js');

test('keygen writes a private 64-byte key outside the repository without printing it', () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'sovereignty-keygen-'));
  try {
    const result = spawnSync(process.execPath, [script], {
      encoding: 'utf8',
      env: { ...process.env, HOME: home },
    });
    assert.equal(result.status, 0, result.stderr);
    assert.match(result.stdout, /KEY_CONTENT=REDACTED/);
    assert.doesNotMatch(result.stdout, /MASTER_KEY_B64|BEGIN PRIVATE KEY/);
    const keyPath = path.join(home, '.sovereignty', 'keys', 'sg-master.key');
    const stat = fs.statSync(keyPath);
    assert.equal(stat.size, 64);
    assert.equal(stat.mode & 0o777, 0o600);
    assert.equal(fs.statSync(path.dirname(keyPath)).mode & 0o777, 0o700);
  } finally {
    fs.rmSync(home, { recursive: true, force: true });
  }
});

test('keygen refuses to overwrite an existing master key', () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'sovereignty-keygen-existing-'));
  try {
    const keyDir = path.join(home, '.sovereignty', 'keys');
    fs.mkdirSync(keyDir, { recursive: true, mode: 0o700 });
    const keyPath = path.join(keyDir, 'sg-master.key');
    fs.writeFileSync(keyPath, Buffer.alloc(64, 0x5a), { mode: 0o600 });
    const result = spawnSync(process.execPath, [script], {
      encoding: 'utf8',
      env: { ...process.env, HOME: home },
    });
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /KEYGEN_FAILED/);
    assert.equal(fs.readFileSync(keyPath)[0], 0x5a);
  } finally {
    fs.rmSync(home, { recursive: true, force: true });
  }
});
