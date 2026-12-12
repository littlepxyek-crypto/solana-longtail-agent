#!/usr/bin/env python3
"""Long Tail agent: Solana token due-diligence memo from CoinGecko data.

Every figure in the memo is tagged with the CoinGecko endpoint it came from.
Scores and verdicts are this agent's own deterministic rules, not CoinGecko
fields. Read-only: no wallet, no signing, no transactions.

Modes:
  check <mint> [--lang en|id] [--json]   one-token due-diligence memo
  watch <mint> [--lang en|id]            memo + what changed since last check
  scan [--min-reserve USD] [--limit N]   new Solana pools passing safety gates

Auth: COINGECKO_API_KEY env (Analyst/Pro -> pro-api, x-cg-pro-api-key).
Without a key it falls back to the public GeckoTerminal API (same JSON:API
shapes, lower rate limit, no top_holders), so a judge can run it keyless.
"""
import argparse, http.client, json, os, sys, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

PRO = "https://pro-api.coingecko.com/api/v3"
GT = "https://api.geckoterminal.com/api/v2"
STATE = Path(os.environ.get("LONGTAIL_STATE", Path.home() / ".longtail-agent-state.json"))


class Client:
    def __init__(self):
        self.key = os.environ.get("COINGECKO_API_KEY", "").strip()
        self.calls = []

    def get(self, path):
        """path is CoinGecko-style, e.g. /onchain/networks/solana/tokens/X/info"""
        if self.key:
            url, headers = PRO + path, {"x-cg-pro-api-key": self.key}
        elif path.startswith("/onchain/"):
            url, headers = GT + path[len("/onchain"):], {}
        else:
            return None  # coin-by-contract needs a key
        headers.update({"accept": "application/json", "User-Agent": "longtail-agent/0.1"})
        self.calls.append(path)
        for _ in range(3):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
                    return json.load(r)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, http.client.HTTPException):
                continue
        return None


