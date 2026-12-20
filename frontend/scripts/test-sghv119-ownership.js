#!/usr/bin/env node
'use strict';

const assert = require('assert');
const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '..', '..');
const canonicalDashboardName = 'DevAssist420SGHv119.html';
const dashboardPath = path.join(root, canonicalDashboardName);
const source = fs.readFileSync(dashboardPath, 'utf8');

assert.ok(fs.existsSync(dashboardPath), 'canonical DevAssist420SGHv119.html is missing');
assert.ok(!source.toLowerCase().includes('trimmed for brevity'), 'canonical dashboard is truncated');

const readme = fs.readFileSync(path.join(root, 'README.md'), 'utf8');
assert.ok(
  readme.includes(canonicalDashboardName),
  'README does not identify the canonical dashboard'
);

const runtimeManifest = JSON.parse(
  fs.readFileSync(path.join(root, 'config', 'runtime-coherence.json'), 'utf8')
);
assert.strictEqual(
  runtimeManifest.canonical_runtime.dashboard,
  canonicalDashboardName,
  'runtime manifest does not identify the canonical dashboard'
);

// Construct the rejected legacy typo in fragments so this test does not match itself.
const rejectedDashboardName = ['DevAssist420', 'DevAssist420SGHv119.html'].join('');
try {
  const matches = execFileSync(
    'git',
    ['grep', '-n', '-I', '-F', rejectedDashboardName],
    { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }
  );
  assert.fail('noncanonical dashboard references remain in tracked text files:\n' + matches);
} catch (error) {
  if (error.status !== 1) {
    throw error;
  }
}

const runtimeFiles = [
  'frontend/runtime/transport.js',
  'frontend/runtime/hawking-channel.js',
  'frontend/runtime/sg-hawking-integration.js',
  'frontend/runtime/sghv119-bootstrap.js'
];

for (const relativePath of runtimeFiles) {
  const absolutePath = path.join(root, relativePath);
  assert.ok(fs.existsSync(absolutePath), 'required runtime module is missing: ' + relativePath);
  assert.ok(
    source.includes(relativePath),
    'canonical dashboard does not load required runtime module: ' + relativePath
  );
}

const orderedTags = runtimeFiles.map((relativePath) =>
  source.indexOf(relativePath)
);
for (let index = 1; index < orderedTags.length; index += 1) {
  assert.ok(
    orderedTags[index - 1] < orderedTags[index],
    'runtime load order is invalid: ' + runtimeFiles[index - 1] + ' must precede ' + runtimeFiles[index]
  );
}

const scriptTags = [...source.matchAll(/<script\b[^>]*src=["']([^"']+)["'][^>]*>/gi)]
  .map((match) => match[1]);
for (const relativePath of runtimeFiles) {
  const normalized = relativePath.replace(/^/, './');
  assert.strictEqual(
    scriptTags.filter((src) => src === normalized || src === relativePath).length,
    1,
    'runtime module must be loaded exactly once: ' + relativePath
  );
}

const runtimeSources = runtimeFiles.map((relativePath) =>
  fs.readFileSync(path.join(root, relativePath), 'utf8')
);
assert.ok(runtimeSources[1].includes('SovereignHawkingChannel'), 'Hawking channel implementation is missing');
assert.ok(runtimeSources[2].includes('SGHv119Hawking'), 'Hawking integration implementation is missing');
assert.ok(runtimeSources[3].includes('SGHv119Runtime'), 'SGHv119 bootstrap implementation is missing');

console.log('DevAssist420SGHv119 canonical runtime ownership checks passed');
