"""
ChatterMate - Letters of Every Script

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

What a word is made of in every script. Thai and Hindi write vowels, and some
systems write accents, as combining marks: neither str.isalnum() nor a pattern's
\\w counts those, which would cut such words to pieces.
"""

import sys
import unicodedata
from itertools import groupby


def is_combining_mark(char: str) -> bool:
    return unicodedata.category(char).startswith("M")


def is_word_char(char: str) -> bool:
    return char.isalnum() or is_combining_mark(char)


def _mark_ranges() -> str:
    marks = [code for code in range(sys.maxunicode + 1) if is_combining_mark(chr(code))]
    runs = (list(run) for _, run in groupby(enumerate(marks), key=lambda pair: pair[1] - pair[0]))
    return "".join(f"{chr(run[0][1])}-{chr(run[-1][1])}" for run in runs)


# For a pattern's character class, beside \w
COMBINING_MARKS = _mark_ranges()
