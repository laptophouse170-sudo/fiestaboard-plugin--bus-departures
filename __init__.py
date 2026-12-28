"""Two bus services, each from its own stop, using TransportAPI."""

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
    _cache: Dict[str, Any] = {"day": None, "calls": 0, "at": 0, "stops": {}}

    @property
    def plugin_id(self) -> str:
        return "bus_departures"

    def validate_config(self, config: Dict[str, Any]) -> List[str]:
        return [f"{k} is required" for k in ("app_id", "app_key", "stop_1", "route_1", "stop_2", "route_2") if not str(config.get(k, "")).strip()]

    def fetch_data(self) -> PluginResult:
        errors = self.validate_config(self.config)
        if errors:
            return PluginResult(available=False, error=", ".join(errors))

        c, now = self._cache, _now()
        wanted = [(self.config[f"stop_{i}"].strip(), self.config[f"route_{i}"].strip().upper()) for i in (1, 2)]
        wanted = [(stop, [x.strip() for x in route.replace("/", ",").split(",") if x.strip()]) for stop, route in wanted]
        stops = list(dict.fromkeys(stop for stop, _ in wanted))
        start = self.config.get("start_time") or "07:00"
        end = self.config.get("end_time") or "09:00"
        clock = now.strftime("%H:%M")
        if not start <= clock < end:
            blank = {}
            for number, (_, routes) in enumerate(wanted, 1):
                for suffix in ("", "_next"):
                    blank.update({f"service_{number}{suffix}_route": routes[0],
                                  f"service_{number}{suffix}_time": "----", f"service_{number}{suffix}_mins": ""})
            return self._result([f"{routes[0]} ----" for _, routes in wanted], "", blank)

        if c["day"] != now.date():
            c.update(day=now.date(), calls=0, at=0, stops={})
        for stop in stops:
            c["stops"].setdefault(stop, {"at": 0, "buses": [], "error": None})

        # Both stops on the first check, then one stop per check, taking turns.
        due_stops = [s for s in stops if not c["stops"][s]["at"]]
        interval = max(int(self.config.get("check_minutes") or 5), 1) * 60
        if not due_stops and time.time() - c["at"] >= interval:
            due_stops = [min(stops, key=lambda s: c["stops"][s]["at"])]
        for stop in due_stops:
            if c["calls"] < DAILY_LIMIT:
                self._fetch(stop)

        today = (str(now.date()), clock)
        first, later, extra = [], [], {}
        for number, (stop, routes) in enumerate(wanted, 1):
            found = []
            for bus in c["stops"][stop]["buses"]:
                line = str(bus.get("line_name") or bus.get("line") or "")
                due = bus.get("best_departure_estimate") or bus.get("expected_departure_time") or bus.get("aimed_departure_time")
                day = bus.get("expected_departure_date") or bus.get("date") or today[0]
                if line.strip().upper() not in routes or not due or (day, due) < today:
                    continue
                text = f"{line} {due.replace(':', '')}"
                found.append(((day, due), text[:15].rstrip(), line))
            found.sort()
            for n, suffix in ((0, ""), (1, "_next")):
                name = f"service_{number}{suffix}"
                extra.update({f"{name}_route": routes[0], f"{name}_time": "----", f"{name}_mins": ""})
                if len(found) > n:
                    (day, due), _, line = found[n]
                    when = datetime.strptime(f"{day} {due}", "%Y-%m-%d %H:%M").replace(tzinfo=now.tzinfo)
                    extra.update({f"{name}_route": line, f"{name}_time": due.replace(":", ""),
                                  f"{name}_mins": str(int((when - now).total_seconds() // 60))})
            first.append(found[0][:2] if found else (None, f"{routes[0]} ----"))
            later += found[1:]

        # A fixed line for each service, then whichever of the two comes next.
        lines = [item[1] for item in first] + [item[1] for item in sorted(later)[:1]]
        errors = [c["stops"][s]["error"] for s in stops if c["stops"][s]["error"]]
        if errors and not any(c["stops"][s]["buses"] for s in stops):
            return PluginResult(available=False, error=errors[0])
        return self._result(lines, "NO BUSES LISTED", extra)

    def _fetch(self, stop: str) -> None:
        c = self._cache
        entry = c["stops"][stop]
        c["at"] = entry["at"] = time.time()
        c["calls"] += 1
        try:
            r = requests.get(URL.format(stop), timeout=10, params={
                "app_id": self.config["app_id"].strip(),
                "app_key": self.config["app_key"].strip(),
                "group": "no", "nextbuses": "yes", "limit": 20})
            r.raise_for_status()
            entry["buses"] = r.json().get("departures", {}).get("all", [])
            entry["error"] = None
        except requests.HTTPError as e:
            # Never show the exception text: it contains the key.
            entry["error"] = f"TransportAPI error {e.response.status_code}"
        except (requests.RequestException, ValueError):
            entry["error"] = "Cannot reach TransportAPI"

    def _result(self, buses: List[str], empty: str, extra: Dict[str, str] = None) -> PluginResult:
        lines = buses or [empty]
        lines = lines + [""] * (3 - len(lines))
        data = {f"bus_{i + 1}": lines[i] for i in range(3)}
        data.update(extra or {})
        return PluginResult(available=True, data=data, formatted_lines=lines)


Plugin = BusDeparturesPlugin
