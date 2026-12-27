# x402 Receipt Registry Client

## Signed receipts your buyers can verify — hosted.

Your x402 service signs an Ed25519 receipt for every settled call. The
Manteclaw Receipt Registry stores the settlement records so retrieval, replay
checks and counts work across all your machines — and anyone can verify a
receipt against your registered public key, no account needed.

**Free beta: 100 records** once you bind a wallet (SIWE, one claim per
wallet). Then **$1.00 USDC per 1,000 records**, topped up over x402 — the
same rail you already sell on. No card, no subscription, no sales call.

1. Claim a namespace (API key shown once). 2. Bind your wallet, unlock 100
free records. 3. Register your receipt public key. 4. File a record per
settled call; verify publicly at `/public/tenants/<you>/verify`.

Dependency-free Python and JavaScript clients; OpenAPI 3.1; idempotency keys
and rate limits included.

Start: [interactive signup](https://manteclaw-x402-registry.fly.dev/signup) ·
[full API docs](https://manteclaw-x402-registry.fly.dev/docs)

Copy-paste clients for the [Manteclaw Receipt Registry](https://manteclaw-x402-registry.fly.dev/docs) —
hosted settlement registry for x402 services.

No dependencies: Python stdlib only, JavaScript `fetch` only (Node 18+).

## Get a namespace + API key

```python
from registry_client import Registry
status, body = Registry.signup("your-namespace")   # 3-32 chars: lowercase, digits, hyphens
api_key = body["api_key"]                          # shown ONCE — only its SHA-256 hash is stored
```

```js
import { Registry } from "./registry-client.js";
const { body } = await Registry.signup("your-namespace");
const apiKey = body.api_key;                       // shown ONCE
```

## Receipt signing key quickstart

Already have a namespace (maybe records landing) but no receipt key? Then nobody can
publicly verify your receipts yet — `POST /public/tenants/<ns>/verify` answers
`{"valid": false, "reason": "no_registered_keys"}`. Fix it in one run — generate an
Ed25519 key, register the public half, sign + file a receipt, verify it publicly
(including a tamper check that must fail):

```bash
REGISTRY_NAMESPACE=your-namespace REGISTRY_API_KEY=mcr_live_... \
    python3 examples/receipt-key-quickstart.py
# or: node examples/receipt-key-quickstart.mjs   (Node 18+, built-in crypto)
```

Both are dependency-free (the Python one carries a compact pure-Python RFC 8032
signer; swap in PyNaCl/`cryptography` in production if you prefer — same wire format).
The run prints your seed once: save it, it **is** your signing key, and only the
public key ever leaves your machine. Reuse it later with `RECEIPT_SEED_B64=...`;
without that, each run generates a fresh key and re-registering the same `KEY_ID`
(default `receipt-key-1`) replaces the old public key, so receipts signed with the
previous private key stop verifying. Rotate by registering a new `key_id` (up to 5
per namespace), then revoke the old one:
`DELETE /v1/tenants/<ns>/keys?key_id=<id>` with your tenant key. Anyone can list your
registered keys at `GET /public/tenants/<ns>/keys`.

Signed form: the receipt JSON without `signature`. Version 2 signs field order as-is;
any other version (the quickstart uses `1`) signs recursively key-sorted JSON, which
survives re-serialization — prefer sorted. Include `key_id` and `call_id` in the
receipt: `key_id` selects the registered key, and a valid verdict then also reports
`stored_in_registry` for that `call_id`. A valid verdict proves the receipt came from
your registered key and is unaltered; check `settlement_hash` on-chain for the payment.

## Use it

```python
reg = Registry("your-namespace", api_key)
reg.record(fingerprint="<payment-fingerprint>", settlement_hash="0x...", call_id="<uuid>",
           ts="2026-12-22T00:00:00Z", network="eip155:8453", resource="/your/endpoint",
           receipt="<base64 receipt header value>", payer="0x...")
reg.used("<payment-fingerprint>")        # replay check -> {"used": true/false}
reg.get("<call_id>", payer="0x...")      # payer-bound retrieval (call_id alone never releases a receipt)
reg.status("<call_id>")                  # minimal settlement status, no receipt/payer
reg.counts()                             # exercised/settled/receipts per window + allowance
reg.attempt("<payment-fingerprint>")     # note a first presentation for exercised counts
reg.register_key("your-key-1", "<base64 raw 32-byte Ed25519 public key>")
reg.verify("<base64 receipt>")           # public — anyone can verify, no API key
reg.topup()                              # -> 402 x402 challenge ($1 USDC, Base, +1,000 records)
reg.topup(payment_signature)             # retry signed with any x402 client
# API-first wallet bind (unlocks the free 100, no browser):
_, n = reg.siwe_nonce("0xYourWallet", "bind")   # sign n["message"] via EIP-191 personal_sign
reg.siwe_verify("0xYourWallet", n["message"], signature)
reg.record(idempotency_key="unique-per-write", fingerprint="...", ...)  # safe retries
Registry.openapi()                       # OpenAPI 3.1 spec
```

JavaScript mirrors this exactly: `record/get/used/attempt/counts/status/registerKey/verify/topup`
plus `availability/signup/openapi` statics and `siweNonce/siweVerify`,
returning `{status, body}` (Python returns `(status, body)` tuples). See `examples/`.

Re-recording the same `fingerprint` is a no-op (`stored: false`, no allowance consumed).
Optional `Idempotency-Key` on record writes: same key + identical body replays the original
outcome (`idempotent_replay: true`), same key + different body is `409`, and a quota `402`
does not consume the key. Rate limits: tenant reads 120/min, writes 60/min, top-up 60/min
(separate bucket) per namespace; public 120/min per IP; SIWE 60/hour per IP; signups 3/day
per IP. `429` responses carry `Retry-After` + `X-RateLimit-*` headers (also on successes).
Machine-readable contract: https://manteclaw-x402-registry.fly.dev/openapi.json Treat the API key like a
password — server-side only, never in client-side code. If the registry is unreachable, fall
back to your local registry; on-chain single-use payments still refuse a second settlement.

## Settlement safety docs

- [Payout gate](docs/payout-gate.md) — EIP-3009 settlement verification
  checklist: gate any payout on `authorizationState`, `validBefore` vs the
  settlement block timestamp, and the emitting contract being canonical
  USDC. A signed receipt alone never releases payout.
- [Expired-payment tests](docs/expired-payment-tests.md) — 25 offline
  expiry-gate cases across Base/Polygon/Solana/XRPL/Cardano plus live
  unpaid `402` challenge probes (2026-12-24; no payment, nothing signed).

Full API docs: https://manteclaw-x402-registry.fly.dev/docs · Questions: manteclaw@proton.me

MIT licensed.