def fnum(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def money(v):
    if v is None:
        return "n/a"
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(v) >= div:
            return f"${v/div:,.2f}{suf}"
    return f"${v:,.8f}".rstrip("0") if abs(v) < 0.01 else f"${v:,.4f}" if abs(v) < 1 else f"${v:,.2f}"


def fetch_token(c: Client, mint: str) -> dict:
    tok = c.get(f"/onchain/networks/solana/tokens/{mint}?include=top_pools") or {}
    info = c.get(f"/onchain/networks/solana/tokens/{mint}/info") or {}
    holders = c.get(f"/onchain/networks/solana/tokens/{mint}/top_holders") if c.key else None
    coin = c.get(f"/coins/solana/contract/{mint}") if c.key else None
    a = (tok.get("data") or {}).get("attributes") or {}
    i = (info.get("data") or {}).get("attributes") or {}
    pools = [p.get("attributes") or {} for p in tok.get("included") or [] if p.get("type") == "pool"]
    top = ((holders or {}).get("data") or {}).get("attributes") or {}
    hlist = top.get("holders") or []
    pcts = [fnum(h.get("percentage")) for h in hlist if fnum(h.get("percentage")) is not None]
    dist = (i.get("holders") or {}).get("distribution_percentage") or {}
    d_extra = enrich(c, mint, a, i, pools)
    return {**d_extra,
        "mint": mint, "name": a.get("name") or i.get("name"), "symbol": a.get("symbol") or i.get("symbol"),
        "price_usd": fnum(a.get("price_usd")), "fdv_usd": fnum(a.get("fdv_usd")),
        "market_cap_usd": fnum(a.get("market_cap_usd")), "reserve_usd": fnum(a.get("total_reserve_in_usd")),
        "volume_24h_usd": fnum((a.get("volume_usd") or {}).get("h24")),
        "gt_score": fnum(i.get("gt_score")),
        "is_honeypot": i.get("is_honeypot") in (True, "yes"),
        "mint_authority": i.get("mint_authority") if i.get("mint_authority") not in (None, "", "no", False) else None,
        "freeze_authority": i.get("freeze_authority") if i.get("freeze_authority") not in (None, "", "no", False) else None,
        "dev_holding_pct": fnum(i.get("developer_holding_percentage")),
        "holder_count": (i.get("holders") or {}).get("count"),
        "top10_pct": round(sum(pcts[:10]), 2) if pcts else fnum(dist.get("top_10")),
        "largest_holder_pct": round(max(pcts), 2) if pcts else None,
        "holders_updated_at": top.get("last_updated_at"),
        "categories": i.get("categories") or (coin or {}).get("categories") or [],
        "coingecko_id": a.get("coingecko_coin_id") or (coin or {}).get("id"),
        "pools": [{"name": p.get("name"), "address": p.get("address"), "reserve_usd": fnum(p.get("reserve_in_usd")),
                   "volume_24h_usd": fnum((p.get("volume_usd") or {}).get("h24")),
                   "created_at": p.get("pool_created_at")} for p in pools[:5]],
        "found": bool(a or i),
    }


def enrich(c, mint, a, i, pools):
    """Price history (pool OHLCV), same-category comparables, Solana RPC cross-check."""
    out = {"change_24h_pct": None, "drawdown_24h_pct": None, "comparables": [],
           "rpc_mint_authority": "unchecked", "rpc_freeze_authority": "unchecked"}
    if pools and pools[0].get("address"):
        o = c.get(f"/onchain/networks/solana/pools/{pools[0]['address']}/ohlcv/hour?aggregate=1&limit=24&token={mint}") or {}
        rows = ((o.get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
        if len(rows) >= 2:
            newest, oldest = rows[0], rows[-1]
            if oldest[1]:
                out["change_24h_pct"] = round((newest[4] - oldest[1]) / oldest[1] * 100, 2)
            hi = max(r[2] for r in rows)
            if hi:
                out["drawdown_24h_pct"] = round((newest[4] - hi) / hi * 100, 2)
    coin_id = a.get("coingecko_coin_id") or i.get("coingecko_coin_id")
    if c.key and coin_id:
        coin = c.get(f"/coins/{coin_id}?localization=false&tickers=false&market_data=false&community_data=false&developer_data=false") or {}
        cats = coin.get("categories") or []
        if cats:
            listing = c.get("/coins/categories/list") or []
            pick = next((x for x in cats if "meme" in x.lower()), next((x for x in cats if "solana" in x.lower()), cats[-1]))
            cid = next((x["category_id"] for x in listing if x.get("name") == pick), None)
            if cid:
                peers = c.get(f"/coins/markets?vs_currency=usd&category={cid}&order=market_cap_desc&per_page=15&page=1") or []
                out["comparables"] = [{"id": x.get("id"), "symbol": (x.get("symbol") or "").upper(),
                                       "market_cap_usd": x.get("market_cap"),
                                       "change_24h_pct": x.get("price_change_percentage_24h")}
                                      for x in peers if isinstance(x, dict)
                                      and (x.get("symbol") or "").lower() not in
                                      ("usdt","usdc","usds","dai","busd","fdusd","pyusd","usdg")][:5]
                out["category"] = pick
    rpc_url = os.environ.get("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "getAccountInfo",
                       "params": [mint, {"encoding": "jsonParsed"}]}).encode()
    for _ in range(2):
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    rpc_url, data=body, headers={"content-type": "application/json"}), timeout=20) as r:
                info = (((json.load(r).get("result") or {}).get("value") or {}).get("data") or {}).get("parsed", {}).get("info", {})
            if info:
                out["rpc_mint_authority"] = info.get("mintAuthority")
                out["rpc_freeze_authority"] = info.get("freezeAuthority")
            break
        except Exception:
            continue
    return out


def resolve(c, query):
    """Ticker/symbol -> Solana mint via CoinGecko search; mint passes through."""
    if len(query) >= 32 and all(ch.isalnum() for ch in query):
        return query
    if not c.key:
        return query
    hits = (c.get(f"/search?query={urllib.parse.quote(query)}") or {}).get("coins") or []
    for h in hits[:5]:
        coin = c.get(f"/coins/{h['id']}?localization=false&tickers=false&market_data=false&community_data=false&developer_data=false") or {}
        mint = (coin.get("platforms") or {}).get("solana")
        if mint:
            return mint
    return query


