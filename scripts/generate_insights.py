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

def render(s):
    # Simple: just the numbers, GitHub dark theme. No cards, no extra UI.
    cells = [
        (s["stars"], "Stars earned"),
        (s["commits"], f"Commits in {s['year']}"),
        (s["contributions"], "Contributions, last 365 days"),
        (s["public_repos"], "Public repositories"),
        (s["contributed"], "Repositories contributed to"),
        (s["prs"], "Pull requests"),
    ]
    cell_svg = ""
    for i, (val, label) in enumerate(cells):
        x = 48 + (i % 3) * 260
        y = 92 + (i // 3) * 84
        cell_svg += f'''
  <text x="{x}" y="{y}" font-size="34" font-weight="650" fill="#e6edf3" letter-spacing="-0.5">{val}</text>
  <text x="{x}" y="{y+22}" font-size="11.5" fill="#7d8590">{label}</text>'''
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="845" height="240" viewBox="0 0 845 240" font-family="-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif">
  <rect width="845" height="240" rx="6" fill="#0d1117"/>
  <rect x="0.5" y="0.5" width="844" height="239" rx="6" fill="none" stroke="#30363d"/>
  <text x="48" y="44" font-size="15" font-weight="600" fill="#e6edf3">GitHub Insights</text>
  <text x="797" y="44" font-size="11.5" fill="#7d8590" text-anchor="end">@{USER} · updated {s["updated"]}</text>
  <line x1="48" y1="60" x2="797" y2="60" stroke="#21262d"/>
  {cell_svg}
</svg>
'''

if __name__ == "__main__":
    main()
