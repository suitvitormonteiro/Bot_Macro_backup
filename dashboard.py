"""
dashboard.py — Bloomberg / TradingView Professional Market Dashboard
"""

import json
import os
import time
import threading
import webbrowser
from datetime import datetime, timezone, timedelta

import pandas as pd
import requests
import yfinance as yf
import dash
from dash import dcc, html, dash_table
from dash.dependencies import Input, Output, State
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from dotenv import load_dotenv

load_dotenv()

# ══════════════════════════════════════════════════════════════════════════════
#  CONSTANTS
# ══════════════════════════════════════════════════════════════════════════════

NEWS_API_KEY = os.getenv("NEWS_API_KEY", "")

ASSETS = {
    "^DJI":     {"name": "Dow Jones",    "short": "DJI"},
    "^GSPC":    {"name": "S&P 500",      "short": "SPX"},
    "^IXIC":    {"name": "Nasdaq",       "short": "NDX"},
    "^VIX":     {"name": "VIX",          "short": "VIX"},
    "DX-Y.NYB": {"name": "DXY",          "short": "DXY"},
    "^TNX":     {"name": "Treasury 10Y", "short": "TNX"},
}

C = {
    "green":  "#00FF88",
    "red":    "#FF3355",
    "yellow": "#FFD700",
    "blue":   "#00B4FF",
    "purple": "#B04FFF",
    "bg":     "#0D0D0D",
    "card":   "#111111",
    "border": "#1E1E1E",
    "text":   "#E0E0E0",
    "muted":  "#444444",
    "grid":   "#1A1A1A",
}

TZ_BR = timezone(timedelta(hours=-3))
TZ_ET = timezone(timedelta(hours=-4))   # EDT (verão); mude para -5 no inverno

TIMEFRAME_MAP = {
    "1d":  {"period": "1d",  "interval": "5m",  "label": "1D"},
    "5d":  {"period": "5d",  "interval": "15m", "label": "5D"},
    "1mo": {"period": "1mo", "interval": "1h",  "label": "1M"},
}

SOURCE_BADGE = {
    "bloomberg":               "#FF6B00",
    "cnbc":                    "#0099CC",
    "the-wall-street-journal": "#004B87",
    "reuters":                 "#FF8000",
    "cnn":                     "#CC0000",
    "financial-times":         "#F25022",
}

# ── Bolsas globais monitoradas no mapa ────────────────────────────────────────
GLOBAL_EXCHANGES = {
    "^GSPC":      {"name": "S&P 500",          "city": "Nova York",       "country": "EUA",          "lat":  40.71, "lon": -74.01},
    "^DJI":       {"name": "Dow Jones",         "city": "Nova York",       "country": "EUA",          "lat":  40.76, "lon": -73.95},
    "^IXIC":      {"name": "Nasdaq",            "city": "Nova York",       "country": "EUA",          "lat":  40.73, "lon": -73.98},
    "^BVSP":      {"name": "Ibovespa",          "city": "São Paulo",       "country": "Brasil",       "lat": -23.55, "lon": -46.63},
    "^MXX":       {"name": "IPC México",        "city": "Cidade do México","country": "México",       "lat":  19.43, "lon": -99.13},
    "^GSPTSE":    {"name": "TSX",               "city": "Toronto",         "country": "Canadá",       "lat":  43.65, "lon": -79.38},
    "^FTSE":      {"name": "FTSE 100",          "city": "Londres",         "country": "Reino Unido",  "lat":  51.51, "lon":  -0.13},
    "^GDAXI":     {"name": "DAX",               "city": "Frankfurt",       "country": "Alemanha",     "lat":  50.11, "lon":   8.68},
    "^FCHI":      {"name": "CAC 40",            "city": "Paris",           "country": "França",       "lat":  48.86, "lon":   2.35},
    "^IBEX":      {"name": "IBEX 35",           "city": "Madri",           "country": "Espanha",      "lat":  40.42, "lon":  -3.70},
    "FTSEMIB.MI": {"name": "FTSE MIB",          "city": "Milão",           "country": "Itália",       "lat":  45.46, "lon":   9.19},
    "^SSMI":      {"name": "SMI",               "city": "Zurique",         "country": "Suíça",        "lat":  47.38, "lon":   8.54},
    "^AEX":       {"name": "AEX",               "city": "Amsterdam",       "country": "Holanda",      "lat":  52.37, "lon":   4.90},
    "IMOEX.ME":   {"name": "MOEX",              "city": "Moscou",          "country": "Rússia",       "lat":  55.75, "lon":  37.62},
    "^N225":      {"name": "Nikkei 225",         "city": "Tóquio",          "country": "Japão",        "lat":  35.69, "lon": 139.69},
    "^HSI":       {"name": "Hang Seng",          "city": "Hong Kong",       "country": "Hong Kong",    "lat":  22.32, "lon": 114.17},
    "000001.SS":  {"name": "Shanghai Comp.",     "city": "Xangai",          "country": "China",        "lat":  31.23, "lon": 121.47},
    "^KS11":      {"name": "KOSPI",              "city": "Seul",            "country": "Coreia do Sul","lat":  37.57, "lon": 126.98},
    "^BSESN":     {"name": "Sensex",             "city": "Mumbai",          "country": "Índia",        "lat":  19.08, "lon":  72.88},
    "^AXJO":      {"name": "ASX 200",            "city": "Sydney",          "country": "Austrália",    "lat": -33.87, "lon": 151.21},
    "^STI":       {"name": "STI",                "city": "Singapura",       "country": "Singapura",    "lat":   1.35, "lon": 103.82},
    "^JN0U.JO":   {"name": "JSE Top 40",         "city": "Joanesburgo",     "country": "África do Sul","lat": -26.20, "lon":  28.04},
}

# ── Simple in-memory cache (TTL in seconds) ────────────────────────────────
_CACHE: dict = {}


def _get(key: str, ttl: int):
    entry = _CACHE.get(key)
    if entry and (time.time() - entry["ts"]) < ttl:
        return entry["data"]
    return None


