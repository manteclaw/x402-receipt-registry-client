#!/usr/bin/env python3
"""Receipt-key quickstart: generate -> register -> sign/file -> verify.

For tenants who already have a namespace + API key (and maybe records
landing) but no registered receipt key yet. Until you register one,
nobody can publicly verify your receipts against your namespace:
POST /public/tenants/<ns>/verify answers {"valid": false,
"reason": "no_registered_keys"}.

Stdlib only, like the client. The Ed25519 signer below is a compact
pure-Python RFC 8032 implementation so this runs anywhere with no
installs; in production you may prefer a vetted library (PyNaCl,
cryptography) — the wire format is identical either way.

Usage:
  REGISTRY_NAMESPACE=your-namespace REGISTRY_API_KEY=mcr_live_... \
      python3 examples/receipt-key-quickstart.py

Optional env:
  KEY_ID            key_id to register (default "receipt-key-1";
                    1-64 chars: letters, digits, dot, underscore, hyphen)
  RECEIPT_SEED_B64  base64 of your existing 32-byte Ed25519 seed, to
                    reuse a key instead of generating a new one

WARNING: without RECEIPT_SEED_B64 this generates a FRESH key and
re-registering the same KEY_ID replaces the old public key — receipts
signed with the previous private key will then fail verification.
Save the printed seed somewhere safe (it IS your signing key; anyone
holding it can issue receipts as you). Up to 5 key_ids per namespace,
so rotate by registering a new key_id, not by overwriting.
"""
import base64, hashlib, json, os, sys, uuid
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from registry_client import Registry

