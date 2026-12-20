#!/usr/bin/env python3
"""Generate assets/insights.svg from live GitHub data.

Runs daily via GitHub Actions (GITHUB_TOKEN) and locally with public data.
Stats: stars, commits this year, contributions (365d), current/longest streak,
public repos, repos contributed to, pull requests, top languages.
"""
import json, os, re, sys, urllib.request
from collections import Counter
from datetime import date, timedelta

USER = os.environ.get("GITHUB_USER", "illuminatiAyush")
TOKEN = os.environ.get("GITHUB_TOKEN", "")

def get(url, headers=None):
    h = {"User-Agent": "insights-generator", "Accept": "application/vnd.github+json"}
    if TOKEN: h["Authorization"] = f"Bearer {TOKEN}"
    if headers: h.update(headers)
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
        return r.read().decode()

def api(path):
    return json.loads(get(f"https://api.github.com{path}"))

def graphql(query):
    req = urllib.request.Request("https://api.github.com/graphql",
        data=json.dumps({"query": query}).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json",
                 "User-Agent": "insights-generator"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["data"]

def contribution_days():
    """Return {date: count} for the last ~370 days."""
    if TOKEN:
        since = (date.today() - timedelta(days=370)).isoformat() + "T00:00:00Z"
        q = f'''{{ user(login:"{USER}") {{ contributionsCollection(from:"{since}") {{
            contributionCalendar {{ totalContributions weeks {{ contributionDays {{ date contributionCount }} }} }}
        }} }} }}'''
        cal = graphql(q)["user"]["contributionsCollection"]["contributionCalendar"]
        return {d["date"]: d["contributionCount"]
                for w in cal["weeks"] for d in w["contributionDays"]}
    html = get(f"https://github.com/users/{USER}/contributions")
    dates = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"', html)
    tips = re.findall(r'<tool-tip[^>]*>(No|\d+) contributions? on', html)
    return {d: (0 if t == "No" else int(t)) for d, t in zip(dates, tips)}

def streaks(days):
    today = date.today()
    def count(d): return days.get(d.isoformat(), 0)
    cur, d = 0, today
    if count(d) == 0: d -= timedelta(days=1)  # today not over yet
    while count(d) > 0:
        cur += 1; d -= timedelta(days=1)
    longest = run = 0
    for ds in sorted(days):
        run = run + 1 if days[ds] > 0 else 0
        longest = max(longest, run)
    return cur, longest

def main():
    user = api(f"/users/{USER}")
    repos, page = [], 1
    while True:
        batch = api(f"/users/{USER}/repos?per_page=100&page={page}&type=owner")
        if not batch: break
        repos += batch; page += 1
    own = [r for r in repos if not r["fork"]]
    stars = sum(r["stargazers_count"] for r in own)
    langs = Counter()
    for r in own:
        if r["language"]: langs[r["language"]] += r["size"] or 1
    total_lang = sum(langs.values()) or 1
    top_langs = [(l, round(100 * c / total_lang, 1)) for l, c in langs.most_common(5)]

    year = date.today().year
    try:
        from urllib.parse import quote
        commits = api("/search/commits?q=" + quote(f"author:{USER} author-date:>={year}-01-01"))["total_count"]
    except Exception: commits = 0
    try:
        from urllib.parse import quote
        prs = api("/search/issues?q=" + quote(f"author:{USER} type:pr"))["total_count"]
    except Exception: prs = 0
    try:
        contributed = len({i["repository_url"] for i in
            api("/search/issues?per_page=100&q=" + quote(f"author:{USER} type:pr"))["items"]})
    except Exception: contributed = 0

    days = contribution_days()
    cutoff = (date.today() - timedelta(days=365)).isoformat()
    contributions = sum(c for d, c in days.items() if d >= cutoff)
    cur, longest = streaks(days)

    stats = dict(stars=stars, commits=commits, year=year, contributions=contributions,
                 public_repos=user["public_repos"], contributed=contributed, prs=prs,
                 streak=cur, longest=longest, langs=top_langs, days=days,
                 updated=date.today().strftime("%d %b %Y"))
    print(json.dumps({k:v for k,v in stats.items() if k!="days"}, indent=1))
    svg = render(stats)
    out = os.path.join(os.path.dirname(__file__), "..", "assets", "insights.svg")
    with open(out, "w") as f: f.write(svg)
    print("wrote", os.path.normpath(out))

LANG_COLORS = {"JavaScript": "#e3b341", "TypeScript": "#f0f6fc", "Python": "#8b949e",
               "CSS": "#6e7681", "HTML": "#c9d1d9", "PLpgSQL": "#484f58", "Java": "#d29922",
               "C++": "#f0f6fc", "Shell": "#8b949e", "Dockerfile": "#484f58"}

ICONS = {
    # simple 16x16 glyphs, drawn at 18px
    "star": '<path d="M8 1.2l2.1 4.3 4.7.7-3.4 3.3.8 4.7L8 12l-4.2 2.2.8-4.7L1.2 6.2l4.7-.7z"/>',
    "commit": '<circle cx="8" cy="8" r="3.2" fill="none" stroke-width="1.8"/><path d="M0 8h4.8M11.2 8H16" stroke-width="1.8" fill="none"/>',
    "graph": '<path d="M1.5 13.5v-4M5.5 13.5v-7M9.5 13.5v-5M13.5 13.5v-9" stroke-width="2.2" fill="none" stroke-linecap="round"/>',
    "repo": '<path d="M3 1.5h9.5A1.5 1.5 0 0114 3v10.5a1.5 1.5 0 01-1.5 1.5H3z" fill="none" stroke-width="1.6"/><path d="M3 12.5h11" stroke-width="1.6" fill="none"/>',
    "people": '<circle cx="5.5" cy="5.5" r="2.8"/><path d="M.8 14c.6-2.6 2.4-4 4.7-4s4.1 1.4 4.7 4z"/><circle cx="11.8" cy="6" r="2.3"/><path d="M12.4 10.2c1.7.3 2.9 1.6 3.3 3.8h-3.1c-.2-1.5-.7-2.8-1.6-3.7z"/>',
    "pr": '<circle cx="4" cy="3.5" r="2" fill="none" stroke-width="1.7"/><circle cx="4" cy="12.5" r="2" fill="none" stroke-width="1.7"/><circle cx="12" cy="12.5" r="2" fill="none" stroke-width="1.7"/><path d="M4 5.5v5M12 10.5V7a2.5 2.5 0 00-2.5-2.5H6" fill="none" stroke-width="1.7"/>',
}

def render(s):
    # Numbers with icons, GitHub dark theme, clean grid.
    cells = [
        ("star", "#e3b341", s["stars"], "Stars earned"),
        ("commit", "#3fb950", s["commits"], f"Commits in {s['year']}"),
        ("graph", "#58a6ff", s["contributions"], "Contributions · last 365 days"),
        ("repo", "#bc8cff", s["public_repos"], "Public repositories"),
        ("people", "#f778ba", s["contributed"], "Repositories contributed to"),
        ("pr", "#39c5cf", s["prs"], "Pull requests"),
    ]
    W, pad = 845, 40
    col_w = (W - pad * 2) / 3
    cell_svg = ""
    for i, (icon, color, val, label) in enumerate(cells):
        x = pad + (i % 3) * col_w
        y = 122 + (i // 3) * 96
        cell_svg += f'''
  <g transform="translate({x:.0f},{y-34}) scale(1.15)" fill="{color}" stroke="{color}">{ICONS[icon]}</g>
  <text x="{x+30:.0f}" y="{y}" font-size="34" font-weight="600" fill="#e6edf3" letter-spacing="-1">{val:,}</text>
  <text x="{x:.0f}" y="{y+26}" font-size="12" fill="#7d8590">{label}</text>'''
    dividers = "".join(
        f'<line x1="{pad+i*col_w-28:.0f}" y1="88" x2="{pad+i*col_w-28:.0f}" y2="270" stroke="#21262d"/>'
        for i in (1, 2))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="845" height="300" viewBox="0 0 845 300" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif">
  <defs><linearGradient id="hd" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="#161b22"/><stop offset="1" stop-color="#0d1117"/>
  </linearGradient></defs>
  <rect width="845" height="300" rx="6" fill="#0d1117"/>
  <rect width="845" height="64" rx="6" fill="url(#hd)"/>
  <rect y="58" width="845" height="6" fill="#0d1117"/>
  <rect x="0.5" y="0.5" width="844" height="299" rx="6" fill="none" stroke="#30363d"/>
  <g transform="translate(40,24) scale(1.1)" fill="#e6edf3"><path d="M8 0a8 8 0 00-2.5 15.6c.4.1.5-.2.5-.4v-1.4c-2.2.5-2.7-1-2.7-1-.4-.9-.9-1.2-.9-1.2-.7-.5.1-.5.1-.5.8.1 1.2.8 1.2.8.7 1.3 1.9.9 2.4.7.1-.5.3-.9.5-1.1-1.9-.2-3.8-.9-3.8-4.1 0-.9.3-1.6.8-2.2-.1-.2-.4-1 .1-2.1 0 0 .7-.2 2.2.8a7.6 7.6 0 014 0c1.5-1 2.2-.8 2.2-.8.5 1.1.2 1.9.1 2.1.5.6.8 1.3.8 2.2 0 3.2-2 3.9-3.8 4.1.3.3.6.8.6 1.6v2.4c0 .2.1.5.5.4A8 8 0 008 0z"/></g>
  <text x="68" y="40" font-size="16" font-weight="600" fill="#e6edf3">GitHub Insights</text>
  <text x="805" y="40" font-size="12" fill="#7d8590" text-anchor="end">@{USER} · updated {s["updated"]}</text>
  <line x1="40" y1="64" x2="805" y2="64" stroke="#21262d"/>
  {dividers}
  {cell_svg}
</svg>
'''

if __name__ == "__main__":
    main()
