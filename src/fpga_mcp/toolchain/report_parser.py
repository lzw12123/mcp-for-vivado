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
_TIMING_NUMERIC_TOKEN = re.compile(r"-?\d+(?:\.\d+)?")
_TIMING_SETUP_DETAIL_PATTERN = re.compile(
    r"Setup\s*:\s*(?P<endpoints>\d+)\s+Failing Endpoints,\s+Worst Slack\s+(?P<wns>-?\d+(?:\.\d+)?)ns,\s+Total Violation\s+(?P<tns>-?\d+(?:\.\d+)?)ns",
    re.I,
)

_UTILIZATION_ALIASES = {
    "lut": {"slice luts", "clb luts*", "clb luts"},
    "ff": {"slice registers", "clb registers", "registers"},
    "dsp": {"dsp", "dsps", "dsp48e1s", "dsp48 blocks"},
    "bram_36": {"block ram tile", "ramb36/fifo*", "ramb36"},
    "bram_18": {"ramb18", "ramb18/fifo*", "block ram tile (18k)"},
}

_UTILIZATION_INTEGER_TOKEN = re.compile(r"^\d+(?:,\d+)*$")
_UTILIZATION_PCT_TOKEN = re.compile(r"^(?:<\s*)?\d+(?:\.\d+)?$")


class VivadoReportParser:
    def parse_timing_summary(self, report_path: str) -> TimingSummary:
        text = Path(report_path).read_text(encoding="utf-8")
        table_metrics = self._extract_design_timing_summary_metrics(text)
        setup_metrics = self._extract_setup_detail_metrics(text)
        return TimingSummary(
            report_path=normalize_path(report_path),
            wns=table_metrics["wns"] if table_metrics["wns"] is not None else setup_metrics["wns"] if setup_metrics["wns"] is not None else self._extract_float(text, "wns"),
            tns=table_metrics["tns"] if table_metrics["tns"] is not None else setup_metrics["tns"] if setup_metrics["tns"] is not None else self._extract_float(text, "tns"),
            setup_violations=table_metrics["setup_violations"] if table_metrics["setup_violations"] is not None else setup_metrics["setup_violations"] if setup_metrics["setup_violations"] is not None else self._extract_int(text, "setup_violations"),
        )

    def parse_utilization_summary(self, report_path: str) -> UtilizationSummary:
        text = Path(report_path).read_text(encoding="utf-8")
        resources: dict[str, ResourceUsage] = {}
        for row in self._iter_table_rows(text):
            parsed = self._parse_utilization_row(row)
            if parsed is None:
                continue
            raw_name, used, available, utilization_pct = parsed
            canonical = self._canonical_resource_name(raw_name)
            if canonical is None or canonical in resources:
                continue
            resources[canonical] = ResourceUsage(used=used, available=available, utilization_pct=utilization_pct)
        return UtilizationSummary(report_path=normalize_path(report_path), resources=resources)

    def _extract_float(self, text: str, key: str) -> float | None:
        match = _TIMING_VALUE_PATTERNS[key].search(text)
        return float(match.group(1)) if match else None

    def _extract_int(self, text: str, key: str) -> int | None:
        match = _TIMING_VALUE_PATTERNS[key].search(text)
        return int(match.group(1)) if match else None

    def _extract_design_timing_summary_metrics(self, text: str) -> dict[str, float | int | None]:
        lines = text.splitlines()
        in_design_timing_summary = False
        for index, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("| Design Timing Summary"):
                in_design_timing_summary = True
                continue
            if not in_design_timing_summary:
                continue
            if "WNS(ns)" not in line or "TNS(ns)" not in line or "TNS Failing Endpoints" not in line:
                continue
            for candidate in lines[index + 1 : index + 6]:
                numeric_tokens = _TIMING_NUMERIC_TOKEN.findall(candidate)
                if len(numeric_tokens) < 3:
                    continue
                return {
                    "wns": float(numeric_tokens[0]),
                    "tns": float(numeric_tokens[1]),
                    "setup_violations": int(float(numeric_tokens[2])),
                }
            break
        return {"wns": None, "tns": None, "setup_violations": None}

    def _extract_setup_detail_metrics(self, text: str) -> dict[str, float | int | None]:
        match = _TIMING_SETUP_DETAIL_PATTERN.search(text)
        if match is None:
            return {"wns": None, "tns": None, "setup_violations": None}
        return {
            "wns": float(match.group("wns")),
            "tns": float(match.group("tns")),
            "setup_violations": int(match.group("endpoints")),
        }

    def _iter_table_rows(self, text: str) -> list[list[str]]:
        rows: list[list[str]] = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped.startswith("|") or not stripped.endswith("|"):
                continue
            columns = [column.strip() for column in stripped.split("|")[1:-1]]
            if columns:
                rows.append(columns)
        return rows

    def _parse_utilization_row(self, columns: list[str]) -> tuple[str, int, int, float] | None:
        if len(columns) == 4:
            name, used_token, available_token, pct_token = columns
        elif len(columns) == 6:
            name, used_token, _, _, available_token, pct_token = columns
        else:
            return None

        used = self._parse_utilization_int(used_token)
        available = self._parse_utilization_int(available_token)
        utilization_pct = self._parse_utilization_pct(pct_token)
        if not name or used is None or available is None or utilization_pct is None:
            return None
        return (name.strip().lower(), used, available, utilization_pct)

    def _parse_utilization_int(self, value: str) -> int | None:
        token = value.strip()
        if not _UTILIZATION_INTEGER_TOKEN.match(token):
            return None
        return int(token.replace(",", ""))

    def _parse_utilization_pct(self, value: str) -> float | None:
        token = value.strip()
        if not _UTILIZATION_PCT_TOKEN.match(token):
            return None
        normalized = token.replace("<", "").strip()
        return float(normalized)

    def _canonical_resource_name(self, raw_name: str) -> str | None:
        for canonical, aliases in _UTILIZATION_ALIASES.items():
            if raw_name in aliases:
                return canonical
        return None
