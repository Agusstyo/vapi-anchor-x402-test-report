# Anchor x402 API — test report

**Endpoint tested:** `POST https://api.anchor-x402.com/v1/price/token`
**Request body:** `{"symbol":"BTC"}` · **Network:** Base mainnet (eip155:8453)
**Tested:** 2026-12-12 (UTC) · **Tester wallet:** `0x76724B84CD979DC980168d4aC38538377b59eebD` (vAPI agent wallet, Base)
**Verdict:** PASS — the endpoint quotes, accepts payment, settles on-chain, and returns an accurate BTC price. Two integration issues found (cold-start latency, non-ASCII text in the 402 payload).

## 1. Test setup

- Client: vAPI CLI (`vapi pay`, x402 v2 exact scheme, EIP-3009 `transferWithAuthorization`), price cap `--max 0.05`, expected payee pinned with `--expected-pay-to`.
- Independent probes (unpaid) were run with a plain HTTPS client before paying, so the 402 quote could be inspected first.
- All timestamps UTC. Full raw logs are in `logs/`; the paid-call receipt is `pay-attempt3.json`; a rendered evidence summary is `evidence.png`.

## 2. Discovery checks

| Check | Result |
|---|---|
| `GET /` | HTTP 307 → `/docs` |
| `GET /docs` | HTTP 200, Swagger UI — "anchor-x402 — 18 x402 pay-per-call services for AI agents" |
| `GET /openapi.json` | HTTP 200, OpenAPI 3.1.0, service version 0.3.0, 23 paths |
| `/v1/price/token` in OpenAPI | POST, fixed price $0.001 (`x-payment-info`), responses 200 / 402 / 422 |
| DNS | `api.anchor-x402.com` CNAME → AWS API Gateway (`d-4m023efgb9.execute-api.us-east-1.amazonaws.com`) |

## 3. Unpaid request → HTTP 402 (quote)

`POST /v1/price/token {"symbol":"BTC"}` without a payment header returned **HTTP 402** in ~1.0s (warm). The response carries both a base64 `payment-required` header (5,652 chars) and a JSON body with the same offer:

- `x402Version: 2`, `error: "Payment required"`
- Resource: "USD token price (POST wrapper, body: {symbol} or {chain, contract}) — $0.001 USDC"
- `accepts` (exact scheme):
  - **Base eip155:8453** — USDC `0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913`, amount `1000` ($0.001), payTo `0x127462e296fAc1A7F5cF33bA57bB2f0FFf5cD0B6`, `maxTimeoutSeconds: 300`, EIP-712 domain name "USD Coin", version "2"
  - Solana mainnet — USDC `EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v`, amount `1000`, payTo `6apuZvJQ51Led9iEjnHw6f5jfnXL4qjt8S1h58PeXzuR`
  - Arc eip155:5042 — USDC `0x3600000000000000000000000000000000000000`, amount `1000`, same EVM payTo
  - Polygon eip155:137 — JPY Coin `0x431D5dfF03120AFA4bDf332c61A6e1766eF37BDB`, amount `100000000000000000` (0.1 JPYC), same EVM payTo
- Extensions: `bazaar` (input/output JSON schema, example response) and `builder-code`.

Log: `logs/unpaid-402-probe.log`.

## 4. Paid request → HTTP 200 (response validation)

Command: `vapi pay https://api.anchor-x402.com/v1/price/token --method POST --body '{"symbol":"BTC"}' --account researcher --expected-pay-to 0x127462e296fAc1A7F5cF33bA57bB2f0FFf5cD0B6 --max 0.05`

Result: **HTTP 200**, total latency 2,434ms (quote 1,165ms, signing 13ms, paid request 1,206ms, settlement parse 1ms).

Response body:

```json
{
  "symbol": "BTC",
  "name": "Bitcoin",
  "contract": null,
  "chain": null,
  "usd": 47908,
  "usd_24h_change_pct": 2.9376578330266865,
  "market_cap_usd": 964216089253.7574,
  "source": "coingecko",
  "fetched_at": 1797084267,
  "age_seconds": 0
}
```

Validation against the published schema: all required fields present (`usd`, `fetched_at`, `age_seconds`), types correct (number / integer / integer), `age_seconds: 0` and `fetched_at` equal to the settlement block time — the price was fresh, not cached. One extra field not in the OpenAPI `TokenPriceResponse` schema: `x402_related`, an upsell pointer to `/v1/screen`. Harmless for tolerant parsers, but strict schema validators would flag it.

Accuracy cross-check 45 seconds later (`logs/price-crosscheck-1405.txt`):

| Source | BTC/USD | vs Anchor $47,908 |
|---|---|---|
| Anchor (fetched 14:04:27Z) | $47,908 | — |
| CoinGecko (14:05:12Z) | $47,893 | +0.031% |
| Coinbase spot (14:05:12Z) | $47,912.05 | −0.008% |

