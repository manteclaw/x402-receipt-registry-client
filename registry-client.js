// Manteclaw Receipt Registry client — fetch only (Node 18+ / browsers; keep the key server-side).
// Docs: https://manteclaw-x402-registry.fly.dev/docs
const BASE = "https://manteclaw-x402-registry.fly.dev";
async function call(method, path, key, body, headers = {}) {
  const r = await fetch(BASE + path, { method,
    headers: { "Content-Type": "application/json", ...(key && { "X-Tenant-Key": key }), ...headers },
    body: body === undefined ? undefined : JSON.stringify(body) });
  return { status: r.status, body: await r.json().catch(() => ({})) };
}
export class Registry {
  constructor(namespace, apiKey) { this.ns = namespace; this.key = apiKey; }
  static availability(namespace) { return call("GET", `/v1/namespaces/${namespace}/availability`, null); }
  static signup(namespace) { return call("POST", "/v1/signup", null, { namespace }); } // api_key shown once; 0 free until wallet bind
  static openapi() { return call("GET", "/openapi.json", null); } // OpenAPI 3.1 contract
  t(method, sub, body, headers) { return call(method, `/v1/tenants/${this.ns}${sub}`, this.key, body, headers); }
  record(rec, idempotencyKey) { return this.t("POST", "/records", rec,
    idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {}); } // fingerprint dedupe built in
  siweNonce(address, purpose = "bind") { return call("POST", "/v1/siwe/nonce", null,
    { namespace: this.ns, address, purpose }); } // sign returned message (EIP-191 personal_sign)
  siweVerify(address, message, signature) { return call("POST", "/v1/siwe/verify", this.key,
    { namespace: this.ns, address, message, signature }); } // bind unlocks free 100; signin -> session; rotate -> new key
  get(key, payer) { const q = new URLSearchParams({ key, ...(payer && { payer }) }); return this.t("GET", `/records?${q}`); }
  used(fingerprint) { return this.t("GET", `/used?fingerprint=${encodeURIComponent(fingerprint)}`); }
  attempt(fingerprint) { return this.t("POST", "/attempts", { fingerprint }); }
  counts() { return this.t("GET", "/counts"); }
  status(callId) { return this.t("GET", `/status?call_id=${encodeURIComponent(callId)}`); }
  registerKey(keyId, publicKeyB64) { return this.t("POST", "/keys", { key_id: keyId, public_key: publicKeyB64 }); }
  verify(receipt) { return call("POST", `/public/tenants/${this.ns}/verify`, null, { receipt }); } // public, no key
  topup(paymentSignature) { return this.t("POST", "/topup", undefined,
    paymentSignature ? { "PAYMENT-SIGNATURE": paymentSignature } : {}); } // no arg -> 402; signed -> +1,000 ($1 USDC Base)
}
