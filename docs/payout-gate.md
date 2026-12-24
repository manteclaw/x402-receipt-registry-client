# Payout Gate — EIP-3009 Settlement Verification

Date: 2026-12-24
Status: design/checklist document only. Nothing here is implemented by this
document, and no server code was changed to produce it.
Origin: vanillasign suggestion — gate any payout / value release on three
on-chain checks that are easy to skip when a signed receipt is already in
hand:

1. the EIP-3009 nonce's `authorizationState` on the USDC contract,
2. `validBefore` compared against the **settlement block's** timestamp, and
3. the **emitting contract** of the settlement logs being the canonical
   USDC contract for that chain.

Scope: EVM rails settling USDC via EIP-3009 `transferWithAuthorization` /
`receiveWithAuthorization` (x402 "exact" scheme). Non-EVM rails
(Solana/XRPL/Cardano) need their own equivalents; do not port these checks
by analogy.

## Why a gate at all: receipt ≠ settlement

A signed receipt and an on-chain settlement prove different things, and a
payout decision needs both, checked independently:

| Artifact | What it proves | What it does **not** prove |
|---|---|---|
| Signed receipt (e.g. `X-MANTECLAW-RECEIPT`, Ed25519) | The issuer attested, at issuance time, to a binding: call id, endpoint/response digest, payer fingerprint, and a claimed `settlement_hash`. Tampering after issuance is detectable. | That the settlement transaction exists, succeeded, paid the right amount to the right recipient, was final (not reorged), or that the authorization was in its validity window. A receipt can be perfectly valid over a settlement that never landed. |
| On-chain settlement (tx + logs + state) | Value actually moved: a specific authorization was consumed, a specific amount reached a specific recipient, in a specific block. | That any particular API call was made, that the response matched what was promised, or that a receipt was issued by the expected key. A real payment can exist with no corresponding delivery. |

Rules that follow:

- **Never release payout on receipt validity alone.** `receipt_valid` is one
  input to the gate, never the gate.
- **Never treat a settlement as proof of delivery.** Delivery/call binding
  comes from the receipt (and its digest fields), not from the chain.
- Report the two verdicts as separate fields, e.g.
  `receipt_valid`, `settlement_verified`, and only then
  `payout_allowed = receipt_valid AND settlement_verified AND finality_ok`.
  Collapsing them into one boolean hides exactly the failures this gate
  exists to catch (valid receipt / failed settlement, real settlement /
  wrong call).
- "Not found" on either side is **unknown**, not denial: a missing receipt
  record or a not-yet-visible settlement means *hold and re-check*, not
  *reject as fraudulent* — and never *pay anyway*.

## Inputs the gate needs

From the payment payload / authorization (all treated as **claims** until
checked on-chain):

- `chainId`, claimed asset contract address
- `authorization.from` (payer/authorizer), `authorization.to` (payee),
  `authorization.value` (atomic units, integer)
- `authorization.validAfter`, `authorization.validBefore` (unix seconds)
- `authorization.nonce` (bytes32)
- claimed `settlement_hash` (tx hash)

From trusted local config (never from the payload):

- canonical USDC contract address per chain — e.g. Base (8453):
  `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`. Other chains' addresses come
  from the deployment's own allowlist, verified against the issuer's
  published deployment, not from any request field.
- expected payee address(es) and expected amount for the call/order
- finality policy per chain (finalized block tag, or confirmation depth)
- RPC endpoint(s) the operator trusts

From chain (the evidence):

- transaction receipt for `settlement_hash`: status, block number, logs
- the settlement block's `timestamp`
- `authorizationState(authorizer, nonce)` read on the USDC contract

## Checklist

### A. Shape and binding (before any chain read)

- [ ] `chainId` is a chain this deployment settles on; claimed asset
      address equals the canonical USDC address **from config** for that
      chain (case-insensitive compare). Mismatch → reject; do not "follow"
      a payload-supplied token address.
- [ ] `authorization.to` equals the expected payee; `authorization.value`
      equals the expected amount in atomic units (exact integer compare —
      no float, no "at least" unless the product explicitly allows
      overpayment, in which case record the excess).
- [ ] `nonce` is 32 bytes; `(chainId, usdcContract, from, nonce)` has not
      already funded a payout in the local ledger (idempotency / replay
      guard — see §D).
- [ ] If verifying pre-settlement: EIP-712 signature recovers to `from`
      under domain `{name: "USD Coin", version: "2", chainId,
      verifyingContract: canonicalUSDC}`. Caveat: contract-wallet payers
      may validate via EIP-1271 instead of `ecrecover`; a recovery mismatch
      is a hard fail only for EOA payers. Post-settlement, the USDC
      contract has already validated the signature — the checks below are
      what matter.

### B. Settlement transaction and emitting contract

- [ ] Tx receipt exists and `status == 1`. No receipt yet → **hold**
      (unknown), re-check; status 0 → reject.
