
import html
import json
import re
from pathlib import Path
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "progress.json"
README_FILE = ROOT / "README.md"
PROGRESS_DIR = ROOT / "assets" / "progress"

START_MARKER = "<!-- PROGRESS:START -->"
END_MARKER = "<!-- PROGRESS:END -->"

DEFAULT_PROGRESS_COLOR = "#ff0033"
TRACK_COLOR = "#30363d"

PROJECT_TYPES = {
    "video": "Video",
    "episode": "Episode",
    "movie": "Movie",
    "documentary": "Documentary",
    "other": "Other",
}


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


def format_time(seconds):
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    if hours:
        return f"{hours:02}:{minutes:02}:{seconds:02}"

    return f"{minutes:02}:{seconds:02}"


def make_progress_svg(filename, percentage, color):
    PROGRESS_DIR.mkdir(parents=True, exist_ok=True)

    width = 1200
    height = 8
    fill_width = width * percentage / 100

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg"
    width="{width}" height="{height}" viewBox="0 0 {width} {height}">
      <rect width="{width}" height="{height}" rx="4"
            fill="{TRACK_COLOR}"/>
      <rect width="{fill_width:.2f}" height="{height}" rx="4"
            fill="{color}"/>
    </svg>'''

    (PROGRESS_DIR / filename).write_text(
        svg,
        encoding="utf-8"
    )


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

    (PROGRESS_DIR / filename).write_text(
        svg,
        encoding="utf-8"
    )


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

        video_id = get_video_id(source_url)

        return (
            f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
        )

    if thumbnail_type == "custom":
        url = validate_url(
            thumbnail.get("url"),
            "thumbnail.url"
        )
        return url

    if thumbnail_type == "auto":
        filename = f"{project['id']}-thumbnail.svg"
        make_placeholder_svg(filename, project["title"])
        return f"assets/progress/{filename}"

    raise ValueError(
        f"Unsupported thumbnail type: {thumbnail_type}"
    )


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
        raise ValueError(
            f"Unsupported project type: {project_type}"
        )

    progress = project.get("progress")

    if not isinstance(progress, dict):
        raise ValueError(
            f"Project {project_id} needs a progress object."
        )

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
        raise ValueError(
            f"Project {project_id}: duration must be positive."
        )

    if current < 0 or current > duration:
        raise ValueError(
            f"Project {project_id}: current must be between "
            "0 and duration."
        )

    status = project.get("status")

    if status not in (None, "in_progress", "completed", "not_started"):
        raise ValueError(
            f"Project {project_id}: unsupported status."
        )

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

    if project.get("status") == "completed":
        return 100.0

    return current / duration * 100


def build_project(project, color, settings):
    title = html.escape(project["title"])
    project_id = project["id"]

    project_type = PROJECT_TYPES[project.get("type", "other")]
    subtitle = html.escape(project.get("subtitle", ""))

    languages = project.get("languages", [])
    language_text = ", ".join(languages)

    progress = project["progress"]
    current = progress["current"]
    duration = progress["duration"]

    percentage = calculate_progress(project)

    if project.get("status") == "completed" or current == duration:
        status = "COMPLETED"
    elif current == 0:
        status = "NOT STARTED"
    else:
        status = "IN PROGRESS"

    thumbnail = resolve_thumbnail(project)

    source_url = project.get("source", {}).get("url")

    thumbnail_html = (
        f'<a href="{html.escape(source_url, quote=True)}">'
        f'<img src="{html.escape(thumbnail, quote=True)}" '
        f'width="100%" alt="{title} thumbnail"></a>'
        if source_url
        else (
            f'<img src="{html.escape(thumbnail, quote=True)}" '
            f'width="100%" alt="{title} thumbnail">'
        )
    )

    title_html = (
        f'<a href="{html.escape(source_url, quote=True)}">'
        f'{title}</a>'
        if source_url
        else title
    )

    # Metadata badges
    badges = [
        project_type.upper(),
        subtitle.upper(),
        language_text.upper(),
        status,
    ]

    badge_html = " ".join(
        f"<kbd>{html.escape(item)}</kbd>"
        for item in badges
        if item
    )

    # Progress heading and percentage
    show_percentage = settings.get("show_percentage", True)

    if show_percentage:
        progress_heading = f'''
<table>
  <tr>
    <td><strong>SUBTITLE PROGRESS</strong></td>
    <td align="right"><strong>{percentage:.1f}%</strong></td>
  </tr>
</table>'''
    else:
        progress_heading = '''
<p><strong>SUBTITLE PROGRESS</strong></p>'''

    # Current and total timestamps
    show_timestamps = settings.get("show_timestamps", True)

    if show_timestamps:
        timestamps_html = f'''
<table>
  <tr>
    <td><sub>{format_time(current)} completed</sub></td>
    <td align="right"><sub>{format_time(duration)} total</sub></td>
  </tr>
</table>'''
    else:
        timestamps_html = ""

    # Progress bar
    svg_filename = f"{project_id}-progress.svg"

    make_progress_svg(
        svg_filename,
        percentage,
        color
    )

    return f'''<div>
{thumbnail_html}

<h3>{title_html}</h3>

<p>{badge_html}</p>

{progress_heading}

<img src="assets/progress/{svg_filename}"
     width="100%" height="8"
     alt="{percentage:.1f}% complete">

{timestamps_html}

<p><sub>Progress is calculated using the latest subtitle timestamp relative to the original video's total duration.</sub></p>
</div>'''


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

    color = settings.get(
        "progress_color",
        DEFAULT_PROGRESS_COLOR
    )

    if not isinstance(color, str) or not re.fullmatch(
        r"#[0-9a-fA-F]{6}", color
    ):
        raise ValueError("Invalid progress_color. Use a hex color.")

    dashboard = render_readme(projects, color, settings)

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
        before
        + START_MARKER
        + "\n\n"
        + dashboard
        + "\n\n"
        + END_MARKER
        + after
    )

    README_FILE.write_text(updated, encoding="utf-8")

    print(
        f"Updated dashboard with {len(projects)} project(s)."
    )


if __name__ == "__main__":
    main()