def _set(key: str, data):
    _CACHE[key] = {"data": data, "ts": time.time()}


# ══════════════════════════════════════════════════════════════════════════════
#  MARKET HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def is_market_open() -> bool:
    now = datetime.now(TZ_ET)
    if now.weekday() >= 5:
        return False
    open_t  = now.replace(hour=9,  minute=30, second=0, microsecond=0)
    close_t = now.replace(hour=16, minute=0,  second=0, microsecond=0)
    return open_t <= now <= close_t


# ══════════════════════════════════════════════════════════════════════════════
#  DATA FETCHING
# ══════════════════════════════════════════════════════════════════════════════

def fetch_latest_prices() -> dict:
    cached = _get("prices", 55)
    if cached:
        return cached

    results = {}
    for ticker, meta in ASSETS.items():
        try:
            info  = yf.Ticker(ticker).fast_info
            price = getattr(info, "last_price", None)
            prev  = getattr(info, "previous_close", None)

            if price is None or prev is None:
                hist = yf.download(ticker, period="2d", interval="1d",
                                   progress=False, auto_adjust=True)
                if isinstance(hist.columns, pd.MultiIndex):
                    hist.columns = hist.columns.get_level_values(0)
                if len(hist) >= 2:
                    price, prev = float(hist["Close"].iloc[-1]), float(hist["Close"].iloc[-2])
                elif len(hist) == 1:
                    price = prev = float(hist["Close"].iloc[-1])

            price = float(price or 0)
            prev  = float(prev  or price)
            chg   = price - prev
            pct   = (chg / prev * 100) if prev else 0.0
            results[ticker] = {
                "name": meta["name"], "short": meta["short"],
                "price": price, "change": chg, "pct": pct,
            }
        except Exception:
            results[ticker] = {
                "name": meta["name"], "short": meta["short"],
                "price": 0.0, "change": 0.0, "pct": 0.0,
            }

    _set("prices", results)
    return results


def fetch_intraday(ticker: str, period: str = "1d", interval: str = "5m") -> pd.DataFrame:
    key    = f"intra_{ticker}_{period}_{interval}"
    cached = _get(key, 55)
    if cached is not None:
        return cached

    try:
        df = yf.download(ticker, period=period, interval=interval,
                         progress=False, auto_adjust=True)
        if df.empty and period == "1d":
            df = yf.download(ticker, period="2d", interval=interval,
                             progress=False, auto_adjust=True)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        _set(key, df)
        return df
    except Exception:
        return pd.DataFrame()


def fetch_news() -> list:
    cached = _get("news", 290)
    if cached is not None:
        return cached

    if not NEWS_API_KEY:
        return []

    try:
        resp = requests.get(
            "https://newsapi.org/v2/everything",
            params={
                "q":        "Dow Jones OR S&P 500 OR Federal Reserve OR Wall Street",
                "sources":  "bloomberg,cnbc,the-wall-street-journal,reuters,cnn,financial-times",
                "sortBy":   "publishedAt",
                "pageSize": 20,
                "language": "en",
                "apiKey":   NEWS_API_KEY,
            },
            timeout=10,
        )
        articles = resp.json().get("articles", []) if resp.status_code == 200 else []
    except Exception:
        articles = []

    _set("news", articles)
    return articles


def fetch_global_exchanges() -> list[dict]:
    """Retorna lista de dicts com preço e variação % de todas as bolsas globais."""
    cached = _get("global_ex", 55)
    if cached is not None:
        return cached

    tickers = list(GLOBAL_EXCHANGES.keys())
    results = []
    try:
        # Download em lote — muito mais rápido que individual
        raw = yf.download(
            tickers, period="2d", interval="1d",
            progress=False, auto_adjust=True, group_by="ticker",
        )
        for ticker, meta in GLOBAL_EXCHANGES.items():
            try:
                if len(tickers) == 1:
                    df = raw
                else:
                    df = raw[ticker] if ticker in raw.columns.get_level_values(0) else pd.DataFrame()
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = df.columns.get_level_values(0)
                df = df.dropna(subset=["Close"])
                if len(df) >= 2:
                    price = float(df["Close"].iloc[-1])
                    prev  = float(df["Close"].iloc[-2])
                elif len(df) == 1:
                    price = prev = float(df["Close"].iloc[-1])
                else:
                    price = prev = 0.0
                pct = ((price - prev) / prev * 100) if prev else 0.0
                results.append({**meta, "ticker": ticker, "price": price, "pct": pct})
            except Exception:
                results.append({**meta, "ticker": ticker, "price": 0.0, "pct": 0.0})
    except Exception:
        for ticker, meta in GLOBAL_EXCHANGES.items():
            results.append({**meta, "ticker": ticker, "price": 0.0, "pct": 0.0})

    _set("global_ex", results)
    return results


# ══════════════════════════════════════════════════════════════════════════════
#  TECHNICAL INDICATORS
# ══════════════════════════════════════════════════════════════════════════════

def add_mas(df: pd.DataFrame) -> pd.DataFrame:
    for w in (50, 200):
        df[f"MA{w}"] = df["Close"].rolling(w).mean() if len(df) >= w else pd.NA
    return df


def add_bollinger(df: pd.DataFrame, period: int = 20) -> pd.DataFrame:
    if len(df) >= period:
        mid = df["Close"].rolling(period).mean()
        std = df["Close"].rolling(period).std()
        df["BB_upper"], df["BB_mid"], df["BB_lower"] = mid + 2*std, mid, mid - 2*std
    else:
        df["BB_upper"] = df["BB_mid"] = df["BB_lower"] = pd.NA
    return df


