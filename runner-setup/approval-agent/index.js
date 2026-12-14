#!/usr/bin/env node
'use strict';

/**
 * Read-only pull-request review advisor.
 *
 * This process may inspect pull requests, labels, authors, and changed paths.
 * It cannot approve, merge, dismiss reviews, push, or authorize deployment.
 * Every consequential decision remains with the human owner.
 */

const https = require('node:https');

const REPO = process.env.GITHUB_REPO || 'AppelJr/Sovereignty-AI-Studio_v1.0.1';
const TOKEN = process.env.GITHUB_TOKEN;

function assertReadOnlyMethod(method) {
  if (method !== 'GET') {
    throw new Error('READ_ONLY_GITHUB_CLIENT: only GET requests are permitted');
  }
}

function ghRequest(method, apiPath) {
  assertReadOnlyMethod(method);
  return new Promise((resolve, reject) => {
    const request = https.request({
      hostname: 'api.github.com',
      path: apiPath,
      method: 'GET',
      headers: {
        Authorization: `Bearer ${TOKEN}`,
        Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
        'User-Agent': 'Sovereignty-PR-Review-Advisor/1.0',
      },
    }, (response) => {
      let body = '';
      response.setEncoding('utf8');
      response.on('data', (chunk) => { body += chunk; });
      response.on('end', () => {
        let data;
        try {
          data = JSON.parse(body);
        } catch {
          reject(new Error(`GITHUB_RESPONSE_NOT_JSON:${response.statusCode}`));
          return;
        }
        if (response.statusCode < 200 || response.statusCode >= 300) {
          reject(new Error(`GITHUB_READ_FAILED:${response.statusCode}:${data.message || 'unknown'}`));
          return;
        }
        resolve(data);
      });
    });
    request.on('error', reject);
    request.end();
  });
}

function evaluatePullRequest(pr, files = []) {
  const changedFiles = Array.isArray(files) ? files : [];
  const workflowOnly = changedFiles.length > 0 && changedFiles.every((file) =>
    typeof file.filename === 'string' &&
    (file.filename.startsWith('.github/workflows/') ||
      file.filename.startsWith('runner-setup/'))
  );
  return {
    pull_request: pr.number,
    title: pr.title,
    author: pr.user && pr.user.login,
    classification: workflowOnly ? 'WORKFLOW_OR_RUNNER_CONFIGURATION_ONLY' : 'GENERAL_CHANGE_REVIEW',
    decision: 'OWNER_REVIEW_REQUIRED',
    auto_approval: false,
    merge_authorized: false,
    deployment_authorized: false,
    reason: 'The coordinator has no authority to approve, merge, or authorize deployment.',
  };
}

async function checkAllPRs() {
  if (!TOKEN) throw new Error('GITHUB_TOKEN_READ_ONLY_REQUIRED');
  const pullRequests = await ghRequest('GET', `/repos/${REPO}/pulls?state=open&sort=updated&direction=desc&per_page=100`);
  if (!Array.isArray(pullRequests)) throw new Error('GITHUB_PULL_REQUEST_RESPONSE_INVALID');
  process.stdout.write(`REPOSITORY=${REPO}\nOPEN_PULL_REQUESTS=${pullRequests.length}\n`);
  for (const pr of pullRequests) {
    const files = await ghRequest('GET', `/repos/${REPO}/pulls/${pr.number}/files?per_page=100`);
    const result = evaluatePullRequest(pr, files);
    process.stdout.write(JSON.stringify(result) + '\n');
  }
}

async function handleWebhook(event, action, pullRequest) {
  if (event !== 'pull_request' || !['opened', 'synchronize', 'reopened', 'ready_for_review'].includes(action)) {
    return { decision: 'NO_ACTION', reason: 'Event is outside the read-only review scope.' };
  }
  return evaluatePullRequest(pullRequest);
}

async function main() {
  if (!TOKEN) {
    throw new Error('GITHUB_TOKEN_READ_ONLY_REQUIRED');
  }
  await checkAllPRs();
}

if (require.main === module) {
  main().catch((error) => {
    process.stderr.write(`REVIEW_ADVISOR_FAILED=${error.message}\n`);
    process.exitCode = 1;
  });
}

module.exports = { assertReadOnlyMethod, evaluatePullRequest, handleWebhook, checkAllPRs };
