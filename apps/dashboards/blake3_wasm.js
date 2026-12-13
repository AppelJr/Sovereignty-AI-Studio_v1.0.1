// Compatibility module name retained; this is a local authenticated API adapter, not WASM.
const API_ROOT = "/api/v1/crypto";

function accessToken() {
  const token = window.__IL6_TOKEN__ || window.localStorage?.getItem("access_token");
  if (!token) {
    const error = new Error("AUTH_REQUIRED: sign in with the backend before using BLAKE3.");
    error.code = "AUTH_REQUIRED";
    throw error;
  }
  return token;
}

function toBase64(value) {
  const bytes = value instanceof Uint8Array ? value : new Uint8Array(value);
  let binary = "";
  const chunkSize = 0x8000;
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + chunkSize));
  }
  return btoa(binary);
}

function fromHex(hex) {
  if (typeof hex !== "string" || hex.length % 2 !== 0 || !/^[0-9a-f]+$/i.test(hex)) {
    throw new Error("BLAKE3_RESPONSE_INVALID: backend returned a malformed digest.");
  }
  const output = new Uint8Array(hex.length / 2);
  for (let i = 0; i < output.length; i += 1) {
    output[i] = Number.parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  }
  return output;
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

export async function initBLAKE3() {
  const status = await requestJson("/status");
  if (status.blake3?.available !== true) {
    throw new Error("NOT_CONFIGURED: the backend has no real BLAKE3 implementation; no substitute hash will be used.");
  }
  return true;
}

export async function hash(value) {
  const payload = value instanceof Uint8Array ? value : new Uint8Array(value);
  const result = await requestJson("/blake3/hash", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ payload_b64: toBase64(payload) }),
  });
  if (result.algorithm !== "BLAKE3") {
    throw new Error("CRYPTO_ALGORITHM_MISMATCH: backend did not return BLAKE3.");
  }
  return fromHex(result.digest_hex);
}

export default initBLAKE3;
