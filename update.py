#!/usr/bin/env python3
"""Fetch Spot Huashan Cinema weekly schedule and generate RFC 5545 ICS."""

from __future__ import annotations

import hashlib
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import List, Optional, Tuple

SCHEDULE_URL = "https://www.spot-hs.org.tw/movie/schedule.html"
OUTPUT_PATH = Path(__file__).resolve().parent / "docs" / "spot-huashan.ics"
USER_AGENT = (
    "Mozilla/5.0 (compatible; spot-huashan-ics/1.0; "
    "+https://github.com/9froom/spot-huashan-ics)"
)
FETCH_TIMEOUT = 30
DEFAULT_DURATION_MIN = 120
LOCATION = "光點華山電影館"
TZID = "Asia/Taipei"

DATE_ID_RE = re.compile(r"^\d{8}$")
TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")
DURATION_RE = re.compile(r"\d+")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


@dataclass(frozen=True)
class Screening:
    date_id: str
    time_str: str
    hall: str
    title: str
    orig_title: str
    duration_min: int
    duration_estimated: bool
    subtitle: str
    rating: str
    start_dt: datetime
    end_dt: datetime

    @property
    def uid(self) -> str:
        raw = f"{self.date_id}|{self.time_str}|{self.hall}|{self.title}"
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
        return f"{digest}@spot-huashan-ics"


def clean_cell_lines(fragments: List[str]) -> List[str]:
    text = "".join(fragments).replace("\r\n", "\n").replace("\r", "\n")
    lines: List[str] = []
    for raw_line in text.split("\n"):
        cleaned = re.sub(r"[ \t\xa0]+", " ", raw_line).strip()
        if cleaned:
            lines.append(cleaned)
    return lines


class ScheduleParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.table_depth = 0
        self.saw_hall1_banner = False
        self.saw_hall2_banner = False
        self.active_date_table: Optional[dict] = None
        self.current_row: Optional[List[List[str]]] = None
        self.current_cell: Optional[List[str]] = None
        self.date_tables: List[dict] = []

    def _flush_cell(self) -> None:
        if self.current_cell is not None and self.current_row is not None:
            self.current_row.append(clean_cell_lines(self.current_cell))
            self.current_cell = None

    def _flush_row(self) -> None:
        self._flush_cell()
        if self.current_row is not None and self.active_date_table is not None:
            if self.current_row:
                self.active_date_table["rows"].append(self.current_row)
            self.current_row = None

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        tag = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if tag == "img":
            alt = attr_map.get("alt", "").strip()
            if "一廳" in alt:
                self.saw_hall1_banner = True
            if "二廳" in alt:
                self.saw_hall2_banner = True
            return

        if tag == "table":
            self.table_depth += 1
            if self.active_date_table is None:
                table_id = attr_map.get("id", "").strip()
                if DATE_ID_RE.fullmatch(table_id):
                    self.active_date_table = {
                        "date_id": table_id,
                        "depth": self.table_depth,
                        "rows": [],
                        "saw_hall1": self.saw_hall1_banner,
                        "saw_hall2": self.saw_hall2_banner,
                    }
                    self.saw_hall1_banner = False
                    self.saw_hall2_banner = False
            return

        if self.active_date_table is None:
            return

        if tag == "tr":
            self._flush_row()
            self.current_row = []
        elif tag in ("td", "th"):
            if self.current_row is None:
                self.current_row = []
            self._flush_cell()
            self.current_cell = []
        elif tag in ("br", "p", "div") and self.current_cell is not None:
            self.current_cell.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()

        if self.active_date_table is not None:
            if tag in ("td", "th"):
                self._flush_cell()
            elif tag == "tr":
                self._flush_row()
            elif tag == "table" and self.table_depth == self.active_date_table["depth"]:
                self._flush_row()
                self.date_tables.append(self.active_date_table)
                self.active_date_table = None

        if tag == "table" and self.table_depth > 0:
            self.table_depth -= 1

    def handle_data(self, data: str) -> None:
        if self.current_cell is not None:
            self.current_cell.append(data)


