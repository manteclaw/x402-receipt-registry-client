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
    def signup(namespace):  # -> (status, {..., "api_key": shown once}); 100 free records
        return _call("POST", "/v1/signup", body={"namespace": namespace})
    def _t(self, method, sub, body=None, headers=None):
        return _call(method, f"/v1/tenants/{self.ns}{sub}", self.key, body, headers)
    def record(self, **rec):  # fingerprint, settlement_hash, call_id, ts, network, resource, receipt, payer
        return self._t("POST", "/records", rec)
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
