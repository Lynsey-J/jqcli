# -*- coding: utf-8 -*-
"""补票战法：通达信条件选股公式的聚宽日频版本。

原公式只定义了入场信号，没有卖出条件。为使策略可以独立回测，
这里的交易层默认持有 5 个交易日；可通过 g.max_hold_days 调整。
"""

def initialize(context):
    set_benchmark("000300.XSHG")
    set_option("use_real_price", True)
    set_option("avoid_future_data", True)
    log.set_level("order", "error")

    set_order_cost(
        OrderCost(
            open_tax=0,
            close_tax=0.001,
            open_commission=0.0005,
            close_commission=0.0005,
            close_today_commission=0,
            min_commission=5,
        ),
        type="stock",
    )
    set_slippage(PriceRelatedSlippage(0.0005), type="stock")

    g.short_period = 3
    g.long_period = 21
    g.short_threshold = 30.0
    g.long_threshold = 85.0
    g.min_circulating_market_cap = 50.0  # 聚宽单位：亿元
    g.max_positions = 5
    g.max_hold_days = 5
    g.entry_dates = {}
    g.today_candidates = []

    run_daily(select_candidates, time="before_open", reference_security="000300.XSHG")
    run_daily(rebalance, time="open", reference_security="000300.XSHG")


def wave_value(close_values, low_values, end_index, period):
    """按原公式计算：100*(C-LLV(L,N))/(HHV(C,N)-LLV(L,N))。"""
    start = end_index - period + 1
    if start < 0:
        return None
    closes = close_values[start : end_index + 1]
    lows = low_values[start : end_index + 1]
    lowest = min(lows)
    denominator = max(closes) - lowest
    if denominator <= 0:
        return None
    return 100.0 * (close_values[end_index] - lowest) / denominator


def matches_bupiao_formula(close_values, low_values, short_period=3, long_period=21,
                           short_threshold=30.0, long_threshold=85.0):
    """严格复现完美1=条件1 AND 条件2（原式未加条件3）。"""
    if len(close_values) < long_period + 1 or len(low_values) < long_period + 1:
        return False

    today = len(close_values) - 1
    yesterday = today - 1
    yesterday_short = wave_value(close_values, low_values, yesterday, short_period)
    yesterday_long = wave_value(close_values, low_values, yesterday, long_period)
    today_short = wave_value(close_values, low_values, today, short_period)
    today_long = wave_value(close_values, low_values, today, long_period)
    values = (yesterday_short, yesterday_long, today_short, today_long)
    if any(value is None for value in values):
        return False

    condition1 = yesterday_long >= long_threshold and yesterday_short >= long_threshold
    condition2 = today_long >= long_threshold and today_short <= short_threshold
    return condition1 and condition2


def select_candidates(context):
    signal_date = context.previous_date
    fundamentals = get_fundamentals(
        query(valuation.code, valuation.circulating_market_cap).filter(
            valuation.circulating_market_cap >= g.min_circulating_market_cap
        ),
        date=signal_date,
    )
    if fundamentals is None or fundamentals.empty:
        g.today_candidates = []
        return

    current_data = get_current_data()
    stocks = []
    for stock in fundamentals["code"].tolist():
        item = current_data[stock]
        name = item.name or ""
        if item.paused or item.is_st or "ST" in name or "退" in name:
            continue
        stocks.append(stock)

    bars = get_price(
        stocks,
        end_date=signal_date,
        count=g.long_period + 1,
        frequency="daily",
        fields=["close", "low"],
        skip_paused=False,
        fq="pre",
        panel=False,
    )
    if bars is None or bars.empty:
        g.today_candidates = []
        return

    if "code" not in bars.columns:
        bars = bars.reset_index()
    candidates = []
    for stock, stock_bars in bars.groupby("code"):
        stock_bars = stock_bars.sort_values("time")
        if stock_bars[["close", "low"]].isnull().any().any():
            continue
        if matches_bupiao_formula(
            stock_bars["close"].tolist(),
            stock_bars["low"].tolist(),
            g.short_period,
            g.long_period,
            g.short_threshold,
            g.long_threshold,
        ):
            candidates.append(stock)

    # 原公式没有排名因子，代码排序使回测结果可重现。
    g.today_candidates = sorted(candidates)
    log.info("补票信号日 %s，候选 %s" % (signal_date, g.today_candidates))


def rebalance(context):
    today = context.current_dt.date()

    # 原选股式未定义退出：默认持有固定交易日数，避免仓位永久占用。
    for stock in list(context.portfolio.positions.keys()):
        entry_date = g.entry_dates.get(stock)
        if entry_date is None:
            g.entry_dates[stock] = today
            continue
        held_days = len(get_trade_days(start_date=entry_date, end_date=today)) - 1
        if held_days >= g.max_hold_days:
            order_target_value(stock, 0)
            g.entry_dates.pop(stock, None)

    open_positions = set(context.portfolio.positions.keys())
    slots = max(0, g.max_positions - len(open_positions))
    if slots == 0:
        return

    current_data = get_current_data()
    to_buy = []
    for stock in g.today_candidates:
        if stock in open_positions:
            continue
        item = current_data[stock]
        if item.paused or item.last_price >= item.high_limit:
            continue
        to_buy.append(stock)
        if len(to_buy) >= slots:
            break

    if not to_buy:
        return
    cash_per_stock = context.portfolio.available_cash / len(to_buy)
    for stock in to_buy:
        order_value(stock, cash_per_stock)
        g.entry_dates[stock] = today


def after_trading_end(context):
    # 订单失败时不应保留虚假的入场日期。
    positions = set(context.portfolio.positions.keys())
    for stock in list(g.entry_dates.keys()):
        if stock not in positions:
            g.entry_dates.pop(stock, None)