def add_rsi(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    delta  = df["Close"].diff()
    avg_g  = delta.clip(lower=0).ewm(com=period-1, adjust=False).mean()
    avg_l  = (-delta.clip(upper=0)).ewm(com=period-1, adjust=False).mean()
    rs     = avg_g / avg_l.replace(0, float("nan"))
    df["RSI"] = 100 - (100 / (1 + rs))
    return df


def add_macd(df: pd.DataFrame, fast=12, slow=26, signal=9) -> pd.DataFrame:
    macd           = df["Close"].ewm(span=fast, adjust=False).mean() - \
                     df["Close"].ewm(span=slow, adjust=False).mean()
    sig            = macd.ewm(span=signal, adjust=False).mean()
    df["MACD"]     = macd
    df["MACD_sig"] = sig
    df["MACD_h"]   = macd - sig
    return df


def compute_risk_score(prices: dict) -> float:
    score = 5.0
    for t in ("^DJI", "^GSPC", "^IXIC"):
        score += 1.0 if prices.get(t, {}).get("pct", 0) > 0 else -0.5
    score += -2.0 if prices.get("^VIX",     {}).get("pct", 0) > 0 else 1.0
    score += -1.5 if prices.get("DX-Y.NYB", {}).get("pct", 0) > 0 else 0.75
    score += -1.5 if prices.get("^TNX",     {}).get("pct", 0) > 0 else 0.75
    return max(0.0, min(10.0, score))


# ══════════════════════════════════════════════════════════════════════════════
#  FORMATTING HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def fmt_price(ticker: str, price: float) -> str:
    if ticker == "^TNX":  return f"{price:.2f}%"
    if ticker == "^VIX":  return f"{price:.2f}"
    return f"{price:,.2f}"


def fmt_ago(iso_str: str) -> str:
    try:
        pub  = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        mins = int((datetime.now(timezone.utc) - pub).total_seconds() / 60)
        if mins < 60:  return f"há {mins} min"
        if mins < 1440: return f"há {mins//60}h"
        return f"há {mins//1440}d"
    except Exception:
        return ""


def risk_color(score: float) -> str:
    if score >= 6.5: return C["green"]
    if score >= 4.0: return C["yellow"]
    return C["red"]


def badge_color(source_id: str) -> str:
    sid = (source_id or "").lower()
    for k, v in SOURCE_BADGE.items():
        if k in sid:
            return v
    return C["muted"]


# ══════════════════════════════════════════════════════════════════════════════
#  CHART BUILDERS
# ══════════════════════════════════════════════════════════════════════════════

_CHART_LAYOUT = dict(
    paper_bgcolor=C["card"],
    plot_bgcolor=C["bg"],
    font=dict(color=C["text"], family="monospace", size=11),
    legend=dict(bgcolor="rgba(0,0,0,0)", orientation="h",
                y=1.06, x=0, font=dict(size=10)),
    margin=dict(l=10, r=10, t=36, b=10),
    hovermode="x unified",
    hoverlabel=dict(bgcolor="#1A1A1A", font_color="#FFF",
                    font_family="monospace"),
    xaxis=dict(gridcolor=C["grid"], showgrid=True, zeroline=False,
               color=C["muted"]),
    yaxis=dict(gridcolor=C["grid"], showgrid=True, zeroline=False,
               color=C["muted"], side="right"),
)


def build_sparkline(df: pd.DataFrame) -> dcc.Graph:
    fig = go.Figure()
    if not df.empty:
        first, last = float(df["Close"].iloc[0]), float(df["Close"].iloc[-1])
        col  = C["green"] if last >= first else C["red"]
        r, g, b = int(col[1:3],16), int(col[3:5],16), int(col[5:7],16)
        fig.add_trace(go.Scatter(
            x=df.index, y=df["Close"], mode="lines",
            line=dict(color=col, width=1.5),
            fill="tozeroy", fillcolor=f"rgba({r},{g},{b},0.08)",
            showlegend=False, hoverinfo="skip",
        ))
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=0, r=0, t=0, b=0), height=46,
        xaxis=dict(visible=False), yaxis=dict(visible=False),
    )
    return dcc.Graph(figure=fig, config={"displayModeBar": False},
                     style={"height": "46px", "marginTop": "8px"})


def build_candlestick(df: pd.DataFrame, title: str,
                      height: int = 440) -> go.Figure:
    df = add_mas(add_bollinger(df.copy()))

    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        row_heights=[0.75, 0.25], vertical_spacing=0.02,
    )

    # Candles
    fig.add_trace(go.Candlestick(
        x=df.index,
        open=df["Open"], high=df["High"],
        low=df["Low"],   close=df["Close"],
        name="DJI",
        increasing_line_color=C["green"], increasing_fillcolor=C["green"],
        decreasing_line_color=C["red"],   decreasing_fillcolor=C["red"],
    ), row=1, col=1)

    # Bollinger
    if df["BB_upper"].notna().any():
        fig.add_trace(go.Scatter(
            x=df.index, y=df["BB_upper"], name="BB+",
            line=dict(color=C["purple"], width=1, dash="dot"), showlegend=True,
        ), row=1, col=1)
        fig.add_trace(go.Scatter(
            x=df.index, y=df["BB_lower"], name="BB−",
            line=dict(color=C["purple"], width=1, dash="dot"),
            fill="tonexty", fillcolor="rgba(176,79,255,0.05)", showlegend=True,
        ), row=1, col=1)

    # Moving Averages
    for label, col in (("MM50", C["yellow"]), ("MM200", C["blue"])):
        key = label.replace("MM", "MA")
        if key in df.columns and df[key].notna().any():
            fig.add_trace(go.Scatter(
                x=df.index, y=df[key], name=label,
                line=dict(color=col, width=1.5, dash="dot"),
            ), row=1, col=1)

    # Suporte / Resistência
    if not df.empty:
        h, l = float(df["High"].max()), float(df["Low"].min())
        for y, color, label in ((h, C["green"], "Resist."), (l, C["red"], "Suporte")):
            fig.add_hline(
                y=y, row=1, col=1,
                line=dict(color=color, width=1, dash="dot"),
                annotation_text=f" {label}: {y:,.0f}",
                annotation_font_color=color,
                annotation_position="right",
            )

    # Volume
    if "Volume" in df.columns:
        vcolors = [C["green"] if c >= o else C["red"]
                   for c, o in zip(df["Close"], df["Open"])]
        fig.add_trace(go.Bar(
            x=df.index, y=df["Volume"], name="Volume",
            marker_color=vcolors, opacity=0.6, showlegend=False,
        ), row=2, col=1)

    base = dict(**_CHART_LAYOUT)
    base["title"] = dict(text=title, font=dict(color=C["text"], size=13), x=0.01)
    base["height"] = height
    fig.update_layout(**base)
    fig.update_xaxes(rangeslider_visible=False)
    fig.update_yaxes(gridcolor=C["grid"], zeroline=False,
                     color=C["muted"], side="right")
    return fig