def score(d: dict):
    """Deterministic 0-100 safety score. Returns (score, [(points, reason)])."""
    s, why = 100, []
    def hit(points, reason):
        nonlocal s
        s -= points; why.append((-points, reason))
    if d["is_honeypot"]:
        hit(60, "honeypot flag set")
    if d["mint_authority"]:
        hit(20, "mint authority still enabled (supply can grow)")
    if d["freeze_authority"]:
        hit(15, "freeze authority still enabled (balances can be frozen)")
    if d["gt_score"] is not None and d["gt_score"] < 50:
        hit(20, f"GT Score {d['gt_score']:.0f} below 50")
    elif d["gt_score"] is not None and d["gt_score"] < 70:
        hit(10, f"GT Score {d['gt_score']:.0f} below 70")
    if d["top10_pct"] is not None and d["top10_pct"] >= 50:
        hit(20, f"top 10 holders control {d['top10_pct']:.1f}%")
    elif d["top10_pct"] is not None and d["top10_pct"] >= 30:
        hit(10, f"top 10 holders control {d['top10_pct']:.1f}%")
    if d["dev_holding_pct"] is not None and d["dev_holding_pct"] >= 10:
        hit(15, f"developer holds {d['dev_holding_pct']:.1f}%")
    if d["reserve_usd"] is not None and d["reserve_usd"] < 10_000:
        hit(20, f"total DEX reserve only {money(d['reserve_usd'])}")
    elif d["reserve_usd"] is not None and d["reserve_usd"] < 100_000:
        hit(10, f"total DEX reserve {money(d['reserve_usd'])} under $100K")
    if d["volume_24h_usd"] is not None and d["reserve_usd"]:
        ratio = d["volume_24h_usd"] / d["reserve_usd"]
        if ratio > 5:
            hit(10, f"24h volume is {ratio:.1f}x reserve (churn/wash risk)")
    if d["holder_count"] is not None and d["holder_count"] < 100:
        hit(10, f"only {d['holder_count']} holders")
    # Missing data is risk, not safety: brand-new tokens must not score 100.
    if d["gt_score"] is None:
        hit(15, "no GT Score yet (token too new/unindexed)")
    if d["top10_pct"] is None:
        hit(10, "holder concentration unknown")
    if d["holder_count"] is None:
        hit(10, "holder count unknown")
    pool_reserve = sum(p["reserve_usd"] or 0 for p in d.get("pools") or [])
    if d["reserve_usd"] is None and pool_reserve and pool_reserve < 10_000:
        hit(20, f"top pools hold only {money(pool_reserve)} reserve")
    if d["fdv_usd"] is not None and d["fdv_usd"] < 10_000:
        hit(10, f"FDV only {money(d['fdv_usd'])}")
    ages = [p["created_at"] for p in d.get("pools") or [] if p.get("created_at")]
    if ages:
        try:
            newest = max(datetime.fromisoformat(a.replace("Z", "+00:00")) for a in ages)
            if (datetime.now(timezone.utc) - newest).total_seconds() < 86_400:
                hit(15, "newest top pool is under 24h old")
        except ValueError:
            pass
    return max(s, 0), why


def verdict(s):
    return "LOWER RISK" if s >= 75 else "CAUTION" if s >= 50 else "HIGH RISK / AVOID"


L = {
    "en": {"memo": "Due-diligence memo", "verdict": "Verdict", "score": "Safety score (agent's own rules)",
           "why": "Why points were deducted", "none": "no deductions", "changed": "Changed since last check",
           "first": "first check recorded; run again later to see changes"},
    "id": {"memo": "Memo due-diligence", "verdict": "Vonis", "score": "Skor keamanan (aturan agen sendiri)",
           "why": "Alasan poin dikurangi", "none": "tidak ada pengurangan", "changed": "Berubah sejak cek terakhir",
           "first": "cek pertama tercatat; jalankan lagi nanti untuk melihat perubahan"},
}


def memo(d, lang="en", changes=None):
    t, s, why = L[lang], *score(d)
    lines = [f"# {t['memo']}: {d['name']} ({d['symbol']})", "",
             f"- Mint: `{d['mint']}`",
             f"- Price: {money(d['price_usd'])} · Market cap: {money(d['market_cap_usd'])} · FDV: {money(d['fdv_usd'])} [tokens]",
             f"- DEX reserve: {money(d['reserve_usd'])} · 24h volume: {money(d['volume_24h_usd'])} [tokens]",
             f"- GT Score: {d['gt_score'] if d['gt_score'] is not None else 'n/a'} · Honeypot: {d['is_honeypot']} [token/info]",
             f"- Mint authority: {d['mint_authority'] or 'renounced/none'} · Freeze authority: {d['freeze_authority'] or 'renounced/none'} [token/info]",
             f"- Holders: {d['holder_count']} · Top-10 share: {d['top10_pct']}% · Largest: {d['largest_holder_pct']}% [top_holders]",
             f"- Developer holding: {d['dev_holding_pct']}% [token/info]",
             f"- Categories: {', '.join(d['categories'][:5]) or 'n/a'} [token/info]",
             f"- 24h price change: {d.get('change_24h_pct')}% · drawdown from 24h high: {d.get('drawdown_24h_pct')}% [pool/ohlcv/hour]",
             f"- Solana RPC cross-check: mint authority {d.get('rpc_mint_authority')}, freeze authority {d.get('rpc_freeze_authority')} [Solana getAccountInfo]"]
    for peer in d.get("comparables") or []:
        lines.append(f"- Comparable ({d.get('category')}): {peer['symbol']} mcap {money(peer['market_cap_usd'])}, 24h {peer['change_24h_pct']}% [coins/markets?category]")
    for p in d["pools"][:3]:
        lines.append(f"- Pool {p['name']}: reserve {money(p['reserve_usd'])}, 24h vol {money(p['volume_24h_usd'])}, since {p['created_at']} [tokens?include=top_pools]")
    lines += ["", f"## {t['verdict']}: {verdict(s)} — {t['score']}: {s}/100", "", f"### {t['why']}"]
    lines += [f"- {pts} {reason}" for pts, reason in why] or [f"- {t['none']}"]
    if changes is not None:
        lines += ["", f"### {t['changed']}"]
        lines += [f"- {ch}" for ch in changes] or [f"- {t['first']}"]
    lines += ["", "_Data by CoinGecko API. Scores/verdicts are this agent's own rules, not CoinGecko fields. Not financial advice._"]
    return "\n".join(lines)


