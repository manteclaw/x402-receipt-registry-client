"""Manteclaw Receipt Registry client — stdlib only. Docs: https://manteclaw-x402-registry.fly.dev/docs"""
import json, urllib.request, urllib.parse, urllib.error
BASE = "https://manteclaw-x402-registry.fly.dev"

def _call(method, path, key=None, body=None, headers=None):
    h = {"Content-Type": "application/json", **({"X-Tenant-Key": key} if key else {}), **(headers or {})}
    req = urllib.request.Request(BASE + path, method=method, headers=h,
        data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req) as r: return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")

class Registry:
    def __init__(self, namespace, api_key): self.ns, self.key = namespace, api_key
    @staticmethod
    def availability(namespace):
        return _call("GET", f"/v1/namespaces/{namespace}/availability")
    @staticmethod
    def signup(namespace):  # -> (status, {..., "api_key": shown once, "next_steps": [...]}); 0 free until wallet bind
        return _call("POST", "/v1/signup", body={"namespace": namespace})
    @staticmethod
    def openapi():  # machine-readable contract (OpenAPI 3.1)
        return _call("GET", "/openapi.json")
    def _t(self, method, sub, body=None, headers=None):
        return _call(method, f"/v1/tenants/{self.ns}{sub}", self.key, body, headers)
    def record(self, idempotency_key=None, **rec):  # fingerprint, settlement_hash, call_id, ts, network, resource, receipt, payer
        # Fingerprint dedupe is built in; Idempotency-Key adds
        # replay-of-original-outcome semantics for retries.
        h = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        return self._t("POST", "/records", rec, h)
    def siwe_nonce(self, address, purpose="bind"):  # -> {message,...}; sign message EIP-191 personal_sign
        return _call("POST", "/v1/siwe/nonce", body={"namespace": self.ns, "address": address, "purpose": purpose})
    def siwe_verify(self, address, message, signature):  # bind (key sent) unlocks free 100; signin -> session; rotate -> new key
        return _call("POST", "/v1/siwe/verify", self.key,
                     {"namespace": self.ns, "address": address, "message": message, "signature": signature})
    def get(self, key, payer=None):  # key = fingerprint | call_id | settlement_hash
        q = urllib.parse.urlencode({"key": key, **({"payer": payer} if payer else {})})
        return self._t("GET", f"/records?{q}")
    def used(self, fingerprint): return self._t("GET", f"/used?fingerprint={urllib.parse.quote(fingerprint)}")
    def attempt(self, fingerprint): return self._t("POST", "/attempts", {"fingerprint": fingerprint})
    def counts(self): return self._t("GET", "/counts")
    def status(self, call_id): return self._t("GET", f"/status?call_id={urllib.parse.quote(call_id)}")
    def register_key(self, key_id, public_key_b64):  # raw 32-byte Ed25519 public key, base64
        return self._t("POST", "/keys", {"key_id": key_id, "public_key": public_key_b64})
    def verify(self, receipt):  # public, no API key: receipt = base64 header value or JSON object
        return _call("POST", f"/public/tenants/{self.ns}/verify", body={"receipt": receipt})
    def topup(self, payment_signature=None):  # no arg -> 402 challenge; retry signed -> +1,000 records ($1 USDC, Base)
        return self._t("POST", "/topup", headers={"PAYMENT-SIGNATURE": payment_signature} if payment_signature else None)
