import hashlib
import html
import json
import math
import re
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "progress.json"
README_FILE = ROOT / "README.md"
PROGRESS_DIR = ROOT / "assets" / "progress"

START_MARKER = "<!-- PROGRESS:START -->"
END_MARKER = "<!-- PROGRESS:END -->"

DEFAULT_PROGRESS_COLOR = "#ff0033"
TRACK_COLOR = "#30363d"
BAR_HEIGHT = 10

PROJECT_TYPES = {
    "video": "Video",
    "episode": "Episode",
    "movie": "Movie",
    "documentary": "Documentary",
    "other": "Other",
}

STATUS_EMOJI = {
    "COMPLETED": "\u2705",
    "NOT STARTED": "\u26aa",
    "IN PROGRESS": "\U0001F534",
}

STATUS_LABELS = {
    "completed": "COMPLETED",
    "not_started": "NOT STARTED",
    "in_progress": "IN PROGRESS",
    "on_hold": "ON HOLD",
    "pending": "PENDING",
}

# Files generated during this run (used to clean up orphaned assets)
GENERATED = set()


def load_config():
    if not DATA_FILE.exists():
        raise FileNotFoundError("progress.json was not found.")

    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def validate_url(url, field_name):
    if not isinstance(url, str) or not url.strip():
        raise ValueError(f"{field_name} must be a valid URL.")

    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid URL in {field_name}: {url}")

    return url


def get_video_id(url):
    parsed = urlparse(url)
    host = parsed.netloc.lower().split(":")[0]

    if host in ("youtu.be", "www.youtu.be"):
        video_id = parsed.path.strip("/").split("/")[0]

    elif host in (
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
    ):
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [""])[0]
        else:
            match = re.match(
                r"^/(?:shorts|embed|live)/([^/?]+)",
                parsed.path
            )
            video_id = match.group(1) if match else ""

    else:
        video_id = ""

    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError(f"Invalid YouTube URL: {url}")

    return video_id


def youtube_thumbnail(video_id):
    """Prefer the clean 16:9 maxres image; fall back to mqdefault
    (also 16:9). hqdefault is 4:3 and shows black bars."""
    maxres = f"https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg"

    try:
        request = Request(maxres, method="HEAD")
        with urlopen(request, timeout=10) as response:
            if response.status == 200:
                return maxres
    except Exception:
        pass

    return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"


def format_time(seconds):
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    if hours:
        return f"{hours:02}:{minutes:02}:{seconds:02}"

    return f"{minutes:02}:{seconds:02}"


def pill_width(text, extra=0):
    return len(text) * 7.4 + 20 + extra


