"""Motor quantitativo determinístico. NÃO depende de LLM, rede ou banco.

Entrada: candles de 5m COMPLETOS. Saída: rascunhos de sinal (SignalDraft).
O score é heurístico e NÃO calibrado: não representa probabilidade de lucro.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.backtest.costs import WDO, WIN, ContractSpec
from app.quant import indicators as ind
from app.quant.indicators import Candle
from app.quant.regime import classify_regime

MODEL_VERSION = "quant-score 0.4.0-demo"
S_ORB = "Rompimento da faixa de abertura"
S_VWAP = "Pullback à VWAP"
S_RSI = "Reversão por RSI extremo"
STRATEGY_VERSIONS = {S_ORB: "1.3.0", S_VWAP: "1.1.0", S_RSI: "1.0.0"}
SPECS: dict[str, ContractSpec] = {"WIN": WIN, "WDO": WDO}
BRT = timedelta(hours=-3)
OPENING_BARS = 6  # 30 min de faixa de abertura em barras de 5m


@dataclass(frozen=True)
class SignalDraft:
    symbol: str
    strategy: str
    strategy_version: str
    direction: str  # COMPRA | VENDA | NEUTRO
    status: str  # WATCHING | BUY | SELL
    issued_at: datetime
    session: str  # AAAA-MM-DD (BRT)
    reference_price: float
    stop: float
    targets: list[float]
    risk_reward: float
    confirmation: list[str]
    invalidation: list[str]
    score: int
    regime: str
    note: str = ""
    extras: dict[str, float] = field(default_factory=dict)


def session_key(ts: int) -> str:
    return (datetime.fromtimestamp(ts, UTC) + BRT).date().isoformat()


def _snap(v: float, tick: float) -> float:
    return round(v / tick) * tick


@dataclass
class _Ctx:
    symbol: str
    candles: list[Candle]
    session: list[Candle]
    last: Candle
    tick: float
    atr: float
    ema9: float
    ema21: float
    rsi: float
    vwap: float
    vol_ratio: float
    regime: str
    issued_at: datetime


def _context(symbol: str, candles: list[Candle]) -> _Ctx | None:
    spec = SPECS[symbol]
    closes = [c["close"] for c in candles]
    atr_s, e9, e21, rsi_s, vw = (
        ind.atr(candles, 14), ind.ema(closes, 9), ind.ema(closes, 21), ind.rsi(closes, 14), ind.vwap(candles),
    )
    vals = (atr_s[-1], e9[-1], e21[-1], rsi_s[-1], vw[-1])
    if any(v is None for v in vals):
        return None
    last = candles[-1]
    key = session_key(last["time"])
    session = [c for c in candles if session_key(c["time"]) == key]
    recent = [c["volume"] for c in candles[-21:-1]]
    avg_vol = sum(recent) / len(recent) if recent else 0.0
    return _Ctx(
        symbol=symbol,
        candles=candles,
        session=session,
        last=last,
        tick=spec.tick,
        atr=vals[0] or 0.0,
        ema9=vals[1] or 0.0,
        ema21=vals[2] or 0.0,
        rsi=vals[3] or 0.0,
        vwap=vals[4] or 0.0,
        vol_ratio=last["volume"] / avg_vol if avg_vol > 0 else 1.0,
        regime=classify_regime(candles[-200:])["regime"],
        issued_at=datetime.fromtimestamp(last["time"] + 300, UTC),  # fechamento da barra
    )


def _score(ctx: _Ctx, regime_fit: bool, rr: float) -> int:
    """Heurística transparente (NÃO calibrada): base 40 + regime + volume + relação R/R."""
    s = 40.0
    s += 15 if regime_fit else 0
    s -= 10 if ctx.regime == "ALTA_VOLATILIDADE" else 0
    s += max(0.0, min(15.0, (ctx.vol_ratio - 1) * 15))
    s += 10 if rr >= 1.5 else 0
    return int(max(0, min(100, round(s))))


def _draft(
    ctx: _Ctx, strategy: str, status: str, lean: int, regime_fit: bool,
    confirmation: list[str], note: str,
) -> SignalDraft:
    """lean: +1 compra / -1 venda (níveis condicionais quando status = WATCHING)."""
    ref = ctx.last["close"]
    risk = _snap(max(ctx.atr * 1.4, ctx.tick * 4), ctx.tick)
    stop = ref - lean * risk
    t1 = ref + lean * _snap(risk * 1.5, ctx.tick)
    t2 = ref + lean * _snap(risk * 2.5, ctx.tick)
    rr = round(abs(t1 - ref) / abs(ref - stop), 2)
    direction = "NEUTRO" if status == "WATCHING" else ("COMPRA" if lean > 0 else "VENDA")
    side = "abaixo" if lean > 0 else "acima"
    return SignalDraft(
        symbol=ctx.symbol, strategy=strategy, strategy_version=STRATEGY_VERSIONS[strategy],
        direction=direction, status=status, issued_at=ctx.issued_at,
        session=session_key(ctx.last["time"]), reference_price=ref, stop=stop, targets=[t1, t2],
        risk_reward=rr, confirmation=confirmation,
        invalidation=[
            f"Fechamento de 5m {side} do stop técnico",
            "Dados desatualizados ou inválidos bloqueiam novos sinais",
            "Janela de validade encerrada sem gatilho",
        ],
        score=_score(ctx, regime_fit, rr), regime=ctx.regime, note=note,
    )


def _orb(ctx: _Ctx) -> SignalDraft | None:
    if len(ctx.session) <= OPENING_BARS:
        return None
    rng = ctx.session[:OPENING_BARS]
    hi, lo = max(c["high"] for c in rng), min(c["low"] for c in rng)
    close, vol_ok = ctx.last["close"], ctx.vol_ratio > 1.0
    fit = ctx.regime == "TENDENCIA"
    if close > hi and vol_ok:
        return _draft(ctx, S_ORB, "BUY", +1, fit, [f"Fechamento acima da máxima da abertura ({hi})", "Volume acima da média de 20 barras"], "Rompimento confirmado")
    if close < lo and vol_ok:
        return _draft(ctx, S_ORB, "SELL", -1, fit, [f"Fechamento abaixo da mínima da abertura ({lo})", "Volume acima da média de 20 barras"], "Rompimento confirmado")
    near = 0.5 * ctx.atr
    if close > hi or hi - close <= near and close <= hi:
        return _draft(ctx, S_ORB, "WATCHING", +1, fit, [f"Fechamento de 5m acima de {hi} com volume acima da média"], "Próximo da máxima da abertura")
    if close < lo or close - lo <= near and close >= lo:
        return _draft(ctx, S_ORB, "WATCHING", -1, fit, [f"Fechamento de 5m abaixo de {lo} com volume acima da média"], "Próximo da mínima da abertura")
    return None


def _vwap_pullback(ctx: _Ctx) -> SignalDraft | None:
    up, down = ctx.ema9 > ctx.ema21, ctx.ema9 < ctx.ema21
    last, v, a = ctx.last, ctx.vwap, ctx.atr
    fit = ctx.regime == "TENDENCIA"
    recent = ctx.candles[-7:-1]
    if up and last["close"] > v and last["low"] <= v + 0.25 * a and last["close"] > last["open"] and any(c["close"] > v + 0.5 * a for c in recent):
        return _draft(ctx, S_VWAP, "BUY", +1, fit, ["Tendência de alta (EMA9 > EMA21)", "Rejeição da VWAP com candle de alta"], "Pullback à VWAP confirmado")
    if down and last["close"] < v and last["high"] >= v - 0.25 * a and last["close"] < last["open"] and any(c["close"] < v - 0.5 * a for c in recent):
        return _draft(ctx, S_VWAP, "SELL", -1, fit, ["Tendência de baixa (EMA9 < EMA21)", "Rejeição da VWAP com candle de baixa"], "Pullback à VWAP confirmado")
    if abs(last["close"] - v) <= 0.6 * a and (up or down):
        lean = +1 if up else -1
        return _draft(ctx, S_VWAP, "WATCHING", lean, fit, ["Aguardar rejeição da VWAP a favor da tendência"], "Preço próximo da VWAP")
    return None


def _rsi_reversal(ctx: _Ctx) -> SignalDraft | None:
    last, r = ctx.last, ctx.rsi
    fit = ctx.regime == "LATERALIZACAO"
    if r >= 75 and last["close"] < last["open"]:
        return _draft(ctx, S_RSI, "SELL", -1, fit, [f"RSI(14) em {r:.1f} (sobrecompra)", "Candle de reversão de baixa"], "Reversão confirmada")
    if r <= 25 and last["close"] > last["open"]:
        return _draft(ctx, S_RSI, "BUY", +1, fit, [f"RSI(14) em {r:.1f} (sobrevenda)", "Candle de reversão de alta"], "Reversão confirmada")
    if r >= 70:
        return _draft(ctx, S_RSI, "WATCHING", -1, fit, ["Aguardar candle de baixa com RSI ≥ 75 → venda"], "RSI em sobrecompra")
    if r <= 30:
        return _draft(ctx, S_RSI, "WATCHING", +1, fit, ["Aguardar candle de alta com RSI ≤ 25 → compra"], "RSI em sobrevenda")
    return None


def evaluate(symbol: str, candles_5m: list[Candle]) -> list[SignalDraft]:
    """Função pura: mesmos candles → mesmos rascunhos."""
    ctx = _context(symbol, candles_5m)
    if ctx is None:
        return []
    drafts = [f(ctx) for f in (_orb, _vwap_pullback, _rsi_reversal)]
    return [d for d in drafts if d is not None]
