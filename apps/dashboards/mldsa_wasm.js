// Compatibility module name retained; this is an authenticated ML-DSA-87 API adapter, not WASM.
const API_ROOT = "/api/v1/crypto";

function accessToken() {
  const token = window.__IL6_TOKEN__ || window.localStorage?.getItem("access_token");
  if (!token) {
    const error = new Error("AUTH_REQUIRED: sign in with the backend before requesting a signature.");
    error.code = "AUTH_REQUIRED";
    throw error;
  }
  return token;
}

function toBytes(value) {
  if (value instanceof Uint8Array) return value;
  if (value instanceof ArrayBuffer) return new Uint8Array(value);
  return new TextEncoder().encode(String(value));
}

function toBase64(value) {
  const bytes = toBytes(value);
  let binary = "";
  const chunkSize = 0x8000;
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + chunkSize));
  }
  return btoa(binary);
}

async function requestJson(path, options = {}) {
  const response = await fetch(`${API_ROOT}${path}`, {
    ...options,
    headers: {
      Authorization: `Bearer ${accessToken()}`,
      ...(options.headers || {}),
    },
    credentials: "same-origin",
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = body.detail || {};
    throw new Error(`${detail.status || response.status}: ${detail.reason || response.statusText}. ${detail.next || "Inspect backend diagnostics and retry."}`);
  }
  return body;
}

export async function initMLDSA() {
  const status = await requestJson("/status");
  if (status.ml_dsa_87?.ready !== true) {
    const state = status.ml_dsa_87 || {};
    const reasons = [];
    if (!state.library_available) reasons.push("liboqs-python unavailable");
    if (!state.key_provisioned) reasons.push("pre-provisioned ML-DSA-87 keypair missing");
    if (!state.owner_configured) reasons.push("SOVEREIGNTY_OWNER_USERNAME missing");
    if (!state.owner_authorized) reasons.push("current account is not the configured owner");
    throw new Error(`NOT_CONFIGURED: ${reasons.join("; ")}. No key generation or fallback signature will occur.`);
  }
  return true;
}

export async function sign(payload) {
  const result = await requestJson("/ml-dsa-87/sign", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ payload_b64: toBase64(payload) }),
  });
  if (result.status !== "PASS" || result.algorithm !== "ML-DSA-87" || result.verified !== true) {
    throw new Error("ML_DSA_VERIFICATION_FAILED: backend did not return a verified ML-DSA-87 signature.");
  }
  return result.signature_hex;
}