# --- Ed25519 signing (RFC 8032, pure Python, stdlib only) ---
_p = 2**255 - 19
_q = 2**252 + 27742317777372353535851937790883648493  # group order L
_d = -121665 * pow(121666, _p - 2, _p) % _p
_I = pow(2, (_p - 1) // 4, _p)

def _xrecover(y):
    xx = (y * y - 1) * pow(_d * y * y + 1, _p - 2, _p) % _p
    x = pow(xx, (_p + 3) // 8, _p)
    if (x * x - xx) % _p != 0:
        x = x * _I % _p
    if x % 2 != 0:
        x = _p - x
    return x

_By = 4 * pow(5, _p - 2, _p) % _p
_B = [_xrecover(_By), _By]

def _edwards(P, Q):
    x1, y1 = P; x2, y2 = Q
    t = _d * x1 * x2 * y1 * y2 % _p
    return [(x1 * y2 + x2 * y1) * pow(1 + t, _p - 2, _p) % _p,
            (y1 * y2 + x1 * x2) * pow(1 - t, _p - 2, _p) % _p]

def _scalarmult(P, e):
    if e == 0:
        return [0, 1]
    Q = _scalarmult(P, e // 2)
    Q = _edwards(Q, Q)
    if e & 1:
        Q = _edwards(Q, P)
    return Q

def _encodeint(y):
    return y.to_bytes(32, "little")

def _encodepoint(P):
    x, y = P
    bits = [(y >> i) & 1 for i in range(255)] + [x & 1]
    return bytes(sum(bits[i * 8 + j] << j for j in range(8))
                 for i in range(32))

def _hint(m):
    h = hashlib.sha512(m).digest()
    return int.from_bytes(h, "little")

def _secret_expand(seed):
    h = hashlib.sha512(seed).digest()
    a = 2**254 + sum(2**i * ((h[i // 8] >> (i % 8)) & 1)
                      for i in range(3, 254))
    return a, h[32:]

def public_key(seed):
    """32-byte seed -> raw 32-byte Ed25519 public key."""
    a, _ = _secret_expand(seed)
    return _encodepoint(_scalarmult(_B, a))

def sign(seed, message):
    """32-byte seed + message bytes -> 64-byte Ed25519 signature."""
    a, prefix = _secret_expand(seed)
    pub = _encodepoint(_scalarmult(_B, a))
    r = _hint(prefix + message) % _q
    R = _encodepoint(_scalarmult(_B, r))
    S = (r + _hint(R + pub + message) * a) % _q
    return R + _encodeint(S)

# --- Receipt canonical form (must match the registry verifier) ---
def canonical(receipt):
    """Bytes that get signed: the receipt JSON without `signature`.
    Version 2 signs field order as-is; any other version (this
    quickstart uses 1) signs recursively key-sorted JSON, which
    survives re-serialization by intermediaries. Prefer sorted."""
    unsigned = {k: v for k, v in receipt.items() if k != "signature"}
    return json.dumps(unsigned, separators=(",", ":"),
                      ensure_ascii=False,
                      sort_keys=receipt.get("version") != 2).encode()

def sign_receipt(seed, receipt):
    receipt = dict(receipt)
    receipt["signature"] = base64.b64encode(
        sign(seed, canonical(receipt))).decode()
    return receipt

def main():
    ns = os.environ.get("REGISTRY_NAMESPACE", "")
    api_key = os.environ.get("REGISTRY_API_KEY", "")
    if not ns or not api_key:
        print(__doc__)
        return 2
    key_id = os.environ.get("KEY_ID", "receipt-key-1")
    reg = Registry(ns, api_key)

    # 1. Generate (or reuse) your Ed25519 signing key. The seed never
    #    leaves your machine; only the public half is registered.
    seed_b64 = os.environ.get("RECEIPT_SEED_B64", "")
    if seed_b64:
        seed = base64.b64decode(seed_b64)
        assert len(seed) == 32, "RECEIPT_SEED_B64 must decode to 32 bytes"
        print("1. Reusing seed from RECEIPT_SEED_B64")
    else:
        seed = os.urandom(32)
        print("1. Generated a new Ed25519 key.")
        print("   SAVE THIS SEED (your signing key, shown once):")
        print("   RECEIPT_SEED_B64=" + base64.b64encode(seed).decode())
    pub_b64 = base64.b64encode(public_key(seed)).decode()
    print("   public_key:", pub_b64)

    # 2. Register the public key against your namespace.
    status, body = reg.register_key(key_id, pub_b64)
    print("2. register_key ->", status, body)
    if status != 200:
        return 1

    # 3. Build + sign a receipt, then file it as a record. In real
    #    use every field except call_id/ts is a placeholder for the
    #    settled payment's data; the registry signs nothing for you
    #    and any extra fields you add are covered by the signature.
    call_id = str(uuid.uuid4())
    receipt = sign_receipt(seed, {
        "version": 1,
        "key_id": key_id,
        "namespace": ns,
        "call_id": call_id,
        "settlement_hash": "0x" + "00" * 32,   # your tx hash
        "network": "eip155:8453",
        "resource": "/your/endpoint",
        "payer": "0x0000000000000000000000000000000000000000",
        "amount": "10000",                     # atomic units, as string
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    receipt_b64 = base64.b64encode(
        json.dumps(receipt).encode()).decode()  # header-style value
    status, body = reg.record(
        fingerprint="quickstart-" + uuid.uuid4().hex,
        settlement_hash=receipt["settlement_hash"], call_id=call_id,
        ts=receipt["ts"], network=receipt["network"],
        resource=receipt["resource"], receipt=receipt_b64,
        payer=receipt["payer"])
    print("3. record ->", status, body)
    if status != 200:
        return 1

    # 4. Verify publicly — no API key; this is what your buyers run.
    status, body = reg.verify(receipt_b64)
    print("4. verify ->", status, body)
    if not body.get("valid"):
        print("   FAILED: receipt did not verify")
        return 1

    # 5. Tamper check: any altered field must fail verification.
    forged = dict(receipt, resource="/free/endpoint")
    status, body = reg.verify(forged)
    print("5. verify(tampered) ->", status, body)
    if body.get("valid"):
        print("   FAILED: tampered receipt verified")
        return 1

    print("OK: key registered, receipt filed and publicly verifiable "
          f"at POST /public/tenants/{ns}/verify")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
