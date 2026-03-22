"""Quick script to reset trades DB for fresh scalping start."""
import sqlite3
import sys
from pathlib import Path

db_path = Path(__file__).parent.parent / "data" / "nexus.db"
print(f"DB: {db_path}")

conn = sqlite3.connect(str(db_path))

# Count existing trades
count = conn.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
print(f"Existing trades: {count}")

# Delete all trades (fresh start for scalping)
conn.execute("DELETE FROM trades")
conn.execute("DELETE FROM risk_events")
conn.execute("DELETE FROM ai_reasoning_log")
conn.execute("DELETE FROM portfolio_snapshots")
conn.commit()

print("All trades, risk events, AI logs, and snapshots cleared.")
print("Fresh start for scalping mode with $100.")

conn.close()
