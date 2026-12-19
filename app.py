
import time
import threading
import requests
from flask import Flask, render_template_string
from datetime import datetime, timezone

app = Flask(__name__)

SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"]
INTERVALS = ["15m", "1h", "4h"]
API_URL = "https://fapi.binance.com/fapi/v1/klines"

results = []
last_update = "等待首次扫描"
lock = threading.Lock()


def calculate_ema(values, period):
    if len(values) < period:
        return None
    multiplier = 2 / (period + 1)
    ema = sum(values[:period]) / period
    for price in values[period:]:
        ema = (price - ema) * multiplier + ema
    return ema


def calculate_rsi(values, period=14):
    if len(values) <= period:
        return None

    gains = []
    losses = []

    for i in range(1, len(values)):
        change = values[i] - values[i - 1]
        gains.append(max(change, 0))
        losses.append(max(-change, 0))

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100

    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def scan_market():
    global results, last_update

    new_results = []

    for symbol in SYMBOLS:
        for interval in INTERVALS:
            try:
                response = requests.get(
                    API_URL,
                    params={
                        "symbol": symbol,
                        "interval": interval,
                        "limit": 100
                    },
                    timeout=15
                )
                response.raise_for_status()
                candles = response.json()

                closes = [float(candle[4]) for candle in candles]

                ema20 = calculate_ema(closes, 20)
                ema50 = calculate_ema(closes, 50)
                rsi = calculate_rsi(closes)

                price = closes[-1]

                if ema20 is None or ema50 is None or rsi is None:
                    signal = "数据不足"
                elif price > ema20 > ema50 and rsi < 70:
                    signal = "偏多"
                elif price < ema20 < ema50 and rsi > 30:
                    signal = "偏空"
                else:
                    signal = "观望"

                new_results.append({
                    "symbol": symbol,
                    "interval": interval,
                    "price": price,
                    "ema20": ema20,
                    "ema50": ema50,
                    "rsi": rsi,
                    "signal": signal,
                    "updated": datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
                })

            except Exception as e:
                new_results.append({
                    "symbol": symbol,
                    "interval": interval,
                    "price": None,
                    "ema20": None,
                    "ema50": None,
                    "rsi": None,
                    "signal": "获取数据失败",
                    "updated": str(e)[:80]
                })

    with lock:
        results = new_results
        last_update = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def background_scanner():
    while True:
        scan_market()
        time.sleep(60)


@app.route("/")
def home():
    with lock:
        data = [item.copy() for item in results]
        updated = last_update

    return render_template_string("""
    <!DOCTYPE html>
    <html lang="zh-CN">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <meta http-equiv="refresh" content="15">
        <title>Binance 行情监控</title>
        <style>
            body {
                background: #10141c;
                color: #f1f5f9;
                font-family: Arial, sans-serif;
                padding: 16px;
            }
            h2 { color: #f0b90b; }
            .info { color: #9ca3af; font-size: 13px; }
            .card {
                background: #1c2431;
                padding: 14px;
                border-radius: 12px;
                margin: 12px 0;
            }
            .symbol { font-size: 18px; font-weight: bold; }
            .price { font-size: 21px; margin: 8px 0; }
            .bull { color: #22c55e; font-weight: bold; }
            .bear { color: #ef4444; font-weight: bold; }
            .wait { color: #facc15; font-weight: bold; }
            .small { color: #9ca3af; font-size: 13px; line-height: 1.8; }
        </style>
    </head>
    <body>
        <h2>Binance 永续合约监控</h2>
        <div class="info">数据来源：Binance Futures 公共行情</div>
        <div class="info">最近扫描：{{ updated }}</div>
        <div class="info">页面每15秒刷新，后台目标每60秒扫描</div>

        {% for item in data %}
        <div class="card">
            <div class="symbol">{{ item.symbol }} · {{ item.interval }}</div>

            {% if item.price is not none %}
                <div class="price">{{ "%.4f"|format(item.price) }}</div>
                <div class="small">
                    EMA20：{{ "%.4f"|format(item.ema20) }}<br>
                    EMA50：{{ "%.4f"|format(item.ema50) }}<br>
                    RSI14：{{ "%.2f"|format(item.rsi) }}
                </div>
            {% else %}
                <div class="small">暂时无法获取行情数据</div>
            {% endif %}

            <p class="{% if item.signal == '偏多' %}bull{% elif item.signal == '偏空' %}bear{% else %}wait{% endif %}">
                信号：{{ item.signal }}
            </p>
        </div>
        {% endfor %}

        <div class="info">
            指标信号仅供参考，不构成投资建议。本程序不会自动下单。
        </div>
    </body>
    </html>
    """, data=data, updated=updated)


if not any(t.name == "binance-scanner" for t in threading.enumerate()):
    scanner_thread = threading.Thread(
        target=background_scanner,
        name="binance-scanner",
        daemon=True
    )
    scanner_thread.start()
