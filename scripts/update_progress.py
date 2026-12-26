
import json
import re
import html
from pathlib import Path
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "progress.json"
README_FILE = ROOT / "README.md"
PROGRESS_DIR = ROOT / "assets" / "progress"

START_MARKER = "<!-- PROGRESS:START -->"
END_MARKER = "<!-- PROGRESS:END -->"


def parse_time(value):
    parts = [int(part) for part in value.split(":")]

    if len(parts) == 2:
        minutes, seconds = parts
        hours = 0
    elif len(parts) == 3:
        hours, minutes, seconds = parts
    else:
        raise ValueError(f"Invalid timestamp: {value}")

    if minutes >= 60 or seconds >= 60:
        raise ValueError(f"Invalid timestamp: {value}")

    return hours * 3600 + minutes * 60 + seconds


def format_time(seconds):
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    if hours:
        return f"{hours:02}:{minutes:02}:{seconds:02}"

    return f"{minutes:02}:{seconds:02}"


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


def make_slug(value):
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "project"


def make_progress_svg(filename, percentage):
    PROGRESS_DIR.mkdir(parents=True, exist_ok=True)

    width = 600
    height = 24
    fill_width = width * percentage / 100

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg"
    width="{width}" height="{height}" viewBox="0 0 {width} {height}">
      <rect width="{width}" height="{height}" rx="12" fill="#30363d"/>
      <rect width="{fill_width:.2f}" height="{height}" rx="12" fill="#2ea043"/>
    </svg>'''

    (PROGRESS_DIR / filename).write_text(svg, encoding="utf-8")


def build_project(project, index):
    title = html.escape(project["title"])
    episode = html.escape(project.get("episode", ""))
    language = html.escape(project.get("language", ""))
    url = html.escape(project["youtube"], quote=True)

    video_id = get_video_id(project["youtube"])
    duration = parse_time(project["duration"])
    last_timestamp = parse_time(project["last_timestamp"])

    if duration <= 0:
        raise ValueError(f"Duration must be positive: {title}")

    if last_timestamp > duration:
        raise ValueError(f"Last timestamp exceeds duration: {title}")

    percentage = last_timestamp / duration * 100

    if percentage == 100:
        status = "Completed"
    elif percentage == 0:
        status = "Not Started"
    else:
        status = "In Progress"

    slug = make_slug(f"{title}-{episode}-{index}")
    svg_filename = f"{slug}.svg"
    make_progress_svg(svg_filename, percentage)

    thumbnail = (
        f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    )

    details = " · ".join(
        item for item in [episode, language, status] if item
    )

    return f'''<tr>
<td width="240" valign="top">
<a href="{url}">
<img src="{thumbnail}" width="240" alt="{title} thumbnail">
</a>
</td>
<td valign="top">

### [{title}]({url})

{html.escape(details)}

**{percentage:.1f}%**

<img src="assets/progress/{svg_filename}" width="100%" alt="{percentage:.1f}% complete">

{format_time(last_timestamp)} / {format_time(duration)}

[▶ Watch on YouTube]({url})

</td>
</tr>'''


def main():
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    projects = data.get("projects", [])

    entries = []

    for index, project in enumerate(projects, start=1):
        entries.append(build_project(project, index))

    if entries:
        dashboard = (
            '<table>\n'
            + "\n".join(entries)
            + '\n</table>'
        )
    else:
        dashboard = "_No active subtitle projects at the moment._"

    readme = README_FILE.read_text(encoding="utf-8")

    if START_MARKER not in readme or END_MARKER not in readme:
        raise ValueError("README progress markers are missing.")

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
    print(f"Updated dashboard with {len(projects)} project(s).")


if __name__ == "__main__":
    main()
