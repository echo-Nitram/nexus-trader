"""
Nexus AI Trader 2026 - Main Entry Point
Supports Scalping (1m/5s/$100/10x) and Swing (1h/30s/$10k) modes.
"""
import asyncio
import json
import random
from contextlib import asynccontextmanager
from datetime import datetime
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from config import settings, ensure_directories
from database import run_migrations, init_lancedb, get_connection
from event_bus import EventBus, Event, EventChannel
from logger import setup_logging, get_logger
from models.events import MarketSnapshot
from modules.health.monitor import HealthMonitor
from modules.ingestor.data_ingestor import DataIngestor
from modules.brain.agile_brain import AgileBrain
from modules.risk.guardian import RiskGuardian
from modules.executor.engine import ExecutionEngine
from modules.portfolio.tracker import PortfolioTracker
from modules.alerts.alert_manager import AlertManager
from modules.backtester.engine import BacktesterEngine
from dashboard import DASHBOARD_HTML

log = get_logger("main")
event_bus = EventBus()
health_monitor = HealthMonitor(event_bus)
data_ingestor = DataIngestor(event_bus)
agile_brain = AgileBrain(event_bus)
risk_guardian = RiskGuardian(event_bus)
execution_engine = ExecutionEngine(event_bus)
portfolio_tracker = PortfolioTracker(event_bus)
alert_manager = AlertManager(event_bus)
backtester = BacktesterEngine()
_tasks = []

@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging(); ensure_directories()
    log.info("=" * 60); log.info("  NEXUS AI TRADER 2026 v3.0 - Starting..."); log.info("=" * 60)
    run_migrations(); init_lancedb()
    _tasks.append(asyncio.create_task(event_bus.start()))
    _tasks.append(asyncio.create_task(health_monitor.start()))
    _tasks.append(asyncio.create_task(data_ingestor.start()))
    _tasks.append(asyncio.create_task(agile_brain.start()))
    execution_engine.set_data_ingestor(data_ingestor)
    _tasks.append(asyncio.create_task(execution_engine.start_position_monitor()))
    mode = f"SCALPING {settings.scalping_timeframe}/{settings.scalping_poll_interval}s/${settings.scalping_starting_balance}/{settings.scalping_leverage}x" if settings.scalping_mode else "SWING 1h/30s/$10000"
    log.info(f"Mode: {mode}")
    log.info(f"Provider: {agile_brain.factory.active_provider_name} | Symbol: {settings.default_symbol} | Paper: {settings.paper_trading}")
    log.info(f"Telegram: {'ON' if alert_manager._telegram_available else 'OFF'}")
    yield
    execution_engine.stop_monitoring()
    for t in [agile_brain, data_ingestor, health_monitor, event_bus]:
        try: await t.stop()
        except: pass
    for t in _tasks:
        t.cancel()
        try: await t
        except: pass

