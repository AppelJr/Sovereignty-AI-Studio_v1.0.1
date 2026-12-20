(function SovereigntyULPADashboard() {
  'use strict';
  if (window.__SG_ULPA_DASHBOARD__) return;
  window.__SG_ULPA_DASHBOARD__ = true;

  var API = '/api/ulpa';
  var panel = null;
  var button = null;
  var lastState = 'NOT_CONNECTED';

  function el(tag, attrs, value) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (key) {
      if (key === 'className') node.className = attrs[key];
      else if (key === 'text') node.textContent = attrs[key];
      else node.setAttribute(key, attrs[key]);
    });
    if (value !== undefined) node.textContent = value;
    return node;
  }

  function safeValue(value) {
    return value === null || value === undefined ? 'UNKNOWN' : String(value);
  }

  function request(path) {
    var controller = new AbortController();
    var timer = setTimeout(function () { controller.abort(); }, 5000);
    return fetch(API + path, {
      method: 'GET',
      cache: 'no-store',
      credentials: 'same-origin',
      headers: { 'Accept': 'application/json' },
      signal: controller.signal
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (body) {
        if (!response.ok) throw new Error(body.reason || body.detail || ('HTTP_' + response.status));
        return body;
      });
    }).finally(function () { clearTimeout(timer); });
  }

  function statusRow(parent, label, value) {
    var row = el('div', { className: 'sg-ulpa-row' });
    row.appendChild(el('span', {}, label));
    row.appendChild(el('strong', {}, safeValue(value)));
    parent.appendChild(row);
  }

  function card(parent, label, value, detail) {
    var node = el('div', { className: 'sg-ulpa-card' });
    node.appendChild(el('small', {}, label));
    node.appendChild(el('strong', {}, safeValue(value)));
    if (detail) node.appendChild(el('span', {}, detail));
    parent.appendChild(node);
  }

  function renderEvents(target, events) {
    target.replaceChildren();
    if (!Array.isArray(events) || !events.length) {
      target.appendChild(el('p', { className: 'sg-ulpa-muted' }, 'No invocation records in the connected ledger.'));
      return;
    }
    events.forEach(function (event) {
      var row = el('div', { className: 'sg-ulpa-event' });
      var heading = el('div', { className: 'sg-ulpa-event-head' });
      heading.appendChild(el('strong', {}, (safeValue(event.provider) + ' / ' + safeValue(event.model))));
      heading.appendChild(el('span', {}, safeValue(event.evidence_status)));
      row.appendChild(heading);
      row.appendChild(el('div', { className: 'sg-ulpa-muted' },
        safeValue(event.invocation_status) + ' · ' + safeValue(event.event_type)));
      row.appendChild(el('div', { className: 'sg-ulpa-muted' },
        'Input: ' + safeValue(event.input_tokens) + ' · Output: ' + safeValue(event.output_tokens) +
        ' · Retries: ' + safeValue(event.retry_count)));
      row.appendChild(el('code', {}, 'invocation_ref: ' + safeValue(event.invocation_ref)));
      target.appendChild(row);
    });
  }

  function renderComparison(target, comparison) {
    target.replaceChildren();
    var models = comparison && Array.isArray(comparison.models) ? comparison.models : [];
    if (!models.length) {
      target.appendChild(el('p', { className: 'sg-ulpa-muted' },
        'No invocation-level records passed ULPA verification. Unknown and unverified records are excluded.'));
      return;
    }
    models.forEach(function (model) {
      var row = el('div', { className: 'sg-ulpa-event' });
      row.appendChild(el('strong', {}, model.provider + ' / ' + model.model));
      row.appendChild(el('div', { className: 'sg-ulpa-muted' },
        'Verified invocations: ' + model.verified_invocations));
      row.appendChild(el('div', { className: 'sg-ulpa-muted' },
        'Input tokens: ' + safeValue(model.complete_totals && model.complete_totals.input_tokens) +
        ' · Output tokens: ' + safeValue(model.complete_totals && model.complete_totals.output_tokens)));
      var billed = model.cost_microunits_by_currency || {};
      var currencies = Object.keys(billed);
      row.appendChild(el('div', { className: 'sg-ulpa-muted' },
        currencies.length ? 'Billed evidence (micro-units): ' +
          currencies.map(function (currency) { return currency + ' ' + billed[currency]; }).join(', ') :
          'Billed cost: UNKNOWN'));
      target.appendChild(row);
    });
    target.appendChild(el('p', { className: 'sg-ulpa-muted' },
      'Excluded records: ' + safeValue(comparison.excluded_events) +
      '. No leaderboard or savings claim is generated from unverified evidence.'));
  }

  function ensurePanel() {
    if (panel) return panel;
    var style = el('style', {});
    style.textContent = [
      '#sg-ulpa-overlay{position:fixed;inset:0;z-index:100500;background:#020811ee;display:none;align-items:flex-start;justify-content:center;padding:calc(env(safe-area-inset-top,0px) + 16px) 12px calc(env(safe-area-inset-bottom,0px) + 16px);overflow:auto;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;color:#d8e8ff}',
      '#sg-ulpa-panel{width:min(760px,100%);background:#081426;border:1px solid #1c4260;border-radius:14px;box-shadow:0 18px 70px #000b;padding:16px;max-height:100%;overflow:auto}',
      '#sg-ulpa-panel h2{margin:0;color:#00ffc8;font-size:15px;letter-spacing:1px}',
      '#sg-ulpa-panel h3{font-size:11px;color:#8bb4d8;margin:18px 0 8px;text-transform:uppercase;letter-spacing:1px}',
      '.sg-ulpa-top{display:flex;justify-content:space-between;align-items:center;gap:10px}',
      '.sg-ulpa-actions{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0}',
      '.sg-ulpa-btn{border:1px solid #275477;border-radius:8px;background:#10243a;color:#d8e8ff;padding:9px 12px;font:700 10px ui-monospace;min-height:38px}',
      '.sg-ulpa-btn.primary{color:#001b18;background:#00ffc8;border-color:#00ffc8}',
      '.sg-ulpa-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}',
      '.sg-ulpa-card{background:#0d1d31;border:1px solid #183954;border-radius:8px;padding:10px;min-width:0}',
      '.sg-ulpa-card small,.sg-ulpa-card span{display:block;color:#7998b8;font-size:9px}',
      '.sg-ulpa-card strong{display:block;font-size:12px;margin:5px 0;overflow-wrap:anywhere}',
      '.sg-ulpa-row{display:flex;justify-content:space-between;gap:10px;border-bottom:1px solid #17324a;padding:8px 0;font-size:10px}',
      '.sg-ulpa-row strong{color:#00ffc8;text-align:right}',
      '.sg-ulpa-event{background:#0b1a2b;border:1px solid #183954;border-radius:8px;padding:10px;margin:7px 0;overflow-wrap:anywhere}',
      '.sg-ulpa-event-head{display:flex;justify-content:space-between;gap:8px;font-size:10px}',
      '.sg-ulpa-event-head span{color:#ffbf69}',
      '.sg-ulpa-event code{display:block;color:#6f91b4;font-size:8px;margin-top:6px;overflow-wrap:anywhere}',
      '.sg-ulpa-muted{color:#7892ad;font-size:9px;line-height:1.5}',
      '.sg-ulpa-link{color:#00ffc8;font-size:10px}',
      '@media(min-width:600px){.sg-ulpa-grid{grid-template-columns:repeat(4,minmax(0,1fr))}}'
    ].join('');
    document.head.appendChild(style);

    panel = el('div', { id: 'sg-ulpa-overlay', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Universal Loss Prevention Audit' });
    var box = el('section', { id: 'sg-ulpa-panel' });
    var top = el('div', { className: 'sg-ulpa-top' });
    top.appendChild(el('h2', {}, 'UNIVERSAL LOSS PREVENTION AUDIT'));
    var close = el('button', { className: 'sg-ulpa-btn', type: 'button', text: 'CLOSE' });
    close.addEventListener('click', closePanel);
    top.appendChild(close);
    box.appendChild(top);
    var meta = el('p', { className: 'sg-ulpa-muted' },
      'Canonical ULPA accounting · metadata only · read-only dashboard projection');
    box.appendChild(meta);
    var actions = el('div', { className: 'sg-ulpa-actions' });
    var refresh = el('button', { className: 'sg-ulpa-btn primary', type: 'button', text: 'REFRESH EVIDENCE' });
    refresh.addEventListener('click', load);
    actions.appendChild(refresh);
    var repoLink = el('a', { className: 'sg-ulpa-link', href: 'https://github.com/AppelJr/AI-SI-Universal-Loss-Prevention-Audit', target: '_blank', rel: 'noopener noreferrer' }, 'ULPA SOURCE REPOSITORY ↗');
    actions.appendChild(repoLink);
    box.appendChild(actions);
    box.appendChild(el('div', { id: 'sg-ulpa-connection', className: 'sg-ulpa-grid' }));
    box.appendChild(el('h3', {}, 'Service and evidence gates'));
    box.appendChild(el('div', { id: 'sg-ulpa-gates' }));
    box.appendChild(el('h3', {}, 'Verified invocation comparison'));
    box.appendChild(el('div', { id: 'sg-ulpa-comparison' }));
    box.appendChild(el('h3', {}, 'Recent metadata-only events'));
    box.appendChild(el('div', { id: 'sg-ulpa-events' }));
    box.appendChild(el('p', { className: 'sg-ulpa-muted' },
      'Privacy: prompts, completions, payloads, credentials, and raw provider responses are not displayed or retained by this view. List-price estimates are not billed costs. Hash-chain validity is not signer authentication.'));
    panel.appendChild(box);
    panel.addEventListener('click', function (event) { if (event.target === panel) closePanel(); });
    document.body.appendChild(panel);
    return panel;
  }

  function openPanel() {
    ensurePanel().style.display = 'flex';
    load();
  }

  function closePanel() {
    if (panel) panel.style.display = 'none';
  }

  function load() {
    var root = ensurePanel();
    var conn = root.querySelector('#sg-ulpa-connection');
    var gates = root.querySelector('#sg-ulpa-gates');
    var comparisonNode = root.querySelector('#sg-ulpa-comparison');
    var eventsNode = root.querySelector('#sg-ulpa-events');
    conn.replaceChildren(el('p', { className: 'sg-ulpa-muted' }, 'Reading ULPA service…'));
    Promise.all([
      request('/status'),
      request('/ledger'),
      request('/comparison'),
      request('/events?limit=30')
    ]).then(function (results) {
      var status = results[0], ledger = results[1], comparison = results[2], events = results[3];
      lastState = status.state || 'UNKNOWN';
      conn.replaceChildren();
      card(conn, 'API SERVICE', status.state, 'Canonical ULPA HTTP API');
      card(conn, 'LEDGER INTEGRITY', ledger.integrity, ledger.entries + ' records');
      card(conn, 'VERIFIED INVOCATIONS', comparison.verified_invocations, 'Five-dimension verification only');
      card(conn, 'EXCLUDED EVENTS', comparison.excluded_events, 'Not counted as verified');
      gates.replaceChildren();
      statusRow(gates, 'Runtime recorder', status.runtime_recorder);
      statusRow(gates, 'Provider adapters', status.provider_adapters);
      statusRow(gates, 'Billing reconciliation', status.billing_reconciliation);
      statusRow(gates, 'Signed SCAR', status.signed_scar);
      statusRow(gates, 'Production certification', status.production_certification);
      renderComparison(comparisonNode, comparison);
      renderEvents(eventsNode, events.events);
      if (button) button.textContent = 'ULPA · ' + (ledger.integrity === 'VALID' ? 'VALID' : ledger.integrity);
    }).catch(function (error) {
      lastState = 'NOT_CONNECTED';
      conn.replaceChildren();
      card(conn, 'API SERVICE', 'NOT_CONNECTED', error.message || 'ULPA API unavailable');
      card(conn, 'LEDGER INTEGRITY', 'NOT_RUN', 'No connected ledger evidence');
      gates.replaceChildren();
      statusRow(gates, 'Provider adapters', 'NOT_CONNECTED');
      statusRow(gates, 'Billing reconciliation', 'NOT_RUN');
      statusRow(gates, 'Signed SCAR', 'NOT_RUN');
      comparisonNode.replaceChildren(el('p', { className: 'sg-ulpa-muted' }, 'No verified comparison available.'));
      eventsNode.replaceChildren(el('p', { className: 'sg-ulpa-muted' }, 'No connected event stream.'));
      if (button) button.textContent = 'ULPA · OFFLINE';
    });
  }

  function install() {
    if (button || !document.body) return;
    var bar = document.getElementById('sg-bottom-bar');
    if (bar) {
      button = el('button', { id: 'sgb-ulpa', className: 'sg-bar-btn', type: 'button', title: 'Universal Loss Prevention Audit' }, 'ULPA · CHECK');
      button.addEventListener('click', openPanel);
      var ping = bar.querySelector('button[title*="PING"],button[onclick*="BRIDGE.health"]');
      if (ping && ping.parentNode) ping.parentNode.insertBefore(button, ping.nextSibling);
      else bar.appendChild(button);
    } else {
      button = el('button', { id: 'sgb-ulpa', className: 'sg-ulpa-btn primary', type: 'button' }, 'ULPA');
      button.style.cssText = 'position:fixed;right:12px;bottom:calc(env(safe-area-inset-bottom,0px) + 56px);z-index:100000';
      button.addEventListener('click', openPanel);
      document.body.appendChild(button);
    }
    ensurePanel();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', install, { once: true });
  else install();
  setTimeout(install, 1200);
  window.SovereigntyULPA = Object.freeze({ open: openPanel, refresh: load, state: function () { return lastState; } });
})();