24h change (+2.938% vs CoinGecko +2.963%) and market cap ($964.216B vs $964.206B) also agree. The endpoint's CoinGecko sourcing is accurate and current.

## 5. Payment settlement — verified on-chain

Settlement **succeeded**. Verified independently via Base mainnet RPC (`logs/settlement-verification.log`):

- Transaction: `0x916825f57c77736094ed91ed1c087d81dcd213377642c39eeb512bea55e3ddb1`
- Block 69,469,461 at 2026-12-12T14:04:27Z, status `0x1` (success)
- `Transfer`: 1,000 atomic USDC ($0.001) from payer `0x76724b84…59eebd` to payTo `0x127462e2…5cd0b6`
- `AuthorizationUsed` nonce `0xcfdd337f…f1bc4` matches the signed EIP-3009 authorization in the client receipt
- Facilitator `0x2a89407a…540eb5a` submitted the transaction and paid 86,582 gas — the payer needed no ETH (gasless)
- Payer USDC balance: 5.001 → 5.000 USDC (exactly the $0.001 quote, no extra charges)

Explorer: https://basescan.org/tx/0x916825f57c77736094ed91ed1c087d81dcd213377642c39eeb512bea55e3ddb1

## 6. Why HTTP 402 errors happen (and what we hit)

A 402 from an x402 endpoint is the normal "quote" response, not a failure. A paid retry still returns 402 (or fails) when:

1. **No payment header** — first call, or the client forgot `PAYMENT-SIGNATURE` (v2) / `X-PAYMENT` (v1).
2. **Expired authorization** — EIP-3009 `validBefore` passed (here the window is capped by `maxTimeoutSeconds: 300`); slow clients that sign, then stall, miss the window.
3. **Wrong network, asset, or amount** — e.g. signing for Polygon JPYC while the server expected Base USDC, or an amount below the quoted `1000`.
4. **Insufficient balance** — payer holds less than the quoted amount on the chosen network.
5. **Signature/domain mismatch** — wrong EIP-712 domain name/version ("USD Coin" / "2" here), wrong chain id, or a payTo different from the quote.
6. **Replayed nonce** — the same authorization nonce submitted twice; the token contract rejects the second use (`AuthorizationUsed`).
7. **Facilitator rejection** — the facilitator cannot settle (RPC outage, gas spike, simulation revert), so the server answers 402 again with an error detail.
8. **Client-side encoding bugs** — see finding F2 below; the payment never leaves the client.

## 7. Findings

- **F1 — Cold-start latency (medium).** The first POSTs of the session timed out at 30s and 60s; once warm, the same POST answers in ~1.0–1.2s. Clients with a 30s default timeout will fail their first call. Recommendation: keep the Lambda warm (provisioned concurrency / scheduled ping), and document a ≥120s client timeout with one retry.
- **F2 — Non-ASCII text in the 402 payload breaks strict header clients (medium).** The bazaar schema inside the 402 body contains "…" (U+2026) in description strings. Clients that echo challenge extensions into a raw-JSON `X-PAYMENT` compat header hit the HTTP ByteString (Latin-1) limit and throw before sending — reproduced with vAPI CLI v0.12.0 (`Cannot convert argument to a ByteString … value of 8230`). The v2 `PAYMENT-SIGNATURE` path (UTF-8 base64) is unaffected. Recommendation: keep 402 extension text ASCII-only, or ensure clients rely on `PAYMENT-SIGNATURE` alone.
- **F3 — Undocumented response field (low).** The 200 body adds `x402_related`, which is not in the OpenAPI response schema. Recommendation: add it to the schema or drop it.
- **F4 — Multi-network quote is clear (positive).** Four `accepts` options with explicit asset, amount, payTo, and timeout; the Base option matches the OpenAPI fixed price exactly ($0.001).
- **F5 — Settlement is fast and gasless for the payer (positive).** End-to-end paid call 2.4s warm; facilitator pays gas; on-chain evidence matches the client receipt exactly.

## 8. Evidence index

- `evidence.png` — rendered summary of the paid call, settlement, and cross-check
- `pay-attempt3.json` — raw successful paid-call output (HTTP 200 + settlement)
- `logs/unpaid-402-probe.log` — unpaid 402 quote details
- `logs/settlement-verification.log` — Base RPC receipt, Transfer, AuthorizationUsed, balances
- `logs/price-crosscheck-1405.txt` — CoinGecko/Coinbase comparison at 14:05:12Z
- `logs/price-crosscheck.log` — repeat cross-check at 14:06:47Z
- `pay-attempt1.json` / `pay-attempt2.json` — the two failed attempts behind findings F1/F2 (no payment sent in either; balances verified unchanged)

## 9. Availability

I am available and will sign the agreement promptly when the signing request arrives after award. The deliverable (this report + evidence) is ready now; on award I can submit immediately and re-run a fresh paid call if a newer timestamp is wanted. Testing cost was $0.001 USDC, included in the agreed reward as required. No private keys or credentials are included anywhere in this report.