def build_rsi(df: pd.DataFrame, height: int = 200) -> go.Figure:
    df  = add_rsi(df.copy())
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df.index, y=df["RSI"], name="RSI(14)",
        line=dict(color=C["blue"], width=1.5),
    ))
    fig.add_hline(y=70, line=dict(color=C["red"],   width=1, dash="dot"))
    fig.add_hline(y=30, line=dict(color=C["green"], width=1, dash="dot"))
    fig.add_hrect(y0=70, y1=100, fillcolor="rgba(255,51,85,0.04)",   line_width=0)
    fig.add_hrect(y0=0,  y1=30,  fillcolor="rgba(0,255,136,0.04)",   line_width=0)
    base = dict(**_CHART_LAYOUT)
    base["height"] = height
    base["title"]  = dict(text="RSI (14)", font=dict(color=C["muted"], size=11), x=0.01)
    base["yaxis"]  = dict(**_CHART_LAYOUT["yaxis"], range=[0, 100])
    fig.update_layout(**base)
    return fig


def build_macd(df: pd.DataFrame, height: int = 200) -> go.Figure:
    df  = add_macd(df.copy())
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=df.index, y=df["MACD_h"], name="Histograma",
        marker_color=[C["green"] if v >= 0 else C["red"]
                      for v in df["MACD_h"].fillna(0)],
        opacity=0.8,
    ))
    fig.add_trace(go.Scatter(
        x=df.index, y=df["MACD"],    name="MACD",
        line=dict(color=C["blue"], width=1.5),
    ))
    fig.add_trace(go.Scatter(
        x=df.index, y=df["MACD_sig"], name="Sinal",
        line=dict(color=C["yellow"], width=1.5),
    ))
    base = dict(**_CHART_LAYOUT)
    base["height"] = height
    base["title"]  = dict(text="MACD (12, 26, 9)", font=dict(color=C["muted"], size=11), x=0.01)
    fig.update_layout(**base)
    return fig


# ══════════════════════════════════════════════════════════════════════════════
#  COMPONENT BUILDERS
# ══════════════════════════════════════════════════════════════════════════════

def box(children, extra=None):
    style = {
        "background": C["card"], "borderRadius": "6px",
        "padding": "18px 20px", "border": f"1px solid {C['border']}",
        "marginBottom": "14px",
    }
    if extra:
        style.update(extra)
    return html.Div(style=style, children=children)


def section_label(text: str) -> html.Div:
    return html.Div(text, style={
        "color": C["muted"], "fontFamily": "monospace",
        "fontSize": "10px", "letterSpacing": "3px",
        "textTransform": "uppercase", "marginBottom": "12px",
    })


def build_card(ticker: str, data: dict,
               sparkline_df=None, market_open: bool = False) -> html.Div:
    chg   = data["change"]
    pct   = data["pct"]
    price = data["price"]
    color = C["green"] if chg >= 0 else C["red"]
    sign  = "+" if chg >= 0 else ""
    cls   = ("card-pulse-pos" if chg >= 0 else "card-pulse-neg") if market_open else ""

    children = [
        html.Div(data["name"], style={
            "color": C["muted"], "fontSize": "10px", "letterSpacing": "2px",
            "textTransform": "uppercase", "marginBottom": "6px", "fontFamily": "monospace",
        }),
        html.Div(fmt_price(ticker, price), style={
            "color": "#FFF", "fontSize": "20px", "fontWeight": "700",
            "fontFamily": "monospace", "letterSpacing": "1px",
        }),
        html.Div(f"{sign}{chg:,.2f}  {sign}{pct:.2f}%", style={
            "color": color, "fontSize": "12px", "fontWeight": "600",
            "fontFamily": "monospace", "marginTop": "4px",
        }),
    ]
    if sparkline_df is not None and not sparkline_df.empty:
        children.append(build_sparkline(sparkline_df))

    return html.Div(
        className=cls,
        style={
            "background": C["card"], "border": f"1px solid {color}",
            "borderRadius": "6px", "padding": "14px 16px",
            "minWidth": "148px", "flex": "1",
        },
        children=children,
    )


def build_news_card(article: dict) -> html.Div:
    src_id   = (article.get("source") or {}).get("id", "")
    src_name = (article.get("source") or {}).get("name", "—")
    bc       = badge_color(src_id)
    desc     = (article.get("description") or "")[:180]
    if len(article.get("description") or "") > 180:
        desc += "..."

    return html.Div(
        style={
            "background": C["card"], "borderLeft": f"3px solid {bc}",
            "border": f"1px solid {C['border']}", "borderRadius": "6px",
            "padding": "14px 16px", "marginBottom": "12px",
        },
        children=[
            html.Div(
                style={"display": "flex", "justifyContent": "space-between",
                       "alignItems": "center", "marginBottom": "8px"},
                children=[
                    html.Span(src_name, style={
                        "background": bc, "color": "#fff", "fontSize": "10px",
                        "padding": "2px 8px", "borderRadius": "3px",
                        "fontWeight": "700", "letterSpacing": "1px", "fontFamily": "monospace",
                    }),
                    html.Span(fmt_ago(article.get("publishedAt", "")), style={
                        "color": C["muted"], "fontSize": "11px", "fontFamily": "monospace",
                    }),
                ],
            ),
            html.A(
                article.get("title", "—"),
                href=article.get("url", "#"), target="_blank",
                style={
                    "color": C["text"], "fontSize": "13px", "fontWeight": "600",
                    "textDecoration": "none", "display": "block",
                    "marginBottom": "6px", "lineHeight": "1.45",
                },
            ),
            html.P(desc, style={
                "color": C["muted"], "fontSize": "12px",
                "margin": "0", "lineHeight": "1.5",
            }),
        ],
    )


