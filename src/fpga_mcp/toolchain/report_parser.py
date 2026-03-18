from __future__ import annotations

import re
from pathlib import Path

from .models import ResourceUsage, TimingSummary, UtilizationSummary, normalize_path

_TIMING_VALUE_PATTERNS = {
    "wns": re.compile(r"\bWNS(?:\(ns\))?[:\s|]+(-?\d+(?:\.\d+)?)", re.I),
    "tns": re.compile(r"\bTNS(?:\(ns\))?[:\s|]+(-?\d+(?:\.\d+)?)", re.I),
    "setup_violations": re.compile(
        r"(?:failing endpoints|setup violations|number of failing endpoints)[:\s|]+(\d+)",
        re.I,
    ),
}

_UTILIZATION_ALIASES = {
    "lut": {"slice luts", "clb luts*", "clb luts"},
    "ff": {"slice registers", "clb registers", "registers"},
    "dsp": {"dsp", "dsp48e1s", "dsp48 blocks"},
    "bram_36": {"block ram tile", "ramb36/fifo*", "ramb36"},
    "bram_18": {"ramb18", "ramb18/fifo*", "block ram tile (18k)"},
}

_UTILIZATION_ROW = re.compile(
    r"\|\s*(?P<name>[^|]+?)\s*\|\s*(?P<used>\d+)\s*\|\s*(?P<available>\d+)\s*\|\s*(?P<pct>\d+(?:\.\d+)?)\s*\|"
)


class VivadoReportParser:
    def parse_timing_summary(self, report_path: str) -> TimingSummary:
        text = Path(report_path).read_text(encoding="utf-8")
        return TimingSummary(
            report_path=normalize_path(report_path),
            wns=self._extract_float(text, "wns"),
            tns=self._extract_float(text, "tns"),
            setup_violations=self._extract_int(text, "setup_violations"),
        )

    def parse_utilization_summary(self, report_path: str) -> UtilizationSummary:
        text = Path(report_path).read_text(encoding="utf-8")
        resources: dict[str, ResourceUsage] = {}
        for match in _UTILIZATION_ROW.finditer(text):
            raw_name = match.group("name").strip().lower()
            canonical = self._canonical_resource_name(raw_name)
            if canonical is None:
                continue
            resources[canonical] = ResourceUsage(
                used=int(match.group("used")),
                available=int(match.group("available")),
                utilization_pct=float(match.group("pct")),
            )
        return UtilizationSummary(report_path=normalize_path(report_path), resources=resources)

    def _extract_float(self, text: str, key: str) -> float | None:
        match = _TIMING_VALUE_PATTERNS[key].search(text)
        return float(match.group(1)) if match else None

    def _extract_int(self, text: str, key: str) -> int | None:
        match = _TIMING_VALUE_PATTERNS[key].search(text)
        return int(match.group(1)) if match else None

    def _canonical_resource_name(self, raw_name: str) -> str | None:
        for canonical, aliases in _UTILIZATION_ALIASES.items():
            if raw_name in aliases:
                return canonical
        return None
