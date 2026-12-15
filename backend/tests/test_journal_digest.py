"""Diário 8.2 (commit 1): digest semanal (fronteiras de semana/fuso, padrões descritivos, texto pt-BR)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from app.journal import DigestParams, Event, JournalInputError, project, weekly_digest
from app.journal.digest import brl, dmy, pct, week_bounds, week_of
from tests.journal_helpers import header, net_trade, opened, reg, trade

SP = "America/Sao_Paulo"
# semana 2026-W50: segunda 07/12 a domingo 13/12 (local, UTC−3). Segunda 00:00 local = 03:00Z.
MON = datetime(2026, 12, 7, 3, 0, 0, tzinfo=UTC)
P = DigestParams()


def wk(vs, **kw):  # type: ignore[no-untyped-def]
    return weekly_digest(vs, 2026, 50, DigestParams(**kw) if kw else P)


def t_at(day: int, hour: int, minute: int = 0) -> datetime:
    """Horário local de SP em UTC."""
    return datetime(2026, 12, day, tzinfo=UTC) + timedelta(hours=hour + 3, minutes=minute)


def op(pid: str, net: float, day: int, hour: int = 10, minute: int = 0, **kw):  # type: ignore[no-untyped-def]
    ex = t_at(day, hour, minute)
    return net_trade(pid, net, t_exit=0, base=ex, **kw)


# ---------- semana e fuso ----------
def test_week_bounds_monday_to_monday_local() -> None:
    s, e = week_bounds(2026, 50, SP)
    assert s == MON and e == MON + timedelta(days=7)
    assert s.tzinfo is not None and s.astimezone(UTC).hour == 3  # 00:00 local = 03:00Z


def test_week_of_boundaries_use_local_time() -> None:
    sunday_last_second = datetime(2026, 12, 14, 2, 59, 59, tzinfo=UTC)  # dom 23:59:59 local
    monday_first = datetime(2026, 12, 14, 3, 0, 0, tzinfo=UTC)  # seg 00:00 local
    assert week_of(sunday_last_second, SP) == (2026, 50)
    assert week_of(monday_first, SP) == (2026, 51)
    assert week_of(sunday_last_second, "UTC") == (2026, 51)  # em UTC já é segunda
    with pytest.raises(JournalInputError):
        week_of(datetime(2026, 12, 9), SP)


def test_iso_year_edge() -> None:
    assert week_of(datetime(2027, 1, 1, 12, tzinfo=UTC), SP) == (2026, 53)
    with pytest.raises(JournalInputError):
        week_bounds(2026, 54, SP)


def test_trade_on_boundary_goes_to_the_right_week() -> None:
    last = op("A", 10, 13, 23, 59)  # domingo 23:59 local → W50
    first = net_trade("B", 20, t_exit=0, base=datetime(2026, 12, 14, 3, 0, 0, tzinfo=UTC))  # seg 00:00 local → W51
    d50, d51 = weekly_digest([last, first], 2026, 50), weekly_digest([last, first], 2026, 51)
    assert (d50.stats.n, d50.stats.net_total) == (1, D(10)) and (d51.stats.n, d51.stats.net_total) == (1, D(20))
    assert d51.previous_stats.net_total == D(10)  # a semana anterior da W51 é a W50


# ---------- conteúdo ----------
def test_daily_best_worst_and_delta() -> None:
    prev = op("P", 30, 3)  # semana anterior (qui 03/12)
    a, b, c = op("A", 100, 7), op("B", -40, 9), op("C", 20, 9, 14)
    d = wk([prev, a, b, c])
    assert (d.week, d.stats.n, d.stats.net_total) == ("2026-W50", 3, D(80))
    assert d.previous_stats.net_total == D(30) and d.net_delta == D(50)
    assert [x["n"] for x in d.daily] == [1, 0, 2, 0, 0, 0, 0]  # seg..dom
    assert d.daily[0] == {"date": "2026-12-07", "n": 1, "net": "100.00"} and d.daily[2]["net"] == "-20.00"
    assert d.best_trade == {"id": "A", "net": "100.00"} and d.worst_trade == {"id": "B", "net": "-40.00"}


def test_empty_week() -> None:
    d = wk([])
    assert d.stats.n == 0 and d.best_trade is None and d.worst_trade is None and d.patterns == ()
    assert d.summary_lines[1] == "Nenhuma operação encerrada na semana."
    assert sum(x["n"] for x in d.daily) == 0 and d.net_delta == 0


def test_counts_open_annulled_cancelled_corrections() -> None:
    aberta = project(header("O"), [reg(t_at(8, 9)), opened(128000, t_at(8, 9, 30))])
    anulada = project(header("N"), [reg(t_at(8, 9)), opened(128000, t_at(8, 9, 30)),
                                    Event("CANCELADA", t_at(8, 11), reason="duplicada", id=3)])
    cancel = project(header("C"), [reg(t_at(9, 9)), Event("CANCELADA", t_at(9, 10), reason="não entrei", id=2)])
    corr = project(header("K"), [reg(t_at(8, 9)), opened(128000, t_at(8, 9, 30)),
                                 Event("ENCERRADA", t_at(8, 12), {"exit_price": D(128100), "exit_reason": "MANUAL"}, id=3),
                                 Event("CORRIGIDA", t_at(9, 8), {"exit_price": D(128050)}, id=4, corrects=3, reason="x")])
    d = wk([aberta, anulada, cancel, corr])
    assert (d.open_at_week_end, d.annulled_in_week, d.cancelled_in_week, d.corrections_in_week) == (1, 1, 1, 1)
    assert d.stats.n == 1 and d.stats.net_total == D(10)  # só a encerrada/corrigida entra no P&L
    joined = " ".join(d.summary_lines)
    assert "1 operação(ões) ainda aberta(s)" in joined and "1 anulada(s) e 1 cancelada(s)" in joined


def test_open_trade_not_counted_before_its_entry() -> None:
    later = project(header("L"), [reg(t_at(14, 9)), opened(128000, t_at(14, 9, 30))])  # entrada na W51
    assert wk([later]).open_at_week_end == 0


# ---------- padrões (descritivos; só com amostra mínima) ----------
def many(n: int, **kw):  # type: ignore[no-untyped-def]
    return [op(f"M{i}", 10, 7 + (i % 5), 10 + i % 3, **kw) for i in range(n)]


def test_patterns_suppressed_below_minimum_sample() -> None:
    d = wk(many(4))
    assert d.patterns_suppressed is True and d.patterns == ()
    assert any("Observações suprimidas" in line for line in d.summary_lines)
    assert wk(many(5)).patterns_suppressed is False


def test_reentry_after_stop_within_window() -> None:
    stop = trade("S", entry=128000, exit_=127950, reason="STOP", t_entry=0, t_exit=10, base=t_at(8, 10))  # sai 10:10
    quick = net_trade("Q", -5, t_exit=0, base=t_at(8, 10, 22))  # entra 10:17 (7 min depois)
    slow = trade("W", entry=128000, exit_=128100, reason="MANUAL", t_entry=0, t_exit=10, base=t_at(8, 11))  # 50 min
    pad = many(4)
    d = wk([stop, quick, slow, *pad])
    pat = {p.code: p for p in d.patterns}
    assert "REENTRADA_APOS_STOP" in pat
    assert pat["REENTRADA_APOS_STOP"].detail["entradas"] == 1 and pat["REENTRADA_APOS_STOP"].detail["janela_min"] == 15
    # fronteira: exatamente 15 min depois do stop já NÃO conta; 14:59 conta
    edge = net_trade("E", 5, t_exit=0, base=t_at(8, 10, 10) + timedelta(minutes=20))  # entra 10:25 = exatamente 15 min
    near = net_trade("N", 5, t_exit=0, base=t_at(8, 10, 10) + timedelta(minutes=19, seconds=59))  # entra 10:24:59
    assert "REENTRADA_APOS_STOP" not in {p.code for p in wk([stop, edge, *pad]).patterns}
    assert "REENTRADA_APOS_STOP" in {p.code for p in wk([stop, near, *pad]).patterns}
    assert "REENTRADA_APOS_STOP" not in {p.code for p in wk([stop, quick, *pad], revenge_window_minutes=0).patterns}


def test_loss_concentration_by_symbol_and_hour() -> None:
    losses = [op("L1", -80, 8, 10), op("L2", -50, 9, 10), net_trade("WL", -20, t_exit=0, base=t_at(10, 14))]
    wdo = trade("DIA-WDO-1", symbol="WDO", direction="VENDA", entry=5000, exit_=5001, reason="STOP",
                base=t_at(10, 15))  # −10 em outro símbolo
    d = wk([*losses, wdo, *many(3)])
    pat = {p.code: p for p in d.patterns}
    # perdas: WIN 150 + WDO 10 → 93,75% em WIN
    assert pat["CONCENTRACAO_POR_SIMBOLO"].detail["grupo"] == "WIN"
    assert "93,8%" in pat["CONCENTRACAO_POR_SIMBOLO"].text
    assert "CONCENTRACAO_POR_HORARIO" in pat
    strict = {p.code for p in wk([*losses, wdo, *many(3)], concentration_pct=D(99)).patterns}
    assert "CONCENTRACAO_POR_SIMBOLO" not in strict  # 93,75% < 99%: abaixo do limite configurado
    only_win = wk([op("A", -10, 8), op("B", -10, 9, 14), *many(3)])
    assert "CONCENTRACAO_POR_SIMBOLO" not in {p.code for p in only_win.patterns}  # um único símbolo: trivial


def test_manual_exits_unlinked_and_divergent_signals() -> None:
    vs = [op(f"M{i}", 10, 7 + i % 5, 10 + i) for i in range(5)]
    d = wk(vs)  # net_trade usa MANUAL por padrão e não tem vínculo
    pat = {p.code: p for p in d.patterns}
    assert pat["SAIDAS_MANUAIS"].detail == {"manuais": 5, "encerradas": 5}
    assert pat["SEM_VINCULO_COM_SINAL"].detail["sem_vinculo"] == 5
    linked = [op(f"L{i}", 10, 7 + i % 5, 10 + i, signal_id="SIM-WIN-00001", diverges_from_signal=(i < 2)) for i in range(5)]
    pl = {p.code: p for p in wk(linked).patterns}
    assert "SEM_VINCULO_COM_SINAL" not in pl and pl["DIVERGE_DO_SINAL"].detail["divergentes"] == 2


# ---------- texto ----------
def test_pt_br_formatting() -> None:
    assert brl(D("1234.5")) == "R$ 1.234,50" and brl(D("-12.3")) == "-R$ 12,30" and brl(D(0)) == "R$ 0,00"
    assert brl(D("1234567.891")) == "R$ 1.234.567,89"
    assert pct(D("0.625")) == "62,5%" and pct(D(1)) == "100,0%" and pct(D(0)) == "0,0%"
    assert dmy(MON) == "07/12/2026"


def test_summary_text_and_disclaimer() -> None:
    d = wk([op("A", 100, 7), op("B", -40, 8), op("C", 20, 9)])
    lines = d.summary_lines
    assert lines[0] == "Semana 2026-W50 (07/12/2026 a 13/12/2026)."
    assert "3 operações encerradas: 2 com ganho, 1 com perda, 0 sem variação." in lines
    assert any("Resultado líquido: R$ 80,00" in x for x in lines)
    assert any("Frequência observada de operações com ganho: 66,7%" in x for x in lines)
    assert any("Amostra pequena" in x for x in lines)
    assert lines[-1].startswith("Frequência e expectativa observadas") and "probabilidade de lucro" in lines[-1]


def test_text_has_no_recommendation_or_prediction_language() -> None:
    forbidden = ("recomend", "compre", "venda agora", "garant", "certeza", "vai subir", "vai cair", "deve operar")
    d = wk([op("A", 100, 7), *many(5)])
    for line in d.summary_lines:
        low = line.lower()
        assert not any(w in low for w in forbidden), line


def test_digest_is_deterministic_and_serializable() -> None:
    import json

    vs = [op("A", 100, 7), op("B", -40, 8), *many(5)]
    a, b = wk(vs), wk(list(reversed(vs)))
    assert a == b
    assert json.loads(json.dumps(a.to_dict()))["week"] == "2026-W50"


@pytest.mark.parametrize("kw", [{"timezone": "Marte/Olimpo"}, {"revenge_window_minutes": -1},
                                {"min_trades_for_patterns": 0}, {"concentration_pct": D(0)}, {"manual_exit_pct": D(101)}])
def test_invalid_params(kw: dict) -> None:  # type: ignore[type-arg]
    with pytest.raises(JournalInputError):
        DigestParams(**kw)

