# Expired-payment tests — offline cases + live unpaid probes

Date: 2026-12-24

Two layers, kept separate on purpose: offline mock cases prove the local
expiry-gate logic; live probes only observe the unpaid `402` challenge each
rail serves. **No payment was made, nothing was signed, and no expired
signed payload was submitted to any live rail** — so the live layer does not
prove a live facilitator rejects an expired authorization, only what expiry
information the challenge itself carries.

## Offline: 25 cases, all five rails

Mock expiry gate (verify → `402` without settle; valid control settles
exactly once, mock). 7 unittest tests, all passing on 2026-12-24,
including a socket-block test proving the harness uses no network.

| Rail | Network | Native expiry field | Expired when | Cases |
|---|---|---|---|---|
| Base | `eip155:8453` | `authorization.validBefore` (unix s, EIP-3009) | `now >= validBefore` | 6 |
| Polygon | `eip155:137` | `authorization.validBefore` (unix s, EIP-3009) | `now >= validBefore` | 6 |
| Solana | `solana:mainnet` | `lastValidBlockHeight` | `current_block_height > lastValidBlockHeight` | 4 |
| XRPL | `xrpl:mainnet` | `LastLedgerSequence` | `current_ledger_index > LastLedgerSequence` | 4 |
| Cardano | `cardano:mainnet` | `invalid_hereafter` (slot) | `current_slot >= invalid_hereafter` | 5 |

Per rail: expired, boundary, valid control, not-yet-valid where the rail
has a lower bound (EVM `validAfter`, Cardano `invalid_before`), and
missing/malformed expiry failing closed. Note the boundary asymmetry:
EVM/Cardano expiry is exclusive at the boundary value (`==` is expired),
Solana/XRPL are inclusive (`==` is still valid).

## Live: unpaid 402 challenge probes (2026-12-24, ~19:00 UTC)

One unpaid `GET` per rail to a paid endpoint; no `PAYMENT-SIGNATURE`
header, no signing, no payment.

| Rail | Endpoint probed | HTTP | `x402Version` | Accepts | `maxTimeoutSeconds` |
|---|---|---|---|---|---|
| Base | `https://manteclaw-x402.fly.dev/defi/gas-tracker` | 402 | 2 | 14 | 300 |
| Solana | `https://manteclaw-x402-solana.fly.dev/chain/block-production` | 402 | 2 (in `payment-required` header; body `{}`) | 7 | 300 |
| XRPL | `https://manteclaw-x402-xrpl.fly.dev/account/balance` | 402 | 2 | 3 | 600 |
| Cardano | `https://manteclaw-x402-cardano.fly.dev/ada/chart/30d` | 402 | 2 | 3 | 600 |
| Polygon | `https://manteclaw-x402-polygon.fly.dev/bridges/pos/child-token` | 402 | 2 | 1 | 600 |

Findings:

- The only expiry datum in any live challenge is `maxTimeoutSeconds`
  (300 on Base/Solana, 600 on XRPL/Cardano/Polygon). The native expiry
  fields in the table above (`validBefore`, `lastValidBlockHeight`,
  `LastLedgerSequence`, `invalid_hereafter`) are chosen by the payer when
  constructing/signing the payment payload — they are not in the
  challenge, so an unpaid probe cannot observe a rail enforcing them.
- Solana serves the challenge in the base64 `payment-required` header
  with an empty `{}` body; the other four rails return the challenge JSON
  in the body (Base also sends the header).
- XRPL's error string is `PAYMENT-SIGNATURE header is required`; the
  others say `Payment required`.

## What remains unproven live

That each live facilitator/rail rejects an expired (or not-yet-valid)
signed payload at verify and never settles it. Proving that needs
submitting a signed-but-expired payload per rail — deliberately not done
here. The offline cases pin the intended semantics (including boundary
rules) so a future live probe has an exact expected verdict per rail.

See also [payout-gate.md](payout-gate.md): gate any payout on settlement
evidence (`authorizationState`, `validBefore` vs the settlement block
timestamp, emitting contract), never on receipt validity alone.