- [ ] In the receipt logs, find an `AuthorizationUsed(address indexed
      authorizer, bytes32 indexed nonce)` log where:
  - [ ] **`log.address` == canonical USDC contract for the chain.** This is
        the check that defeats look-alike tokens: anyone can deploy a
        contract emitting byte-identical `Transfer`/`AuthorizationUsed`
        topics. Topic match without emitter match proves nothing.
  - [ ] `authorizer == authorization.from` and `nonce ==
        authorization.nonce`.
- [ ] In the same receipt, find a `Transfer(address indexed from, address
      indexed to, uint256 value)` log where:
  - [ ] **`log.address` == canonical USDC contract** (same reason).
  - [ ] `from == authorization.from`, `to == authorization.to`,
        `value == authorization.value`.
- [ ] Do **not** require `tx.to == USDC contract`: a facilitator may route
      through a helper/multicall. The logs and their emitter are the
      evidence, not the tx destination. Conversely, `tx.to == USDC` with
      no matching logs is not evidence of this payment.
- [ ] No `AuthorizationCanceled(authorizer, nonce)` log from the USDC
      contract for this nonce in or before the settlement block (a cancel
      and a use cannot both succeed for one nonce, but seeing the cancel
      explains an `authorizationState == true` with no transfer — see §C).

### C. Nonce state: `authorizationState`

EIP-3009 exposes `authorizationState(address authorizer, bytes32 nonce)
returns (bool)`: `false` = unused, `true` = **used or canceled** — the
boolean alone does not distinguish the two.

- [ ] Read `authorizationState(from, nonce)` **on the canonical USDC
      contract** (calling it on a look-alike contract returns whatever the
      attacker wants).
- [ ] For a payout after settlement, require `true` **and** the matching
      `AuthorizationUsed` + `Transfer` logs from §B in the claimed
      settlement tx. `true` alone is insufficient: it is equally consistent
      with the payer having canceled the authorization, or with the nonce
      having been consumed by a *different* transaction (different amount,
      recipient, or order) than the one being paid out against.
- [ ] `false` after a claimed settlement → the claimed settlement did not
      consume this authorization: hold/reject, investigate the hash. (Or
      the read hit a lagging/reorged node — re-read at the finalized block
      before concluding.)
- [ ] Read at a block consistent with the finality policy (finalized tag or
      settlement block + required depth), not blindly at `latest`, so a
      reorg cannot flip the answer after payout. If the settlement block is
      reorged out, `authorizationState` may return to `false` and the
      `AuthorizationUsed` log disappears — the gate must be re-run, and any
      payout already released is an incident, not a rounding error.

### D. Validity window vs settlement block timestamp

- [ ] Fetch the **settlement block's timestamp** (`block.timestamp` of the
      block containing the settlement tx).