def fetch_html(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as resp:
        raw = resp.read()
    return raw.decode("utf-8", errors="replace")


def parse_title_cell(lines: List[str]) -> Tuple[str, str]:
    if not lines:
        return "", ""
    cjk_index = next((idx for idx, line in enumerate(lines) if CJK_RE.search(line)), None)
    if cjk_index is not None:
        title = lines[cjk_index]
        others = [line for idx, line in enumerate(lines) if idx != cjk_index]
        orig_title = " / ".join(others)
        return title, orig_title
    title = lines[0]
    orig_title = " / ".join(lines[1:])
    return title, orig_title


def parse_schedule(html: str) -> List[Screening]:
    parser = ScheduleParser()
    parser.feed(html)
    parser.close()

    screenings: List[Screening] = []
    seen_uids = set()
    current_hall = "1廳"
    prev_date_id: Optional[str] = None

    for idx, tbl in enumerate(parser.date_tables):
        date_id = tbl["date_id"]
        try:
            base_date = datetime.strptime(date_id, "%Y%m%d")
        except ValueError:
            continue

        if idx == 0:
            if tbl["saw_hall2"] and not tbl["saw_hall1"]:
                current_hall = "2廳"
            else:
                current_hall = "1廳"
        elif current_hall == "1廳":
            if (prev_date_id is not None and date_id <= prev_date_id) or (
                tbl["saw_hall2"] and not tbl["saw_hall1"]
            ):
                current_hall = "2廳"

        prev_date_id = date_id

        for row in tbl["rows"]:
            time_idx = None
            time_match = None
            for cell_idx, cell_lines in enumerate(row):
                cell_text = " ".join(cell_lines).strip()
                m = TIME_RE.fullmatch(cell_text)
                if m:
                    time_idx = cell_idx
                    time_match = m
                    break

            if time_idx is None or time_match is None:
                continue

            hour = int(time_match.group(1))
            minute = int(time_match.group(2))
            if minute >= 60 or hour > 30:
                continue

            time_str = f"{hour:02d}:{minute:02d}"
            title_lines = row[time_idx + 1] if time_idx + 1 < len(row) else []
            title, orig_title = parse_title_cell(title_lines)
            if not title:
                continue

            duration_text = (
                " ".join(row[time_idx + 2]).strip() if time_idx + 2 < len(row) else ""
            )
            dur_match = DURATION_RE.search(duration_text)
            if dur_match and int(dur_match.group(0)) > 0:
                duration_min = int(dur_match.group(0))
                duration_estimated = False
            else:
                duration_min = DEFAULT_DURATION_MIN
                duration_estimated = True

            subtitle = (
                " ".join(row[time_idx + 3]).strip() if time_idx + 3 < len(row) else ""
            )
            rating = (
                " ".join(row[time_idx + 4]).strip() if time_idx + 4 < len(row) else ""
            )

            start_dt = base_date + timedelta(hours=hour, minutes=minute)
            end_dt = start_dt + timedelta(minutes=duration_min)

            screening = Screening(
                date_id=date_id,
                time_str=time_str,
                hall=current_hall,
                title=title,
                orig_title=orig_title,
                duration_min=duration_min,
                duration_estimated=duration_estimated,
                subtitle=subtitle,
                rating=rating,
                start_dt=start_dt,
                end_dt=end_dt,
            )

            if screening.uid not in seen_uids:
                seen_uids.add(screening.uid)
                screenings.append(screening)

    screenings.sort(key=lambda s: (s.start_dt, s.hall, s.title))
    return screenings


def escape_ics_text(text: str) -> str:
    text = text.replace("\\", "\\\\")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace(";", r"\;")
    text = text.replace(",", r"\,")
    text = text.replace("\n", r"\n")
    return text


def fold_ics_line(line: str, max_octets: int = 75) -> str:
    if len(line.encode("utf-8")) <= max_octets:
        return line

    parts: List[str] = []
    current: List[str] = []
    current_octets = 0

    for ch in line:
        ch_octets = len(ch.encode("utf-8"))
        if current and current_octets + ch_octets > max_octets:
            parts.append("".join(current))
            current = [" ", ch]
            current_octets = 1 + ch_octets
        else:
            current.append(ch)
            current_octets += ch_octets

    if current:
        parts.append("".join(current))

    return "\r\n".join(parts)


def build_description(s: Screening) -> str:
    lines: List[str] = []
    if s.orig_title:
        lines.append(f"原片名：{s.orig_title}")
    if s.duration_estimated:
        lines.append(f"片長：未提供（預設 {s.duration_min} 分鐘）")
    else:
        lines.append(f"片長：{s.duration_min} 分鐘")
    if s.subtitle:
        lines.append(f"字幕：{s.subtitle}")
    if s.rating:
        lines.append(f"分級：{s.rating}")
    return "\n".join(lines)


def generate_ics(screenings: List[Screening], dtstamp: str) -> str:
    raw_lines: List[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//9froom//spot-huashan-ics//ZH",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:光點華山場次",
        f"X-WR-TIMEZONE:{TZID}",
        "REFRESH-INTERVAL;VALUE=DURATION:PT6H",
        "X-PUBLISHED-TTL:PT6H",
        "BEGIN:VTIMEZONE",
        f"TZID:{TZID}",
        f"X-LIC-LOCATION:{TZID}",
        "BEGIN:STANDARD",
        "TZOFFSETFROM:+0800",
        "TZOFFSETTO:+0800",
        "TZNAME:CST",
        "DTSTART:19700101T000000",
        "END:STANDARD",
        "END:VTIMEZONE",
    ]

    for s in screenings:
        summary = f"{s.title}（{s.hall}）"
        description = build_description(s)
        raw_lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{s.uid}",
                f"DTSTAMP:{dtstamp}",
                f"DTSTART;TZID={TZID}:{s.start_dt.strftime('%Y%m%dT%H%M%S')}",
                f"DTEND;TZID={TZID}:{s.end_dt.strftime('%Y%m%dT%H%M%S')}",
                f"SUMMARY:{escape_ics_text(summary)}",
                f"LOCATION:{escape_ics_text(LOCATION)}",
                f"DESCRIPTION:{escape_ics_text(description)}",
                "TRANSP:TRANSPARENT",
                "END:VEVENT",
            ]
        )

    raw_lines.append("END:VCALENDAR")
    folded = [fold_ics_line(line) for line in raw_lines]
    return "\r\n".join(folded) + "\r\n"


