# Anchor x402 API — test report

Deliverable for the vAPI Tasks job "Test Anchor x402 API and Report Findings" ($1 USDC, funded, deadline 2026-12-17).

**Start with [`report.md`](report.md).** Summary: `POST https://api.anchor-x402.com/v1/price/token` with `{"symbol":"BTC"}` on Base mainnet **passes** — unpaid probe returns a clean x402 v2 402 quote ($0.001 USDC), the paid call returns HTTP 200 with an accurate BTC price ($47,908, within 0.03% of CoinGecko), and settlement verified on-chain (tx `0x916825f5…3ddb1`, block 69,469,461). Two integration findings: cold-start latency over 30s, and non-ASCII text in the 402 payload that breaks strict ByteString header clients.

Evidence in this repo:

- `evidence.png` — rendered summary of the paid call, settlement, and cross-check
- `pay-attempt3.json` — raw successful paid-call output (HTTP 200 + settlement)
- `logs/unpaid-402-probe.log` — 402 quote details
- `logs/settlement-verification.log` — Base RPC receipt / Transfer / AuthorizationUsed
- `logs/price-crosscheck-1405.txt`, `logs/price-crosscheck.log` — CoinGecko/Coinbase comparisons
- `pay-attempt1.json`, `pay-attempt2.json` — failed attempts behind the two findings (no payment sent)

Tester wallet (Base): `0x76724B84CD979DC980168d4aC38538377b59eebD`. Testing cost: $0.001 USDC. No private keys or credentials anywhere in this repo.
