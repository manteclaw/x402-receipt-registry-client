// Receipt-key quickstart: generate -> register -> sign/file -> verify.
// Node 18+, built-in crypto only (Ed25519 is in node:crypto).
//
// For tenants who already have a namespace + API key (and maybe records
// landing) but no registered receipt key yet. Until you register one,
// nobody can publicly verify your receipts against your namespace:
// POST /public/tenants/<ns>/verify answers
// {"valid": false, "reason": "no_registered_keys"}.
//
//   REGISTRY_NAMESPACE=your-namespace REGISTRY_API_KEY=mcr_live_... \
//       node examples/receipt-key-quickstart.mjs
//
// Optional env: KEY_ID (default "receipt-key-1"),
// RECEIPT_SEED_B64 (base64 32-byte Ed25519 seed to reuse a key).
//
// WARNING: without RECEIPT_SEED_B64 this generates a FRESH key and
// re-registering the same KEY_ID replaces the old public key — receipts
// signed with the previous private key will then fail verification.
// Save the printed seed somewhere safe (it IS your signing key). Up to
// 5 key_ids per namespace, so rotate with a new key_id, not overwrite.
import { generateKeyPairSync, createPrivateKey, createPublicKey,
         randomBytes, randomUUID, sign } from "node:crypto";
import { Registry } from "../registry-client.js";

const ns = process.env.REGISTRY_NAMESPACE;
const apiKey = process.env.REGISTRY_API_KEY;
if (!ns || !apiKey) {
  console.error("Set REGISTRY_NAMESPACE and REGISTRY_API_KEY");
  process.exit(2);
}
const keyId = process.env.KEY_ID || "receipt-key-1";
const reg = new Registry(ns, apiKey);

// 1. Generate (or reuse) your Ed25519 signing key. The seed never
//    leaves your machine; only the public half is registered.
let seed;
if (process.env.RECEIPT_SEED_B64) {
  seed = Buffer.from(process.env.RECEIPT_SEED_B64, "base64");
  if (seed.length !== 32) throw new Error("RECEIPT_SEED_B64 must decode to 32 bytes");
  console.log("1. Reusing seed from RECEIPT_SEED_B64");
} else {
  seed = randomBytes(32);
  console.log("1. Generated a new Ed25519 key.");
  console.log("   SAVE THIS SEED (your signing key, shown once):");
  console.log("   RECEIPT_SEED_B64=" + seed.toString("base64"));
}
// PKCS#8 DER prefix for an Ed25519 private key wrapping a 32-byte seed.
const privateKey = createPrivateKey({
  key: Buffer.concat([Buffer.from("302e020100300506032b657004220420", "hex"), seed]),
  format: "der", type: "pkcs8" });
const publicKeyB64 = Buffer.from(
  createPublicKey(privateKey).export({ format: "jwk" }).x, "base64url"
).toString("base64"); // raw 32-byte public key, base64
console.log("   public_key:", publicKeyB64);

// 2. Register the public key against your namespace.
let r = await reg.registerKey(keyId, publicKeyB64);
console.log("2. registerKey ->", r.status, r.body);
if (r.status !== 200) process.exit(1);

// Canonical signed form (must match the registry verifier): receipt
// JSON without `signature`. Version 2 signs field order as-is; any
// other version (this quickstart uses 1) signs recursively key-sorted
// JSON, which survives re-serialization. Prefer sorted.
const sortKeys = (v) => Array.isArray(v) ? v.map(sortKeys)
  : v && typeof v === "object"
    ? Object.fromEntries(Object.keys(v).sort().map(k => [k, sortKeys(v[k])]))
    : v;
function signReceipt(receipt) {
  const unsigned = { ...receipt };
  delete unsigned.signature;
  const msg = Buffer.from(JSON.stringify(
    receipt.version === 2 ? unsigned : sortKeys(unsigned)));
  return { ...receipt,
           signature: sign(null, msg, privateKey).toString("base64") };
}

// 3. Build + sign a receipt, then file it as a record. In real use
//    every field except call_id/ts is a placeholder for the settled
//    payment's data; any extra fields you add are covered by the signature.
const callId = randomUUID();
const receipt = signReceipt({
  version: 1,
  key_id: keyId,
  namespace: ns,
  call_id: callId,
  settlement_hash: "0x" + "00".repeat(32), // your tx hash
  network: "eip155:8453",
  resource: "/your/endpoint",
  payer: "0x0000000000000000000000000000000000000000",
  amount: "10000", // atomic units, as string
  ts: new Date().toISOString().replace(/\.\d+Z$/, "Z"),
});
const receiptB64 = Buffer.from(JSON.stringify(receipt)).toString("base64");
r = await reg.record({
  fingerprint: "quickstart-" + randomUUID().replaceAll("-", ""),
  settlement_hash: receipt.settlement_hash, call_id: callId,
  ts: receipt.ts, network: receipt.network, resource: receipt.resource,
  receipt: receiptB64, payer: receipt.payer });
console.log("3. record ->", r.status, r.body);
if (r.status !== 200) process.exit(1);

// 4. Verify publicly — no API key; this is what your buyers run.
r = await reg.verify(receiptB64);
console.log("4. verify ->", r.status, r.body);
if (!r.body.valid) { console.error("FAILED: receipt did not verify"); process.exit(1); }

// 5. Tamper check: any altered field must fail verification.
r = await reg.verify({ ...receipt, resource: "/free/endpoint" });
console.log("5. verify(tampered) ->", r.status, r.body);
if (r.body.valid) { console.error("FAILED: tampered receipt verified"); process.exit(1); }

console.log(`OK: key registered, receipt filed and publicly verifiable ` +
            `at POST /public/tenants/${ns}/verify`);
