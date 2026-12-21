"""Run from xpgm with python3 -m unittest -v test_auction."""

import random
import unittest

if __package__:
    from .auction import Order, bounds, clear, fee
else:
    from auction import Order, bounds, clear, fee


def exhaustive(prev, orders, n):
    """独立参考实现，逐分求供需，随后按单位展开委托做逐单位撮合。"""
    lo, hi = bounds(prev)
    candidates = []
    for p in range(lo, hi + 1):
        buy = sum(o.qty for o in orders if o.side == "buy" and o.limit >= p)
        sell = sum(o.qty for o in orders if o.side == "sell" and o.limit <= p)
        candidates.append((min(buy, sell), -abs(buy - sell), -abs(prev - p), -p))
    volume, _, _, negative = max(candidates)
    price = -negative if volume else prev
    change = [0] * n
    for side, sign in (("buy", 1), ("sell", -1)):
        units = sorted((-sign * o.limit, t, o.who) for t, o in enumerate(orders)
                       if o.side == side and (o.limit - price) * sign >= 0
                       for _ in range(o.qty))
        for _, _, who in units[:volume]:
            change[who] += sign
    return price, volume, change


class AuctionTests(unittest.TestCase):
    def test_rounding(self):
        self.assertEqual(bounds(1), (1, 1))
        self.assertEqual(bounds(105), (95, 116))
        self.assertEqual(bounds(10000), (9000, 11000))
        self.assertEqual([fee(n) for n in (0, 1, 1999, 2000, 2001)], [0, 1, 1, 1, 2])
        self.assertEqual(fee(1, 0), 0)
        for x in (-1, 0, 1.0, False):
            with self.assertRaises(ValueError):
                bounds(x)
        for args in ((-1, 5), (1.0, 5), (1, -1), (1, True), (1, 10001)):
            with self.assertRaises(ValueError):
                fee(*args)

    def test_no_trade(self):
        orders = [Order(0, "buy", 99, 2), Order(1, "sell", 100, 1)]
        for book, imbalance in (([], None), (orders, 1 / 3), (orders[:1], 1), (orders[1:], -1)):
            cash, shares = [200, 0], [0, 1]
            out = clear(100, book, cash, shares)
            self.assertEqual(out, dict(price=100, volume=0, fees=0, fills=[0, 0],
                                       imbalance=imbalance))
            self.assertEqual((cash, shares), ([200, 0], [0, 1]))

    def test_price_inside_plateau(self):
        book = [Order(0, "buy", 110, 6), Order(1, "sell", 95, 6)]
        for extra, expected in (([], 100), ([Order(2, "buy", 102, 2)], 103),
                                ([Order(2, "sell", 98, 3)], 97)):
            out = clear(100, book + extra, [1000] * 3, [6] * 3)
            self.assertEqual((out["volume"], out["price"]), (6, expected))

    def test_large_price_band(self):
        prev = 10 ** 12
        book = [Order(0, "buy", 11 * prev // 10, 1), Order(1, "sell", 9 * prev // 10, 1)]
        out = clear(prev, book, [2 * prev, 0], [0, 1])
        self.assertEqual((out["volume"], out["price"]), (1, prev))

    def test_priority_and_rounding_by_account(self):
        book = [Order(1, "buy", 105, 3), Order(0, "buy", 105, 3),
                Order(2, "buy", 109, 2), Order(3, "sell", 97, 6), Order(4, "sell", 110, 1)]
        cash, shares = [1000] * 5, [20] * 5
        out = clear(100, book, cash, shares)
        self.assertEqual(out, dict(price=100, volume=6, fills=[1, 3, 2, -6, 0], fees=4,
                                   imbalance=1 / 15))
        self.assertEqual(cash, [899, 699, 799, 1599, 1000])
        self.assertEqual(shares, [21, 23, 22, 14, 20])
        mirror = [Order(o.who, "buy" if o.side == "sell" else "sell", 200 - o.limit, o.qty)
                  for o in book]
        reverse = clear(100, mirror, [1000] * 5, [20] * 5)
        self.assertEqual(reverse["fills"], [-1, -3, -2, 6, 0])

    def test_exact_budget_and_next_day(self):
        cash, shares = [101, 0], [0, 1]
        clear(100, [Order(0, "buy", 100, 1), Order(1, "sell", 100, 1)], cash, shares)
        self.assertEqual((cash, shares), ([0, 99], [1, 0]))
        clear(100, [Order(0, "sell", 98, 1), Order(1, "buy", 98, 1)], cash, shares)
        self.assertEqual((cash, shares), ([97, 0], [0, 1]))

    def test_invalid_is_atomic(self):
        valid = [Order(0, "buy", 100, 1), Order(1, "sell", 100, 1)]
        for bad in (Order(0, "sell", 100, 1), Order(-1, "buy", 100, 1),
                    Order(3, "sell", 100, 1), Order(True, "buy", 100, 1),
                    Order(2, "bad", 100, 1), Order(2, "sell", 111, 1),
                    Order(2, "sell", 89, 1), Order(2, "sell", 100.0, 1),
                    Order(2, "sell", 100, 0), Order(2, "sell", 100, False),
                    Order(2, "sell", 100, 2), Order(2, "buy", 100, 1), None):
            cash, shares = [200, 0, 100], [0, 1, 1]
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                clear(100, valid + [bad], cash, shares)
            self.assertEqual((cash, shares), ([200, 0, 100], [0, 1, 1]))
        same = [0]
        for cash, shares in (([100], []), ([1], [-1]), ([True], [1]), (same, same)):
            with self.assertRaises(ValueError):
                clear(100, [], cash, shares)

    def test_random_books_vs_exhaustive(self):
        rng = random.Random(117)
        for case in range(1500):
            prev, n = rng.randint(1, 600), rng.randint(2, 25)
            bps = rng.choice((0, 1, 5, 37, 10000))
            orders = [Order(i, rng.choice(("buy", "sell")), rng.randint(*bounds(prev)),
                            rng.randint(1, 20)) for i in range(n) if rng.random() < 0.9]
            rng.shuffle(orders)
            cash, shares = [30000] * n, [20] * n
            price, vol, fills = exhaustive(prev, orders, n)
            out = clear(prev, orders, cash, shares, bps)
            self.assertEqual((out["price"], out["volume"], out["fills"]), (price, vol, fills), case)
            fees = [-(-(abs(q) * price * bps) // 10000) for q in fills]
            self.assertEqual(out["fees"], sum(fees))
            self.assertEqual(cash, [30000 - q * price - f for q, f in zip(fills, fees)])
            self.assertEqual(shares, [20 + q for q in fills])
            self.assertEqual(sum(shares), n * 20)
            self.assertEqual(sum(cash) + out["fees"], n * 30000)
            self.assertGreaterEqual(min(cash), 0)
            self.assertGreaterEqual(min(shares), 0)


if __name__ == "__main__":
    unittest.main()
