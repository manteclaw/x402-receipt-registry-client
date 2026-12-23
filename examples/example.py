import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from registry_client import Registry

# One-time: status, body = Registry.signup("your-namespace"); save body["api_key"] (shown once)
reg = Registry(os.environ["REGISTRY_NAMESPACE"], os.environ["REGISTRY_API_KEY"])
print(reg.record(fingerprint="<payment-fingerprint>", settlement_hash="0x...", call_id="<uuid>",
                 ts="2026-12-22T00:00:00Z", network="eip155:8453", resource="/your/endpoint",
                 receipt="<base64 receipt header value>", payer="0x..."))
print(reg.used("<payment-fingerprint>"))          # replay check
print(reg.get("<call_id>", payer="0x..."))         # payer-bound retrieval
print(reg.counts())
print(reg.topup())                                 # 402 challenge; retry reg.topup(payment_signature)
