"""Streamlit dashboard for illustrative JSE liquidity and market-making data."""

import math

import plotly.express as px
import streamlit as st

from market_maker import (
    DEFAULT_POSITION_JMD,
    INSTITUTIONAL_FEE_RATE,
    MAX_DAILY_PARTICIPATION,
    SIMULATED_DAILY_PARTICIPATION,
    build_liquidity_scorecard,
    calculate_liquidity_metrics,
    clear_jse_market_data_cache,
    fetch_live_jse_data,
    get_intraday_samples,
    simulate_market_maker_quotes,
)


st.set_page_config(
    page_title="JSE Liquidity Terminal",
    page_icon="📈",
    layout="wide",
)

st.markdown(
    """
    <style>
    .stApp { background: #0b1118; color: #e6edf3; }
    [data-testid="stHeader"] { background: rgba(11, 17, 24, 0.95); }
    [data-testid="stMetric"] {
        background: #111b26; border: 1px solid #253344;
        padding: 14px 16px; border-radius: 10px;
    }
    [data-testid="stMetricLabel"] { color: #9fb0c2; }
    h1, h2, h3 { color: #edf4fb; }
    .caption { color: #9fb0c2; }
    .status-badge {
        display: inline-block; padding: 7px 12px; margin: 4px 0 12px;
        border-radius: 999px; font-size: 0.78rem; font-weight: 700;
        letter-spacing: 0.06em; border: 1px solid;
    }
    .status-live { color: #2dd4bf; background: #0c2927; border-color: #16665e; }
    .status-fallback { color: #facc15; background: #302713; border-color: #80621b; }
    </style>
    """,
    unsafe_allow_html=True,
)

st.sidebar.subheader("Market data")
st.sidebar.caption("Daily JSE quotes refresh automatically every hour.")
if st.sidebar.button("Refresh Market Data", use_container_width=True):
    clear_jse_market_data_cache()

with st.spinner("Loading JSE daily market data..."):
    stocks, data_status = fetch_live_jse_data()

scorecard = build_liquidity_scorecard(stocks=stocks)
intraday = get_intraday_samples()
stock_labels = {
    row["ticker"]: f'{row["ticker"]} — {row["company_name"]}'
    for _, row in stocks.iterrows()
}

st.title("JSE Liquidity & Market-Making Terminal")
is_live = data_status == "LIVE JSE DATA"
badge_class = "status-live" if is_live else "status-fallback"
badge_text = "LIVE JSE DATA" if is_live else "FALLBACK DATA"
st.markdown(
    f'<span class="status-badge {badge_class}">{badge_text}</span>',
    unsafe_allow_html=True,
)
if is_live:
    st.caption(
        "Daily prices and volume are from the JSE market summary. Market capitalization "
        "is not included in that source; missing bid/ask quotes are left unavailable."
    )
else:
    st.caption(
        "The terminal is displaying illustrative sample data, not live prices or investment "
        "advice. " + stocks.attrs.get("fallback_reason", "")
    )

tab_scorecard, tab_exit, tab_simulator = st.tabs(
    [
        "JSE Liquidity Scorecard",
        "CEO Illiquidity Cost Calculator",
        "Market-Making Bot Simulator",
    ]
)

