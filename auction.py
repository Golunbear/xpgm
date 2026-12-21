"""单资产实验市场，每日一次集合竞价，限价及现金的单位均为分。

每日仅收取每个账户的一笔委托，未成交部分在本日结束时撤销。
平局规则和双边固定费率属于模拟设定。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Order:
    """who 为从零开始的账户下标，先出现的委托在同价时优先。"""

    who: int
    side: str
    limit: int
    qty: int


def bounds(prev: int) -> tuple[int, int]:
    """前收上下各 10%，四舍五入到分，最低一分。"""
    if type(prev) is not int or prev <= 0:
        raise ValueError("前收价必须是正整数分")
    return max(1, (9 * prev + 5) // 10), (11 * prev + 5) // 10


def fee(notional: int, fee_bps: int = 5) -> int:
    """每个账户的当日成交金额按基点计费，不足一分向上取整。"""
    if type(notional) is not int or notional < 0:
        raise ValueError("成交额必须是非负整数分")
    if type(fee_bps) is not int or not 0 <= fee_bps <= 10000:
        raise ValueError("费率必须是 0 到 10000 之间的整数基点")
    return (notional * fee_bps + 9999) // 10000


def _price(prev, lo, total_buy, changes):
    # 卖单在限价开始计入，买单到限价的下一分才退出。
    # 在相邻变动点间，供需均恒定，只需评估离前收最近的整数价格。
    demand, supply, start = total_buy, 0, lo
    price, volume, best = prev, 0, None
    for stop in sorted(changes):
        if start < stop:
            qty = min(demand, supply)
            if qty > 0:
                tick = min(max(prev, start), stop - 1)
                rank = (-qty, abs(demand - supply), abs(tick - prev), tick)
                if best is None or rank < best:
                    best, price, volume = rank, tick, qty
        out_buy, in_sell = changes[stop]
        demand -= out_buy
        supply += in_sell
        start = stop
    return price, volume


def clear(prev: int, orders: list[Order], cash: list[int], shares: list[int],
          fee_bps: int = 5) -> dict:
    """最大化成交量，再依次最小化可成交委托量差、前收距离与价格。

    撮合前按限价全额验资验券。任一委托非法则拒绝整批，不改变账户。
    排序和价格扫描合计 O(n log n)，不随价格区间宽度线性增长。
    fills 按账户返回有符号数量。imbalance 基于全部有效委托，包含未成交单。
    """
    lo, hi = bounds(prev)
    fee(0, fee_bps)
    if not isinstance(orders, (list, tuple)):
        raise ValueError("委托需按提交先后排成列表或元组")
    if (type(cash) is not list or type(shares) is not list or
            cash is shares or len(cash) != len(shares)):
        raise ValueError("现金与持仓必须是两份独立且等长的列表")
    if any(type(x) is not int or x < 0 for row in (cash, shares) for x in row):
        raise ValueError("期初现金与持仓必须为非负整数")

    changes = {hi + 1: [0, 0]}
    buys, sells, seen = [], [], set()
    total_buy = total_sell = 0
    for pos, order in enumerate(orders):
        if not isinstance(order, Order):
            raise ValueError(f"委托 {pos} 必须为 Order")
        who, limit, qty = order.who, order.limit, order.qty
        if type(who) is not int or not 0 <= who < len(cash):
            raise ValueError(f"委托 {pos} 无效账户编号")
        if who in seen:
            raise ValueError(f"账户 {who} 每天最多提交一笔委托")
        seen.add(who)
        if type(limit) is not int or not lo <= limit <= hi:
            raise ValueError(f"账户 {who} 限价必须是 [{lo}, {hi}] 范围内的整数分")
        if type(qty) is not int or qty <= 0:
            raise ValueError(f"账户 {who} 委托量必须是正整数")
        if order.side == "buy":
            value = limit * qty
            if cash[who] < value + fee(value, fee_bps):
                raise ValueError(f"账户 {who} 现金不足以支付限价金额及手续费")
            buys.append(order)
            total_buy += qty
            changes.setdefault(limit + 1, [0, 0])[0] += qty
        elif order.side == "sell":
            if shares[who] < qty:
                raise ValueError(f"账户 {who} 期初可售持仓不足")
            sells.append(order)
            total_sell += qty
            changes.setdefault(limit, [0, 0])[1] += qty
        else:
            raise ValueError(f"账户 {who} 方向必须是 buy 或 sell")

    price, volume = _price(prev, lo, total_buy, changes)
    fills = [0] * len(cash)
    next_cash, next_shares = cash.copy(), shares.copy()
    fees = 0
    if volume:
        for book, sign in ((buys, 1), (sells, -1)):
            # Python 稳定排序保持同价委托的提交顺序。
            book.sort(key=lambda o: o.limit, reverse=(sign == 1))
            remaining = volume
            for order in book:
                if (order.limit - price) * sign < 0:
                    raise ArithmeticError("成交价违反限价")
                traded = min(remaining, order.qty)
                i = order.who
                fills[i] = sign * traded
                cost = fee(price * traded, fee_bps)
                fees += cost
                next_cash[i] -= fills[i] * price + cost
                next_shares[i] += fills[i]
                remaining -= traded
                if not remaining:
                    break
            if remaining:
                raise ArithmeticError("单边成交量未对齐")
        if (min(next_cash) < 0 or min(next_shares) < 0 or
                sum(next_cash) + fees != sum(cash) or sum(next_shares) != sum(shares)):
            raise ArithmeticError("交收后账户透支或现金、股份不守恒")
        cash[:], shares[:] = next_cash, next_shares
    total = total_buy + total_sell
    return dict(price=price, volume=volume, fees=fees, fills=fills,
                imbalance=(total_buy - total_sell) / total if total else None)
