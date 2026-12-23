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
  static signup(namespace) { return call("POST", "/v1/signup", null, { namespace }); } // api_key shown once; 100 free
  t(method, sub, body, headers) { return call(method, `/v1/tenants/${this.ns}${sub}`, this.key, body, headers); }
  record(rec) { return this.t("POST", "/records", rec); } // {fingerprint,settlement_hash,call_id,ts,network,resource,receipt,payer}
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
