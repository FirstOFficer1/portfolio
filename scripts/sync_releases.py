#!/usr/bin/env python3
"""Sync OFficerYT releases from Apple Music, Deezer, and Spotify Embed.

Updates music/releases.json, downloads missing cover art into music/covers/,
and refreshes marked HTML sections in music/index.html and index.html.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MUSIC_DIR = ROOT / "music"
COVERS_DIR = MUSIC_DIR / "covers"
RELEASES_JSON = MUSIC_DIR / "releases.json"
MUSIC_HTML = MUSIC_DIR / "index.html"
PORTFOLIO_HTML = ROOT / "index.html"
BASE_URL = "https://firstofficer1.github.io/portfolio"

USER_AGENT = "OFficerYT-ReleaseSync/1.0 (+https://firstofficer1.github.io/portfolio/music/)"

TRANSLIT = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "e",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "i",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "shch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}

ARROW_ICON = (
    '<svg class="icon" viewBox="0 0 16 16" aria-hidden="true">'
    '<path d="M5 11L11 5M6 5h5v5" />'
    "</svg>"
)

TYPE_LABELS = {
    "single": "Сингл",
    "ep": "EP",
    "album": "Альбом",
}


def fetch_bytes(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_json(url: str, timeout: int = 15) -> dict:
    return json.loads(fetch_bytes(url, timeout=timeout).decode("utf-8"))


def strip_release_suffix(title: str) -> tuple[str, str | None]:
    raw = title.strip()
    m = re.search(r"\s*[-–—]\s*(single|ep)\s*$", raw, flags=re.IGNORECASE)
    if m:
        return raw[: m.start()].strip(), m.group(1).lower()
    m = re.search(r"\s*\(\s*(single|ep)\s*\)\s*$", raw, flags=re.IGNORECASE)
    if m:
        return raw[: m.start()].strip(), m.group(1).lower()
    return raw, None


def normalize_title(title: str) -> str:
    clean, _ = strip_release_suffix(title)
    clean = clean.lower().replace("ё", "е")
    clean = re.sub(r"[^\w\s]", " ", clean, flags=re.UNICODE)
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean


def slugify(title: str) -> str:
    clean, _ = strip_release_suffix(title)
    chars: list[str] = []
    for ch in clean.lower():
        if ch in TRANSLIT:
            chars.append(TRANSLIT[ch])
        elif ch.isascii() and ch.isalnum():
            chars.append(ch)
        else:
            chars.append("-")
    slug = re.sub(r"-+", "-", "".join(chars)).strip("-")
    return slug or "release"


def safe_https_url(url: str | None) -> str | None:
    if not url or not isinstance(url, str):
        return None
    trimmed = url.strip()
    return trimmed if trimmed.startswith("https://") else None


def safe_cover_path(cover: str | None) -> str | None:
    if not cover or not isinstance(cover, str):
        return None
    trimmed = cover.strip()
    if re.fullmatch(r"covers/[a-z0-9._-]+\.(?:jpg|jpeg|png|webp)", trimmed):
        return trimmed
    return None


def fetch_apple_music(artist_id: str) -> list[dict]:
    url = f"https://itunes.apple.com/lookup?id={artist_id}&entity=album&country=RU"
    data = fetch_json(url)
    items: list[dict] = []
    for row in data.get("results", []):
        if row.get("wrapperType") != "collection":
            continue
        raw_name = row.get("collectionName") or ""
        title, suffix = strip_release_suffix(raw_name)
        if not title:
            continue
        track_count = row.get("trackCount")
        if suffix == "single" or track_count == 1:
            rel_type = "single"
        elif suffix == "ep" or (isinstance(track_count, int) and 2 <= track_count <= 6):
            rel_type = "ep"
        else:
            rel_type = "album"
        release_date = (row.get("releaseDate") or "")[:10] or None
        art = row.get("artworkUrl100") or ""
        cover_url = re.sub(r"\d+x\d+bb", "600x600bb", art) if art else None
        items.append(
            {
                "source": "appleMusic",
                "sourceId": str(row["collectionId"]) if row.get("collectionId") else None,
                "title": title,
                "type": rel_type,
                "releaseDate": release_date,
                "url": safe_https_url(row.get("collectionViewUrl")),
                "coverUrl": safe_https_url(cover_url),
            }
        )
    return items


def fetch_deezer(artist_id: str) -> list[dict]:
    url = f"https://api.deezer.com/artist/{artist_id}/albums"
    data = fetch_json(url)
    items: list[dict] = []
    for row in data.get("data", []):
        raw_title = row.get("title") or ""
        title, _ = strip_release_suffix(raw_title)
        if not title:
            continue
        rec_type = (row.get("record_type") or "single").lower()
        if rec_type not in TYPE_LABELS:
            rec_type = "single"
        cover_url = row.get("cover_xl") or row.get("cover_big") or row.get("cover_medium")
        items.append(
            {
                "source": "deezer",
                "sourceId": str(row["id"]) if row.get("id") else None,
                "title": title,
                "type": rec_type,
                "releaseDate": (row.get("release_date") or "")[:10] or None,
                "url": safe_https_url(row.get("link")),
                "coverUrl": safe_https_url(cover_url),
            }
        )
    return items


def fetch_spotify_embed(artist_id: str) -> list[dict]:
    url = f"https://open.spotify.com/embed/artist/{artist_id}"
    page = fetch_bytes(url).decode("utf-8", errors="replace")
    m = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        page,
        flags=re.DOTALL,
    )
    if not m:
        raise ValueError("Spotify embed __NEXT_DATA__ not found")
    data = json.loads(m.group(1))
    entity = data["props"]["pageProps"]["state"]["data"]["entity"]
    items: list[dict] = []
    for track in entity.get("trackList", []):
        raw_title = track.get("title") or ""
        title, _ = strip_release_suffix(raw_title)
        uri = track.get("uri") or ""
        tm = re.fullmatch(r"spotify:track:([A-Za-z0-9]+)", uri)
        if not title or not tm:
            continue
        track_id = tm.group(1)
        items.append(
            {
                "source": "spotifyTrack",
                "sourceId": track_id,
                "title": title,
                "type": "single",
                "releaseDate": None,
                "url": f"https://open.spotify.com/track/{track_id}",
                "coverUrl": None,
            }
        )
    return items


def is_valid_image(data: bytes) -> bool:
    return data.startswith(b"\xff\xd8") or data.startswith(b"\x89PNG\r\n\x1a\n")


def download_cover(release_id: str, cover_urls: list[str]) -> str | None:
    COVERS_DIR.mkdir(parents=True, exist_ok=True)
    target = COVERS_DIR / f"{release_id}.jpg"
    if target.exists() and target.stat().st_size > 0:
        return f"covers/{release_id}.jpg"
    for url in cover_urls:
        safe_url = safe_https_url(url)
        if not safe_url:
            continue
        try:
            blob = fetch_bytes(safe_url, timeout=20)
            if is_valid_image(blob):
                target.write_bytes(blob)
                return f"covers/{release_id}.jpg"
            print(f"[warn] Invalid image bytes for {release_id} from {safe_url}", file=sys.stderr)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(f"[warn] Failed to download cover for {release_id} from {safe_url}: {exc}", file=sys.stderr)
    return None


def find_match(releases: list[dict], item: dict) -> dict | None:
    source = item["source"]
    source_id = item.get("sourceId")
    if source_id:
        for rel in releases:
            if rel.get("sourceIds", {}).get(source) == source_id:
                return rel
    target_norm = normalize_title(item["title"])
    for rel in releases:
        if normalize_title(rel.get("title", "")) == target_norm:
            return rel
    return None


def make_unique_id(base_slug: str, used_ids: set[str]) -> str:
    candidate = base_slug
    idx = 2
    while candidate in used_ids:
        candidate = f"{base_slug}-{idx}"
        idx += 1
    used_ids.add(candidate)
    return candidate


def plural_ru(n: int, one: str, few: str, many: str) -> str:
    n_abs = abs(n) % 100
    n1 = n_abs % 10
    if 11 <= n_abs <= 19:
        return many
    if 2 <= n1 <= 4:
        return few
    if n1 == 1:
        return one
    return many


def format_release_date_year(release_date: str | None) -> str:
    if release_date and re.match(r"^\d{4}", release_date):
        return release_date[:4]
    return ""


def merge_releases(catalog: dict) -> tuple[dict, bool]:
    artist = catalog["artist"]
    existing: list[dict] = [dict(r) for r in catalog.get("releases", [])]
    for rel in existing:
        rel["links"] = dict(rel.get("links") or {})
        rel["sourceIds"] = dict(rel.get("sourceIds") or {})
        rel.setdefault("cover", None)
        rel.setdefault("description", "")
        rel.setdefault("type", "single")
        rel.setdefault("status", "published")
        rel.setdefault("releaseDate", None)

    used_ids = {r["id"] for r in existing}
    cover_candidates: dict[str, list[str]] = {}

    sources = [
        ("Apple Music", lambda: fetch_apple_music(artist["appleMusicId"])),
        ("Deezer", lambda: fetch_deezer(artist["deezerId"])),
        ("Spotify Embed", lambda: fetch_spotify_embed(artist["spotifyId"])),
    ]

    discovered_any = False
    for label, loader in sources:
        try:
            items = loader()
            print(f"[info] {label}: {len(items)} item(s)")
            discovered_any = discovered_any or bool(items)
        except Exception as exc:  # noqa: BLE001
            print(f"[warn] {label} failed: {exc}", file=sys.stderr)
            continue

        for item in items:
            rel = find_match(existing, item)
            if rel is None:
                rel_id = make_unique_id(slugify(item["title"]), used_ids)
                rel = {
                    "id": rel_id,
                    "title": item["title"],
                    "type": item["type"],
                    "status": "published",
                    "releaseDate": item.get("releaseDate"),
                    "description": "",
                    "cover": None,
                    "links": {},
                    "sourceIds": {},
                }
                existing.append(rel)
            else:
                if rel.get("status") == "upcoming":
                    rel["status"] = "published"
                if item.get("releaseDate") and (
                    not rel.get("releaseDate") or item["releaseDate"] < rel["releaseDate"]
                ):
                    rel["releaseDate"] = item["releaseDate"]
                if item["source"] in ("appleMusic", "deezer") and item.get("type"):
                    rel["type"] = item["type"]

            src = item["source"]
            if item.get("sourceId"):
                rel["sourceIds"][src] = item["sourceId"]

            link_key = "spotify" if src == "spotifyTrack" else src
            if item.get("url"):
                rel["links"][link_key] = item["url"]

            if item.get("coverUrl"):
                cover_candidates.setdefault(rel["id"], []).append(item["coverUrl"])

    yandex_artist_url = safe_https_url(artist.get("yandexUrl"))
    for rel in existing:
        if rel.get("status") == "published":
            if not rel["links"].get("yandex") and yandex_artist_url:
                rel["links"]["yandex"] = yandex_artist_url
            local_cover = safe_cover_path(rel.get("cover"))
            if local_cover and (MUSIC_DIR / local_cover).exists():
                rel["cover"] = local_cover
            else:
                urls = cover_candidates.get(rel["id"], [])
                downloaded = download_cover(rel["id"], urls)
                if downloaded:
                    rel["cover"] = downloaded

    upcoming_indexed = [
        (idx, rel) for idx, rel in enumerate(existing) if rel.get("status") != "published"
    ]
    published = [rel for rel in existing if rel.get("status") == "published"]
    published.sort(
        key=lambda r: (r.get("releaseDate") or "0000-00-00", r.get("title", "")),
        reverse=True,
    )
    ordered = published + [rel for _, rel in upcoming_indexed]

    before_comparable = json.dumps(
        {"artist": catalog.get("artist"), "releases": catalog.get("releases")},
        ensure_ascii=False,
        sort_keys=True,
    )
    after_comparable = json.dumps(
        {"artist": artist, "releases": ordered},
        ensure_ascii=False,
        sort_keys=True,
    )
    changed = before_comparable != after_comparable
    if not discovered_any and not changed:
        print("[warn] No upstream items fetched; keeping existing releases.json", file=sys.stderr)

    updated = {
        "artist": artist,
        "updatedAt": (
            dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
            if changed or not catalog.get("updatedAt")
            else catalog["updatedAt"]
        ),
        "releases": ordered,
    }
    return updated, changed


def build_platform_links(rel: dict, indent: str) -> str:
    links = rel.get("links") or {}
    order = [
        ("spotify", "Spotify"),
        ("yandex", "Яндекс Музыка"),
        ("appleMusic", "Apple Music"),
        ("deezer", "Deezer"),
    ]
    parts: list[str] = []
    for key, label in order:
        url = safe_https_url(links.get(key))
        if not url:
            continue
        parts.append(
            f'{indent}<a\n'
            f'{indent}  class="textlink"\n'
            f'{indent}  href="{html.escape(url, quote=True)}"\n'
            f'{indent}  target="_blank"\n'
            f'{indent}  rel="noopener noreferrer"\n'
            f'{indent}>\n'
            f'{indent}  {html.escape(label)}\n'
            f'{indent}  {ARROW_ICON}\n'
            f'{indent}</a>'
        )
    return "\n".join(parts)


def format_meta_type_year(rel: dict) -> str:
    label = TYPE_LABELS.get(rel.get("type", "single"), "Сингл")
    year = format_release_date_year(rel.get("releaseDate"))
    return f"{label}, {year}" if year else label


def format_releases_count(published: list[dict], upcoming: list[dict]) -> str:
    pub_count = len(published)
    pub_word = plural_ru(pub_count, "релиз", "релиза", "релизов")
    parts = [f"{pub_count} {pub_word}"]
    if upcoming:
        parts.append(f"{len(upcoming)} в работе")
    years = sorted(
        {
            format_release_date_year(r.get("releaseDate"))
            for r in published
            if format_release_date_year(r.get("releaseDate"))
        }
    )
    if years:
        parts.append(years[-1] if len(years) == 1 else f"{years[0]}–{years[-1]}")
    return ", ".join(parts)


def render_music_hero_cover(latest: dict) -> str:
    cover = safe_cover_path(latest.get("cover"))
    title = html.escape(latest.get("title", ""))
    meta = html.escape(format_meta_type_year(latest))
    img_block = ""
    if cover:
        img_block = (
            '            <img\n'
            f'              src="{html.escape(cover, quote=True)}"\n'
            f'              alt="Обложка релиза «{title}»"\n'
            '              width="600"\n'
            '              height="600"\n'
            '              fetchpriority="high"\n'
            '            />\n'
        )
    return (
        '          <figure class="cover-card">\n'
        f"{img_block}"
        '            <figcaption class="cover-caption">\n'
        '              <div>\n'
        f'                <div class="cover-name">{title}</div>\n'
        f'                <div class="cover-meta mono">{meta}</div>\n'
        '              </div>\n'
        '              <span class="cover-status mono">\n'
        '                <span class="status-dot" aria-hidden="true"></span>\n'
        '                Опубликован\n'
        '              </span>\n'
        '            </figcaption>\n'
        '          </figure>'
    )


def render_music_releases(catalog: dict) -> str:
    releases = catalog.get("releases", [])
    published = [r for r in releases if r.get("status") == "published"]
    upcoming = [r for r in releases if r.get("status") != "published"]
    count_text = html.escape(format_releases_count(published, upcoming))

    lines: list[str] = [
        '          <header class="section-head">',
        '            <h2 class="display">Релизы</h2>',
        f'            <p class="count mono">{count_text}</p>',
        '          </header>',
    ]

    if published:
        lead = published[0]
        lead_title = html.escape(lead.get("title", ""))
        lead_type = TYPE_LABELS.get(lead.get("type", "single"), "Сингл").lower()
        lead_year = format_release_date_year(lead.get("releaseDate"))
        lead_meta = f"Опубликован, {lead_type}" + (f", {lead_year}" if lead_year else "")
        lead_cover = safe_cover_path(lead.get("cover"))
        lead_desc = (lead.get("description") or "").strip()
        lead_links = build_platform_links(lead, "                ")

        lines.append("")
        lines.append('          <article class="lead-track">')
        if lead_cover:
            lines.extend(
                [
                    '            <div class="lead-art">',
                    '              <img',
                    '                loading="lazy"',
                    '                width="600"',
                    '                height="600"',
                    f'                alt="Обложка релиза «{lead_title}»"',
                    f'                src="{html.escape(lead_cover, quote=True)}"',
                    '              />',
                    '            </div>',
                ]
            )
        lines.extend(
            [
                '            <div class="lead-body">',
                '              <p class="cat-meta mono">',
                '                <span class="cat-num">01</span>',
                f'                <span>{html.escape(lead_meta)}</span>',
                '              </p>',
                f'              <h3 class="display">{lead_title}</h3>',
            ]
        )
        if lead_desc:
            lines.append(f'              <p class="track-desc">{html.escape(lead_desc)}</p>')
        if lead_links:
            lines.append('              <div class="track-links">')
            lines.append(lead_links)
            lines.append('              </div>')
        lines.extend(
            [
                '            </div>',
                '          </article>',
            ]
        )

    rest = published[1:] + upcoming
    if rest:
        lines.append("")
        lines.append('          <div class="catalogue-grid">')
        start_num = 2 if published else 1
        for offset, rel in enumerate(rest):
            num = f"{start_num + offset:02d}"
            is_pub = rel.get("status") == "published"
            title = html.escape(rel.get("title", ""))
            year = format_release_date_year(rel.get("releaseDate"))
            rel_type = TYPE_LABELS.get(rel.get("type", "single"), "Сингл").lower()
            meta_label = (
                f"Опубликован, {rel_type}" + (f", {year}" if year else "")
                if is_pub
                else "В работе"
            )
            cover = safe_cover_path(rel.get("cover")) if is_pub else None
            desc = (rel.get("description") or "").strip()

            lines.append('            <article class="cat-card">')
            if cover:
                lines.extend(
                    [
                        '              <div class="cat-head">',
                        '                <img',
                        '                  class="cat-thumb"',
                        '                  loading="lazy"',
                        '                  width="56"',
                        '                  height="56"',
                        f'                  alt="Обложка релиза «{title}»"',
                        f'                  src="{html.escape(cover, quote=True)}"',
                        '                />',
                        '                <div class="cat-head-text">',
                        '                  <p class="cat-meta mono">',
                        f'                    <span class="cat-num">{num}</span>',
                        f'                    <span>{html.escape(meta_label)}</span>',
                        '                  </p>',
                        f'                  <h3 class="display">{title}</h3>',
                        '                </div>',
                        '              </div>',
                    ]
                )
            else:
                lines.extend(
                    [
                        '              <p class="cat-meta mono">',
                        f'                <span class="cat-num">{num}</span>',
                        f'                <span>{html.escape(meta_label)}</span>',
                        '              </p>',
                        f'              <h3 class="display">{title}</h3>',
                    ]
                )
            if desc:
                lines.append(f'              <p class="track-desc">{html.escape(desc)}</p>')
            lines.append('              <div class="track-links">')
            if is_pub:
                links_html = build_platform_links(rel, "                ")
                if links_html:
                    lines.append(links_html)
            else:
                lines.append('                <a class="textlink" href="#contact">Связаться с артистом</a>')
            lines.append('              </div>')
            lines.append('            </article>')
        lines.append('          </div>')

    return "\n".join(lines)


def render_portfolio_music_card(catalog: dict) -> str:
    artist = catalog.get("artist", {})
    published = [r for r in catalog.get("releases", []) if r.get("status") == "published"]
    if not published:
        return ""
    latest = published[0]
    latest_title = html.escape(latest.get("title", ""))
    latest_year = format_release_date_year(latest.get("releaseDate"))
    latest_cover = safe_cover_path(latest.get("cover"))
    count = len(published)
    word = plural_ru(count, "релиз", "релиза", "релизов")
    summary_parts = [f"Последний сингл — «{latest.get('title', '')}»"]
    if latest_year:
        summary_parts[0] += f" ({latest_year})"
    if count > 1:
        summary_parts.append(f"всего {count} {word}")
    summary = ", ".join(summary_parts)

    spotify_url = safe_https_url((latest.get("links") or {}).get("spotify")) or safe_https_url(
        artist.get("spotifyUrl")
    )
    yandex_url = safe_https_url((latest.get("links") or {}).get("yandex")) or safe_https_url(
        artist.get("yandexUrl")
    )

    lines: list[str] = []
    if latest_cover:
        lines.extend(
            [
                '              <img',
                '                class="cover-thumb"',
                f'                src="music/{html.escape(latest_cover, quote=True)}"',
                '                width="88"',
                '                height="88"',
                '                loading="lazy"',
                f'                alt="Обложка релиза «{latest_title}»"',
                '              />',
            ]
        )
    lines.extend(
        [
            '              <div class="mini-body">',
            '                <p class="kicker mono">',
            '                  <span class="kicker-num">03</span>',
            '                  <span>Музыка — OFficerYT</span>',
            '                </p>',
            '                <h3>OFficerYT</h3>',
            f'                <p class="case-text">{html.escape(summary)}</p>',
            '                <div class="links">',
        ]
    )
    if spotify_url:
        lines.extend(
            [
                '                  <a',
                '                    class="textlink"',
                f'                    href="{html.escape(spotify_url, quote=True)}"',
                '                    target="_blank"',
                '                    rel="noopener noreferrer"',
                '                  >',
                '                    Spotify',
                f'                    {ARROW_ICON}',
                '                  </a>',
            ]
        )
    if yandex_url:
        lines.extend(
            [
                '                  <a',
                '                    class="textlink"',
                f'                    href="{html.escape(yandex_url, quote=True)}"',
                '                    target="_blank"',
                '                    rel="noopener noreferrer"',
                '                  >',
                '                    Яндекс Музыка',
                f'                    {ARROW_ICON}',
                '                  </a>',
            ]
        )
    lines.extend(
        [
            '                  <a class="textlink" href="music/">',
            '                    Сайт OFficerYT',
            f'                    {ARROW_ICON}',
            '                  </a>',
            '                </div>',
            '              </div>',
        ]
    )
    return "\n".join(lines)


def replace_marker(content: str, marker: str, body: str) -> str:
    start = f"<!-- {marker}:START -->"
    end = f"<!-- {marker}:END -->"
    pattern = re.compile(
        rf"([ \t]*{re.escape(start)}\n).*?([ \t]*{re.escape(end)})",
        flags=re.DOTALL,
    )
    if not pattern.search(content):
        print(f"[warn] Marker {marker} not found", file=sys.stderr)
        return content
    return pattern.sub(lambda m: f"{m.group(1)}{body}\n{m.group(2)}", content, count=1)


def update_og_image(content: str, latest_cover: str) -> str:
    og_url = f"{BASE_URL}/music/{latest_cover}"
    return re.sub(
        r'(<meta\s+property="og:image"\s+content=")[^"]*(")',
        rf"\1{og_url}\2",
        content,
        count=1,
    )


def sync_html_files(catalog: dict) -> None:
    published = [r for r in catalog.get("releases", []) if r.get("status") == "published"]
    if not published:
        return
    latest = published[0]
    latest_cover = safe_cover_path(latest.get("cover"))

    if MUSIC_HTML.exists():
        text = MUSIC_HTML.read_text(encoding="utf-8")
        new_text = replace_marker(text, "HERO_COVER", render_music_hero_cover(latest))
        new_text = replace_marker(new_text, "RELEASES", render_music_releases(catalog))
        if latest_cover:
            new_text = update_og_image(new_text, latest_cover)
        if new_text != text:
            MUSIC_HTML.write_text(new_text, encoding="utf-8")
            print("[info] Updated music/index.html")

    if PORTFOLIO_HTML.exists():
        text = PORTFOLIO_HTML.read_text(encoding="utf-8")
        card_html = render_portfolio_music_card(catalog)
        if card_html:
            new_text = replace_marker(text, "LATEST_MUSIC", card_html)
            if new_text != text:
                PORTFOLIO_HTML.write_text(new_text, encoding="utf-8")
                print("[info] Updated index.html")


def main() -> int:
    if not RELEASES_JSON.exists():
        print(f"[error] Missing {RELEASES_JSON}", file=sys.stderr)
        return 1

    catalog = json.loads(RELEASES_JSON.read_text(encoding="utf-8"))
    updated, changed = merge_releases(catalog)

    new_json = json.dumps(updated, ensure_ascii=False, indent=2) + "\n"
    old_json = RELEASES_JSON.read_text(encoding="utf-8")
    if new_json != old_json:
        RELEASES_JSON.write_text(new_json, encoding="utf-8")
        print(f"[info] Updated music/releases.json (changed={changed})")
    else:
        print("[info] music/releases.json is already up to date")

    sync_html_files(updated)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
