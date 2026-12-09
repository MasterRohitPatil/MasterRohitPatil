import html
import os
import re
import xml.etree.ElementTree as ET
import requests

BAR_COLORS = ["#ED0C1F", "#E2E8F0", "#94A3B8", "#64748B"]


def _read_existing_commits(existing_svg_path: str | None, default: int = 189) -> int:
    if not existing_svg_path or not os.path.exists(existing_svg_path):
        return default
    try:
        with open(existing_svg_path, "r", encoding="utf-8") as f:
            content = f.read()
        match = re.search(r'data-testid="commits">(\d+)<', content)
        if match:
            return int(match.group(1))
    except Exception:
        pass
    return default


def _top_languages_from_bytes(lang_bytes: dict[str, int], limit: int = 4) -> list[dict]:
    total = sum(lang_bytes.values())
    if total <= 0:
        return []
    ranked = sorted(lang_bytes.items(), key=lambda item: item[1], reverse=True)[:limit]
    return [
        {"name": name, "bytes": size, "pct": round((size / total) * 100.0, 1)}
        for name, size in ranked
    ]


def fetch_github_stats(
    username: str,
    token: str | None,
    existing_svg_path: str | None = None,
) -> dict:
    if token:
        headers = {"Authorization": f"Bearer {token}"}
        query = """
        query($login: String!) {
          user(login: $login) {
            repositoriesContributedTo(
              first: 1,
              includeUserRepositories: true,
              contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]
            ) {
              totalCount
            }
            contributionsCollection {
              totalCommitContributions
              restrictedContributionsCount
            }
            repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
              totalCount
              nodes {
                languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
                  edges {
                    size
                    node {
                      name
                    }
                  }
                }
              }
            }
          }
        }
        """
        try:
            response = requests.post(
                "https://api.github.com/graphql",
                json={"query": query, "variables": {"login": username}},
                headers=headers,
                timeout=15,
            )
            if response.status_code == 200:
                payload = response.json()
                user = payload.get("data", {}).get("user")
                if user:
                    cc = user["contributionsCollection"]
                    commits = (
                        cc["totalCommitContributions"]
                        + cc["restrictedContributionsCount"]
                    )
                    contributed_to = user["repositoriesContributedTo"]["totalCount"]
                    public_repos = user["repositories"]["totalCount"]
                    lang_bytes: dict[str, int] = {}
                    for repo in user["repositories"]["nodes"]:
                        edges = (repo.get("languages") or {}).get("edges") or []
                        for edge in edges:
                            name = edge["node"]["name"]
                            size = edge["size"]
                            lang_bytes[name] = lang_bytes.get(name, 0) + size
                    return {
                        "commits": commits,
                        "public_repos": public_repos,
                        "contributed_to": contributed_to,
                        "top_languages": _top_languages_from_bytes(lang_bytes),
                    }
        except Exception as exc:
            print(f"GraphQL request error: {exc}")

    # Unauthenticated public REST fallback (preserves last GraphQL commit count)
    commits = _read_existing_commits(existing_svg_path, default=189)
    public_repos = 8
    contributed_to = 8
    lang_bytes = {}
    rest_headers = {"User-Agent": "MasterRohitPatil-Stats-Generator"}

    try:
        r_resp = requests.get(
            f"https://api.github.com/users/{username}/repos?per_page=100",
            headers=rest_headers,
            timeout=10,
        )
        if r_resp.status_code == 200:
            repos_data = r_resp.json()
            if isinstance(repos_data, list):
                non_fork = [r for r in repos_data if not r.get("fork")]
                public_repos = len(non_fork)
                contributed_to = public_repos
                for repo in non_fork:
                    lang_url = repo.get("languages_url")
                    if not lang_url:
                        continue
                    l_resp = requests.get(lang_url, headers=rest_headers, timeout=10)
                    if l_resp.status_code == 200:
                        langs = l_resp.json()
                        if isinstance(langs, dict):
                            for name, size in langs.items():
                                lang_bytes[name] = lang_bytes.get(name, 0) + int(size)
    except Exception as exc:
        print(f"Public REST fallback warning: {exc}")

    return {
        "commits": commits,
        "public_repos": public_repos,
        "contributed_to": contributed_to,
        "top_languages": _top_languages_from_bytes(lang_bytes),
    }


