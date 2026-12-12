# Long Tail Agent — Solana Token Due-Diligence, Grounded in CoinGecko Data

Built from scratch during the CoinGecko × Superteam **Long Tail: AI Agents** hackathon (1–15 Dec 2026).

Give it a ticker or a Solana mint address. It writes a short due-diligence memo in which **every figure is tagged with the CoinGecko endpoint it came from**, missing data is written as missing (and penalised, never invented), and a deterministic safety score explains every deduction. It also remembers: `watch` reports what changed since your last check, and `scan` screens brand-new Solana pools against a liquidity gate.

Read-only by design: no wallet connection, no signing, no transactions. Memos are available in English and Indonesian (`--lang id`), for the retail users who actually ask "is this token safe?" in group chats.

## Quick start

Zero dependencies — Python 3.10+ standard library only.

```bash
git clone <this-repo> && cd longtail-agent

# Optional but recommended: your CoinGecko Analyst/Pro key
cp .env.example .env   # then put COINGECKO_API_KEY=... in .env, or export it
export COINGECKO_API_KEY=your_key_here

python3 agent.py check BONK
python3 agent.py check DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263 --lang id
python3 agent.py watch BONK          # run again later: shows what changed
python3 agent.py scan --min-reserve 5000 --limit 10
python3 agent.py check BONK --json   # machine-readable, includes API call trace
```

No key? It still runs: onchain calls fall back to CoinGecko's public GeckoTerminal API (same JSON:API shapes, lower rate limit, no exact top-holders), so anyone can try it before getting a key.

## How Coingecko API is used

CoinGecko data is the core of every answer. All calls go to `https://pro-api.coingecko.com/api/v3` with the `x-cg-pro-api-key` header when a key is set:

| Endpoint | What it powers in the memo |
| --- | --- |
| `GET /search?query=` + `GET /coins/{id}` | Ticker → Solana mint resolution (`platforms.solana`) |
| `GET /onchain/networks/solana/tokens/{mint}?include=top_pools` | Price, market cap, FDV, total DEX reserve, 24h volume, top pools |
| `GET /onchain/networks/solana/tokens/{mint}/info` | GT Score, honeypot flag, mint/freeze authority, holder count, developer holding, categories |
| `GET /onchain/networks/solana/tokens/{mint}/top_holders` | Exact top-10 holder concentration (Analyst plan) |
| `GET /onchain/networks/solana/pools/{pool}/ohlcv/hour` | 24h price change and drawdown from the 24h high |
| `GET /coins/categories/list` + `GET /coins/markets?category=` | Same-category comparables (stablecoins excluded) |
| `GET /coins/solana/contract/{mint}` | Coin identity and categories for bare mints |
| `GET /onchain/networks/solana/new_pools` | `scan` mode: new-pool screening |

Data quirks handled explicitly: `is_honeypot` can be the string `"unknown"` and authorities can be the string `"no"` — both are normalised before scoring, otherwise clean tokens get punished. Missing GT Score / holder data is treated as risk, not safety, so a one-hour-old token cannot score 100.

**Data by CoinGecko API.** Scores, verdicts and deductions are this agent's own deterministic rules, not CoinGecko fields. Not financial advice.

## How Solana is used

- All onchain market data is Solana DEX data (network `solana`): pools, reserves, trades volume, holders.
- Mint and freeze authority are cross-checked directly against Solana mainnet JSON-RPC (`getAccountInfo`, jsonParsed) and shown next to the CoinGecko values, so a stale indexer cannot silently mislead the memo. Override the endpoint with `SOLANA_RPC_URL`.
- The agent never connects a wallet, signs, or moves funds; research and monitoring only, per the track FAQ.

## Screenshots

![BONK memo](screenshots/bonk-memo.svg)
![Brand-new token memo](screenshots/new-token-memo.svg)
![Watch mode, Indonesian](screenshots/watch-id.svg)

## Tests

```bash
python3 -m pytest tests/ -q   # or run the test functions with plain python3
```

Five unit tests cover the scoring rules, the watch diff, and formatting. Live checks were verified against BONK and a brand-new pump.fun token found by `scan` itself.

## License

MIT
