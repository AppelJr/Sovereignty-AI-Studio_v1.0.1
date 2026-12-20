'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const http = require('node:http');
const WebSocket = require('ws');
const { createDashboardServer } = require('../server_9898');

function request(port, pathname, headers = {}) {
  return new Promise((resolve, reject) => {
    http.get({ hostname: '127.0.0.1', port, path: pathname, headers }, response => {
      let body = '';
      response.setEncoding('utf8');
      response.on('data', chunk => { body += chunk; });
      response.on('end', () => resolve({ status: response.statusCode, body, headers: response.headers }));
    }).on('error', reject);
  });
}

test('dashboard serves health and canonical HTML over loopback', async t => {
  const app = createDashboardServer({ root: process.cwd(), upstreamPort: 1 });
  await new Promise(resolve => app.server.listen(0, '127.0.0.1', resolve));
  t.after(() => app.close());
  const port = app.server.address().port;
  const health = await request(port, '/health');
  assert.equal(health.status, 200);
  assert.equal(JSON.parse(health.body).service, 'sovereignty-dashboard');
  const page = await request(port, '/');
  assert.equal(page.status, 200);
  assert.match(page.headers['content-type'], /text\/html/);
  assert.match(page.body, /DevAssist420|Sovereignty/i);
  assert.equal((await request(port, '/.env')).status, 404);
  assert.equal((await request(port, '/state/canonical.json')).status, 404);
});

test('dashboard UI websocket is read-only and supports ping', async t => {
  const app = createDashboardServer({ root: process.cwd(), upstreamPort: 1 });
  await new Promise(resolve => app.server.listen(0, '127.0.0.1', resolve));
  t.after(() => app.close());
  const port = app.server.address().port;
  const ws = new WebSocket('ws://127.0.0.1:' + port + '/ws/ui', { perMessageDeflate: false });
  t.after(() => ws.close());
  const first = await new Promise((resolve, reject) => {
    ws.once('message', raw => resolve(JSON.parse(String(raw))));
    ws.once('error', reject);
  });
  assert.equal(first.type, 'ui.connected');
  const pong = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('UI websocket ping timeout')), 2000);
    ws.on('message', raw => {
      const value = JSON.parse(String(raw));
      if (value.type === 'ui.pong') { clearTimeout(timer); resolve(value); }
    });
    ws.once('error', reject);
  });
  ws.send(JSON.stringify({ type: 'ping' }));
  assert.equal((await pong).type, 'ui.pong');
  const rejected = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('UI websocket rejection timeout')), 2000);
    ws.on('message', raw => {
      const value = JSON.parse(String(raw));
      if (value.type === 'ui.error') { clearTimeout(timer); resolve(value); }
    });
    ws.once('error', reject);
  });
  ws.send(JSON.stringify({ type: 'execute', command: 'must-not-run' }));
  assert.equal((await rejected).reason, 'READ_ONLY_UI_CHANNEL');
});


test('dashboard proxies API only to loopback and preserves owner-session proof', async t => {
  const upstream = http.createServer((req, res) => {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({
      path: req.url,
      owner_session: req.headers['x-sovereignty-owner-session'] || null
    }));
  });
  await new Promise(resolve => upstream.listen(0, '127.0.0.1', resolve));
  const upstreamPort = upstream.address().port;
  const app = createDashboardServer({ root: process.cwd(), upstreamPort });
  await new Promise(resolve => app.server.listen(0, '127.0.0.1', resolve));
  t.after(async () => {
    await app.close();
    await new Promise(resolve => upstream.close(resolve));
  });
  const response = await request(
    app.server.address().port,
    '/api/echo?probe=1',
    { 'x-sovereignty-owner-session': 'test-proof-not-a-credential' }
  );
  assert.equal(response.status, 200);
  assert.deepEqual(JSON.parse(response.body), {
    path: '/api/echo?probe=1',
    owner_session: 'test-proof-not-a-credential'
  });
});


test('dashboard ULPA proxy keeps bearer token server-side and exposes GET only', async t => {
  const previous = {
    host: process.env.ULPA_API_HOST,
    port: process.env.ULPA_API_PORT,
    token: process.env.ULPA_API_TOKEN
  };
  const token = 'test-ulpa-token-' + 'x'.repeat(40);
  const upstream = http.createServer((req, res) => {
    const ok = req.headers.authorization === 'Bearer ' + token;
    res.writeHead(ok ? 200 : 401, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ path: req.url, authenticated: ok }));
  });
  await new Promise(resolve => upstream.listen(0, '127.0.0.1', resolve));
  process.env.ULPA_API_HOST = '127.0.0.1';
  process.env.ULPA_API_PORT = String(upstream.address().port);
  process.env.ULPA_API_TOKEN = token;
  const app = createDashboardServer({ root: process.cwd(), upstreamPort: 1 });
  await new Promise(resolve => app.server.listen(0, '127.0.0.1', resolve));
  t.after(async () => {
    await app.close();
    await new Promise(resolve => upstream.close(resolve));
    for (const [key, value] of Object.entries({
      ULPA_API_HOST: previous.host,
      ULPA_API_PORT: previous.port,
      ULPA_API_TOKEN: previous.token
    })) {
      if (value === undefined) delete process.env[key];
      else process.env[key] = value;
    }
  });
  const port = app.server.address().port;
  const status = await request(port, '/api/ulpa/status');
  assert.equal(status.status, 200);
  assert.deepEqual(JSON.parse(status.body), { path: '/v1/status', authenticated: true });
  const events = await request(port, '/api/ulpa/events?limit=25');
  assert.equal(events.status, 200);
  assert.deepEqual(JSON.parse(events.body), { path: '/v1/events?limit=25', authenticated: true });
  assert.equal((await request(port, '/api/ulpa/events?limit=999')).status, 400);
  assert.equal((await request(port, '/api/ulpa/status?arbitrary=1')).status, 400);
  assert.equal((await request(port, '/api/ulpa/unknown')).status, 404);
});
