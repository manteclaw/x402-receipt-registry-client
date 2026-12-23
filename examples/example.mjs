import { Registry } from "../registry-client.js";

// One-time: const { body } = await Registry.signup("your-namespace"); save body.api_key (shown once)
const reg = new Registry(process.env.REGISTRY_NAMESPACE, process.env.REGISTRY_API_KEY);
console.log(await reg.record({ fingerprint: "<payment-fingerprint>", settlement_hash: "0x...",
  call_id: "<uuid>", ts: "2026-12-22T00:00:00Z", network: "eip155:8453",
  resource: "/your/endpoint", receipt: "<base64 receipt header value>", payer: "0x..." }));
console.log(await reg.used("<payment-fingerprint>"));       // replay check
console.log(await reg.get("<call_id>", "0x..."));           // payer-bound retrieval
console.log(await reg.counts());
console.log(await reg.topup());                             // 402 challenge; retry reg.topup(paymentSignature)
