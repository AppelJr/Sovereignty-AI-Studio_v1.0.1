#!/usr/bin/env node
'use strict';

const crypto = require('node:crypto');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

function createMasterKey() {
  const directory = path.join(os.homedir(), '.sovereignty', 'keys');
  fs.mkdirSync(directory, { recursive: true, mode: 0o700 });
  const directoryStat = fs.lstatSync(directory);
  if (!directoryStat.isDirectory() || directoryStat.isSymbolicLink()) {
    throw new Error('KEY_DIRECTORY_NOT_PRIVATE_DIRECTORY');
  }
  fs.chmodSync(directory, 0o700);

  const filePath = path.join(directory, 'sg-master.key');
  const key = crypto.randomBytes(64);
  const fingerprint = crypto.createHash('sha256').update(key).digest('hex');
  let fd;
  try {
    fd = fs.openSync(filePath, fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_EXCL, 0o600);
    fs.writeFileSync(fd, key);
    fs.fsyncSync(fd);
  } finally {
    if (fd !== undefined) fs.closeSync(fd);
    key.fill(0);
  }
  fs.chmodSync(filePath, 0o600);
  return { filePath, fingerprint };
}

if (require.main === module) {
  try {
    const result = createMasterKey();
    process.stdout.write([
      'KEY_CREATED=true',
      'KEY_BYTES=64',
      'KEY_CONTENT=REDACTED',
      'KEY_FILE=' + result.filePath,
      'KEY_SHA256=' + result.fingerprint,
    ].join('\n') + '\n');
  } catch (error) {
    process.stderr.write('KEYGEN_FAILED=' + error.message + '\n');
    process.exitCode = 1;
  }
}

module.exports = { createMasterKey };