with tab_scorecard:
    st.subheader("Liquidity scorecard")
    st.caption(
        "Days-to-exit uses a J$10M order and caps participation at 20% of estimated daily "
        "traded value. Click column headers to sort."
    )

    display_columns = scorecard[
        [
            "ticker",
            "company_name",
            "liquidity_grade",
            "bid_ask_spread_pct",
            "daily_volume",
            "daily_dollar_volume",
            "days_to_exit",
        ]
    ].rename(
        columns={
            "ticker": "Ticker",
            "company_name": "Company",
            "liquidity_grade": "Grade",
            "bid_ask_spread_pct": "Spread (%)",
            "daily_volume": "Daily Volume (shares)",
            "daily_dollar_volume": "Daily Value (JMD)",
            "days_to_exit": "Days-to-Exit",
        }
    )
    st.dataframe(
        display_columns,
        use_container_width=True,
        hide_index=True,
        column_config={
            "Spread (%)": st.column_config.NumberColumn(format="%.2f%%"),
            "Daily Volume (shares)": st.column_config.NumberColumn(format="%d"),
            "Daily Value (JMD)": st.column_config.NumberColumn(format="J$%,.0f"),
            "Days-to-Exit": st.column_config.NumberColumn(format="%.2f"),
        },
    )

    chart = px.bar(
        scorecard.sort_values("bid_ask_spread_pct", ascending=False),
        x="ticker",
        y="bid_ask_spread_pct",
        color="liquidity_grade",
        color_discrete_map={
            "A": "#2dd4bf",
            "B": "#60a5fa",
            "C": "#facc15",
            "D": "#fb923c",
            "F": "#f87171",
        },
        labels={"ticker": "Company", "bid_ask_spread_pct": "Bid-Ask Spread (%)"},
        title="Indicative bid-ask spread by company",
    )
    chart.update_layout(
        template="plotly_dark",
        paper_bgcolor="#0b1118",
        plot_bgcolor="#0b1118",
        xaxis_title="",
        yaxis_title="Spread (%)",
        legend_title="Liquidity grade",
    )
    st.plotly_chart(chart, use_container_width=True)

with tab_exit:
    st.subheader("J$10M pension-fund exit scenario")
    selected_ticker = st.selectbox(
        "Select a JSE stock",
        options=list(stock_labels),
        format_func=lambda ticker: stock_labels[ticker],
        key="exit_ticker",
    )
    selected_stock = stocks.loc[stocks["ticker"] == selected_ticker].iloc[0]
    metrics = calculate_liquidity_metrics(
        selected_stock,
        position_jmd=DEFAULT_POSITION_JMD,
        participation_rate=MAX_DAILY_PARTICIPATION,
    )

    has_spread = math.isfinite(metrics["bid_ask_spread_pct"])
    if has_spread:
        tighter_spread_pct = metrics["bid_ask_spread_pct"] * 0.60
        tightening_pct = (
            (metrics["bid_ask_spread_pct"] - tighter_spread_pct)
            / metrics["bid_ask_spread_pct"]
            * 100
            if metrics["bid_ask_spread_pct"] > 0
            else 0
        )
        current_spread_label = f'{metrics["bid_ask_spread_pct"]:.2f}%'
        maker_spread_label = f"{tighter_spread_pct:.2f}%"
        maker_spread_delta = f"{tightening_pct:.1f}% tighter"
    else:
        current_spread_label = "Unavailable"
        maker_spread_label = "Unavailable"
        maker_spread_delta = "Bid/ask not reported"

    metric_a, metric_b, metric_c = st.columns(3)
    exit_label = (
        f'{metrics["days_to_exit"]:.2f} trading days'
        if math.isfinite(metrics["days_to_exit"])
        else "No reported daily volume"
    )
    metric_a.metric("Estimated exit time", exit_label)
    metric_b.metric("Current indicative spread", current_spread_label)
    metric_c.metric(
        "Illustrative market-maker spread",
        maker_spread_label,
        delta=maker_spread_delta,
        delta_color="normal",
    )
    if has_spread and math.isfinite(metrics["days_to_exit"]):
        st.info(
            f'At a maximum {MAX_DAILY_PARTICIPATION:.0%} participation of estimated daily '
            f'traded value (J${metrics["daily_dollar_volume"]:,.0f}), a J$'
            f'{DEFAULT_POSITION_JMD:,.0f} position takes about '
            f'{metrics["days_to_exit"]:.2f} trading days to exit. The tighter spread is a '
            "scenario assumption (60% of the quoted spread), not a market-maker guarantee."
        )
    elif has_spread:
        st.info("No daily traded volume was reported, so a reliable exit-time estimate is unavailable.")
    else:
        st.info(
            "A spread comparison is unavailable because the source did not report both "
            "bid and ask prices for this stock."
        )

