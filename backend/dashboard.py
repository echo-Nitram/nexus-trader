"""
Nexus AI Trader 2026 - Dashboard v3 (Scalping + Swing)
Dynamic timeframe, SL/TP %-based for scalping, ATR-based for swing.
"""

DASHBOARD_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Nexus AI Trader 2026</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <script>tailwind.config={theme:{extend:{colors:{nexus:{bg:'#0a0e17',card:'#111827',border:'#1e293b',accent:'#3b82f6',green:'#10b981',red:'#ef4444',yellow:'#f59e0b',text:'#e2e8f0',muted:'#64748b'}}}}}</script>
    <style>
        body{background:#0a0e17;color:#e2e8f0;font-family:'Inter',system-ui,sans-serif}
        .card{background:#111827;border:1px solid #1e293b;border-radius:12px;padding:16px}
        .status-dot{width:10px;height:10px;border-radius:50%;display:inline-block}
        .status-healthy{background:#10b981}.status-degraded{background:#f59e0b}.status-down{background:#ef4444}
        .btn{padding:8px 16px;border-radius:8px;font-weight:600;cursor:pointer;transition:all .2s;border:none}
        .btn-blue{background:#3b82f6;color:#fff}.btn-blue:hover{background:#2563eb}
        .btn-red{background:#ef4444;color:#fff}.btn-red:hover{background:#dc2626}
        .profile-btn{padding:10px 16px;border-radius:10px;cursor:pointer;transition:all .3s;border:2px solid transparent;text-align:center;flex:1}
        .profile-btn:hover{transform:translateY(-2px)}
        .profile-conservative{background:#0f172a;border-color:#1e293b}.profile-conservative.active{border-color:#10b981;background:#10b98115}
        .profile-moderate{background:#0f172a;border-color:#1e293b}.profile-moderate.active{border-color:#3b82f6;background:#3b82f615}
        .profile-aggressive{background:#0f172a;border-color:#1e293b}.profile-aggressive.active{border-color:#ef4444;background:#ef444415}
        .metric{display:flex;justify-content:space-between;padding:4px 0;font-size:13px}
        .metric-label{color:#64748b}.metric-value{color:#e2e8f0}
        .vote-bar{height:6px;border-radius:3px;margin-top:4px;background:#1e293b;overflow:hidden}
        .vote-fill{height:100%;border-radius:3px;transition:width .5s}
        .fin-card{text-align:center;padding:12px;border-radius:10px}
        .fin-big{font-size:1.5rem;font-weight:700;margin:4px 0}
        .fin-label{font-size:11px;color:#64748b;text-transform:uppercase;letter-spacing:.5px}
        .pulse{animation:pulse 2s infinite}@keyframes pulse{0%,100%{opacity:1}50%{opacity:.5}}
    </style>
</head>
<body class="p-4 md:p-6 max-w-7xl mx-auto">
    <div class="flex items-center justify-between mb-4">
        <div><h1 class="text-2xl font-bold text-white">Nexus AI Trader <span class="text-nexus-accent">2026</span></h1>
        <p class="text-nexus-muted text-xs mt-1" id="mode-label">Loading...</p></div>
        <div class="flex items-center gap-3">
            <span id="system-status" class="status-dot status-healthy"></span>
            <span id="system-status-text" class="text-xs">...</span>
            <span id="last-update" class="text-xs text-nexus-muted"></span>
            <button onclick="triggerAnalysis()" class="btn btn-blue text-sm">Analizar</button>
            <button onclick="killSwitch()" class="btn btn-red text-sm">KILL SWITCH</button>
        </div>
    </div>
    <div class="card mb-4"><div class="flex gap-3" id="profile-selector">
        <div class="profile-btn profile-conservative" onclick="switchProfile('conservative')"><div class="text-sm font-bold text-nexus-green">Conservador</div><div class="text-xs text-nexus-muted">SL:0.10% | 80% | 1 pos</div></div>
        <div class="profile-btn profile-moderate active" onclick="switchProfile('moderate')"><div class="text-sm font-bold text-nexus-accent">Moderado</div><div class="text-xs text-nexus-muted">SL:0.15% | 70% | 1 pos</div></div>
        <div class="profile-btn profile-aggressive" onclick="switchProfile('aggressive')"><div class="text-sm font-bold text-nexus-red">Agresivo</div><div class="text-xs text-nexus-muted">SL:0.20% | 60% | 2 pos</div></div>
    </div></div>
    <div class="card mb-4" style="border-color:#3b82f640">
        <p class="text-nexus-muted text-xs uppercase tracking-wider mb-3">Resumen financiero ($100 capital, 10x leverage)</p>
        <div class="grid grid-cols-2 md:grid-cols-6 gap-3">
            <div class="fin-card" style="background:#10b98110"><div class="fin-label">Ganado</div><div id="fin-won" class="fin-big text-nexus-green">$0.00</div></div>
            <div class="fin-card" style="background:#ef444410"><div class="fin-label">Perdido</div><div id="fin-lost" class="fin-big text-nexus-red">$0.00</div></div>
            <div class="fin-card" style="background:#3b82f610"><div class="fin-label">Neto cerrados</div><div id="fin-net-closed" class="fin-big">$0.00</div></div>
            <div class="fin-card" style="background:#f59e0b10"><div class="fin-label">PnL abiertos</div><div id="fin-open-pnl" class="fin-big">$0.00</div></div>
            <div class="fin-card" style="background:#64748b10"><div class="fin-label">Fees + IA</div><div id="fin-costs" class="fin-big text-nexus-muted">$0.00</div></div>
            <div class="fin-card" style="background:#8b5cf610"><div class="fin-label">Resultado neto</div><div id="fin-net-total" class="fin-big" style="font-size:1.7rem">$0.00</div><div id="fin-return-pct" class="text-xs text-nexus-muted">0.00%</div></div>
        </div>
    </div>
    <div class="grid grid-cols-2 md:grid-cols-5 gap-3 mb-4">
        <div class="card text-center"><p class="text-nexus-muted text-xs">BTC/USDT</p><p id="price" class="text-2xl font-bold text-white">--</p></div>
        <div class="card text-center"><p class="text-nexus-muted text-xs">Senal</p><p id="signal-action" class="text-2xl font-bold">--</p><p id="signal-confidence" class="text-xs text-nexus-muted">--</p></div>
        <div class="card text-center"><p class="text-nexus-muted text-xs">Proveedor</p><p id="provider" class="text-lg font-bold text-nexus-accent">--</p><p id="provider-latency" class="text-xs text-nexus-muted">--</p></div>
        <div class="card text-center"><p class="text-nexus-muted text-xs">Balance</p><p id="balance" class="text-xl font-bold text-white">--</p><p id="pnl" class="text-xs">--</p></div>
        <div class="card text-center"><p class="text-nexus-muted text-xs">Posiciones</p><p id="unrealized-pnl" class="text-xl font-bold">--</p><p id="open-pos-count" class="text-xs text-nexus-muted">0</p></div>
    </div>
    <div class="card mb-4"><p class="text-nexus-muted text-xs uppercase tracking-wider mb-2" id="chart-title">BTC/USDT</p><div id="tv-chart" style="height:350px;width:100%;"></div></div>
    <div class="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
        <div class="card"><p class="text-nexus-muted text-xs uppercase tracking-wider mb-2">Indicadores</p><div id="indicators" class="space-y-1"><p class="text-nexus-muted text-sm">Cargando...</p></div></div>
        <div class="card"><p class="text-nexus-muted text-xs uppercase tracking-wider mb-2">Risk Guardian <span id="risk-badge" class="text-xs px-2 py-0.5 rounded bg-blue-900 text-blue-300 ml-1">MODERADO</span></p><div id="risk-status" class="space-y-1"></div></div>
        <div class="card"><p class="text-nexus-muted text-xs uppercase tracking-wider mb-2">Votos de agentes</p><div id="agent-info" class="space-y-2"><p class="text-nexus-muted text-sm">Esperando...</p></div><div class="mt-2 pt-2 border-t border-nexus-border"><p class="text-xs text-nexus-muted">Senales: <span id="signal-count" class="text-white">0</span> | RAG: <span id="rag-count" class="text-white">0</span></p></div></div>
    </div>
    <div class="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4">
        <div class="card"><p class="text-nexus-muted text-xs uppercase tracking-wider mb-2">Trades recientes</p><div id="trades-list" class="space-y-1 max-h-56 overflow-y-auto text-xs"><p class="text-nexus-muted">Sin trades...</p></div></div>
        <div class="card"><p class="text-nexus-muted text-xs uppercase tracking-wider mb-2">Metricas</p><div id="portfolio-metrics" class="space-y-1"></div></div>
    </div>
    <div class="card"><p class="text-nexus-muted text-xs uppercase tracking-wider mb-2">Modulos</p><div id="modules-health" class="flex flex-wrap gap-2"></div></div>

    <script src="https://unpkg.com/lightweight-charts@4.1.0/dist/lightweight-charts.standalone.production.js"></script>
    <script>
const API='';
let chart=null,candleSeries=null,currentProfile='moderate',currentPrice=0,updateCount=0;

function initChart(){
    if(typeof LightweightCharts==='undefined'){console.error('LightweightCharts not loaded');return false;}
    const el=document.getElementById('tv-chart');
    if(!el){console.error('tv-chart element not found');return false;}
    chart=LightweightCharts.createChart(el,{
        width:el.clientWidth,
        height:350,
        layout:{background:{type:'solid',color:'#111827'},textColor:'#64748b'},
        grid:{vertLines:{color:'#1e293b'},horzLines:{color:'#1e293b'}},
        crosshair:{mode:LightweightCharts.CrosshairMode.Normal},
        timeScale:{borderColor:'#1e293b',timeVisible:true,secondsVisible:false},
        rightPriceScale:{borderColor:'#1e293b'}
    });
    candleSeries=chart.addCandlestickSeries({upColor:'#10b981',downColor:'#ef4444',borderUpColor:'#10b981',borderDownColor:'#ef4444',wickUpColor:'#10b981',wickDownColor:'#ef4444'});
    console.log('Chart initialized OK');
    return true;
}

async function loadChartData(){
    if(!chart||!candleSeries){console.log('Chart not ready, retrying...');return;}
    try{
        const r=await fetch(API+'/market/candles');
        const data=await r.json();
        console.log('Candles received:',data.count,'timeframe:',data.timeframe);
        if(data.candles&&data.candles.length>0){
            candleSeries.setData(data.candles);
            chart.timeScale().fitContent();
            console.log('Chart updated with',data.candles.length,'candles');
        }
    }catch(e){console.error('Chart load error:',e);}
}

function sc(a){return a==='BUY'?'text-nexus-green':a==='SELL'?'text-nexus-red':'text-nexus-yellow'}
function voteColor(a){return a==='BUY'?'#10b981':a==='SELL'?'#ef4444':'#f59e0b'}
function stc(s){return s==='healthy'?'status-healthy':s==='degraded'?'status-degraded':'status-down'}
function mc(v){return v>=0?'text-nexus-green':'text-nexus-red'}
function fm(v){return(v>=0?'+$':'-$')+Math.abs(v).toFixed(2)}
function parseVote(s){if(!s)return{action:'?',confidence:0};const m=s.match(/^(\w+)\((\d+\.?\d*)%\)$/);return m?{action:m[1],confidence:parseFloat(m[2])}:{action:s,confidence:0};}
function renderVotes(votes){if(!votes||!Object.keys(votes).length)return'<p class="text-nexus-muted text-sm">Esperando...</p>';const n={technical:'Tecnico (40%)',sentiment:'Sentimiento (25%)',macro:'Macro (15%)'};let h='';for(const[a,vs]of Object.entries(votes)){const v=parseVote(vs),nm=n[a]||a,c=voteColor(v.action);h+=`<div><div class="flex justify-between text-xs"><span class="text-nexus-muted">${nm}</span><span style="color:${c};font-weight:600">${v.action} ${v.confidence}%</span></div><div class="vote-bar"><div class="vote-fill" style="width:${v.confidence}%;background:${c}"></div></div></div>`;}return h;}
async function fetchFinSummary(){try{const s=await(await fetch(API+'/portfolio/summary')).json();if(s.error)return;const ct=s.closed_trades||{},ot=s.open_trades||{},co=s.costs||{},nr=s.net_result||{};document.getElementById('fin-won').textContent='+$'+(ct.total_won_usd||0).toFixed(2);document.getElementById('fin-lost').textContent='-$'+Math.abs(ct.total_lost_usd||0).toFixed(2);const nc=ct.net_pnl_usd||0;const nce=document.getElementById('fin-net-closed');nce.textContent=fm(nc);nce.className='fin-big '+mc(nc);const op=ot.unrealized_pnl_usd||0;const ope=document.getElementById('fin-open-pnl');ope.textContent=fm(op);ope.className='fin-big '+mc(op);document.getElementById('fin-costs').textContent='-$'+(co.total_costs||0).toFixed(2);const nt=nr.total_pnl_after_costs||0;const nte=document.getElementById('fin-net-total');nte.textContent=fm(nt);nte.className='fin-big '+mc(nt);nte.style.fontSize='1.7rem';const rp=nr.return_pct||0;const rpe=document.getElementById('fin-return-pct');rpe.textContent=(rp>=0?'+':'')+rp.toFixed(2)+'%';rpe.className='text-xs '+mc(rp);if(s.current_balance)document.getElementById('balance').textContent='$'+s.current_balance.toLocaleString(undefined,{minimumFractionDigits:2});}catch(e){}}
async function switchProfile(p){try{const r=await fetch(API+'/risk/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({profile:p})});if(r.ok){currentProfile=p;updProf(p);fetchData();}}catch(e){}}
function updProf(p){document.querySelectorAll('.profile-btn').forEach(b=>b.classList.remove('active'));document.querySelector('.profile-'+p)?.classList.add('active');const b=document.getElementById('risk-badge'),m={conservative:{bg:'bg-green-900',t:'text-green-300',l:'CONSERVADOR'},moderate:{bg:'bg-blue-900',t:'text-blue-300',l:'MODERADO'},aggressive:{bg:'bg-red-900',t:'text-red-300',l:'AGRESIVO'}},c=m[p]||m.moderate;b.className='text-xs px-2 py-0.5 rounded ml-1 '+c.bg+' '+c.t;b.textContent=c.l;}

async function fetchData(){
try{
const[market,brain,portfolio,risk,trades,health,rag]=await Promise.all([fetch(API+'/market/snapshot').then(r=>r.json()),fetch(API+'/brain/status').then(r=>r.json()),fetch(API+'/portfolio').then(r=>r.json()),fetch(API+'/risk/status').then(r=>r.json()),fetch(API+'/trades').then(r=>r.json()),fetch(API+'/health').then(r=>r.json()),fetch(API+'/brain/rag/stats').then(r=>r.json())]);
updateCount++;document.getElementById('last-update').textContent='#'+updateCount+' '+new Date().toLocaleTimeString();
const bufs=market.buffers||{};const tf=Object.keys(bufs)[0]||'1m';
document.getElementById('chart-title').textContent='BTC/USDT '+tf.toUpperCase();
document.getElementById('mode-label').textContent=risk.mode==='scalping'?'Scalping '+tf+' | $'+(portfolio.starting_balance||100)+' | '+(portfolio.leverage||10)+'x':'Swing Trading';
const bufData=bufs[tf];
if(bufData?.latest){currentPrice=parseFloat(bufData.latest.close);document.getElementById('price').textContent='$'+currentPrice.toLocaleString(undefined,{maximumFractionDigits:1});}
const pn=brain.factory?.active_provider||'--',pi=brain.factory?.providers?.[pn]||{};document.getElementById('provider').textContent=pn.toUpperCase();document.getElementById('provider-latency').textContent=(pi.latency_ms||0)+'ms';document.getElementById('signal-count').textContent=brain.signal_count||0;document.getElementById('rag-count').textContent=rag.total_entries||0;
if(brain.last_signal){const s=brain.last_signal;document.getElementById('signal-action').className='text-2xl font-bold '+sc(s.action);document.getElementById('signal-action').textContent=s.action;document.getElementById('signal-confidence').textContent='Conf: '+s.confidence.toFixed(1)+'%';}
let av=null;if(trades.trades?.length>0){const lt=trades.trades[0];if(lt.agent_votes){try{av=typeof lt.agent_votes==='string'?JSON.parse(lt.agent_votes):lt.agent_votes;}catch(e){}}}document.getElementById('agent-info').innerHTML=renderVotes(av);
const pe=document.getElementById('pnl');pe.textContent=portfolio.total_pnl_pct.toFixed(2)+'% | WR:'+portfolio.win_rate.toFixed(0)+'%';pe.className='text-xs '+(portfolio.total_pnl_pct>=0?'text-nexus-green':'text-nexus-red');
const ot=trades.trades?.filter(t=>t.status==='OPEN')||[];let urp=0;ot.forEach(t=>{if(currentPrice>0&&t.entry_price>0){urp+=t.side==='BUY'?(currentPrice-t.entry_price)/t.entry_price*100:(t.entry_price-currentPrice)/t.entry_price*100;}});
const ue=document.getElementById('unrealized-pnl');ue.textContent=(urp>=0?'+':'')+urp.toFixed(3)+'%';ue.className='text-xl font-bold '+mc(urp);document.getElementById('open-pos-count').textContent=ot.length+' posicion'+(ot.length!==1?'es':'');
const ct=trades.trades?.filter(t=>t.status==='CLOSED')||[],td=trades.trades?.length||0,wt=ct.filter(t=>(t.pnl_pct||0)>0),wr=ct.length>0?(wt.length/ct.length*100):0;
document.getElementById('portfolio-metrics').innerHTML=`<div class="metric"><span class="metric-label">Sharpe</span><span class="metric-value">${portfolio.metrics?.sharpe_ratio||0}</span></div><div class="metric"><span class="metric-label">Sortino</span><span class="metric-value">${portfolio.metrics?.sortino_ratio||0}</span></div><div class="metric"><span class="metric-label">Profit Factor</span><span class="metric-value">${portfolio.metrics?.profit_factor||0}</span></div><div class="metric"><span class="metric-label">Max DD</span><span class="metric-value">${portfolio.max_drawdown_pct||0}%</span></div><div class="metric"><span class="metric-label">Total (DB)</span><span class="metric-value">${td}</span></div><div class="metric"><span class="metric-label">Cerrados</span><span class="metric-value">${ct.length} (WR: ${wr.toFixed(0)}%)</span></div><div class="metric"><span class="metric-label">Abiertos</span><span class="metric-value">${ot.length}</span></div>`;
currentProfile=risk.active_profile||'moderate';updProf(currentProfile);const lim=risk.limits;
const sltp=lim.sl_pct!==undefined?'SL:'+lim.sl_pct+'% / TP:'+lim.tp_pct+'% ('+(lim.leverage||10)+'x)':(lim.sl_atr_multiplier||'?')+'x/'+(lim.tp_atr_multiplier||'?')+'x ATR';
document.getElementById('risk-status').innerHTML=`<div class="metric"><span class="metric-label">Pausa</span><span class="${risk.paused?'text-nexus-red':'text-nexus-green'} text-sm">${risk.paused?'SI':'NO'}</span></div><div class="metric"><span class="metric-label">Perdidas</span><span class="metric-value">${risk.consecutive_losses}</span></div><div class="metric"><span class="metric-label">Riesgo/trade</span><span class="metric-value">${(lim.max_risk_per_trade*100).toFixed(1)}%</span></div><div class="metric"><span class="metric-label">DD diario</span><span class="metric-value">${risk.daily_pnl_pct.toFixed(2)}%/${(lim.max_daily_drawdown*100).toFixed(0)}%</span></div><div class="metric"><span class="metric-label">DD semanal</span><span class="metric-value">${risk.weekly_pnl_pct.toFixed(2)}%/${(lim.max_weekly_drawdown*100).toFixed(0)}%</span></div><div class="metric"><span class="metric-label">Consenso</span><span class="metric-value">${(lim.consensus_threshold*100).toFixed(0)}%</span></div><div class="metric"><span class="metric-label">SL/TP</span><span class="metric-value">${sltp}</span></div>`;
if(trades.trades?.length>0){document.getElementById('trades-list').innerHTML=trades.trades.slice(0,10).map(t=>{let pt='',pc='text-nexus-muted';if(t.pnl_pct!==null&&t.status==='CLOSED'){pt=(t.pnl_pct>=0?'+':'')+t.pnl_pct.toFixed(2)+'%';pc=t.pnl_pct>=0?'text-nexus-green':'text-nexus-red';}else if(t.status==='OPEN'&&currentPrice>0){let lp=t.side==='BUY'?(currentPrice-t.entry_price)/t.entry_price*100:(t.entry_price-currentPrice)/t.entry_price*100;pt=(lp>=0?'+':'')+lp.toFixed(3)+'% LIVE';pc=lp>=0?'text-nexus-green':'text-nexus-red';}else{pt='OPEN';}return`<div class="flex justify-between py-1 border-b border-nexus-border items-center">${t.status==='OPEN'?'<span class="pulse" style="color:#f59e0b">&#9679;</span>':''}<span class="${t.side==='BUY'?'text-nexus-green':'text-nexus-red'} font-mono font-bold">${t.side}</span><span>@${parseFloat(t.entry_price).toFixed(0)}</span><span>${t.stop_loss?'SL:'+parseFloat(t.stop_loss).toFixed(0):'--'}</span><span class="${pc} font-mono">${pt}</span><span class="text-nexus-muted">${t.provider_used||'--'}</span></div>`;}).join('');}
document.getElementById('system-status').className='status-dot '+stc(health.status);document.getElementById('system-status-text').textContent=health.status.toUpperCase();if(health.modules){document.getElementById('modules-health').innerHTML=Object.entries(health.modules).map(([n,i])=>`<div class="flex items-center gap-1 bg-nexus-bg px-2 py-1 rounded-lg"><span class="status-dot ${stc(i.status)}"></span><span class="text-xs">${n}</span></div>`).join('');}
fetchFinSummary();
}catch(e){console.error('fetchData error:',e);}}

async function triggerAnalysis(){try{const r=await(await fetch(API+'/brain/analyze',{method:'POST'})).json();if(r.rsi){document.getElementById('indicators').innerHTML=`<div class="metric"><span class="metric-label">RSI(14)</span><span class="metric-value ${parseFloat(r.rsi)<30?'text-nexus-green':parseFloat(r.rsi)>70?'text-nexus-red':''}">${parseFloat(r.rsi).toFixed(1)}</span></div><div class="metric"><span class="metric-label">ATR(14)</span><span class="metric-value">${r.atr?parseFloat(r.atr).toFixed(1):'--'}</span></div><div class="metric"><span class="metric-label">MACD</span><span class="metric-value">${r.macd?parseFloat(r.macd).toFixed(2):'--'}</span></div><div class="metric"><span class="metric-label">BB Upper</span><span class="metric-value">${r.bb_upper?parseFloat(r.bb_upper).toFixed(0):'--'}</span></div><div class="metric"><span class="metric-label">BB Lower</span><span class="metric-value">${r.bb_lower?parseFloat(r.bb_lower).toFixed(0):'--'}</span></div>`;}setTimeout(()=>{fetchData();loadChartData();},8000);}catch(e){}}
async function killSwitch(){if(!confirm('ACTIVAR KILL SWITCH?'))return;if(prompt('Escribe CONFIRM:')!=='CONFIRM')return;await fetch(API+'/risk/kill-switch',{method:'POST'});fetchData();}

// Initialize after DOM and library are ready
window.addEventListener('load',function(){
    console.log('Window loaded. LightweightCharts available:',typeof LightweightCharts!=='undefined');
    if(initChart()){
        loadChartData();
    } else {
        setTimeout(function(){initChart();loadChartData();},2000);
    }
    fetchData();
    setInterval(fetchData,10000);
    setInterval(loadChartData,30000);
});
    </script>
</body>
</html>
"""
