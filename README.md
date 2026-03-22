# Nexus AI Trader 2026

**Plataforma de Trading Agentico** - Consenso Multi-Proveedor . Memoria RAG . Riesgo Multinivel

---

## Quick Start (Windows)

### 1. Clonar / Copiar el proyecto

```powershell
cd C:\Users\maguiar\Documents\Proyectos de Claude\nexus-trader
```

### 2. Setup del Backend (Python)

```powershell
cd backend

# Crear virtual environment
python -m venv venv

# Activar venv
.\venv\Scripts\Activate.ps1

# Instalar dependencias
pip install -r requirements.txt
```

> **Nota sobre TA-Lib:** Si `ta-lib` falla al instalar, no te preocupes.
> Para la Fase 1, el sistema funciona sin TA-Lib (usa calculos propios).
> Si queres instalarlo despues, descarga el wheel precompilado desde
> https://github.com/cgohlke/talib-build/releases

### 3. Obtener API Key de Binance Testnet (GRATIS)

1. Ir a **https://testnet.binancefuture.com/**
2. Click en **"Log In with GitHub"** (necesitas cuenta de GitHub)
3. Una vez logueado, ir a la esquina superior derecha -> **API Management**
4. Click **"Create API"** -> copiar **API Key** y **Secret Key**
5. El testnet te da fondos ficticios automaticamente para practicar

### 4. Configurar Variables de Entorno

```powershell
# Desde la raiz del proyecto (nexus-trader/)
copy .env.example .env
```

Editar `.env` con tus valores:
```env
BINANCE_API_KEY=tu_api_key_de_testnet
BINANCE_API_SECRET=tu_secret_de_testnet
BINANCE_TESTNET=true
```

> Las API keys de Claude, Gemini y Telegram se configuran en la Fase 2.
> Por ahora solo necesitas Binance Testnet.

### 5. Inicializar Base de Datos

```powershell
cd backend
python database.py
```

Deberias ver:
```
Applying migration 001_trades.sql...
Applying migration 002_risk_events.sql...
Applying migration 003_ai_reasoning_log.sql...
Applying migration 004_portfolio_snapshots.sql...
Database initialization complete!
```

### 6. Ejecutar el Sistema

```powershell
cd backend
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

### 7. Verificar que Funciona

Abrir en el navegador:

- **http://localhost:8000/** -> Info del sistema
- **http://localhost:8000/health** -> Estado de todos los modulos
- **http://localhost:8000/market/snapshot** -> Datos de mercado actuales
- **http://localhost:8000/docs** -> Documentacion Swagger automatica

### 8. Ejecutar Tests

```powershell
cd backend
pytest tests/test_phase1.py -v
```

---

## Estructura del Proyecto

```
nexus-trader/
|-- backend/               # Python / FastAPI
|   |-- main.py            # Entry point
|   |-- config.py          # Environment config
|   |-- database.py        # SQLite migrations
|   |-- event_bus.py       # Inter-module communication
|   |-- logger.py          # Structured JSON logging
|   |-- modules/
|   |   |-- brain/         # AI Core (Phase 2)
|   |   |   |-- factory.py
|   |   |   |-- providers/ # claude.py, gemini.py, ollama.py
|   |   |   |-- agents/    # technical, sentiment, macro
|   |   |   +-- memory/    # LanceDB RAG
|   |   |-- risk/          # Risk Guardian L1-L11 (Phase 3)
|   |   |-- ingestor/      # Market data WebSocket
|   |   |-- executor/      # Order execution
|   |   |-- portfolio/     # Portfolio tracking
|   |   |-- alerts/        # Telegram + Email
|   |   |-- health/        # Health monitoring
|   |   +-- backtester/    # Strategy backtesting
|   |-- models/            # Pydantic v2 schemas
|   |-- prompts/           # Jinja2 templates
|   |-- migrations/        # SQL migrations
|   +-- tests/
|-- frontend/              # React 18 + Tailwind (Phase 3)
|-- data/                  # SQLite + LanceDB + logs (gitignored)
|-- .env.example
+-- README.md
```

---

## Roadmap

| Fase | Semanas | Estado |
|------|---------|--------|
| **Fase 1:** Cimientos (DB, Ingestor, Health) | 1-2 | ACTUAL |
| **Fase 2:** Brain + Backtester (AI, RAG, Prompts) | 3-4 | Proximo |
| **Fase 3:** Multi-Agente + Risk + Frontend | 5-6 | Pendiente |
| **Fase 4:** Paper Trading + Produccion | 7-8 | Pendiente |

---

## Stack

**Backend:** Python 3.12 . FastAPI . SQLite . LanceDB . CCXT Pro
**Frontend:** React 18 . Tailwind CSS . Recharts
**IA:** Claude Sonnet 4 (primario) . Gemini 2.5 Pro (alternativo) . Ollama/Mistral 7B (fallback local)
