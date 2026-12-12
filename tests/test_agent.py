import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from agent import score, verdict, diff, money

BASE = dict(is_honeypot=False, mint_authority=None, freeze_authority=None, gt_score=90,
            top10_pct=10, dev_holding_pct=0, reserve_usd=1_000_000, volume_24h_usd=100_000,
            holder_count=10_000, price_usd=1.0, fdv_usd=1_000_000, pools=[])

def test_clean_token_scores_high():
    s, why = score(BASE); assert s == 100 and why == [] and verdict(s) == "LOWER RISK"

def test_honeypot_and_authorities_crush_score():
    d = {**BASE, "is_honeypot": True, "mint_authority": "x", "freeze_authority": "y"}
    s, _ = score(d); assert s == 5 and verdict(s) == "HIGH RISK / AVOID"

def test_concentration_and_thin_liquidity():
    d = {**BASE, "top10_pct": 65, "reserve_usd": 5_000, "holder_count": 40}
    s, why = score(d); assert s == 40 and len(why) == 4  # + volume/reserve churn

def test_diff_reports_price_and_score_change():
    old = {**BASE}; new = {**BASE, "price_usd": 1.5, "mint_authority": "x"}
    out = diff(old, new)
    assert any("+50.0%" in x for x in out) and any("safety score: 100 -> 80" in x for x in out)

def test_money_formats():
    assert money(1_500_000) == "$1.50M" and money(None) == "n/a"
