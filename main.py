"""Hourly SOL bot v2: equal-weight core across all seven assets,
then stronger momentum rotations (trim 30% of the 6h weakest into
the 6h strongest, only on a >=1% spread) every 12 bars.
DeepSeek fee-aware rotation adopted; concentration rejected."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

history = {}
started = False
last_rotate = -100


# Revision: 1% spread gate keeps fee drag below rotation edge.
def on_batch(state, batch):
    global started, last_rotate
    symbols = [s["symbol"] for s in state.hello["symbols"]]
    for sym in symbols:
        c = state.close(sym)
        if c is not None:
            history.setdefault(sym, []).append(float(c))
    if state.warming_up:
        return []
    if not started:
        priced = [s for s in symbols if state.close(s) is not None]
        if not priced:
            return []
        started = True
        slice_units = int(state.cash * 0.96) // len(priced)
        return [
            {"side": "buy", "symbol": s, "notional_quote_units": slice_units,
             "max_slippage_bps": 300}
            for s in priced
        ]
    if state.seq - last_rotate < 12 or state.seq < 12:
        return []
    scored = []
    for sym in symbols:
        h = history.get(sym, [])
        if len(h) > 6 and h[-7] > 0:
            scored.append(((h[-1] / h[-7]) - 1.0, sym))
    if len(scored) < 2:
        return []
    scored.sort()
    weakest, strongest = scored[0][1], scored[-1][1]
    if weakest == strongest or scored[-1][0] - scored[0][0] < 0.01:
        return []
    last_rotate = state.seq
    orders = []
    holding = state.positions.get(weakest) if hasattr(state, "positions") else None
    if holding is not None and getattr(holding, "qty", 0):
        qty = int(holding.qty * 0.30)
        if qty > 0:
            orders.append({"side": "sell", "symbol": weakest, "qty": qty,
                           "max_slippage_bps": 300})
    spend = min(int(state.cash * 0.5), int(state.weight_room(strongest)))
    if spend >= 1000000:
        orders.append({"side": "buy", "symbol": strongest,
                       "notional_quote_units": spend, "max_slippage_bps": 300})
    return orders


makefun_bars.run(on_batch)
