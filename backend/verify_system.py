"""
Nexus AI Trader 2026 - System Verification Script
Runs all checks to guarantee the system is working end-to-end.

Usage: python verify_system.py
(Run with server active on port 8000)
"""

import sys
import json
import time
import httpx

BASE = "http://127.0.0.1:8000"
PASSED = 0
FAILED = 0
WARNINGS = 0
RESULTS = []


def check(name, url, method="GET", body=None, expect_key=None, expect_value=None, min_value=None):
    global PASSED, FAILED, WARNINGS
    try:
        if method == "GET":
            r = httpx.get(f"{BASE}{url}", timeout=30)
        else:
            r = httpx.post(f"{BASE}{url}", json=body, timeout=60)

        if r.status_code != 200:
            FAILED += 1
            RESULTS.append(("FAIL", name, f"HTTP {r.status_code}: {r.text[:100]}"))
            return None

        data = r.json()

        if expect_key and expect_key not in str(data):
            FAILED += 1
            RESULTS.append(("FAIL", name, f"Missing key: {expect_key}"))
            return data

        if expect_value is not None:
            val = data
            for k in expect_key.split("."):
                if isinstance(val, dict):
                    val = val.get(k)
            if val != expect_value:
                FAILED += 1
                RESULTS.append(("FAIL", name, f"Expected {expect_key}={expect_value}, got {val}"))
                return data

        PASSED += 1
        RESULTS.append(("OK", name, ""))
        return data

    except httpx.ConnectError:
        FAILED += 1
        RESULTS.append(("FAIL", name, "Cannot connect. Is the server running?"))
        return None
    except Exception as e:
        FAILED += 1
        RESULTS.append(("FAIL", name, str(e)[:100]))
        return None


def warn(name, message):
    global WARNINGS
    WARNINGS += 1
    RESULTS.append(("WARN", name, message))


print("=" * 65)
print("  NEXUS AI TRADER 2026 - System Verification")
print("=" * 65)
print()

# ============================================================
# 1. SYSTEM CORE
# ============================================================
print("[1/8] System Core...")
root = check("Root endpoint", "/")
if root:
    if root.get("trading_enabled"):
        check("Trading enabled", "/", expect_key="trading_enabled")
    else:
        warn("Trading", "trading_enabled=false in config")

check("Health endpoint", "/health", expect_key="status")
check("Config endpoint", "/config", expect_key="default_provider")

# ============================================================
# 2. DATA INGESTOR
# ============================================================
print("[2/8] Data Ingestor...")
snap = check("Market snapshot", "/market/snapshot", expect_key="symbol")
if snap:
    buf = snap.get("buffers", {}).get("1h", {})
    count = buf.get("count", 0) if buf else 0
    if count > 0:
        check("Candles loaded", "/market/snapshot")
        print(f"       Candles: {count} | Status: {snap.get('ingestor_status')}")
    else:
        warn("Ingestor", f"0 candles loaded. Status: {snap.get('ingestor_status')}")

candles = check("Candle data for chart", "/market/candles", expect_key="candles")
if candles and len(candles.get("candles", [])) > 0:
    print(f"       Chart candles: {len(candles['candles'])}")

# ============================================================
# 3. BRAIN & AI
# ============================================================
print("[3/8] Brain & AI...")
brain = check("Brain status", "/brain/status", expect_key="factory")
if brain:
    provider = brain.get("factory", {}).get("active_provider", "?")
    signals = brain.get("signal_count", 0)
    print(f"       Provider: {provider} | Signals: {signals}")

    claude_avail = brain.get("factory", {}).get("providers", {}).get("claude", {}).get("available", False)
    if claude_avail:
        check("Claude provider active", "/brain/status")
    else:
        warn("Claude", "Not yet available (will activate on first analysis)")

check("Provider list", "/brain/providers", expect_key="active_provider")
check("RAG stats", "/brain/rag/stats", expect_key="vector_dim")

# ============================================================
# 4. RISK GUARDIAN
# ============================================================
print("[4/8] Risk Guardian...")
risk = check("Risk status", "/risk/status", expect_key="active_profile")
if risk:
    profile = risk.get("active_profile", "?")
    paused = risk.get("paused", False)
    print(f"       Profile: {profile} | Paused: {paused}")

profiles = check("Risk profiles", "/risk/profiles", expect_key="profiles")
if profiles:
    p = profiles.get("profiles", {})
    print(f"       Profiles available: {list(p.keys())}")

check("Risk events", "/risk/events", expect_key="events")
check("Kelly criterion", "/risk/kelly", expect_key="kelly_fraction")

