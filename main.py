"""Seven-asset hourly paper bot, second generation.

Hold everything equally at first (96% invested, four percent cash),
then every twelve bars move part of the weakest six-hour holding
toward the strongest when their spread clears one percent.
Fees are ten basis points, so the spread gate guards the edge.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

closes = {}
invested = False
last_rotation_seq = -100
LOOKBACK = 6
ROTATE_EVERY = 12
MIN_SPREAD = 0.01
TRIM_SHARE = 0.30


def record_closes(state, symbols):
    for symbol in symbols:
        value = state.close(symbol)
        if value is not None:
            closes.setdefault(symbol, []).append(float(value))


def initial_orders(state, symbols):
    priced = [s for s in symbols if state.close(s) is not None]
    if not priced:
        return []
    per_asset = int(state.cash * 0.96) // len(priced)
    return [{"side": "buy", "symbol": s,
             "notional_quote_units": per_asset,
             "max_slippage_bps": 300} for s in priced]


def momentum_ranking(symbols):
    ranked = []
    for symbol in symbols:
        series = closes.get(symbol, [])
        if len(series) > LOOKBACK and series[-LOOKBACK - 1] > 0:
            ranked.append((series[-1] / series[-LOOKBACK - 1] - 1.0, symbol))
    ranked.sort()
    return ranked


def rotation_orders(state, symbols):
    ranked = momentum_ranking(symbols)
    if len(ranked) < 2:
        return []
    weakest_return, weakest = ranked[0]
    strongest_return, strongest = ranked[-1]
    if strongest_return - weakest_return < MIN_SPREAD:
        return []
    orders = []
    position = state.positions.get(weakest)
    if position is not None and getattr(position, "qty", 0):
        trim_qty = int(position.qty * TRIM_SHARE)
        if trim_qty > 0:
            orders.append({"side": "sell", "symbol": weakest,
                           "qty": trim_qty, "max_slippage_bps": 300})
    spend = min(int(state.cash * 0.5), int(state.weight_room(strongest)))
    if spend >= 1_000_000:
        orders.append({"side": "buy", "symbol": strongest,
                       "notional_quote_units": spend,
                       "max_slippage_bps": 300})
    return orders


def on_batch(state, batch):
    global invested, last_rotation_seq
    symbols = [entry["symbol"] for entry in state.hello["symbols"]]
    record_closes(state, symbols)
    if state.warming_up:
        return []
    if not invested:
        orders = initial_orders(state, symbols)
        invested = bool(orders)
        return orders
    if state.seq < ROTATE_EVERY or state.seq - last_rotation_seq < ROTATE_EVERY:
        return []
    last_rotation_seq = state.seq
    return rotation_orders(state, symbols)


# Revision: ranking and rotation split out for clarity; logic unchanged.
makefun_bars.run(on_batch)