def make_card_svg(filename, title, badges, status, percentage,
                  percent_text, color, current, duration,
                  show_percentage, show_timestamps):
    """One SVG card: background panel, glowing title, pill badges and
    the progress section (heading, bar, times).

    Sizes are percentages (no viewBox), so the bar keeps its real pixel
    height at any width. GitHub strips width="100%" from HTML tables, so
    alignment is done here. Colors adapt to light/dark.
    Returns the SVG's pixel height.
    """
    PROGRESS_DIR.mkdir(parents=True, exist_ok=True)

    radius = BAR_HEIGHT // 2
    prog_y = 108
    inner_h = 68 if show_timestamps else 46
    height = prog_y + inner_h + 16

    # --- title (shrinks for long titles) ---
    safe_title = html.escape(title)
    title_size = 26 if len(title) <= 20 else max(16, 26 * 20 / len(title))

    # --- pill badges, centered as a group ---
    status_colors = {
        "COMPLETED": "#2ea043",
        "NOT STARTED": "#8b949e",
        "IN PROGRESS": color,
        "ON HOLD": "#d29922",
        "PENDING": "#388bfd",
    }
    pills = []
    gap = 6
    x = 0
    for label in badges:
        w = pill_width(label)
        pills.append(
            f'<rect class="pill" x="{x}" width="{w:.0f}" height="22" rx="11"/>'
            f'<text class="badge" x="{x + w / 2:.1f}" y="15" '
            f'text-anchor="middle">{html.escape(label)}</text>'
        )
        x += w + gap

    w = pill_width(status, extra=14)
    pills.append(
        f'<rect class="pill" x="{x}" width="{w:.0f}" height="22" rx="11"/>'
        f'<circle cx="{x + 13}" cy="11" r="4" fill="{status_colors[status]}"/>'
        f'<text class="badge" x="{x + 24}" y="15">{status}</text>'
    )
    total_w = x + w
    # Shrink the row if it would not fit on a narrow phone.
    fit = min(1.0, 280 / total_w)
    pills_svg = "\n      ".join(pills)

    # --- progress section (same layout as before) ---
    pct = (
        f'<text class="pct" x="100%" y="19" text-anchor="end" '
        f'fill="{color}" stroke="{color}" stroke-width="0.5" '
        f'stroke-linejoin="round">{percent_text}%</text>'
        if show_percentage
        else ""
    )

    footer = ""
    if show_timestamps:
        remaining = duration - current
        footer = f'''
    <text class="small" y="62"><tspan class="value">{format_time(current)}</tspan> completed</text>
    <text class="small" x="50%" y="62" text-anchor="middle"><tspan class="value">{format_time(remaining)}</tspan> remaining</text>
    <text class="small" x="100%" y="62" text-anchor="end"><tspan class="value">{format_time(duration)}</tspan> total</text>'''

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg"
    width="100%" height="{height}">
  <title>{safe_title}: subtitle progress {percent_text}%</title>
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop class="bg1" offset="0"/>
      <stop class="bg2" offset="1"/>
    </linearGradient>
    <linearGradient id="tg" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="{color}"/>
      <stop offset="1" stop-color="#ff8a4c"/>
    </linearGradient>
    <filter id="glow" x="-20%" y="-60%" width="140%" height="220%">
      <feGaussianBlur in="SourceGraphic" stdDeviation="5" result="b"/>
      <feColorMatrix in="b" type="matrix"
        values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 0.5 0" result="g"/>
      <feMerge><feMergeNode in="g"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
  </defs>
  <style>
    text {{ font-family: -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Helvetica, Arial, sans-serif; }}
    .bg1 {{ stop-color: #ffffff; }}
    .bg2 {{ stop-color: #f3f5f8; }}
    .panel {{ fill: url(#bg); stroke: #d0d7de; }}
    .divider {{ stroke: #d0d7de; }}
    .title {{ font-weight: 700; letter-spacing: 0.5px; }}
    .pill {{ fill: #ffffff; stroke: #d0d7de; }}
    .badge {{ font-size: 10px; font-weight: 600; letter-spacing: 0.8px; fill: #57606a; }}
    .label {{ font-size: 11px; font-weight: 600; letter-spacing: 1.2px; fill: #57606a; }}
    .pct   {{ font-size: 20px; font-weight: 700; }}
    .small {{ font-size: 12px; fill: #57606a; }}
    .value {{ font-weight: 600; fill: #1f2328; }}
    .track {{ fill: #d0d7de; }}
    @media (prefers-color-scheme: dark) {{
      .bg1 {{ stop-color: #161b22; }}
      .bg2 {{ stop-color: #0d1117; }}
      .panel {{ stroke: #30363d; }}
      .divider {{ stroke: #30363d; }}
      .pill {{ fill: #21262d; stroke: #30363d; }}
      .badge, .label, .small {{ fill: #8b949e; }}
      .value {{ fill: #e6edf3; }}
      .track {{ fill: {TRACK_COLOR}; }}
    }}
  </style>

  <rect class="panel" x="0" y="0" width="100%" height="{height}" rx="12" stroke-width="2"/>

  <text class="title" x="50%" y="46" text-anchor="middle"
        font-size="{title_size:.0f}" fill="url(#tg)" stroke="url(#tg)"
        stroke-width="0.7" stroke-linejoin="round" filter="url(#glow)">{safe_title}</text>

  <svg x="50%" y="62" width="1" height="22" overflow="visible">
    <g transform="translate({-total_w * fit / 2:.1f} 0) scale({fit:.3f})">
      {pills_svg}
    </g>
  </svg>

  <line class="divider" x1="4%" x2="96%" y1="98" y2="98"/>

  <svg x="4%" y="{prog_y}" width="92%" height="{inner_h}" overflow="visible">
    <text class="label" y="17">SUBTITLE PROGRESS</text>
    {pct}
    <rect class="track" y="30" width="100%" height="{BAR_HEIGHT}" rx="{radius}"/>
    <rect y="30" width="{percentage:.2f}%" height="{BAR_HEIGHT}" rx="{radius}" fill="{color}"/>{footer}
  </svg>
</svg>'''

    (PROGRESS_DIR / filename).write_text(svg, encoding="utf-8")
    GENERATED.add(filename)
    return height


def make_placeholder_svg(filename, title):
    PROGRESS_DIR.mkdir(parents=True, exist_ok=True)

    safe_title = html.escape(title)

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg"
    width="1200" height="675" viewBox="0 0 1200 675">
  <rect width="1200" height="675" fill="#161b22"/>
  <text x="600" y="338" text-anchor="middle"
        dominant-baseline="middle"
        fill="#8b949e" font-size="42"
        font-family="Arial, sans-serif">
    {safe_title}
  </text>
</svg>'''

    (PROGRESS_DIR / filename).write_text(svg, encoding="utf-8")
    GENERATED.add(filename)


def resolve_thumbnail(project):
    thumbnail = project.get("thumbnail")
    source = project.get("source", {})

    if not isinstance(source, dict):
        raise ValueError("Project source must be an object.")

    platform = source.get("platform", "").lower()
    source_url = source.get("url")

    if source_url:
        validate_url(source_url, "source.url")

    if thumbnail is None:
        thumbnail = {}

    if not isinstance(thumbnail, dict):
        raise ValueError("Project thumbnail must be an object.")

    thumbnail_type = thumbnail.get("type", "auto")

    if thumbnail_type == "youtube" or (
        thumbnail_type == "auto" and platform == "youtube"
    ):
        if not source_url:
            raise ValueError("YouTube thumbnails require source.url.")

        return youtube_thumbnail(get_video_id(source_url))

    if thumbnail_type == "custom":
        return validate_url(thumbnail.get("url"), "thumbnail.url")

    if thumbnail_type == "auto":
        filename = f"{project['id']}-thumbnail.svg"
        make_placeholder_svg(filename, project["title"])
        return f"assets/progress/{filename}"

    raise ValueError(f"Unsupported thumbnail type: {thumbnail_type}")


def validate_project(project, used_ids):
    if not isinstance(project, dict):
        raise ValueError("Every project must be an object.")

    project_id = project.get("id")

    if not isinstance(project_id, str) or not re.fullmatch(
        r"[a-z0-9][a-z0-9_-]*", project_id
    ):
        raise ValueError(
            "Every project needs a lowercase ID using letters, "
            "numbers, hyphens, or underscores."
        )

    if project_id in used_ids:
        raise ValueError(f"Duplicate project ID: {project_id}")

    used_ids.add(project_id)

    title = project.get("title")

    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"Project {project_id} needs a title.")

    project_type = project.get("type", "other")

    if project_type not in PROJECT_TYPES:
        raise ValueError(f"Unsupported project type: {project_type}")

    progress = project.get("progress")

    if not isinstance(progress, dict):
        raise ValueError(f"Project {project_id} needs a progress object.")

    current = progress.get("current")
    duration = progress.get("duration")

    if (
        isinstance(current, bool)
        or not isinstance(current, int)
        or isinstance(duration, bool)
        or not isinstance(duration, int)
    ):
        raise ValueError(
            f"Project {project_id}: progress values must be integers."
        )

    if duration <= 0:
        raise ValueError(f"Project {project_id}: duration must be positive.")

    if current < 0 or current > duration:
        raise ValueError(
            f"Project {project_id}: current must be between 0 and duration."
        )

    status = project.get("status")

    if status not in (None, *STATUS_LABELS):
        raise ValueError(f"Project {project_id}: unsupported status.")

    if status == "completed" and current != duration:
        raise ValueError(
            f"Project {project_id}: completed projects must have "
            "current equal to duration."
        )

    if status == "not_started" and current != 0:
        raise ValueError(
            f"Project {project_id}: not_started projects must "
            "have current set to 0."
        )

    languages = project.get("languages", [])

    if (
        not isinstance(languages, list)
        or not all(isinstance(item, str) for item in languages)
    ):
        raise ValueError(
            f"Project {project_id}: languages must be a list of strings."
        )


def calculate_progress(project):
    progress = project["progress"]
    current = progress["current"]
    duration = progress["duration"]

    if project.get("status") == "completed" or current == duration:
        return 100.0

    return current / duration * 100


def display_percentage(percentage):
    """Round DOWN to one decimal so 99.96% never shows as 100.0%."""
    if percentage >= 100:
        return "100"

    return f"{math.floor(percentage * 10) / 10:.1f}"


def resolve_status(project, current, duration):
    status = project.get("status")

    if status:
        return STATUS_LABELS[status]

    if current == duration:
        return STATUS_LABELS["completed"]
    if current == 0:
        return STATUS_LABELS["not_started"]

    return STATUS_LABELS["in_progress"]


def build_project(project, color, settings):
    raw_title = project["title"]
    title = html.escape(raw_title)
    project_id = project["id"]

    project_type = PROJECT_TYPES[project.get("type", "other")]
    raw_subtitle = project.get("subtitle", "")

    languages = project.get("languages", [])
    language_text = ", ".join(languages)

    progress = project["progress"]
    current = progress["current"]
    duration = progress["duration"]

    percentage = calculate_progress(project)
    percent_text = display_percentage(percentage)
    status = resolve_status(project, current, duration)
    if status == "ON HOLD":
        color = "#d29922"

    thumbnail = resolve_thumbnail(project)
    source_url = project.get("source", {}).get("url")

    img_tag = (
        f'<img src="{html.escape(thumbnail, quote=True)}" '
        f'width="100%" alt="{title} thumbnail">'
    )

    thumbnail_html = (
        f'<a href="{html.escape(source_url, quote=True)}">{img_tag}</a>'
        if source_url
        else img_tag
    )

    # Badges. Skip the type badge when the subtitle already starts with it
    # (e.g. type "Episode" + subtitle "Episode 01" -> only "EPISODE 01").
    badges = []

    if not raw_subtitle.lower().startswith(project_type.lower()):
        badges.append(project_type.upper())

    badges.extend([raw_subtitle.upper(), language_text.upper()])
    badges = [item for item in badges if item]

    svg_filename = f"{project_id}-progress.svg"

    card_height = make_card_svg(
        svg_filename,
        raw_title,
        badges,
        status,
        percentage,
        percent_text,
        color,
        current,
        duration,
        settings.get("show_percentage", True),
        settings.get("show_timestamps", True),
    )

    alt_text = html.escape(
        f"{raw_title} {raw_subtitle}".strip()
        + f" subtitles: {percent_text}% complete, "
        + f"{format_time(current)} of {format_time(duration)}",
        quote=True,
    )

    # ?v= is a hash of the SVG itself, so GitHub's image cache refreshes
    # whenever the card changes (progress OR design), and only then.
    cache_bust = hashlib.sha1(
        (PROGRESS_DIR / svg_filename).read_bytes()
    ).hexdigest()[:8]

    card_img = (
        f'<img src="assets/progress/{svg_filename}?v={cache_bust}" '
        f'width="100%" height="{card_height}" alt="{alt_text}">'
    )

    card_html = (
        f'<a href="{html.escape(source_url, quote=True)}">{card_img}</a>'
        if source_url
        else card_img
    )

    updated = project.get("updated")
    note = "Progress follows the latest subtitle timestamp against the video's total length."

    if updated:
        note = f"🕒 Updated {html.escape(str(updated))} &nbsp;·&nbsp; " + note
    else:
        note = "ℹ️ " + note

    status_note = project.get("status_note")

    if status_note:
        icon = "⏸️" if status == "ON HOLD" else "📌"
        note = f"{icon} <b>{html.escape(str(status_note))}</b><br>" + note

    return f'''<div>
{thumbnail_html}

<p align="center">{card_html}</p>

<p align="center"><sub><i>{note}</i></sub></p>
</div>'''


def cleanup_orphans():
    """Remove generated SVGs for projects that no longer exist."""
    if not PROGRESS_DIR.exists():
        return

    for path in PROGRESS_DIR.glob("*.svg"):
        is_generated_type = path.name.endswith(
            ("-progress.svg", "-thumbnail.svg")
        )

        if is_generated_type and path.name not in GENERATED:
            path.unlink()
            print(f"Removed orphaned asset: {path.name}")


def render_readme(projects, color, settings):
    entries = []
    used_ids = set()

    for project in projects:
        validate_project(project, used_ids)
        entries.append(build_project(project, color, settings))

    if not entries:
        return "_No projects currently listed._"

    return "\n\n---\n\n".join(entries)


def main():
    data = load_config()

    if data.get("version") != 2:
        raise ValueError(
            "Unsupported progress.json version. Expected version 2."
        )

    projects = data.get("projects", [])

    if not isinstance(projects, list):
        raise ValueError("'projects' must be a list.")

    settings = data.get("settings", {})

    color = settings.get("progress_color", DEFAULT_PROGRESS_COLOR)

    if not isinstance(color, str) or not re.fullmatch(
        r"#[0-9a-fA-F]{6}", color
    ):
        raise ValueError("Invalid progress_color. Use a hex color.")

    dashboard = render_readme(projects, color, settings)
    cleanup_orphans()

    readme = README_FILE.read_text(encoding="utf-8")

    if (
        readme.count(START_MARKER) != 1
        or readme.count(END_MARKER) != 1
    ):
        raise ValueError(
            "README must contain exactly one pair of progress markers."
        )

    before, remainder = readme.split(START_MARKER, 1)
    _, after = remainder.split(END_MARKER, 1)

    updated = (
        before + START_MARKER + "\n\n" + dashboard + "\n\n" + END_MARKER + after
    )

    README_FILE.write_text(updated, encoding="utf-8")

    print(f"Updated dashboard with {len(projects)} project(s).")


if __name__ == "__main__":
    main()
