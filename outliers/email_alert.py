"""Sends the morning email through Gmail.

Needs two GitHub secrets: GMAIL_ADDRESS and GMAIL_APP_PASSWORD. Without them it says so
and stops quietly, so the dashboard still publishes.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import smtplib
import sys
import time
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
LONDON = ZoneInfo("Europe/London")
MAX_STOCKS = 15


def move(a: dict) -> str:
    return (f"{a['m']:+.1f}bp" if a["k"] == "yield" else f"{a['m']:+.1f}%").replace("-", "−")


def todays_data(data: dict, most: int = 8) -> list[str]:
    """Today's main releases with the consensus, in time order. Ones with a consensus get priority."""
    built = dt.datetime.fromisoformat(data["built"])
    day = built.astimezone(LONDON).date()
    due = [e for e in data.get("calendar", []) if e["main"] and dt.datetime.fromisoformat(e["t"]) > built
           and dt.datetime.fromisoformat(e["t"]).astimezone(LONDON).date() == day]
    due = sorted(sorted(due, key=lambda e: (not e["e"], e["t"]))[:most], key=lambda e: e["t"])
    out = []
    for e in due:
        nums = ", ".join(f"{k} {e[f]}" for k, f in (("expected", "e"), ("previous", "p")) if e[f])
        out.append(f"{dt.datetime.fromisoformat(e['t']).astimezone(LONDON):%H:%M} {data['places'][e['c']]} {e['n']}" + (f": {nums}" if nums else ""))
    return out


def compose(data: dict, url: str) -> tuple[str, str, str]:
    """(subject, plain text, html)"""
    i = next(k for k, w in enumerate(data["windows"]) if w["id"] == data["default"])
    score = lambda a: (a.get("o") or a["z"])[i]  # stocks are judged on what their index and sector don't explain  # noqa: E731
    hot = sorted((a for a in data["assets"] if a["ok"] and score(a) is not None and abs(score(a)) >= data["threshold"]),
                 key=lambda a: -abs(score(a)))
    macro, stocks = [a for a in hot if a["c"] != "stock"], [a for a in hot if a["c"] == "stock"]
    day = dt.date.fromisoformat(data["asof"])
    top = (macro or stocks)[:1]
    subject = f"{len(hot)} outliers, {day:%a} {day.day} {day:%b}" + (f": {top[0]['n']} {move(top[0])}" if top else "")
    if not hot:
        subject = f"No outliers, {day:%a} {day.day} {day:%b}"
    text, rows = [], []

    def section(title, items, extra=0):
        if not items:
            return
        text.extend(["", title.upper()])
        rows.append(f'<h2 style="font-size:16px;margin:22px 0 6px">{title}</h2>')
        for a in items:
            z = f"{score(a):+.1f}σ".replace("-", "−")
            head = (data["news"].get(a["id"]) or [None])[0]
            text.append(f"{a['n']}: {move(a)} ({z}). {a['why']}" + (f"\n  {head['t']} ({head['s']})\n  {head['u']}" if head else ""))
            col = "#1f6cc4" if a["m"] >= 0 else "#c62f30"
            rows.append('<div style="padding:9px 0;border-top:1px solid #dfe4ec"><b>' + html.escape(a["n"]) +
                        f'</b> <b style="color:{col}">{move(a)}</b> <span style="color:#5a6579">{z}</span>' +
                        (f'<br><span style="color:#5a6579;font-size:14px">{html.escape(a["why"])}</span>' if a["why"] else "") +
                        (f'<br><a style="font-size:14px;color:#14213a" href="{html.escape(head["u"], quote=True)}">{html.escape(head["t"])}</a>'
                         f' <span style="color:#5a6579;font-size:14px">{html.escape(head["s"])}</span>' if head else "") + "</div>")
        if extra:
            more = f"And {extra} more stocks on the dashboard."
            text.append(more)
            rows.append(f'<p style="color:#5a6579;font-size:14px">{more}</p>')

    due = todays_data(data)
    if due:
        text.extend(["", "TODAY'S DATA (LONDON TIME)", *due])
        rows.append('<h2 style="font-size:16px;margin:22px 0 6px">Today\'s data (London time)</h2>' +
                    "".join(f'<div style="padding:7px 0;border-top:1px solid #dfe4ec">{html.escape(x)}</div>' for x in due))
    section("Bonds, FX, crypto and indices", macro)
    section("Stocks", stocks[:MAX_STOCKS], max(0, len(stocks) - MAX_STOCKS))
    m = data["mood"]
    lead = f"Moves were bigger than on {m['score']}% of days in the past year. " if m else ""
    lead += (f"{len(hot)} markets moved more than {data['threshold']:g} standard deviations against the last three months." if hot
             else f"Nothing moved more than {data['threshold']:g} standard deviations against the last three months.")
    late = len(data["stale"])
    foot = f"{late} markets had late prices and were left out." if late else ""
    plain = "\n".join([lead, "", f"Dashboard: {url}", *text, "", foot])
    body = (f'<div style="font:16px/1.5 -apple-system,system-ui,Segoe UI,sans-serif;color:#14213a;max-width:600px">'
            f'<p>{lead}</p><p><a href="{html.escape(url, quote=True)}" style="display:inline-block;background:#14213a;color:#fff;'
            f'padding:11px 18px;border-radius:9px;text-decoration:none">Open the dashboard</a></p>{"".join(rows)}'
            f'<p style="color:#5a6579;font-size:14px;margin-top:22px">{foot}</p></div>')
    return subject, plain, body


def wait_until(hhmm: str) -> None:
    """Hold the email until the given London time. Does nothing if that has passed."""
    h, m = map(int, hhmm.split(":"))
    now = dt.datetime.now(LONDON)
    gap = (now.replace(hour=h, minute=m, second=0, microsecond=0) - now).total_seconds()
    if 0 < gap < 3 * 3600:
        print(f"waiting {gap / 60:.0f} minutes for {hhmm} London")
        time.sleep(gap)


def main() -> None:
    url = os.environ.get("PAGE_URL", "")
    user, pw = os.environ.get("GMAIL_ADDRESS", "").strip(), os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "")
    subject, plain, body = compose(json.loads((ROOT / "build" / "data.json").read_text()), url)
    if not user or not pw:
        print("::notice::Email not sent: add the GMAIL_ADDRESS and GMAIL_APP_PASSWORD secrets to switch it on.")
        print("It would have said:", subject)
        return
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, user, user
    msg.set_content(plain)
    msg.add_alternative(body, subtype="html")
    if len(sys.argv) > 1:
        wait_until(sys.argv[1])
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(user, pw)
        s.send_message(msg)
    print("email sent")


if __name__ == "__main__":
    main()
