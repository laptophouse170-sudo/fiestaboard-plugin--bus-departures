"""Next three buses from one stop, using TransportAPI."""

import time
from datetime import datetime
from typing import Any, Dict, List
from zoneinfo import ZoneInfo

import requests

from src.plugins.base import PluginBase, PluginResult

URL = "https://transportapi.com/v3/uk/bus/stop/{}/live.json"
DAILY_LIMIT = 30


def _now() -> datetime:
    return datetime.now(ZoneInfo("Europe/London"))


class BusDeparturesPlugin(PluginBase):
    # Shared between instances so a settings reload does not reset the count.
    _cache: Dict[str, Any] = {"day": None, "calls": 0, "at": 0, "stop": None, "buses": [], "error": None}

    @property
    def plugin_id(self) -> str:
        return "bus_departures"

    def validate_config(self, config: Dict[str, Any]) -> List[str]:
        return [f"{k} is required" for k in ("app_id", "app_key", "stop_code") if not str(config.get(k, "")).strip()]

    def fetch_data(self) -> PluginResult:
        errors = self.validate_config(self.config)
        if errors:
            return PluginResult(available=False, error=", ".join(errors))

        c, now = self._cache, _now()
        stop = self.config["stop_code"].strip()
        start = self.config.get("start_time") or "07:00"
        end = self.config.get("end_time") or "09:00"
        clock = now.strftime("%H:%M")
        if not start <= clock < end:
            return self._result([], f"BUSES FROM {start}")

        if c["day"] != now.date():
            c.update(day=now.date(), calls=0, at=0)
        if c["stop"] != stop:
            c.update(stop=stop, at=0, buses=[], error=None)

        interval = max(int(self.config.get("check_minutes") or 5), 1) * 60
        if time.time() - c["at"] >= interval and c["calls"] < DAILY_LIMIT:
            c["at"] = time.time()
            c["calls"] += 1
            try:
                r = requests.get(URL.format(stop), timeout=10, params={
                    "app_id": self.config["app_id"].strip(),
                    "app_key": self.config["app_key"].strip(),
                    "group": "no", "nextbuses": "yes"})
                r.raise_for_status()
                c["buses"] = r.json().get("departures", {}).get("all", [])
                c["error"] = None
            except requests.HTTPError as e:
                # Never show the exception text: it contains the key.
                c["error"] = f"TransportAPI error {e.response.status_code}"
            except (requests.RequestException, ValueError):
                c["error"] = "Cannot reach TransportAPI"
        if c["error"]:
            return PluginResult(available=False, error=c["error"])

        lines = []
        for bus in c["buses"]:
            due = bus.get("best_departure_estimate") or bus.get("expected_departure_time") or bus.get("aimed_departure_time")
            day = bus.get("expected_departure_date") or bus.get("date") or str(now.date())
            if not due or (day, due) < (str(now.date()), clock):
                continue
            text = f"{bus.get('line_name') or bus.get('line', '')} {due.replace(':', '')} {bus.get('direction', '')}"
            lines.append(text[:15].rstrip())
        return self._result(lines[:3], "NO BUSES LISTED")

    def _result(self, buses: List[str], empty: str) -> PluginResult:
        lines = buses or [empty]
        lines = lines + [""] * (3 - len(lines))
        data = {f"bus_{i + 1}": lines[i] for i in range(3)}
        return PluginResult(available=True, data=data, formatted_lines=lines)


Plugin = BusDeparturesPlugin
