"""
Copyright 2024-2026 ChatterMate

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

Reading the export files a row at a time, so a large one never has to fit in
memory.

A CSV is UTF-8 as Respond.io writes it, with or without a byte-order mark.
One saved again by a spreadsheet on Windows is often Windows-1252 instead,
and in a Spanish or other European locale separated by ';' rather than ','.
Both are worked out from the file itself.
"""

import codecs
import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

UTF8 = "utf-8-sig"
# What a spreadsheet on Windows saves in Western Europe and the Americas
LEGACY_ENCODING = "cp1252"
DELIMITERS = ",;\t"
_CHUNK = 1 << 20
# A cell as long as a long email thread, not the csv module's 128 KB default
_MAX_CELL = 16 * 1024 * 1024


@dataclass(frozen=True)
class Row:
    number: int      # the line a person sees it on, counting the header as 1
    values: Dict[str, str]


class InputError(ValueError):
    """The file can't be read as an export at all."""


def detect_encoding(path: Path) -> str:
    """UTF-8 if every byte of the file decodes as it, else Windows-1252."""
    decoder = codecs.getincrementaldecoder(UTF8)()
    try:
        with open(path, "rb") as f:
            while chunk := f.read(_CHUNK):
                decoder.decode(chunk)
            decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return LEGACY_ENCODING
    return UTF8


def _delimiter(header_line: str) -> str:
    """The separator the header row uses most."""
    counts = {d: header_line.count(d) for d in DELIMITERS}
    best = max(counts, key=counts.get)
    return best if counts[best] else ","


def read_csv(path: Path, encoding: Optional[str] = None) -> Tuple[List[str], str, Iterator[Row]]:
    """(headers, encoding used, rows). Rows are read lazily, from the file."""
    path = Path(path)
    if not path.is_file():
        raise InputError(f"{path}: no such file")
    encoding = encoding or detect_encoding(path)
    with open(path, encoding=encoding, newline="") as f:
        header_line = f.readline()
    if not header_line.strip():
        raise InputError(f"{path}: the file is empty")
    delimiter = _delimiter(header_line)
    csv.field_size_limit(_MAX_CELL)
    headers = next(csv.reader([header_line], delimiter=delimiter))
    headers = [h.strip() for h in headers]
    if len(set(headers)) != len(headers):
        raise InputError(f"{path}: two columns have the same header")
    return headers, encoding, _rows(path, encoding, delimiter, headers)


def _rows(path: Path, encoding: str, delimiter: str, headers: List[str]) -> Iterator[Row]:
    with open(path, encoding=encoding, newline="") as f:
        reader = csv.reader(f, delimiter=delimiter)
        next(reader, None)
        for cells in reader:
            if not any(c.strip() for c in cells):
                continue
            values = dict(zip(headers, cells))
            yield Row(number=reader.line_num, values=values)


def read_jsonl(path: Path) -> Iterator[Row]:
    """The records the fetch step wrote, one JSON object per line. A line that
    isn't one comes back with values=None, for the caller to report."""
    path = Path(path)
    if not path.is_file():
        raise InputError(f"{path}: no such file")
    with open(path, encoding="utf-8") as f:
        for number, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                record = None
            yield Row(number=number, values=record if isinstance(record, dict) else None)


def is_jsonl(path: Path) -> bool:
    return Path(path).suffix.lower() in (".jsonl", ".ndjson")
