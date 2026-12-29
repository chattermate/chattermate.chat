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

What an import did, counted, with the reason for everything it left out.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, List

# Rows quoted per skip reason, so a bad file doesn't print a line per row
EXAMPLES_PER_REASON = 5


@dataclass
class Tally:
    """One kind of thing (contacts, messages, ...) and what became of each."""
    name: str
    counts: Counter = field(default_factory=Counter)
    skipped: Counter = field(default_factory=Counter)
    examples: Dict[str, List[int]] = field(default_factory=lambda: defaultdict(list))

    def add(self, outcome: str, amount: int = 1) -> None:
        self.counts[outcome] += amount

    def skip(self, reason: str, row: int) -> None:
        self.skipped[reason] += 1
        if len(self.examples[reason]) < EXAMPLES_PER_REASON:
            self.examples[reason].append(row)

    @property
    def total_skipped(self) -> int:
        return sum(self.skipped.values())

    def lines(self) -> List[str]:
        parts = [f"{n} {outcome}" for outcome, n in self.counts.items() if n]
        parts.append(f"{self.total_skipped} skipped")
        out = [f"{self.name}: {', '.join(parts)}"]
        for reason, n in self.skipped.most_common():
            rows = ", ".join(str(r) for r in self.examples[reason])
            more = " ..." if n > len(self.examples[reason]) else ""
            out.append(f"  skipped {n}: {reason} (line {rows}{more})")
        return out


@dataclass
class Report:
    dry_run: bool
    notes: List[str] = field(default_factory=list)
    tallies: Dict[str, Tally] = field(default_factory=dict)

    def tally(self, name: str) -> Tally:
        if name not in self.tallies:
            self.tallies[name] = Tally(name)
        return self.tallies[name]

    def note(self, line: str) -> None:
        self.notes.append(line)

    def render(self) -> str:
        head = "DRY RUN: nothing was saved. This is what the import would do." if self.dry_run \
            else "Import finished."
        body = [line for tally in self.tallies.values() if tally.counts or tally.skipped for line in tally.lines()]
        return "\n".join([head, *self.notes, *body])