def build_macro_rows(prices: dict, dji_df: pd.DataFrame) -> list:
    rows = []
    dji_ma = add_mas(dji_df.copy()) if not dji_df.empty else pd.DataFrame()
    for ticker, data in prices.items():
        price = data["price"]
        sign  = "+" if data["pct"] >= 0 else ""
        ma50_pos = ma200_pos = "—"
        if ticker == "^DJI" and not dji_ma.empty:
            ma50  = dji_ma["MA50"].dropna()
            ma200 = dji_ma["MA200"].dropna()
            if len(ma50):  ma50_pos  = "Acima ▲" if price > float(ma50.iloc[-1])  else "Abaixo ▼"
            if len(ma200): ma200_pos = "Acima ▲" if price > float(ma200.iloc[-1]) else "Abaixo ▼"
        rows.append({
            "Ativo":    data["name"],
            "Preço":    fmt_price(ticker, price),
            "Var %":    f"{sign}{data['pct']:.2f}%",
            "vs MM50":  ma50_pos,
            "vs MM200": ma200_pos,
        })
    return rows


# ══════════════════════════════════════════════════════════════════════════════
#  CSS  (injected via index_string)
# ══════════════════════════════════════════════════════════════════════════════

_CSS = """
<style>
* { box-sizing: border-box; }
body { margin: 0; background: #0D0D0D; }

/* ── Ticker tape ─────────────────────────────── */
.ticker-wrap {
  overflow: hidden;
  background: #080808;
  border-bottom: 1px solid #1A1A1A;
  padding: 5px 0;
  white-space: nowrap;
}
.ticker-track {
  display: inline-flex;
  animation: ticker-run 50s linear infinite;
}
@keyframes ticker-run {
  0%   { transform: translateX(0); }
  100% { transform: translateX(-50%); }
}
.ticker-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0 20px;
  font-family: monospace;
  font-size: 12px;
  border-right: 1px solid #1E1E1E;
}
.t-name  { color: #aaa; font-weight: 700; }
.t-price { color: #888; }
.t-up    { color: #00FF88; font-weight: 700; }
.t-down  { color: #FF3355; font-weight: 700; }

/* ── Card pulse ──────────────────────────────── */
@keyframes glow-pos {
  0%, 100% { box-shadow: 0 0 4px rgba(0,255,136,0.15); }
  50%       { box-shadow: 0 0 16px rgba(0,255,136,0.45); }
}
@keyframes glow-neg {
  0%, 100% { box-shadow: 0 0 4px rgba(255,51,85,0.15); }
  50%       { box-shadow: 0 0 16px rgba(255,51,85,0.45); }
}
.card-pulse-pos { animation: glow-pos 2.5s ease-in-out infinite; }
.card-pulse-neg { animation: glow-neg 2.5s ease-in-out infinite; }

/* ── Tabs ────────────────────────────────────── */
.bb-tabs     { background: #111 !important; border-bottom: none !important; }
.bb-tab {
  background: #111 !important;
  color: #555 !important;
  border: none !important;
  border-bottom: 2px solid #1A1A1A !important;
  padding: 10px 22px !important;
  font-family: monospace !important;
  font-size: 13px !important;
  letter-spacing: 0.5px !important;
}
.bb-tab--sel {
  background: #0D0D0D !important;
  color: #00B4FF !important;
  border-bottom: 2px solid #00B4FF !important;
  font-weight: 700 !important;
}

/* ── Timeframe buttons ───────────────────────── */
.tf-btn {
  background: #111; color: #444;
  border: 1px solid #1E1E1E; border-radius: 4px;
  padding: 5px 16px; cursor: pointer;
  font-family: monospace; font-size: 12px; font-weight: 600;
  user-select: none;
}
.tf-btn:hover { color: #aaa; border-color: #333; }
.tf-btn-sel {
  background: #0A1A2A; color: #00B4FF;
  border-color: #00B4FF;
}

/* ── Scrollbar ───────────────────────────────── */
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: #0D0D0D; }
::-webkit-scrollbar-thumb { background: #1E1E1E; border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: #333; }
</style>
"""


# ══════════════════════════════════════════════════════════════════════════════
#  APP + LAYOUT
# ══════════════════════════════════════════════════════════════════════════════

app = dash.Dash(
    __name__,
    title="Bloomberg Terminal",
    suppress_callback_exceptions=True,
)

app.index_string = f"""<!DOCTYPE html>
<html>
  <head>
    {{%metas%}}
    <title>{{%title%}}</title>
    {{%favicon%}}
    {_CSS}
  </head>
  <body>
    {{%app_entry%}}
    <footer>{{%config%}}{{%scripts%}}{{%renderer%}}</footer>
  </body>
</html>"""