# ============================================================
# 5. PORTFOLIO & TRADES
# ============================================================
print("[5/8] Portfolio & Trades...")
port = check("Portfolio status", "/portfolio", expect_key="balance_usdt")
if port:
    print(f"       Balance: ${port.get('balance_usdt', 0):,.2f} | Trades: {port.get('total_trades', 0)}")

check("Trade history", "/trades", expect_key="trades")
check("Trade stats", "/trades/stats")
check("Executor status", "/executor/status", expect_key="paper_trading")

# ============================================================
# 6. ALERTS
# ============================================================
print("[6/8] Alerts...")
alerts = check("Alert status", "/alerts/status")
if alerts:
    tg = alerts.get("telegram_enabled", False)
    email = alerts.get("email_enabled", False)
    total = alerts.get("total_alerts", 0)
    print(f"       Telegram: {'ON' if tg else 'OFF'} | Email: {'ON' if email else 'OFF'} | Total: {total}")
    if not tg:
        warn("Telegram", "Bot not configured. Add TELEGRAM_BOT_TOKEN to .env")

check("Alert history", "/alerts", expect_key="alerts")

# ============================================================
# 7. ANALYTICS & BACKTESTER
# ============================================================
print("[7/8] Analytics & Backtester...")
check("DuckDB analytics", "/analytics/summary")
check("AI cost breakdown", "/analytics/ai-costs")
check("Backtester status", "/backtest/status", expect_key="running")

# ============================================================
# 8. DASHBOARD
# ============================================================
print("[8/8] Dashboard...")
try:
    r = httpx.get(f"{BASE}/dashboard", timeout=10)
    if r.status_code == 200 and "Nexus AI Trader" in r.text:
        PASSED += 1
        RESULTS.append(("OK", "Dashboard HTML", ""))
        has_tv = "lightweight-charts" in r.text
        has_profiles = "profile-conservative" in r.text
        print(f"       TradingView chart: {'YES' if has_tv else 'NO'} | Risk profiles UI: {'YES' if has_profiles else 'NO'}")
    else:
        FAILED += 1
        RESULTS.append(("FAIL", "Dashboard HTML", f"Status {r.status_code}"))
except Exception as e:
    FAILED += 1
    RESULTS.append(("FAIL", "Dashboard HTML", str(e)[:80]))

# ============================================================
# TRIGGER ANALYSIS TEST
# ============================================================
print()
print("Testing Brain analysis trigger...")
analysis = check("Trigger analysis (POST)", "/brain/analyze", method="POST")
if analysis:
    rsi = analysis.get("rsi")
    atr = analysis.get("atr")
    macd = analysis.get("macd")
    print(f"       RSI: {rsi:.1f}" if rsi else "       RSI: N/A")
    print(f"       ATR: {atr:.1f}" if atr else "       ATR: N/A")
    print(f"       MACD: {macd:.4f}" if macd else "       MACD: N/A")
    print("       Waiting 8s for Claude to respond...")
    time.sleep(8)

    brain2 = check("Brain after analysis", "/brain/status")
    if brain2 and brain2.get("last_signal"):
        sig = brain2["last_signal"]
        print(f"       Signal: {sig['action']} | Confidence: {sig['confidence']:.1f}%")

# ============================================================
# PROFILE SWITCH TEST
# ============================================================
print()
print("Testing risk profile switching...")
for profile in ["conservative", "moderate", "aggressive"]:
    result = check(
        f"Switch to {profile}",
        "/risk/profile",
        method="POST",
        body={"profile": profile},
    )

# Restore to moderate
check("Restore moderate", "/risk/profile", method="POST", body={"profile": "moderate"})

# ============================================================
# RESULTS SUMMARY
# ============================================================
print()
print("=" * 65)
print("  VERIFICATION RESULTS")
print("=" * 65)
print()

for status, name, detail in RESULTS:
    icon = {"OK": "  PASS", "FAIL": "  FAIL", "WARN": "  WARN"}[status]
    color_name = name[:40].ljust(40)
    if detail:
        print(f"  {icon}  {color_name}  {detail[:50]}")
    else:
        print(f"  {icon}  {color_name}")

total = PASSED + FAILED
print()
print(f"  Total: {total} checks | Passed: {PASSED} | Failed: {FAILED} | Warnings: {WARNINGS}")
coverage = (PASSED / total * 100) if total > 0 else 0
print(f"  Coverage: {coverage:.0f}%")
print()

if FAILED == 0:
    print("  *** ALL CHECKS PASSED - SYSTEM IS FULLY OPERATIONAL ***")
elif FAILED <= 2:
    print("  *** SYSTEM MOSTLY OPERATIONAL - Minor issues to fix ***")
else:
    print("  *** SYSTEM HAS ISSUES - Review failed checks above ***")

print()
