#!/usr/bin/env node
'use strict';

/**
 * Read-only PR triage agent.
 *
 * This process may summarize pull requests. It cannot approve, merge, dismiss,
 * request changes, alter labels, or otherwise exercise repository authority.
 * Every consequential decision remains with the human owner/reviewer.
 */

const https = require('node:https');

const REPO = process.env.GITHUB_REPO || 'AppelJr/Sovereignty-AI-Studio_v1.0.1';
const TOKEN = process.env.GITHUB_TOKEN || '';
const [OWNER, REPO_NAME] = REPO.split('/');

if (!OWNER || !REPO_NAME || REPO.split('/').length !== 2) {
  throw new Error('GITHUB_REPO must be owner/name');
}

/**
 * Produce a non-authorizing review disposition. Labels and author identity
 * are context only; neither can grant approval authority.
 */
function evaluatePR(pr) {
  if (!pr || !Number.isInteger(pr.number) || !pr.user || typeof pr.user.login !== 'string') {
    return Object.freeze({
      disposition: 'INVALID_INPUT',
      requiresHumanReview: true,
      autoApproval: false,
      reasons: ['Pull request metadata is incomplete']
    });
  }

  const reasons = ['Human review is mandatory'];
  if (Array.isArray(pr.labels) && pr.labels.some(label =>
    label && ['safe-to-merge', 'auto-approve'].includes(label.name)
  )) {
    reasons.push('Approval-like labels are informational only');
  }
  if (pr.user.login === 'Appel420') {
    reasons.push('Historical author identity is not an authorization grant');
  }

  return Object.freeze({
    disposition: 'REQUIRES_HUMAN_REVIEW',
    requiresHumanReview: true,
    autoApproval: false,
    pullRequest: pr.number,
    author: pr.user.login,
    reasons
  });
}

/** GET-only GitHub API client. Any attempted write is rejected locally. */
function ghGet(path) {
  if (typeof path !== 'string' || !path.startsWith('/repos/') ||
      path.includes('..') || path.includes('\n') || path.includes('\r')) {
    return Promise.reject(new Error('Invalid GitHub API path'));
  }

  return new Promise((resolve, reject) => {
    const headers = {
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'Sovereignty-PR-Triage/1.0'
    };
    if (TOKEN) headers.Authorization = `Bearer ${TOKEN}`;

    const req = https.request({
      hostname: 'api.github.com',
      path,
      method: 'GET',
      headers,
      timeout: 15000
    }, res => {
      let data = '';
      res.setEncoding('utf8');
      res.on('data', chunk => { data += chunk; });
      res.on('end', () => {
        let parsed;
        try { parsed = data ? JSON.parse(data) : null; }
        catch { return reject(new Error(`GitHub returned non-JSON HTTP ${res.statusCode}`)); }
        if (res.statusCode < 200 || res.statusCode >= 300) {
          return reject(new Error(`GitHub GET failed: HTTP ${res.statusCode}`));
        }
        resolve(parsed);
      });
    });
    req.on('timeout', () => req.destroy(new Error('GitHub request timed out')));
    req.on('error', reject);
    req.end();
  });
}

async function checkAllPRs() {
  const prs = await ghGet(`/repos/${OWNER}/${REPO_NAME}/pulls?state=open&sort=updated&direction=desc&per_page=100`);
  if (!Array.isArray(prs)) throw new Error('GitHub pull-request response was not an array');

  const results = prs.map(evaluatePR);
  for (const result of results) {
    process.stdout.write(`${JSON.stringify(result)}\n`);
  }
  return results;
}

/** Compatibility guard: callers cannot use this agent to approve a PR. */
function approvePR() {
  throw new Error('AUTHORITY_DENIED: this agent is read-only; a human reviewer must approve');
}

async function handleWebhook(event, action, pr) {
  if (event !== 'pull_request' || !['opened', 'synchronize', 'reopened'].includes(action)) {
    return null;
  }
  return evaluatePR(pr);
}

async function main() {
  const intervalMs = Number(process.env.POLL_INTERVAL_MS || 300000);
  if (!Number.isSafeInteger(intervalMs) || intervalMs < 60000) {
    throw new Error('POLL_INTERVAL_MS must be an integer of at least 60000');
  }
  await checkAllPRs();
  setInterval(() => {
    checkAllPRs().catch(error => {
      process.stderr.write(`TRIAGE_ERROR: ${error.message}\n`);
    });
  }, intervalMs);
}

if (require.main === module) {
  main().catch(error => {
    process.stderr.write(`FATAL: ${error.message}\n`);
    process.exitCode = 1;
  });
}

module.exports = { evaluatePR, shouldApprove: () => false, approvePR, handleWebhook, ghGet, checkAllPRs };