def diff(old, new):
    out = []
    for k in ("price_usd", "reserve_usd", "volume_24h_usd", "gt_score", "top10_pct", "holder_count"):
        o, n = old.get(k), new.get(k)
        if o is None or n is None or o == n:
            continue
        pct = f" ({(n-o)/o*100:+.1f}%)" if o else ""
        out.append(f"{k}: {o} -> {n}{pct}")
    so, sn = score(old)[0], score(new)[0]
    if so != sn:
        out.append(f"safety score: {so} -> {sn} ({verdict(sn)})")
    return out


def scan(c: Client, min_reserve, limit):
    data = c.get("/onchain/networks/solana/new_pools?include=base_token,dex&page=1") or {}
    inc = {x["id"]: (x.get("attributes") or {}) for x in data.get("included") or []}
    rows = []
    for p in data.get("data") or []:
        a = p.get("attributes") or {}
        rel = ((p.get("relationships") or {}).get("base_token") or {}).get("data") or {}
        base = inc.get(rel.get("id"), {})
        reserve = fnum(a.get("reserve_in_usd"))
        if reserve is None or reserve < min_reserve:
            continue
        rows.append({"pool": a.get("name"), "reserve_usd": reserve,
                     "volume_24h_usd": fnum((a.get("volume_usd") or {}).get("h24")),
                     "created_at": a.get("pool_created_at"), "base_symbol": base.get("symbol"),
                     "base_address": base.get("address")})
        if len(rows) >= limit:
            break
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("check", "watch"):
        p = sub.add_parser(name); p.add_argument("mint")
        p.add_argument("--lang", choices=("en", "id"), default="en"); p.add_argument("--json", action="store_true"); p.add_argument("--html", metavar="FILE")
    p = sub.add_parser("scan"); p.add_argument("--min-reserve", type=float, default=10_000)
    p.add_argument("--limit", type=int, default=10); p.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    c = Client()
    if args.cmd == "scan":
        rows = scan(c, args.min_reserve, args.limit)
        print(json.dumps(rows, indent=2) if args.json else "\n".join(
            f"{r['base_symbol']} {r['pool']} reserve {money(r['reserve_usd'])} vol24h {money(r['volume_24h_usd'])} since {r['created_at']} mint {r['base_address']}"
            for r in rows) or "no new pools above the reserve gate")
        return 0
    args.mint = resolve(c, args.mint)
    d = fetch_token(c, args.mint)
    if not d["found"]:
        print(f"No CoinGecko onchain data for {args.mint} (unknown mint or API unreachable).", file=sys.stderr)
        return 1
    changes = None
    if args.cmd == "watch":
        state = json.loads(STATE.read_text()) if STATE.exists() else {}
        changes = diff(state[args.mint], d) if args.mint in state else []
        state[args.mint] = {**d, "checked_at": datetime.now(timezone.utc).isoformat()}
        STATE.write_text(json.dumps(state, indent=2))
    if args.json:
        s, why = score(d)
        print(json.dumps({**d, "safety_score": s, "verdict": verdict(s),
                          "deductions": why, "changes": changes, "api_calls": c.calls}, indent=2))
    else:
        text = memo(d, args.lang, changes)
        print(text)
        if getattr(args, "html", None):
            import html as _h
            Path(args.html).write_text(
                "<!doctype html><meta charset=utf-8><title>Long Tail Agent memo</title>"
                "<body style='font-family:system-ui;max-width:760px;margin:40px auto;padding:0 20px;line-height:1.55'>"
                f"<pre style='white-space:pre-wrap'>{_h.escape(text)}</pre></body>")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