app.layout = html.Div(
    style={"backgroundColor": C["bg"], "minHeight": "100vh",
           "fontFamily": "'Segoe UI', Roboto, monospace"},
    children=[
        # ── Sticky header ───────────────────────────────────────────────────
        html.Div(
            style={"position": "sticky", "top": "0", "zIndex": "200",
                   "backgroundColor": C["bg"]},
            children=[
                html.Div(
                    style={
                        "display": "flex", "alignItems": "center",
                        "justifyContent": "space-between",
                        "padding": "10px 24px",
                        "borderBottom": f"1px solid {C['border']}",
                    },
                    children=[
                        html.Div([
                            html.Span("◈ ", style={"color": C["blue"], "fontSize": "18px"}),
                            html.Span("US MARKET TERMINAL", style={
                                "color": "#FFF", "fontSize": "15px",
                                "fontWeight": "700", "fontFamily": "monospace",
                                "letterSpacing": "3px",
                            }),
                        ]),
                        html.Div(id="hdr-status",
                                 style={"display": "flex", "alignItems": "center", "gap": "14px"}),
                    ],
                ),
                # Ticker tape
                html.Div(
                    className="ticker-wrap",
                    children=[html.Div(id="ticker-tape", className="ticker-track")],
                ),
            ],
        ),

        # ── Content ─────────────────────────────────────────────────────────
        html.Div(
            style={"padding": "18px 24px"},
            children=[
                dcc.Tabs(
                    id="tabs", value="t-dash",
                    className="bb-tabs",
                    children=[
                        dcc.Tab(label="📊  Dashboard",       value="t-dash",
                                className="bb-tab", selected_className="bb-tab--sel"),
                        dcc.Tab(label="📰  Notícias",        value="t-news",
                                className="bb-tab", selected_className="bb-tab--sel"),
                        dcc.Tab(label="📈  Análise Técnica", value="t-tech",
                                className="bb-tab", selected_className="bb-tab--sel"),
                    ],
                ),
                html.Div(id="tab-body", style={"marginTop": "14px"}),
            ],
        ),

        # ── Intervals ───────────────────────────────────────────────────────
        dcc.Interval(id="iv-market", interval=60_000,  n_intervals=0),
        dcc.Interval(id="iv-news",   interval=300_000, n_intervals=0),
        dcc.Store(id="store-tf", data="1d"),
    ],
)


# ══════════════════════════════════════════════════════════════════════════════
#  CALLBACKS
# ══════════════════════════════════════════════════════════════════════════════

# ── Header ────────────────────────────────────────────────────────────────────
@app.callback(
    Output("ticker-tape", "children"),
    Output("hdr-status",  "children"),
    Input("iv-market", "n_intervals"),
)
def cb_header(_):
    prices   = fetch_latest_prices()
    open_mkt = is_market_open()
    now_br   = datetime.now(TZ_BR)

    def ticker_item(ticker, d):
        pct   = d["pct"]
        color = "t-up" if pct >= 0 else "t-down"
        sign  = "+" if pct >= 0 else ""
        return html.Span(className="ticker-item", children=[
            html.Span(d["short"],                className="t-name"),
            html.Span(fmt_price(ticker, d["price"]), className="t-price"),
            html.Span(f"{sign}{pct:.2f}%",       className=color),
        ])

    items = [ticker_item(t, d) for t, d in prices.items()]
    tape  = items + items   # duplicate for seamless loop

    dot   = C["green"] if open_mkt else C["red"]
    label = "MARKET OPEN" if open_mkt else "MARKET CLOSED"
    status = [
        html.Span("●", style={"color": dot, "fontSize": "14px"}),
        html.Span(label, style={"color": dot, "fontFamily": "monospace",
                                "fontSize": "11px", "fontWeight": "700",
                                "letterSpacing": "1px"}),
        html.Span(now_br.strftime("%d/%m/%Y  %H:%M:%S"),
                  style={"color": C["muted"], "fontFamily": "monospace",
                         "fontSize": "11px"}),
    ]
    return tape, status


# ── Tab router ────────────────────────────────────────────────────────────────
@app.callback(
    Output("tab-body", "children"),
    Input("tabs",      "value"),
    Input("iv-market", "n_intervals"),
    Input("iv-news",   "n_intervals"),
    Input("store-tf",  "data"),
)
def cb_tabs(tab, _mkt, _news, timeframe):
    if tab == "t-dash":  return render_dashboard()
    if tab == "t-news":  return render_news()
    if tab == "t-tech":  return render_technical(timeframe or "1d")
    return html.Div()


# ── Timeframe store ───────────────────────────────────────────────────────────
@app.callback(
    Output("store-tf", "data"),
    Input({"type": "tf", "idx": dash.ALL}, "n_clicks"),
    State("store-tf", "data"),
    prevent_initial_call=True,
)
def cb_timeframe(_, current):
    ctx = dash.callback_context
    if not ctx.triggered:
        return current
    try:
        return json.loads(ctx.triggered[0]["prop_id"].split(".")[0])["idx"]
    except Exception:
        return current


# ══════════════════════════════════════════════════════════════════════════════
#  TAB RENDERERS
# ══════════════════════════════════════════════════════════════════════════════

