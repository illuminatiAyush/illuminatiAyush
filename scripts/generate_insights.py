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
    # Editorial minimal: near-black, white type, hairlines, one amber accent. No blue.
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
        x = 48 + (i % 3) * 196
        y = 118 + (i // 3) * 88
        cell_svg += f'''
  <text x="{x}" y="{y}" font-size="34" font-weight="650" fill="#f0f6fc" letter-spacing="-0.5">{val}</text>
  <text x="{x}" y="{y+22}" font-size="11.5" fill="#8b949e">{label}</text>'''
    dividers = "".join(
        f'<line x1="{48+i*196-24}" y1="92" x2="{48+i*196-24}" y2="262" stroke="#21262d"/>'
        for i in (1, 2))
    frac = min(s["streak"] / max(s["longest"], 1), 1)
    circ = 2 * 3.14159 * 46
    bar, x = "", 48
    for lang, pct in s["langs"]:
        w = 749 * pct / 100
        bar += f'<rect x="{x:.1f}" y="312" width="{max(w-2,3):.1f}" height="6" rx="3" fill="{LANG_COLORS.get(lang, "#8b949e")}"/>'
        x += w
    legend, lx = "", 48
    for lang, pct in s["langs"]:
        legend += (f'<circle cx="{lx+3.5}" cy="337" r="3.5" fill="{LANG_COLORS.get(lang, "#8b949e")}"/>'
                   f'<text x="{lx+13}" y="341" font-size="11.5" fill="#c9d1d9">{lang} <tspan fill="#8b949e">{pct}%</tspan></text>')
        lx += 30 + len(f"{lang} {pct}%") * 7.0
    # contribution heatmap, last 52 weeks, amber scale
    from datetime import date as _d, timedelta as _td
    today = _d.today()
    start = today - _td(days=today.weekday() + 1 + 51 * 7)  # Sunday, 52 weeks back
    shades = ["#161b22", "#3a2f14", "#6b5416", "#a87f1f", "#e3b341"]
    def shade(c):
        return shades[0] if c == 0 else shades[1] if c <= 2 else shades[2] if c <= 5 else shades[3] if c <= 9 else shades[4]
    heat, months, seen_month = "", "", set()
    for w in range(52):
        for dow in range(7):
            d = start + _td(days=w * 7 + dow)
            if d > today: continue
            c = s["days"].get(d.isoformat(), 0)
            heat += f'<rect x="{48 + w * 14.4:.1f}" y="{398 + dow * 14.4:.1f}" width="11" height="11" rx="2.5" fill="{shade(c)}"/>'
            if d.day <= 7 and d.month not in seen_month:
                seen_month.add(d.month)
                months += f'<text x="{48 + w * 14.4:.1f}" y="390" font-size="10" fill="#6e7681">{d.strftime("%b")}</text>'
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="845" height="530" viewBox="0 0 845 530" font-family="-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif">
  <rect width="845" height="530" rx="16" fill="#0a0a0a"/>
  <rect x="0.5" y="0.5" width="844" height="529" rx="16" fill="none" stroke="#21262d"/>
  <text x="48" y="52" font-size="17" font-weight="650" fill="#f0f6fc">GitHub Insights</text>
  <text x="797" y="52" font-size="11.5" fill="#8b949e" text-anchor="end">@{USER} · updated {s["updated"]}</text>
  <line x1="48" y1="72" x2="797" y2="72" stroke="#21262d"/>
  {dividers}
  <line x1="612" y1="92" x2="612" y2="262" stroke="#21262d"/>
  {cell_svg}
  <circle cx="705" cy="158" r="46" fill="none" stroke="#21262d" stroke-width="5"/>
  <circle cx="705" cy="158" r="46" fill="none" stroke="#e3b341" stroke-width="5" stroke-linecap="round"
          stroke-dasharray="{circ*frac:.1f} {circ:.1f}" transform="rotate(-90 705 158)"/>
  <text x="705" y="168" font-size="32" font-weight="650" fill="#f0f6fc" text-anchor="middle">{s["streak"]}</text>
  <text x="705" y="232" font-size="11.5" fill="#8b949e" text-anchor="middle">day streak · longest {s["longest"]}</text>
  <line x1="48" y1="286" x2="797" y2="286" stroke="#21262d"/>
  <text x="48" y="304" font-size="11" letter-spacing="1.4" fill="#8b949e">MOST USED LANGUAGES</text>
  {bar}
  {legend}
  <line x1="48" y1="362" x2="797" y2="362" stroke="#21262d"/>
  {months}
  {heat}
  <text x="797" y="518" font-size="10" fill="#6e7681" text-anchor="end">Less to more · last 52 weeks</text>
</svg>
'''

if __name__ == "__main__":
    main()