with tab_simulator:
    st.subheader("Inventory-aware two-sided quote simulator")
    control_col, quote_col = st.columns([1, 2])

    with control_col:
        selected_ticker = st.selectbox(
            "Select a JSE stock",
            options=list(stock_labels),
            format_func=lambda ticker: stock_labels[ticker],
            key="simulator_ticker",
        )
        selected_stock = stocks.loc[stocks["ticker"] == selected_ticker].iloc[0]
        quotes_available = (
            math.isfinite(selected_stock["bid_price"])
            and math.isfinite(selected_stock["ask_price"])
            and selected_stock["bid_price"] > 0
            and selected_stock["ask_price"] > selected_stock["bid_price"]
        )
        starting_inventory = st.slider(
            "Starting inventory (shares)",
            min_value=-50_000,
            max_value=50_000,
            value=0,
            step=500,
        )
        risk_aversion = st.slider(
            "Risk aversion",
            min_value=0.1,
            max_value=2.0,
            value=0.75,
            step=0.05,
        )
        st.caption(
            f"Illustrative institutional fee: {INSTITUTIONAL_FEE_RATE:.2%} per side. "
            f"Daily capture assumes {SIMULATED_DAILY_PARTICIPATION:.0%} of daily volume "
            "completes a buy/sell round trip."
        )
        if not quotes_available:
            st.warning(
                "The source did not report both quotes. The simulator uses last price "
                "and an assumed 1.00% target spread for this stock."
            )

    if quotes_available:
        mid_price = (selected_stock["bid_price"] + selected_stock["ask_price"]) / 2
        target_spread_pct = (
            (selected_stock["ask_price"] - selected_stock["bid_price"])
            / mid_price
            * 100
        )
    else:
        mid_price = selected_stock["last_price"]
        target_spread_pct = 1.0
    quote = simulate_market_maker_quotes(
        mid_price=mid_price,
        current_inventory=starting_inventory,
        target_spread_pct=target_spread_pct,
        risk_aversion=risk_aversion,
        inventory_limit=50_000,
        daily_volume=int(selected_stock["daily_volume"]),
        daily_participation=SIMULATED_DAILY_PARTICIPATION,
    )

    with quote_col:
        bid_col, ask_col, skew_col = st.columns(3)
        bid_col.metric("Recommended bid", f'J${quote["bid_quote"]:,.4f}')
        ask_col.metric("Recommended ask", f'J${quote["ask_quote"]:,.4f}')
        skew_col.metric("Inventory skew", f'J${quote["inventory_skew_jmd"]:+,.4f}')

        gross_col, net_col, per_trade_col = st.columns(3)
        gross_col.metric(
            "Projected daily gross capture",
            f'J${quote["projected_daily_gross_capture_jmd"]:,.0f}',
        )
        net_col.metric(
            "Projected daily net after fees",
            f'J${quote["projected_daily_net_capture_jmd"]:,.0f}',
        )
        per_trade_col.metric(
            "Net estimate / 1,000-share round trip",
            f'J${quote["estimated_net_profit_jmd"]:,.0f}',
        )
        st.caption(
            f'Mid-price J${mid_price:,.4f} • target spread {target_spread_pct:.2f}% • '
            f'projected matched volume {quote["projected_daily_shares"]:,.0f} shares/day. '
            "A negative net estimate means the assumed spread does not cover both fees."
        )

    if is_live:
        st.info(
            "The JSE source provides a daily market summary rather than intraday history; "
            "no live intraday chart is available."
        )
    else:
        intraday_stock = intraday.loc[intraday["ticker"] == selected_ticker]
        intraday_chart = px.line(
            intraday_stock,
            x="time",
            y="price_jmd",
            markers=True,
            labels={"time": "Mock session time", "price_jmd": "Price (JMD)"},
            title=f"{selected_ticker} — illustrative intraday prices",
        )
        intraday_chart.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0b1118",
            plot_bgcolor="#0b1118",
            yaxis_tickprefix="J$",
        )
        st.plotly_chart(intraday_chart, use_container_width=True)