def render_dashboard():
    prices   = fetch_latest_prices()
    open_mkt = is_market_open()
    score    = compute_risk_score(prices)
    sc       = risk_color(score)
    sl       = "RISK-ON" if score >= 6.5 else ("NEUTRO" if score >= 4.0 else "RISK-OFF")
    now_br   = datetime.now(TZ_BR)

    dji_df = fetch_intraday("^DJI")
    spx_df = fetch_intraday("^GSPC")
    ndx_df = fetch_intraday("^IXIC")

    # ── Status + Risk ──────────────────────────────────────────────────────
    dot_col = C["green"] if open_mkt else C["red"]
    status_box = html.Div(
        style={
            "background": C["card"], "border": f"1px solid {C['border']}",
            "borderRadius": "6px", "padding": "20px 24px",
            "display": "flex", "flexDirection": "column",
            "alignItems": "center", "justifyContent": "center",
            "minWidth": "190px", "textAlign": "center",
        },
        children=[
            html.Div("●", style={"color": dot_col, "fontSize": "30px"}),
            html.Div(
                "MARKET OPEN" if open_mkt else "MARKET CLOSED",
                style={"color": dot_col, "fontFamily": "monospace",
                       "fontWeight": "700", "fontSize": "12px",
                       "letterSpacing": "2px", "marginTop": "6px"},
            ),
            html.Div(now_br.strftime("%H:%M:%S"), style={
                "color": C["muted"], "fontFamily": "monospace",
                "fontSize": "12px", "marginTop": "4px",
            }),
            *([] if open_mkt else [
                html.Div("⚠ Últimos dados disponíveis", style={
                    "color": C["yellow"], "fontSize": "10px",
                    "marginTop": "8px", "fontFamily": "monospace",
                }),
            ]),
        ],
    )

    risk_box = html.Div(
        style={
            "background": C["card"], "border": f"1px solid {C['border']}",
            "borderRadius": "6px", "padding": "20px 24px", "flex": "1",
        },
        children=[
            html.Div("RISK SCORE", style={
                "color": C["muted"], "fontFamily": "monospace",
                "fontSize": "10px", "letterSpacing": "3px", "marginBottom": "8px",
            }),
            html.Div([
                html.Span(f"{score:.1f}", style={
                    "fontSize": "34px", "fontWeight": "700",
                    "color": sc, "fontFamily": "monospace",
                }),
                html.Span(f" / 10 — {sl}", style={
                    "color": sc, "fontSize": "13px",
                    "fontFamily": "monospace", "fontWeight": "600",
                }),
            ]),
            html.Div(
                style={"background": "#1A1A1A", "borderRadius": "3px",
                       "height": "6px", "width": "100%", "marginTop": "12px"},
                children=[html.Div(style={
                    "background": sc, "width": f"{score/10*100:.0f}%",
                    "height": "100%", "borderRadius": "3px",
                    "transition": "width 0.8s ease",
                })],
            ),
            html.Div(
                "VIX↓ + DXY↓ + Índices↑ = Risk-On  |  VIX↑ + DXY↑ + TNX↑ = Risk-Off",
                style={"color": C["muted"], "fontSize": "10px",
                       "fontFamily": "monospace", "marginTop": "10px"},
            ),
        ],
    )

    row_status = html.Div(
        style={"display": "flex", "gap": "12px",
               "marginBottom": "14px", "flexWrap": "wrap"},
        children=[status_box, risk_box],
    )

    # ── Asset cards ────────────────────────────────────────────────────────
    cards = []
    for ticker, data in prices.items():
        sp = spx_df if ticker == "^GSPC" else (ndx_df if ticker == "^IXIC" else None)
        cards.append(build_card(ticker, data, sp, open_mkt))

    row_cards = html.Div(
        style={"display": "flex", "gap": "10px",
               "marginBottom": "14px", "flexWrap": "wrap"},
        children=cards,
    )

    # ── Mapa Mundial de Bolsas ─────────────────────────────────────────────
    exchanges   = fetch_global_exchanges()
    world_fig   = build_world_map(exchanges)
    chart_section = box([
        dcc.Graph(
            figure=world_fig,
            config={"displayModeBar": False, "scrollZoom": True},
            style={"height": "460px"},
        ),
    ])

    # ── Macro table ────────────────────────────────────────────────────────
    table_section = box([
        section_label("Resumo Macro"),
        dash_table.DataTable(
            data=build_macro_rows(prices, dji_df),
            columns=[{"name": c, "id": c}
                     for c in ["Ativo", "Preço", "Var %", "vs MM50", "vs MM200"]],
            style_table={"overflowX": "auto"},
            style_header={
                "backgroundColor": C["bg"], "color": C["muted"],
                "border": "none", "fontSize": "10px", "fontWeight": "600",
                "textTransform": "uppercase", "letterSpacing": "2px",
                "fontFamily": "monospace", "padding": "8px 14px",
            },
            style_cell={
                "backgroundColor": C["card"], "color": C["text"],
                "border": f"1px solid {C['border']}", "padding": "10px 14px",
                "fontSize": "13px", "textAlign": "center", "fontFamily": "monospace",
            },
            style_data_conditional=[
                {"if": {"filter_query": '{Var %} contains "+"',    "column_id": "Var %"},   "color": C["green"]},
                {"if": {"filter_query": '{Var %} contains "-"',    "column_id": "Var %"},   "color": C["red"]},
                {"if": {"filter_query": '{vs MM50} contains "Acima"',  "column_id": "vs MM50"},  "color": C["green"]},
                {"if": {"filter_query": '{vs MM50} contains "Abaixo"', "column_id": "vs MM50"},  "color": C["red"]},
                {"if": {"filter_query": '{vs MM200} contains "Acima"', "column_id": "vs MM200"}, "color": C["green"]},
                {"if": {"filter_query": '{vs MM200} contains "Abaixo"',"column_id": "vs MM200"}, "color": C["red"]},
            ],
        ),
    ])

    return html.Div([row_status, row_cards, chart_section, table_section])


# ── News ───────────────────────────────────────────────────────────────────────
def render_news():
    if not NEWS_API_KEY:
        return box([
            html.Div("⚠  NEWS API KEY não configurada", style={
                "color": C["yellow"], "fontFamily": "monospace",
                "fontSize": "14px", "fontWeight": "700", "marginBottom": "12px",
            }),
            html.P([
                "Crie um arquivo ",
                html.Code(".env", style={"color": C["blue"]}),
                " na raiz do projeto com:",
            ], style={"color": C["muted"]}),
            html.Pre("NEWS_API_KEY=sua_chave_aqui", style={
                "background": C["bg"], "padding": "10px 14px",
                "borderRadius": "4px", "color": C["green"],
                "fontFamily": "monospace", "fontSize": "13px",
                "border": f"1px solid {C['border']}",
            }),
            html.P([
                "Obtenha gratuitamente em ",
                html.A("newsapi.org", href="https://newsapi.org",
                       target="_blank", style={"color": C["blue"]}),
            ], style={"color": C["muted"]}),
        ])

    articles = fetch_news()
    if not articles:
        return box([html.Div("Sem notícias no momento.",
                             style={"color": C["muted"], "fontFamily": "monospace"})])

    left, right = articles[::2], articles[1::2]
    return html.Div([
        section_label("Notícias Ao Vivo"),
        html.Div(
            style={"display": "flex", "gap": "14px"},
            children=[
                html.Div([build_news_card(a) for a in left],  style={"flex": "1"}),
                html.Div([build_news_card(a) for a in right], style={"flex": "1"}),
            ],
        ),
    ])


