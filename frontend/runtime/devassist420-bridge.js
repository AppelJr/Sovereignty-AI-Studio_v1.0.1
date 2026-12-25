(function () {
  "use strict";

  const ROOT = "/api/devassist420";
  const PROTOCOL = "devassist420-live-v2";
  const ALLOWED_STATES = new Set(["AUTHORIZED", "DENY", "REQUIRE_APPROVAL", "YANK", "BLOCKED", "UNAVAILABLE"]);

  function resolveBase(value) {
    const candidate = value || window.SOVEREIGN_DEVASSIST420_BASE || "";
    return String(candidate).replace(/\/+$/, "");
  }

  function normalizeRequest(input) {
    const value = input && typeof input === "object" ? input : {};
    const requestId = typeof value.request_id === "string" ? value.request_id.trim() : "";
    return {
      request_id: requestId,
      action: String(value.action || "chat"),
      prefer: value.prefer === "external" ? "external" : "local",
      provider: String(value.provider || "local"),
      required_permission: String(value.required_permission || "ai.inference"),
      text: String(value.text || "")
    };
  }

  function stableJson(value) {
    if (value === null || typeof value !== "object") return JSON.stringify(value);
    if (Array.isArray(value)) return "[" + value.map((item) => item === undefined ? "null" : stableJson(item)).join(",") + "]";
    const keys = Object.keys(value).filter((key) => value[key] !== undefined).sort();
    return "{" + keys.map((key) => JSON.stringify(key) + ":" + stableJson(value[key])).join(",") + "}";
  }

  function sameJson(left, right) {
    return stableJson(left) === stableJson(right);
  }

  function gateOneFields(context, expected) {
    if (!context || typeof context !== "object" || !context.receipt ||
        !context.task_envelope || !context.task_payload ||
        typeof context.task_id !== "string" ||
        typeof context.task_digest !== "string" ||
        !/^[0-9a-f]{128}$/.test(context.task_digest)) {
      throw new Error("GATEONE_AUTHORIZATION_REQUIRED");
    }
    const envelope = context.task_envelope;
    const payload = context.task_payload;
    if (envelope.schema_version !== "sovereignty.genesis.task-envelope.v3" ||
        envelope.hash_algorithm !== "BLAKE3-512" ||
        envelope.signature_algorithm !== "ML-DSA-87" ||
        envelope.envelope_id !== context.task_id ||
        envelope.digest !== context.task_digest ||
        envelope.intent !== expected.operation ||
        envelope.target !== expected.target ||
        !Array.isArray(envelope.constraints && envelope.constraints.scope) ||
        envelope.constraints.scope.length !== 1 ||
        envelope.constraints.scope[0] !== expected.scope ||
        payload.operation !== expected.operation ||
        payload.target !== expected.target ||
        payload.capability_id !== expected.capabilityId ||
        payload.scope !== expected.scope ||
        !sameJson(payload.input, expected.input)) {
      throw new Error("GATEONE_TASK_BINDING_INVALID");
    }
    return {
      task_id: context.task_id,
      task_digest: context.task_digest,
      task_envelope: envelope,
      task_payload: payload,
      gateone_receipt: context.receipt
    };
  }

  async function post(url, body, options) {
    const ownerSession = options && options.ownerSession;
    if (!ownerSession || typeof ownerSession !== "string") {
      throw new Error("OWNER_SESSION_REQUIRED");
    }
    const base = resolveBase(options && options.baseUrl);
    const response = await fetch(base + url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Sovereignty-Owner-Session": ownerSession,
        "X-Sovereignty-Protocol": PROTOCOL
      },
      body: JSON.stringify(body)
    });
    const result = await response.json();
    if (!response.ok) {
      const error = new Error(result.reason || "DEVASSIST420_REQUEST_DENIED");
      error.status = response.status;
      error.result = result;
      throw error;
    }
    if (!result || !ALLOWED_STATES.has(result.state) && result.state !== "UPDATED") {
      throw new Error("DEVASSIST420_RESPONSE_INVALID");
    }
    return result;
  }

  function createBridge(defaults) {
    const config = defaults || {};
    return Object.freeze({
      normalizeRequest,

      async requestCapability(input, options) {
        const request = normalizeRequest(input);
        if (!request.request_id) {
          return { state: "REQUIRE_APPROVAL", reason: "REQUEST_ID_REQUIRED_FOR_GATEONE_BINDING" };
        }
        const gateone = gateOneFields(options && options.gateoneAuthorization, {
          operation: "ai.inference",
          target: "devassist420://inference",
          capabilityId: "ai.inference",
          scope: "ai.inference",
          input: request
        });
        return post(ROOT + "/authorize", Object.assign({}, request, gateone), Object.assign({}, config, options));
      },

      async executeAuthorized(authorization, input, options) {
        if (!authorization || authorization.state !== "AUTHORIZED" ||
            typeof authorization.capability_id !== "string" ||
            typeof authorization.gateone_authorization_id !== "string" ||
            typeof authorization.gateone_task_id !== "string" ||
            typeof authorization.gateone_task_digest !== "string") {
          throw new Error("VALID_AUTHORIZATION_REQUIRED");
        }
        const request = normalizeRequest(input);
        return post(ROOT + "/execute", {
          request,
          capability_id: authorization.capability_id,
          session_id: authorization.session_id,
          epoch: authorization.epoch,
          gateone_authorization_id: authorization.gateone_authorization_id,
          task_id: authorization.gateone_task_id,
          task_digest: authorization.gateone_task_digest
        }, Object.assign({}, config, options));
      },

      async executeLocalTool(tool, args, requestId, options) {
        const request_id = typeof requestId === "string" ? requestId.trim() : "";
        if (!request_id) throw new Error("REQUEST_ID_REQUIRED_FOR_GATEONE_BINDING");
        const toolName = String(tool || "");
        const safeArgs = args && typeof args === "object" && !Array.isArray(args) ? args : {};
        const gateone = gateOneFields(options && options.gateoneAuthorization, {
          operation: "local.tool.execute",
          target: "devassist420://local-tool/" + toolName,
          capabilityId: "local.tool.execute",
          scope: "local.tool.execute",
          input: { tool: toolName, args: safeArgs, request_id }
        });
        return post(ROOT + "/tools/execute", {
          tool: toolName, args: safeArgs, request_id, ...gateone
        }, Object.assign({}, config, options));
      },

      async getProviderPolicy(options) {
        const ownerSession = (options && options.ownerSession) || config.ownerSession;
        const base = resolveBase((options && options.baseUrl) || config.baseUrl);
        const response = await fetch(base + ROOT + "/provider-policy", {
          headers: {
            "X-Sovereignty-Owner-Session": ownerSession || "",
            "X-Sovereignty-Protocol": PROTOCOL
          }
        });
        const result = await response.json();
        if (!response.ok || !result || result.state !== "VALID") {
          throw new Error("PROVIDER_POLICY_UNAVAILABLE");
        }
        return result.policy;
      },

      async updateProviderPolicy(policy, options) {
        const gateone = gateOneFields(options && options.gateoneAuthorization, {
          operation: "provider.policy.write",
          target: "devassist420://provider-policy",
          capabilityId: "provider.policy.write",
          scope: "provider.policy.write",
          input: { policy }
        });
        return post(ROOT + "/provider-policy", { policy, ...gateone }, Object.assign({}, config, options));
      }
    });
  }

  window.SovereignDevAssist420 = createBridge(window.SOVEREIGN_DEVASSIST420_CONFIG);
})();
