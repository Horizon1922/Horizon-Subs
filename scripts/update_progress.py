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

STATUS_LABELS = {
    "completed": "COMPLETED",
    "not_started": "NOT STARTED",
    "in_progress": "IN PROGRESS",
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


def make_card_svg(filename, percentage, percent_text, color,
                  current, duration, show_percentage, show_timestamps):
    """One SVG holding the heading, the bar and the time row.

    GitHub strips width="100%" from HTML tables, so alignment is done
    here instead. Sizes are percentages (no viewBox), so the bar keeps
    its real pixel height at any width. Colors adapt to light/dark.
    Returns the SVG's pixel height.
    """
    PROGRESS_DIR.mkdir(parents=True, exist_ok=True)

    bar_y = 30
    height = 72 if show_timestamps else 48
    radius = BAR_HEIGHT // 2

    pct = (
        f'<text class="pct" x="100%" y="19" text-anchor="end" '
        f'fill="{color}">{percent_text}%</text>'
        if show_percentage
        else ""
    )

    footer = ""
    if show_timestamps:
        remaining = duration - current
        footer = f'''
  <text class="small" y="62">
    <tspan class="value">{format_time(current)}</tspan> completed
  </text>
  <text class="small" x="50%" y="62" text-anchor="middle">
    <tspan class="value">{format_time(remaining)}</tspan> remaining
  </text>
  <text class="small" x="100%" y="62" text-anchor="end">
    <tspan class="value">{format_time(duration)}</tspan> total
  </text>'''

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg"
    width="100%" height="{height}">
  <title>Subtitle progress: {percent_text}%</title>
  <style>
    text {{ font-family: -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; }}
    .label {{ font-size: 11px; font-weight: 600; letter-spacing: 1.2px; fill: #57606a; }}
    .pct   {{ font-size: 20px; font-weight: 700; }}
    .small {{ font-size: 12px; fill: #57606a; }}
    .value {{ font-weight: 600; fill: #1f2328; }}
    .track {{ fill: #d0d7de; }}
    @media (prefers-color-scheme: dark) {{
      .label, .small {{ fill: #8b949e; }}
      .value {{ fill: #e6edf3; }}
      .track {{ fill: {TRACK_COLOR}; }}
    }}
  </style>
  <text class="label" y="17">SUBTITLE PROGRESS</text>
  {pct}
  <rect class="track" y="{bar_y}" width="100%" height="{BAR_HEIGHT}" rx="{radius}"/>
  <rect y="{bar_y}" width="{percentage:.2f}%" height="{BAR_HEIGHT}" rx="{radius}"
        fill="{color}"/>{footer}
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

    if status not in (None, "in_progress", "completed", "not_started"):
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

    title_html = (
        f'<a href="{html.escape(source_url, quote=True)}">{title}</a>'
        if source_url
        else title
    )

    # Badges. Skip the type badge when the subtitle already starts with it
    # (e.g. type "Episode" + subtitle "Episode 01" -> only "EPISODE 01").
    badges = []

    if not raw_subtitle.lower().startswith(project_type.lower()):
        badges.append(project_type.upper())

    badges.extend([raw_subtitle.upper(), language_text.upper(), status])

    # Escape exactly once, here.
    badge_html = " ".join(
        f"<kbd>{html.escape(item)}</kbd>" for item in badges if item
    )

    svg_filename = f"{project_id}-progress.svg"

    card_height = make_card_svg(
        svg_filename,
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

    # ?v= changes with the progress so GitHub's image cache refreshes.
    cache_bust = f"{current}-{duration}"

    updated = project.get("updated")
    note = "Progress follows the latest subtitle timestamp against the video's total length."

    if updated:
        note = f"🕒 Updated {html.escape(str(updated))} &nbsp;·&nbsp; " + note
    else:
        note = "ℹ️ " + note

    return f'''<div>
{thumbnail_html}

<h3>{title_html}</h3>

<p>{badge_html}</p>

<img src="assets/progress/{svg_filename}?v={cache_bust}"
     width="100%" height="{card_height}"
     alt="{alt_text}">

<p><sub><i>{note}</i></sub></p>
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