def normalize_for_diff(ics_content: str) -> str:
    return re.sub(r"^DTSTAMP:[^\r\n]+\r?\n", "", ics_content, flags=re.MULTILINE)


def write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".spot-huashan-", suffix=".ics", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(content)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def main() -> int:
    try:
        html = fetch_html(SCHEDULE_URL)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"Error: failed to fetch {SCHEDULE_URL}: {exc}", file=sys.stderr)
        return 1

    screenings = parse_schedule(html)
    if not screenings:
        print("Error: parsed 0 screenings; keeping existing ICS file.", file=sys.stderr)
        return 1

    dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    new_ics = generate_ics(screenings, dtstamp)

    dates = sorted({s.date_id for s in screenings})
    hall1_count = sum(1 for s in screenings if s.hall == "1廳")
    hall2_count = sum(1 for s in screenings if s.hall == "2廳")

    if OUTPUT_PATH.exists():
        existing_ics = OUTPUT_PATH.read_text(encoding="utf-8")
        if normalize_for_diff(existing_ics) == normalize_for_diff(new_ics):
            print(
                f"Unchanged: {len(screenings)} screenings "
                f"({dates[0]}–{dates[-1]}, 1廳: {hall1_count}, 2廳: {hall2_count})."
            )
            return 0

    write_atomic(OUTPUT_PATH, new_ics)
    print(
        f"Updated {OUTPUT_PATH}: {len(screenings)} screenings "
        f"({dates[0]}–{dates[-1]}, 1廳: {hall1_count}, 2廳: {hall2_count})."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
