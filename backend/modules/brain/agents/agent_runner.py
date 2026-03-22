"""
Nexus AI Trader 2026 - Specialized Agents (Section 3.3.2)
Three parallel agents that analyze market data from different perspectives.
Each agent uses the same LLM but with specialized system prompts.
"""

import asyncio
import hashlib
import json
import time
from datetime import datetime

from pydantic import ValidationError

from config import settings
from logger import get_logger
from database import get_connection
from models.signals import TradeSignal, TradeAction, AgentVote, AgentType
from models.events import MarketSnapshot, PortfolioState
from modules.brain.providers.base import BaseLLMProvider, LLMResponse
from modules.brain.prompt_builder import build_system_prompt, build_market_prompt

log = get_logger("brain.agents")

# Agent weights (Section 3.3.2)
AGENT_WEIGHTS = {
    "technical": 0.40,
    "sentiment": 0.25,
    "macro": 0.15,
}


async def run_agent(
    agent_type: str,
    provider: BaseLLMProvider,
    snapshot: MarketSnapshot,
    rag_context: list[dict] | None = None,
    portfolio: PortfolioState | None = None,
) -> AgentVote:
    """
    Run a single specialized agent.
    Sends the prompt, parses response, validates with Pydantic.
    """
    system_prompt = build_system_prompt(
        agent_type=agent_type,
        symbol=snapshot.symbol,
        timeframe=snapshot.timeframe,
    )
    user_prompt = build_market_prompt(
        snapshot=snapshot,
        rag_context=rag_context,
        portfolio=portfolio,
    )

    # Generate response from LLM
    llm_response = await provider.generate(system_prompt, user_prompt)

    # Log to ai_reasoning_log
    _log_reasoning(
        agent_type=agent_type,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        llm_response=llm_response,
    )

    # Parse the response into a TradeSignal
    signal = _parse_signal(llm_response, snapshot.symbol, provider.name)

    return AgentVote(
        agent_type=AgentType(agent_type),
        action=signal.action,
        confidence=signal.confidence,
        reasoning=signal.reasoning,
        weight=AGENT_WEIGHTS.get(agent_type, 0.15),
    )


async def run_all_agents_parallel(
    provider: BaseLLMProvider,
    snapshot: MarketSnapshot,
    rag_context: list[dict] | None = None,
    portfolio: PortfolioState | None = None,
) -> list[AgentVote]:
    """
    Run all 3 agents in parallel and collect their votes.
    If an agent fails, it returns a HOLD vote with 0 confidence.
    """
    agent_types = ["technical", "sentiment", "macro"]

    tasks = [
        run_agent(agent_type, provider, snapshot, rag_context, portfolio)
        for agent_type in agent_types
    ]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    votes = []
    for agent_type, result in zip(agent_types, results):
        if isinstance(result, Exception):
            log.error(f"Agent {agent_type} failed: {result}")
            # Failed agent defaults to HOLD with 0 confidence
            votes.append(AgentVote(
                agent_type=AgentType(agent_type),
                action=TradeAction.HOLD,
                confidence=0,
                reasoning=f"Agent failed with error: {str(result)[:200]}",
                weight=AGENT_WEIGHTS.get(agent_type, 0.15),
            ))
        else:
            votes.append(result)

    return votes


def compute_consensus(
    votes: list[AgentVote],
    rag_vote: AgentVote | None = None,
) -> tuple[TradeAction, float, dict[str, str]]:
    """
    Compute weighted consensus from agent votes.
    Formula: signal_final = sum(agent_signal * weight * confidence/100)
    Threshold: >= 0.70 for active signal (BUY/SELL). Below = HOLD.

    Returns: (action, consensus_score, agent_votes_dict)
    """
    all_votes = list(votes)
    if rag_vote:
        all_votes.append(rag_vote)

    # Convert actions to numeric: BUY=+1, SELL=-1, HOLD=0
    action_values = {"BUY": 1.0, "SELL": -1.0, "HOLD": 0.0}

    weighted_sum = 0.0
    total_weight = 0.0

    for vote in all_votes:
        value = action_values[vote.action.value]
        weighted_sum += value * vote.weight * (vote.confidence / 100)
        total_weight += vote.weight

    # Normalize
    if total_weight > 0:
        consensus_score = abs(weighted_sum) / total_weight
    else:
        consensus_score = 0.0

    # Determine direction
    if weighted_sum > 0:
        direction = TradeAction.BUY
    elif weighted_sum < 0:
        direction = TradeAction.SELL
    else:
        direction = TradeAction.HOLD

    # Apply threshold (Section 3.3.2: >= 0.70 for active signal)
    if consensus_score < 0.70:
        direction = TradeAction.HOLD

    # Build votes summary
    votes_dict = {
        v.agent_type.value: f"{v.action.value}({v.confidence}%)"
        for v in all_votes
    }

    log.info(
        f"Consensus: {direction.value} (score={consensus_score:.3f}) | "
        f"Votes: {votes_dict}"
    )

    return direction, consensus_score, votes_dict


def _parse_signal(
    llm_response: LLMResponse,
    symbol: str,
    provider: str,
) -> TradeSignal:
    """Parse and validate LLM response into TradeSignal."""
    parsed = llm_response.parsed_json

    if parsed is None:
        log.warning("LLM response had no valid JSON. Defaulting to HOLD.")
        return _default_hold(symbol, provider, "No valid JSON in LLM response")

    try:
        # Ensure required fields
        parsed.setdefault("symbol", symbol)
        parsed.setdefault("provider_used", provider)

        signal = TradeSignal(**parsed)
        return signal

    except ValidationError as e:
        log.warning(f"Pydantic validation failed: {e}. Defaulting to HOLD.")
        return _default_hold(
            symbol, provider,
            f"Validation error: {str(e)[:200]}"
        )


def _default_hold(symbol: str, provider: str, reason: str) -> TradeSignal:
    """Create a default HOLD signal when parsing fails."""
    return TradeSignal(
        action=TradeAction.HOLD,
        symbol=symbol,
        confidence=0,
        reasoning=f"AUTO-HOLD: {reason}. Insufficient data or parsing failure to make a confident trading decision.",
        provider_used=provider,
    )


def _log_reasoning(
    agent_type: str,
    system_prompt: str,
    user_prompt: str,
    llm_response: LLMResponse,
):
    """Log AI reasoning to the ai_reasoning_log table."""
    try:
        prompt_text = system_prompt + user_prompt
        prompt_hash = hashlib.sha256(prompt_text.encode()).hexdigest()

        conn = get_connection()
        conn.execute(
            """
            INSERT INTO ai_reasoning_log
            (prompt_hash, response_json, provider_used, model_version,
             agent_type, latency_ms, tokens_input, tokens_output, cost_usd)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                prompt_hash,
                json.dumps(llm_response.parsed_json) if llm_response.parsed_json else llm_response.raw_text,
                llm_response.provider,
                llm_response.model,
                agent_type,
                llm_response.latency_ms,
                llm_response.tokens_input,
                llm_response.tokens_output,
                llm_response.cost_usd,
            ),
        )
        conn.commit()
        conn.close()
    except Exception as e:
        log.error(f"Failed to log reasoning: {e}")