def generate_svg(stats: dict, output_path: str) -> None:
    commits = stats["commits"]
    public_repos = stats["public_repos"]
    contributed_to = stats["contributed_to"]
    top_languages = stats.get("top_languages") or []

    lang_summary = ", ".join(f"{l['name']} {l['pct']:.1f}%" for l in top_languages)
    desc_text = html.escape(
        f"Commits (last year): {commits}, Public Repos: {public_repos}, "
        f"Contributed to: {contributed_to}. Top Languages: {lang_summary}"
    )

    lang_rows = []
    for idx, lang in enumerate(top_languages[:4]):
        y_offset = 78 + idx * 26
        delay_ms = 450 + idx * 120
        name = html.escape(lang["name"])
        pct = float(lang["pct"])
        bar_width = max(4.0, round(218.0 * (pct / 100.0), 1))
        color = BAR_COLORS[idx % len(BAR_COLORS)]
        lang_rows.append(
            f"""    <g class="stagger" style="animation-delay: {delay_ms}ms" transform="translate(254, {y_offset})">
      <text class="lang-name" x="0" y="9">{name}</text>
      <text class="lang-pct" x="218" y="9" text-anchor="end">{pct:.1f}%</text>
      <rect x="0" y="14" width="218" height="5" rx="2.5" fill="#18181b" />
      <rect x="0" y="14" width="{bar_width}" height="5" rx="2.5" fill="{color}" />
    </g>"""
        )
    langs_block = "\n".join(lang_rows)

    # Exact 495x195 dimensions & #27272a border matching Streak Stats card
    svg = f"""<svg
  width="495"
  height="195"
  viewBox="0 0 495 195"
  fill="none"
  xmlns="http://www.w3.org/2000/svg"
  role="img"
  aria-labelledby="descId"
>
  <title id="titleId">ROHIT PATIL · GitHub Activity &amp; Top Languages</title>
  <desc id="descId">{desc_text}</desc>
  <style>
    .header {{
      font: 700 16.5px 'Segoe UI', Ubuntu, Sans-Serif;
      fill: #ffffff;
      animation: fadeInAnimation 0.8s ease-in-out forwards;
    }}
    .section-label {{
      font: 800 10.5px 'SFMono-Regular', Consolas, monospace;
      fill: #ED0C1F;
      letter-spacing: 1.4px;
    }}
    .stat {{
      font: 600 13px 'Segoe UI', Ubuntu, "Helvetica Neue", Sans-Serif;
      fill: #b4b4bd;
    }}
    .val {{
      font: 700 14px 'Segoe UI', Ubuntu, "Helvetica Neue", Sans-Serif;
      fill: #ffffff;
    }}
    .lang-name {{
      font: 600 12px 'Segoe UI', Ubuntu, "Helvetica Neue", Sans-Serif;
      fill: #e4e4e7;
    }}
    .lang-pct {{
      font: 600 11.5px 'SFMono-Regular', Consolas, monospace;
      fill: #a1a1aa;
    }}
    .stagger {{
      opacity: 0;
      animation: fadeInAnimation 0.35s ease-in-out forwards;
    }}
    .icon {{
      fill: #ED0C1F;
      display: block;
    }}
    @keyframes fadeInAnimation {{
      from {{
        opacity: 0;
      }}
      to {{
        opacity: 1;
      }}
    }}
  </style>

  <rect
    data-testid="card-bg"
    x="0.5"
    y="0.5"
    rx="16"
    height="194"
    stroke="#27272a"
    width="494"
    fill="#050505"
    stroke-opacity="1"
  />

  <g data-testid="card-title" transform="translate(24, 34)">
    <text x="0" y="0" class="header" data-testid="header">ROHIT PATIL · Activity &amp; Stack</text>
  </g>

  <line x1="236" y1="54" x2="236" y2="174" stroke="#27272a" stroke-width="1" />

  <g data-testid="main-card-body">
    <text class="section-label" x="24" y="64">ACTIVITY (1Y)</text>

    <g class="stagger" style="animation-delay: 300ms" transform="translate(24, 82)">
      <svg class="icon" viewBox="0 0 16 16" width="16" height="16">
        <path fill-rule="evenodd" d="M1.643 3.143L.427 1.927A.25.25 0 000 2.104V5.75c0 .138.112.25.25.25h3.646a.25.25 0 00.177-.427L2.715 4.215a6.5 6.5 0 11-1.18 4.458.75.75 0 10-1.493.154 8.001 8.001 0 101.6-5.684zM7.75 4a.75.75 0 01.75.75v2.992l2.028.812a.75.75 0 01-.557 1.392l-2.5-1A.75.75 0 017 8.25v-3.5A.75.75 0 017.75 4z"/>
      </svg>
      <text class="stat" x="24" y="12.5">Commits (1Y)</text>
      <text class="val" x="196" y="12.5" text-anchor="end" data-testid="commits">{commits}</text>
    </g>

    <g class="stagger" style="animation-delay: 420ms" transform="translate(24, 114)">
      <svg class="icon" viewBox="0 0 16 16" width="16" height="16">
        <path fill-rule="evenodd" d="M2 2.5A2.5 2.5 0 014.5 0h8.75a.75.75 0 01.75.75v12.5a.75.75 0 01-.75.75h-2.5a.75.75 0 110-1.5h1.75v-2h-8a1 1 0 00-.714 1.7.75.75 0 01-1.072 1.05A2.495 2.495 0 012 11.5v-9zm10.5-1V9h-8c-.356 0-.694.074-1 .208V2.5a1 1 0 011-1h8zM5 12.25v3.25a.25.25 0 00.4.2l1.45-1.087a.25.25 0 01.3 0L8.6 15.7a.25.25 0 00.4-.2v-3.25a.25.25 0 00-.25-.25h-3.5a.25.25 0 00-.25.25z"/>
      </svg>
      <text class="stat" x="24" y="12.5">Public Repos</text>
      <text class="val" x="196" y="12.5" text-anchor="end" data-testid="repos">{public_repos}</text>
    </g>

    <g class="stagger" style="animation-delay: 540ms" transform="translate(24, 146)">
      <svg class="icon" viewBox="0 0 16 16" width="16" height="16">
        <path fill-rule="evenodd" d="M5 3.25a.75.75 0 11-1.5 0 .75.75 0 011.5 0zm0 2.122a2.25 2.25 0 10-1.5 0v.878A2.25 2.25 0 005.75 8.5h1.5v2.128a2.251 2.251 0 101.5 0V8.5h1.5a2.25 2.25 0 002.25-2.25v-.878a2.25 2.25 0 10-1.5 0v.878a.75.75 0 01-.75.75h-4.5A.75.75 0 015 6.25v-.878zm3.75 7.378a.75.75 0 11-1.5 0 .75.75 0 011.5 0zm3-8.75a.75.75 0 100-1.5.75.75 0 000 1.5z"/>
      </svg>
      <text class="stat" x="24" y="12.5">Contributed To</text>
      <text class="val" x="196" y="12.5" text-anchor="end" data-testid="contribs">{contributed_to}</text>
    </g>

    <text class="section-label" x="254" y="64">TOP LANGUAGES</text>
{langs_block}
  </g>
</svg>
"""

    ET.fromstring(svg)

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Successfully wrote activity & stack SVG to {output_path}")


if __name__ == "__main__":
    username = os.getenv("GITHUB_USER", "MasterRohitPatil")
    token = os.getenv("GITHUB_TOKEN")
    out_file = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "assets", "stats.svg")
    )
    stats_data = fetch_github_stats(username, token, existing_svg_path=out_file)
    generate_svg(stats_data, out_file)
