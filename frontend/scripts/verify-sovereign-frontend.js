#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const frontendRoot = path.resolve(__dirname, '..');
const repoRoot = path.resolve(frontendRoot, '..');
const publicDir = path.join(frontendRoot, 'public');

function fail(message) {
  console.error(`frontend validation failed: ${message}`);
  process.exitCode = 1;
}

function walk(directory) {
  if (!fs.existsSync(directory)) return [];
  return fs.readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(directory, entry.name);
    if (entry.isDirectory()) {
      if (['.git', 'node_modules', '.venv', 'dist', 'build'].includes(entry.name)) return [];
      return walk(full);
    }
    return [full];
  });
}

const frontendFiles = walk(frontendRoot);
const forbiddenExtensions = frontendFiles.filter((file) => /\.(tsx|jsx)$/i.test(file));
for (const file of forbiddenExtensions) fail(`forbidden React source remains: ${path.relative(repoRoot, file)}`);

const manifests = walk(repoRoot).filter((file) => path.basename(file) === 'package.json');
for (const file of manifests) {
  try {
    const manifest = JSON.parse(fs.readFileSync(file, 'utf8'));
    const dependencies = { ...(manifest.dependencies || {}), ...(manifest.devDependencies || {}), ...(manifest.peerDependencies || {}) };
    const forbidden = Object.keys(dependencies).filter((name) =>
      /^(react|react-dom|react-scripts|jest|@testing-library\/|@types\/jest)$/.test(name)
    );
    for (const name of forbidden) fail(`forbidden package ${name} in ${path.relative(repoRoot, file)}`);
  } catch (error) {
    fail(`invalid package manifest ${path.relative(repoRoot, file)}: ${error.message}`);
  }
}

if (!fs.existsSync(path.join(publicDir, 'index.html'))) fail('public/index.html is missing');
if (!fs.existsSync(path.join(publicDir, 'code-narration.js'))) fail('code narration parser is missing');
if (!fs.existsSync(path.join(publicDir, 'code-narration-ui.js'))) fail('code narration UI is missing');
if (!fs.existsSync(path.join(publicDir, 'device-family-tree.js'))) fail('device family-tree dashboard is missing');
if (!fs.existsSync(path.join(publicDir, 'device-family-tree.css'))) fail('device family-tree styles are missing');

const index = fs.readFileSync(path.join(publicDir, 'index.html'), 'utf8');
const familyTree = fs.readFileSync(path.join(publicDir, 'device-family-tree.js'), 'utf8');
if (!index.includes('family-tree-panel')) fail('family-tree panel is not mounted');
if (!index.includes('device-family-tree.js')) fail('family-tree script is not loaded');
if (!familyTree.includes("network !== 'disabled'")) fail('network boundary is not enforced');
if (!familyTree.includes('remote_recognition !== false')) fail('remote listening boundary is not enforced');
if (!familyTree.includes('NOT EVALUATED')) fail('authorization default is missing');
if (!familyTree.includes('LOCAL-ONLY / UNAVAILABLE')) fail('local SCAR fallback is missing');
if (familyTree.includes('http://') || familyTree.includes('https://')) fail('remote URL found in dashboard');

const context = { console, globalThis: {} };
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(publicDir, 'code-narration.js'), 'utf8'), context);
const api = context.globalThis.SovereignCodeNarration;
if (!api) fail('narration API did not initialize');
if (api.extractCodeBlocks('\\x60\\x60\\x60python\\ndef verify():\\n    return True\\n\\x60\\x60\\x60').length !== 1) fail('Python extraction failed');
if (api.extractCodeBlocks('\\x60\\x60\\x60javascript\\nfunction verify() {}\\n\\x60\\x60\\x60')[0].language !== 'JavaScript') fail('JavaScript detection failed');
if (api.extractCodeBlocks('\\x60\\x60\\x60typescript\\ninterface Policy {}\\n\\x60\\x60\\x60')[0].language !== 'TypeScript') fail('TypeScript detection failed');
if (!api.containsCode('    def verify_state():\\n        return False')) fail('indented-code detection failed');
const mixed = api.narrationText('The loader fails closed.\\n\\x60\\x60\\x60python\\nreturn False\\n\\x60\\x60\\x60', 'explain-code');
if (mixed.includes('\\x60\\x60\\x60') || !mixed.includes('text only')) fail('mixed narration failed');

if (!process.exitCode) console.log('static frontend validation passed');
