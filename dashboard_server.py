from __future__ import annotations

from pathlib import Path
import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


HTML_PAGE = """<!doctype html>
<html>
<head>
  <meta charset=\"utf-8\" />
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />
  <title>KC Paper Trading Dashboard</title>
  <style>
    body { font-family: Arial, sans-serif; margin: 20px; background: #0f172a; color: #e2e8f0; }
    h1, h2 { margin-bottom: 8px; }
    .muted { color: #94a3b8; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin: 16px 0; }
    .card { background: #111827; border: 1px solid #1f2937; border-radius: 12px; padding: 14px; }
    .label { font-size: 12px; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.04em; }
    .value { font-size: 24px; margin-top: 6px; font-weight: 700; }
    .subgrid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; }
    img { max-width: 100%; border-radius: 12px; border: 1px solid #1f2937; background: white; }
    code { background: #1e293b; padding: 2px 6px; border-radius: 6px; }
  </style>
</head>
<body>
  <h1>KC Paper Trading Dashboard</h1>
  <div id=\"meta\" class=\"muted\"></div>

  <h2>Current config</h2>
  <div id=\"config\" class=\"grid\"></div>

  <h2>Live-time result of current config</h2>
  <div id=\"liveTime\" class=\"grid\"></div>

  <h2>Last hour</h2>
  <div id=\"lastHour\" class=\"grid\"></div>

  <h2>Recent 30 bars</h2>
  <img id=\"chart\" src=\"/chart.png\" alt=\"Recent 30 bars chart\" />

  <script>
    function card(label, value) {
      return `<div class=\"card\"><div class=\"label\">${label}</div><div class=\"value\">${value}</div></div>`;
    }

    function formatNum(value) {
      if (typeof value !== 'number') return value ?? '-';
      return value.toFixed(2);
    }

    async function refresh() {
      const response = await fetch('/api/dashboard');
      const data = await response.json();

      document.getElementById('meta').innerHTML =
        `Updated: <code>${data.updated_at}</code> | Runner started: <code>${data.runner_started_at}</code> | Mode: <code>${data.mode}</code>`;

      document.getElementById('config').innerHTML = [
        card('Symbol', data.config.symbol),
        card('Timeframe (min)', data.config.timeframe_minutes),
        card('KC period', data.config.kc_period),
        card('KC multiplier', data.config.kc_multiplier),
        card('Entry offset', data.config.entry_offset_points),
        card('Last processed bar', data.current.last_processed_timestamp || '-'),
        card('Pending order', data.current.pending_order ? data.current.pending_order.side : 'none'),
        card('Open trade', data.current.open_trade ? data.current.open_trade.side : 'none'),
        card('Historical replay trades', data.current.historical_replayed_trades),
        card('Live closed trades', data.current.live_closed_trades)
      ].join('');

      document.getElementById('liveTime').innerHTML = [
        card('Long signals', data.live_time.signals_long),
        card('Short signals', data.live_time.signals_short),
        card('Trades entered', data.live_time.trades_entered),
        card('Wins', data.live_time.wins),
        card('Avg win amount', formatNum(data.live_time.average_win_amount)),
        card('Losses', data.live_time.losses),
        card('Avg loss amount', formatNum(data.live_time.average_loss_amount)),
        card('Total P/L', formatNum(data.live_time.total_profit_loss))
      ].join('');

      document.getElementById('lastHour').innerHTML = [
        card('Long signals', data.last_hour.signals_long),
        card('Short signals', data.last_hour.signals_short),
        card('Trades entered', data.last_hour.trades_entered),
        card('Wins', data.last_hour.wins),
        card('Avg win amount', formatNum(data.last_hour.average_win_amount)),
        card('Losses', data.last_hour.losses),
        card('Avg loss amount', formatNum(data.last_hour.average_loss_amount)),
        card('Total P/L', formatNum(data.last_hour.total_profit_loss))
      ].join('');

      document.getElementById('chart').src = `/chart.png?ts=${Date.now()}`;
    }

    refresh();
    setInterval(refresh, 15000);
  </script>
</body>
</html>
"""


class DashboardHandler(BaseHTTPRequestHandler):
    dashboard_path: Path
    chart_path: Path

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML_PAGE.encode("utf-8"))
            return

        if parsed.path == "/api/dashboard":
            payload = self.dashboard_path.read_text(encoding="utf-8") if self.dashboard_path.exists() else json.dumps({"error": "dashboard file missing"})
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(payload.encode("utf-8"))
            return

        if parsed.path == "/chart.png":
            if not self.chart_path.exists():
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.end_headers()
            self.wfile.write(self.chart_path.read_bytes())
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:  # noqa: A003
        return


def main() -> int:
    parser = argparse.ArgumentParser(description="Serve the KC paper trading dashboard locally.")
    parser.add_argument("--results-dir", default="results\\paper_demo2")
    parser.add_argument("--environment", default="live")
    parser.add_argument("--profile", default="demo2")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()

    results_dir = Path(args.results_dir)
    dashboard_path = results_dir / f"dashboard_{args.environment}_{args.profile}.json"
    chart_path = results_dir / f"recent_30_{args.environment}_{args.profile}.png"

    handler_cls = type(
        "BoundDashboardHandler",
        (DashboardHandler,),
        {"dashboard_path": dashboard_path, "chart_path": chart_path},
    )

    server = ThreadingHTTPServer((args.host, args.port), handler_cls)
    print(f"Dashboard serving at http://{args.host}:{args.port}")
    print(f"Reading dashboard data from: {dashboard_path}")
    print(f"Reading chart from: {chart_path}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