app = FastAPI(title="Nexus AI Trader 2026", version="3.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

class ProviderSwitchRequest(BaseModel):
    provider: str
class ProfileSwitchRequest(BaseModel):
    profile: str
class ForceTradeRequest(BaseModel):
    action: str = "BUY"
    confidence: float = 85.0

def _tf():
    return settings.scalping_timeframe if settings.scalping_mode else "1h"

@app.get("/")
async def root():
    return {"name": "Nexus AI Trader 2026", "version": "3.0.0", "mode": "scalping" if settings.scalping_mode else "swing", "provider": agile_brain.factory.active_provider_name, "symbol": settings.default_symbol, "leverage": settings.scalping_leverage if settings.scalping_mode else 1, "paper_trading": settings.paper_trading}

@app.get("/health")
async def health_check():
    return health_monitor.get_system_health()

@app.get("/config")
async def get_config():
    return {"scalping_mode": settings.scalping_mode, "scalping_timeframe": settings.scalping_timeframe, "scalping_leverage": settings.scalping_leverage, "starting_balance": settings.scalping_starting_balance if settings.scalping_mode else 10000, "paper_trading": settings.paper_trading}

@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard():
    return DASHBOARD_HTML

@app.get("/market/snapshot")
async def get_market_snapshot():
    buffers = {}
    for tf, buf in data_ingestor.candle_buffers.items():
        buffers[tf] = {"count": len(buf), "latest": {"close": buf[-1].close, "volume": buf[-1].volume, "timestamp": buf[-1].timestamp.isoformat()} if buf else None}
    return {"symbol": data_ingestor.symbol, "buffers": buffers, "ingestor_status": data_ingestor.get_health().status.value, "fear_greed": data_ingestor._fear_greed, "funding_rate": data_ingestor._funding_rate}

@app.get("/market/candles")
async def get_candles():
    buffer = data_ingestor.candle_buffers.get(_tf())
    if not buffer: return {"candles": [], "count": 0, "timeframe": _tf()}
    seen = {}
    for c in buffer:
        ts = int(c.timestamp.timestamp())
        seen[ts] = {"time": ts, "open": c.open, "high": c.high, "low": c.low, "close": c.close}
    candles = sorted(seen.values(), key=lambda x: x["time"])
    return {"candles": candles, "count": len(candles), "timeframe": _tf(), "symbol": data_ingestor.symbol}

@app.get("/brain/status")
async def brain_status():
    return agile_brain.get_status()

@app.get("/brain/providers")
async def list_providers():
    return agile_brain.factory.get_status()

@app.post("/brain/provider")
async def switch_provider(request: ProviderSwitchRequest):
    success = await agile_brain.switch_provider(request.provider)
    if not success: raise HTTPException(400, f"Failed to switch to '{request.provider}'")
    return {"status": "switched", "active_provider": agile_brain.factory.active_provider_name}

@app.post("/brain/provider/check")
async def check_providers():
    return {"providers": await agile_brain.factory.check_all_providers(), "active": agile_brain.factory.active_provider_name}

@app.get("/brain/rag/stats")
async def rag_stats():
    return agile_brain.rag.get_stats()

@app.post("/brain/analyze")
async def trigger_analysis():
    buffer = data_ingestor.candle_buffers.get(_tf())
    if not buffer or len(buffer) < 2: raise HTTPException(400, "Not enough data")
    candles_list = list(buffer)
    indicators = DataIngestor._compute_indicators(candles_list)
    snapshot = MarketSnapshot(symbol=data_ingestor.symbol, timeframe=_tf(), candles=candles_list[-50:], indicators=indicators, timestamp=datetime.utcnow())
    await event_bus.publish(Event(channel=EventChannel.MARKET_SNAPSHOT, data=snapshot, source="manual_trigger"))
    return {"status": "triggered", "timeframe": _tf(), "candles": len(snapshot.candles), "rsi": indicators.rsi_14, "atr": indicators.atr_14, "macd": indicators.macd_histogram, "bb_upper": indicators.bb_upper, "bb_lower": indicators.bb_lower}

@app.get("/risk/status")
async def risk_status():
    return risk_guardian.get_status()

@app.get("/risk/events")
async def risk_events():
    try:
        conn = get_connection()
        events = [dict(r) for r in conn.execute("SELECT * FROM risk_events ORDER BY created_at DESC LIMIT 20").fetchall()]
        conn.close()
        return {"events": events, "count": len(events)}
    except Exception as e: return {"events": [], "error": str(e)}

@app.post("/risk/kill-switch")
async def activate_kill_switch():
    await risk_guardian.kill_switch()
    return {"status": "KILL SWITCH ACTIVATED"}

@app.post("/risk/resume")
async def resume_trading():
    risk_guardian.resume_trading()
    return {"status": "Trading resumed"}

from modules.risk.profiles import list_profiles, RISK_PROFILES

@app.get("/risk/profiles")
async def get_risk_profiles():
    return {"profiles": list_profiles(), "active": risk_guardian.active_profile_name}

@app.post("/risk/profile")
async def switch_risk_profile(request: ProfileSwitchRequest):
    if request.profile not in RISK_PROFILES: raise HTTPException(400, f"Unknown: {request.profile}")
    risk_guardian.set_profile(request.profile)
    return {"status": "switched", "active_profile": risk_guardian.active_profile_name, "profile": risk_guardian.get_status()}

from modules.risk.kelly import calculate_kelly

@app.get("/risk/kelly")
async def get_kelly():
    return calculate_kelly()

@app.get("/portfolio")
async def portfolio_status():
    return portfolio_tracker.get_status()

@app.get("/portfolio/summary")
async def portfolio_financial_summary():
    try:
        conn = get_connection()
        closed = conn.execute("SELECT COUNT(*), COALESCE(SUM(CASE WHEN pnl_usd>0 THEN pnl_usd ELSE 0 END),0), COALESCE(SUM(CASE WHEN pnl_usd<0 THEN pnl_usd ELSE 0 END),0), COALESCE(SUM(pnl_usd),0), COALESCE(SUM(pnl_pct),0), COALESCE(SUM(fees_usd),0), COUNT(CASE WHEN pnl_usd>0 THEN 1 END), COUNT(CASE WHEN pnl_usd<=0 THEN 1 END) FROM trades WHERE status='CLOSED'").fetchone()
        open_trades = conn.execute("SELECT id, symbol, side, entry_price, quantity, fees_usd FROM trades WHERE status='OPEN'").fetchall()
        all_fees = conn.execute("SELECT COALESCE(SUM(fees_usd),0) FROM trades").fetchone()[0]
        ai_cost = conn.execute("SELECT COALESCE(SUM(cost_usd),0) FROM ai_reasoning_log").fetchone()[0]
        conn.close()
        price = 0
        buf = data_ingestor.candle_buffers.get(_tf())
        if buf and len(buf) > 0: price = buf[-1].close
        lev = settings.scalping_leverage if settings.scalping_mode else 1
        starting = settings.scalping_starting_balance if settings.scalping_mode else 10000.0
        open_pnl = 0
        for t in open_trades:
            e = t["entry_price"]
            if price > 0 and e > 0:
                pp = ((price - e) / e * 100 if t["side"] == "BUY" else (e - price) / e * 100) * lev
                open_pnl += starting * t["quantity"] * pp / 100
        net_closed = closed[3] or 0
        net_total = net_closed + open_pnl
        current_balance = starting + net_total - all_fees
        return {
            "starting_balance": starting, "current_balance": round(current_balance, 2), "current_price_btc": round(price, 2), "leverage": lev,
            "closed_trades": {"count": closed[0] or 0, "winners": closed[6] or 0, "losers": closed[7] or 0, "total_won_usd": round(closed[1] or 0, 2), "total_lost_usd": round(closed[2] or 0, 2), "net_pnl_usd": round(net_closed, 2)},
            "open_trades": {"count": len(open_trades), "unrealized_pnl_usd": round(open_pnl, 2)},
            "costs": {"total_trading_fees": round(all_fees, 2), "total_ai_costs": round(ai_cost, 4), "total_costs": round(all_fees + ai_cost, 2)},
            "net_result": {"total_pnl_usd": round(net_total, 2), "total_pnl_after_costs": round(net_total - all_fees - ai_cost, 2), "return_pct": round((current_balance - starting) / starting * 100, 2)},
        }
    except Exception as e: return {"error": str(e)}

@app.get("/executor/status")
async def executor_status():
    return execution_engine.get_status()

@app.get("/trades")
async def get_trades():
    try:
        conn = get_connection()
        trades = [dict(r) for r in conn.execute("SELECT * FROM trades ORDER BY opened_at DESC LIMIT 50").fetchall()]
        conn.close()
        return {"trades": trades, "count": len(trades)}
    except Exception as e: return {"trades": [], "error": str(e)}

@app.get("/trades/stats")
async def trade_stats():
    try:
        conn = get_connection()
        t = conn.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
        w = conn.execute("SELECT COUNT(*) FROM trades WHERE pnl_pct > 0").fetchone()[0]
        a = conn.execute("SELECT AVG(pnl_pct) FROM trades WHERE pnl_pct IS NOT NULL").fetchone()[0]
        conn.close()
        return {"total_trades": t, "winners": w, "losers": t-w, "win_rate": (w/t*100) if t>0 else 0, "avg_pnl_pct": a or 0}
    except Exception as e: return {"error": str(e)}

@app.post("/backtest/simple")
async def run_simple_backtest():
    if backtester._running: raise HTTPException(400, "Already running")
    result = await backtester.run_backtest(symbol="BTC/USDT", timeframe="1h", days=30, starting_balance=10000.0, use_ai=False)
    return result.to_dict()

@app.get("/backtest/status")
async def backtest_status():
    return backtester.get_status()

@app.get("/alerts")
async def get_alerts():
    return {"alerts": alert_manager.get_history(50), "status": alert_manager.get_status()}

@app.get("/alerts/status")
async def alerts_status():
    return alert_manager.get_status()

import duckdb

@app.get("/analytics/summary")
async def analytics_summary():
    try:
        conn = duckdb.connect()
        from config import DATA_DIR
        conn.execute(f"ATTACH '{DATA_DIR / 'nexus.db'}' AS nexus (TYPE sqlite)")
        stats = conn.execute("SELECT COUNT(*), COUNT(CASE WHEN pnl_pct>0 THEN 1 END), ROUND(AVG(pnl_pct),2), ROUND(SUM(pnl_usd),2), ROUND(SUM(fees_usd),2) FROM nexus.trades WHERE status='CLOSED'").fetchone()
        by_provider = conn.execute("SELECT provider_used, COUNT(*), ROUND(AVG(pnl_pct),2) FROM nexus.trades WHERE status='CLOSED' GROUP BY provider_used").fetchall()
        ai_costs = conn.execute("SELECT provider_used, COUNT(*), ROUND(SUM(cost_usd),4), ROUND(AVG(latency_ms),0) FROM nexus.ai_reasoning_log GROUP BY provider_used").fetchall()
        conn.close()
        return {"overall": {"total_trades": stats[0] or 0, "winners": stats[1] or 0, "avg_pnl": stats[2] or 0, "total_pnl_usd": stats[3] or 0, "total_fees": stats[4] or 0}, "by_provider": [{"provider": r[0], "trades": r[1], "avg_pnl": r[2]} for r in by_provider], "ai_costs": [{"provider": r[0], "calls": r[1], "cost": r[2], "latency": r[3]} for r in ai_costs]}
    except Exception as e: return {"error": str(e)}

@app.get("/analytics/ai-costs")
async def ai_cost_breakdown():
    try:
        conn = get_connection()
        rows = [dict(r) for r in conn.execute("SELECT provider_used, COUNT(*) as calls, ROUND(SUM(cost_usd),4) as total_cost, ROUND(AVG(latency_ms)) as avg_latency FROM ai_reasoning_log GROUP BY provider_used").fetchall()]
        conn.close()
        return {"costs": rows}
    except Exception as e: return {"error": str(e)}

# === Force Trade - DIRECT DB INSERT (bypasses Event Bus) ===
@app.post("/test/force-trade")
async def force_trade(request: ForceTradeRequest):
    buffer = data_ingestor.candle_buffers.get(_tf())
    if not buffer or len(buffer) < 2: raise HTTPException(400, f"No data for {_tf()}")
    price = buffer[-1].close
    profile = risk_guardian.active_profile
    action = request.action.upper()
    if settings.scalping_mode:
        sl_pct = profile.get("sl_pct", settings.scalping_sl_pct) / 100
        tp_pct = profile.get("tp_pct", settings.scalping_tp_pct) / 100
        sl = round(price * (1 - sl_pct), 2) if action == "BUY" else round(price * (1 + sl_pct), 2)
        tp = round(price * (1 + tp_pct), 2) if action == "BUY" else round(price * (1 - tp_pct), 2)
    else:
        indicators = DataIngestor._compute_indicators(list(buffer))
        atr = indicators.atr_14 or (price * 0.02)
        sl_m, tp_m = profile.get("sl_atr_multiplier", 1.5), profile.get("tp_atr_multiplier", 3.0)
        sl = round(price - atr * sl_m, 2) if action == "BUY" else round(price + atr * sl_m, 2)
        tp = round(price + atr * tp_m, 2) if action == "BUY" else round(price - atr * tp_m, 2)
    lev = settings.scalping_leverage if settings.scalping_mode else 1
    pos_size = round(0.5 * profile.get("position_size_multiplier", 1.0), 4)
    slippage = random.uniform(0.0001, 0.0003)
    exec_price = round(price * (1 + slippage if action == "BUY" else 1 - slippage), 2)
    fees = round(exec_price * pos_size * 0.0004, 4)
    order_id = f"FORCED-{int(datetime.utcnow().timestamp())}"
    votes = json.dumps({"technical": f"{action}({request.confidence}%)", "sentiment": f"{action}({request.confidence}%)", "macro": f"{action}({request.confidence}%)"})
    reasoning = f"FORCED: {action} @ {exec_price:.2f} SL:{sl:.2f} TP:{tp:.2f} Lev:{lev}x"
    try:
        conn = get_connection()
        conn.execute(
            "INSERT INTO trades (symbol, side, entry_price, quantity, stop_loss, take_profit, confidence, reasoning, agent_votes, provider_used, status, exchange_order_id, slippage_pct, fees_usd) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (settings.default_symbol, action, exec_price, pos_size, sl, tp, int(request.confidence), reasoning, votes, "claude", "OPEN", order_id, round(slippage*100, 4), fees)
        )
        conn.commit()
        trade_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.close()
        log.info(f"FORCED TRADE #{trade_id}: {action} {settings.default_symbol} @ {exec_price:.2f} | SL:{sl:.2f} TP:{tp:.2f} | Lev:{lev}x")
    except Exception as e:
        log.error(f"Force trade DB error: {e}")
        raise HTTPException(500, str(e))
    try:
        await event_bus.publish(Event(channel=EventChannel.ALERT, data={"level": "info", "message": f"FORCED: {action} @ {exec_price:.2f} | SL:{sl:.2f} TP:{tp:.2f} | {lev}x"}, source="force_trade"))
    except: pass
    return {"status": "trade_opened", "trade_id": trade_id, "action": action, "price": exec_price, "stop_loss": sl, "take_profit": tp, "leverage": lev, "profile": risk_guardian.active_profile_name}