- [ ] Require `validAfter < settlement_block_timestamp < validBefore`
      (strict inequalities, matching EIP-3009's own enforcement).
- [ ] Compare against the settlement block time — **not** wall-clock now,
      not receipt issuance time, not when the payload was received. An
      authorization that was in-window when signed and when the receipt was
      issued, but whose settlement landed after `validBefore`, was expired
      at execution; the real USDC contract would have reverted. If the logs
      in §B exist anyway, something is inconsistent (wrong chain, wrong
      contract, wrong hash, or a non-EIP-3009 transfer being passed off as
      this authorization) — reject and investigate rather than paying.
- [ ] Symmetrically, `settlement_block_timestamp <= validAfter` is
      impossible for a genuine `transferWithAuthorization` execution.
- [ ] Pre-settlement (deciding whether to submit/accept an authorization):
      require `validBefore` comfortably ahead of the current block
      timestamp, with margin for inclusion delay; an authorization expiring
      within a block or two is a race, not a payment.

### E. Finality, replay, and bookkeeping

- [ ] Settlement block satisfies the chain's finality policy before payout
      (finalized tag where available; otherwise the configured confirmation
      depth). Payout on `latest`-only evidence is a reorg loan.
- [ ] Record `(chainId, usdcContract, from, nonce, settlement_hash,
      blockNumber)` in the payout ledger in the same transaction/step as
      releasing payout; a second presentation of the same nonce — even with
      a different, also-real settlement hash — must not pay twice. (On-chain
      the nonce is single-use; the ledger guard covers the case where the
      same consumed nonce is re-presented against a different order.)
- [ ] Log every gate decision with its inputs: verdict fields
      (`receipt_valid`, `settlement_verified`, `payout_allowed`), the
      failing check if any, block number/timestamp used, and
      `authorizationState` value read. "Gate said no" without the reason is
      not debuggable after the fact.
- [ ] RPC failure / timeout / lagging node → **hold** (unknown), retry.
      Never fail open: an unreachable chain is not a verified settlement.

## Pseudocode

```python
def payout_gate(claim, expected, config, rpc) -> Verdict:
    # claim:    payload fields (untrusted)
    # expected: payee, amount_atomic, order/call binding from local records
    # config:   canonical USDC per chainId, finality policy
    usdc = config.canonical_usdc.get(claim.chain_id)
    if usdc is None:                       return reject("unsupported_chain")
    if lower(claim.asset) != lower(usdc):  return reject("non_canonical_asset")
    if claim.auth.to != expected.payee:    return reject("wrong_payee")
    if claim.auth.value != expected.amount_atomic:
                                           return reject("wrong_amount")
    if ledger.nonce_already_paid(claim.chain_id, usdc,
                                 claim.auth.from_, claim.auth.nonce):
                                           return reject("nonce_replay")

    receipt = rpc.get_transaction_receipt(claim.settlement_hash)
    if receipt is None:                    return hold("settlement_not_found")
    if receipt.status != 1:                return reject("settlement_reverted")
    if not finality_ok(receipt.block_number, config, rpc):
                                           return hold("awaiting_finality")

    # Emitting-contract checks: topics alone prove nothing.
    used = [log for log in receipt.logs
            if lower(log.address) == lower(usdc)
            and log.topic0 == AUTHORIZATION_USED_TOPIC
            and log.authorizer == claim.auth.from_
            and log.nonce == claim.auth.nonce]
    if not used:                           return reject("no_authorization_used_log")

    xfer = [log for log in receipt.logs
            if lower(log.address) == lower(usdc)
            and log.topic0 == TRANSFER_TOPIC
            and log.from_ == claim.auth.from_
            and log.to == claim.auth.to
            and log.value == claim.auth.value]
    if not xfer:                           return reject("no_matching_transfer_log")

    # Nonce state on the canonical contract, at a finalized-consistent block.
    state = rpc.call(usdc, "authorizationState(address,bytes32)",
                     [claim.auth.from_, claim.auth.nonce],
                     block=finalized_block(rpc, config))
    if state is not True:                  return hold("nonce_not_consumed")
    # state == True alone would also match a cancellation; the
    # AuthorizationUsed + Transfer logs above are what pin it to THIS payment.

    # Validity window against the settlement block, not the wall clock.
    block_ts = rpc.get_block(receipt.block_number).timestamp
    if not (claim.auth.valid_after < block_ts < claim.auth.valid_before):
                                           return reject("outside_validity_window")

    return Verdict(receipt_valid=verify_receipt(claim),   # separate verdict
                   settlement_verified=True,
                   payout_allowed=verify_receipt(claim))   # both, or no payout
```

Notes on the pseudocode:

- `hold` ≠ `reject`: hold means evidence is not yet available (no receipt,
  awaiting finality, RPC trouble) and the claim is re-checked later; reject
  means evidence contradicts the claim. Neither releases payout.
- `verify_receipt` is deliberately a separate call with its own verdict —
  see "receipt ≠ settlement" above. A deployment that pays out on
  settlement alone (no receipt/delivery binding) should say so explicitly
  in its own policy, not by silently dropping the field.
- Event topics: `AuthorizationUsed(address,bytes32)`,
  `AuthorizationCanceled(address,bytes32)`, `Transfer(address,address,uint256)`
  — compute topic0 as keccak256 of the signature string; do not copy topic
  hashes from untrusted sources.

## Failure modes this gate catches

| Attack / accident | Caught by |
|---|---|
| Look-alike token contract emitting identical `Transfer` logs | Emitting-contract check (`log.address` == canonical USDC), §B |
| Real settlement, but for a different amount/recipient/order | Exact `Transfer` field match + expected payee/amount, §A–B |
| Authorization canceled, then presented as paid (`authorizationState == true`) | Requiring `AuthorizationUsed` + `Transfer` logs, not the boolean alone, §C |
| Nonce consumed by an earlier, different transaction | `AuthorizationUsed` must be in the *claimed* settlement tx; ledger replay guard, §B/E |
| Settlement landed after `validBefore` (expired authorization, or a plain transfer dressed up as EIP-3009) | `validBefore` vs settlement block timestamp, §D |
| Valid signed receipt over a settlement that reverted / never landed / reorged out | Receipt vs settlement separation; status + finality + state re-read, §B/C/E |
| Payload points at attacker-chosen token/chain | Canonical addresses from config only, §A |
| RPC outage used to force a fail-open payout | Hold-on-unknown rule, §E |

## Suggested test vectors (when implemented)

1. Happy path: genuine Base USDC settlement, all checks pass.
2. Same logs, emitted by a freshly deployed look-alike contract → reject.
3. `authorizationState == true` via `cancelAuthorization`, no transfer →
   reject (no `AuthorizationUsed`/`Transfer` in claimed tx).
4. Settlement block timestamp == `validBefore` (boundary, strict `<`) →
   reject; == `validBefore - 1` → pass on this check.
5. Settlement block timestamp == `validAfter` → reject.
6. Correct `AuthorizationUsed`, `Transfer` value off by 1 atomic unit →
   reject.
7. Same nonce presented twice with two different order ids → second payout
   blocked by ledger guard.
8. Settlement tx status 0 with a valid signed receipt → receipt verdict
   stays valid, `payout_allowed` false.
9. Receipt valid, settlement hash unknown to chain → hold, not reject,
   not pay.
10. Reorg simulation: settlement block removed after first read → gate
    re-run flips to hold/reject; no payout on stale evidence.