# ── Technical ──────────────────────────────────────────────────────────────────
def render_technical(timeframe: str):
    tf    = TIMEFRAME_MAP.get(timeframe, TIMEFRAME_MAP["1d"])
    df    = fetch_intraday("^DJI", period=tf["period"], interval=tf["interval"])

    # Timeframe selector
    def tf_btn(key, label):
        sel = key == timeframe
        cls = "tf-btn tf-btn-sel" if sel else "tf-btn"
        return html.Div(
            label,
            id={"type": "tf", "idx": key},
            className=cls,
            n_clicks=0,
        )

    selector = html.Div(
        style={"display": "flex", "gap": "8px", "marginBottom": "14px"},
        children=[tf_btn("1d", "1D"), tf_btn("5d", "5D"), tf_btn("1mo", "1M")],
    )

    if not df.empty:
        main_fig = build_candlestick(df, f"Dow Jones — {tf['label']}", height=500)
        rsi_fig  = build_rsi(df,  height=200)
        macd_fig = build_macd(df, height=200)
    else:
        main_fig = rsi_fig = macd_fig = _empty_fig(200)

    return html.Div([
        box([selector, dcc.Graph(figure=main_fig,
                                 config={"displayModeBar": True},
                                 style={"height": "500px"})]),
        box([section_label("RSI (14)"),
             dcc.Graph(figure=rsi_fig,  config={"displayModeBar": False},
                       style={"height": "200px"})]),
        box([section_label("MACD (12, 26, 9)"),
             dcc.Graph(figure=macd_fig, config={"displayModeBar": False},
                       style={"height": "200px"})]),
    ])


def build_world_map(exchanges: list[dict]) -> go.Figure:
    """Mapa mundial das bolsas: verde = alta, vermelho = queda no dia."""
    lats, lons, texts, colors, sizes, hovers = [], [], [], [], [], []

    for ex in exchanges:
        pct   = ex["pct"]
        color = C["green"] if pct >= 0 else C["red"]
        sign  = "+" if pct >= 0 else ""
        # Tamanho proporcional à magnitude, com mínimo de 8 e máximo de 28
        sz    = max(8, min(28, 8 + abs(pct) * 3))
        label = f"{sign}{pct:.2f}%"

        hover = (
            f"<b>{ex['name']}</b><br>"
            f"{ex['city']} — {ex['country']}<br>"
            f"Variação: <b style='color:{color}'>{label}</b><br>"
            f"Preço: {ex['price']:,.2f}"
        )

        lats.append(ex["lat"])
        lons.append(ex["lon"])
        texts.append(label)
        colors.append(color)
        sizes.append(sz)
        hovers.append(hover)

    fig = go.Figure()

    # Círculos com glow (camada de fundo maior e transparente)
    fig.add_trace(go.Scattergeo(
        lat=lats, lon=lons,
        mode="markers",
        marker=dict(
            size=[s * 2.2 for s in sizes],
            color=colors,
            opacity=0.12,
            line_width=0,
        ),
        hoverinfo="skip",
        showlegend=False,
    ))

    # Marcadores principais
    fig.add_trace(go.Scattergeo(
        lat=lats, lon=lons,
        mode="markers+text",
        text=texts,
        textposition="top center",
        textfont=dict(family="monospace", size=9, color=colors),
        marker=dict(
            size=sizes,
            color=colors,
            opacity=0.92,
            line=dict(width=1, color="rgba(255,255,255,0.15)"),
        ),
        hovertext=hovers,
        hoverinfo="text",
        hoverlabel=dict(bgcolor="#1A1A1A", font_color="#FFF",
                        font_family="monospace", bordercolor="#333"),
        showlegend=False,
    ))

    # Nomes das bolsas abaixo (segunda camada de texto)
    fig.add_trace(go.Scattergeo(
        lat=lats, lon=lons,
        mode="text",
        text=[ex["name"] for ex in exchanges],
        textposition="bottom center",
        textfont=dict(family="monospace", size=8, color="#666666"),
        hoverinfo="skip",
        showlegend=False,
    ))

    fig.update_geos(
        projection_type="natural earth",
        bgcolor=C["bg"],
        landcolor="#1A1A1A",
        oceancolor="#0D0D0D",
        lakecolor="#0D0D0D",
        showocean=True,
        showland=True,
        showcountries=True,
        countrycolor="#2A2A2A",
        showcoastlines=True,
        coastlinecolor="#2E2E2E",
        showframe=False,
        lataxis_showgrid=False,
        lonaxis_showgrid=False,
    )

    up_count   = sum(1 for ex in exchanges if ex["pct"] >= 0)
    down_count = len(exchanges) - up_count
    col_green  = C["green"]
    col_red    = C["red"]
    col_text   = C["text"]
    col_bg     = C["bg"]

    map_title = (
        f"Bolsas Globais  ·  "
        f"<span style='color:{col_green}'>▲ {up_count} em alta</span>  "
        f"<span style='color:{col_red}'>▼ {down_count} em queda</span>"
    )

    fig.update_layout(
        paper_bgcolor=col_bg,
        margin=dict(l=0, r=0, t=36, b=0),
        height=460,
        title=dict(text=map_title, font=dict(family="monospace", size=12, color=col_text), x=0.01),
        geo=dict(bgcolor=col_bg),
    )
    return fig


def _empty_fig(height: int = 300) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        paper_bgcolor=C["card"], plot_bgcolor=C["bg"], height=height,
        annotations=[dict(
            text="Dados indisponíveis", x=0.5, y=0.5,
            xref="paper", yref="paper", showarrow=False,
            font=dict(color=C["muted"], size=14, family="monospace"),
        )],
        xaxis=dict(visible=False), yaxis=dict(visible=False),
        margin=dict(l=10, r=10, t=10, b=10),
    )
    return fig


# ══════════════════════════════════════════════════════════════════════════════
#  ENTRYPOINT
# ══════════════════════════════════════════════════════════════════════════════

def _open_browser():
    time.sleep(1.5)
    webbrowser.open("http://localhost:8050")


if __name__ == "__main__":
    threading.Thread(target=_open_browser, daemon=True).start()
    app.run(debug=False, host="0.0.0.0", port=8050)
