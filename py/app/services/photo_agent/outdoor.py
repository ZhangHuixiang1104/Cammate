"""Read-only outdoor tools. Fixed public endpoints, bounded requests, real attribution.

Open-Meteo's public API is used for this non-commercial learning deployment.
Locations must come from this tool session; no model-selected URL is accepted.
"""

import asyncio
from datetime import date, datetime, timedelta, timezone
import json
import logging
import math
import re
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import httpx

GEO = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
WEATHER = {0: "晴", 1: "少云", 2: "多云", 3: "阴", 45: "雾", 48: "冻雾",
           51: "小毛毛雨", 53: "毛毛雨", 55: "强毛毛雨", 56: "冻毛毛雨", 57: "冻毛毛雨",
           61: "小雨", 63: "中雨", 65: "大雨", 66: "冻雨", 67: "冻雨",
           71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒", 80: "阵雨", 81: "阵雨", 82: "强阵雨",
           85: "阵雪", 86: "强阵雪", 95: "雷暴", 96: "雷暴伴冰雹", 99: "雷暴伴冰雹"}


class OutdoorUnavailable(RuntimeError):
    pass


async def _request(url: str, params: dict) -> dict:
    if url not in {GEO, FORECAST}:
        raise ValueError("outdoor endpoint is not allowed")
    try:
        budget = 14 if url == FORECAST else 8
        async with asyncio.timeout(budget + 1), httpx.AsyncClient(timeout=budget, trust_env=False, follow_redirects=False) as client:
            async with client.stream("GET", url, params=params,
                                     headers={"Accept": "application/json", "User-Agent": "CammatePhotoAssistant/1.4"}) as response:
                response.raise_for_status()
                parts, size = [], 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > 256000:
                        raise OutdoorUnavailable("outdoor response too large")
                    parts.append(chunk)
        data = json.loads(b"".join(parts))
        if not isinstance(data, dict) or data.get("error"):
            raise OutdoorUnavailable("invalid outdoor response")
        return data
    except (httpx.HTTPError, ValueError, TimeoutError) as exc:
        logging.getLogger("app.outdoor").warning("outdoor.fetch_failed endpoint=%s kind=%s", "forecast" if url == FORECAST else "geocoding", type(exc).__name__)
        raise OutdoorUnavailable("outdoor data currently unavailable") from exc


def _number(value, low=-1000, high=1000):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
        return None
    return round(value, 2) if low <= value <= high else None


class OutdoorTools:
    def __init__(self):
        self.locations = {}
        self.cache = {}

    async def search_locations(self, query: str, country_code: str = "") -> dict:
        query, country_code = query.strip(), country_code.strip().upper()
        if not 2 <= len(query) <= 80 or (country_code and (len(country_code) != 2 or not country_code.isascii() or not country_code.isalpha())):
            raise ValueError("invalid place query")
        try:
            params = {"name": query, "count": 3, "language": "zh", "format": "json"}
            if country_code:
                params["countryCode"] = country_code
            # Short Chinese names can resolve to same-name villages instead of
            # the intended city (e.g. 青岛 vs 青岛市). Prefer the municipal name,
            # but fall back to the original query if there is no such match.
            candidate = query + "市" if re.fullmatch(r"[\u4e00-\u9fff]{2,5}", query) and query[-1] not in "市县区镇乡" else query
            data = await _request(GEO, {**params, "name": candidate})
            if not data.get("results") and candidate != query:
                data = await _request(GEO, params)
            results = []
            rows = data.get("results", [])
            if not isinstance(rows, list):
                raise OutdoorUnavailable("invalid location list")
            for row in rows[:3]:
                if not isinstance(row, dict):
                    continue
                lat, lon = _number(row.get("latitude"), -90, 90), _number(row.get("longitude"), -180, 180)
                ident = row.get("id")
                if not isinstance(ident, int) or ident < 1 or lat is None or lon is None:
                    continue
                tz = str(row.get("timezone", ""))[:64]
                try:
                    ZoneInfo(tz)
                except (ValueError, ZoneInfoNotFoundError):
                    continue
                item = {"location_id": ident, "name": str(row.get("name", ""))[:80],
                        "region": str(row.get("admin1", ""))[:80], "district": str(row.get("admin2", ""))[:80],
                        "feature_code": str(row.get("feature_code", ""))[:12], "country": str(row.get("country", ""))[:60],
                        "latitude": lat, "longitude": lon, "timezone": tz,
                        "local_today": datetime.now(ZoneInfo(tz)).date().isoformat()}
                self.locations[ident] = item
                results.append(item)
            while len(self.locations) > 12:
                self.locations.pop(next(iter(self.locations)))
            return {"items": results, "source": "Open-Meteo / GeoNames",
                    "note": "城市级地点，不提供景区营业状态或潮汐；有歧义时先确认地区。"}
        except OutdoorUnavailable:
            return {"error": "地点服务暂时不可用，无法确认具体地点；请明确城市，不能猜测坐标。"}

    async def get_shooting_conditions(self, location_id: int, day: str = "") -> dict:
        location = self.locations.get(location_id)
        if location is None:
            raise ValueError("search_locations must supply this location first")
        today = datetime.now(ZoneInfo(location["timezone"])).date()
        selected = date.fromisoformat(day) if day else today
        if not today <= selected <= today + timedelta(days=15):
            return {"error": "日期不在未来16天预报范围内，请调整日期；不提供虚构天气。", "local_today": today.isoformat()}
        cache_key = (location_id, selected.isoformat())
        cached = self.cache.get(cache_key)
        if cached and time.monotonic() - cached[0] < 600:
            return cached[1]
        try:
            data = await _request(FORECAST, {
                "latitude": location["latitude"], "longitude": location["longitude"],
                "timezone": location["timezone"], "start_date": selected.isoformat(), "end_date": selected.isoformat(),
                "daily": "sunrise,sunset,weather_code,precipitation_probability_max,wind_speed_10m_max,temperature_2m_max,temperature_2m_min",
                "hourly": "precipitation_probability,cloud_cover,wind_speed_10m", "wind_speed_unit": "kmh",
            })
            daily = data.get("daily", {})
            if not isinstance(daily, dict) or daily.get("time") != [selected.isoformat()]:
                raise OutdoorUnavailable("forecast date mismatch")
            def first(name):
                values = daily.get(name, [])
                return values[0] if isinstance(values, list) and values else None
            sunrise, sunset = first("sunrise"), first("sunset")
            for value in (sunrise, sunset):
                if value is not None and (not isinstance(value, str) or len(value) > 40):
                    raise OutdoorUnavailable("invalid solar time")
            windows = []
            for label, value, before in [("日出后", sunrise, False), ("日落前", sunset, True)]:
                if value:
                    instant = datetime.fromisoformat(value)
                    if instant.date() != selected:
                        raise OutdoorUnavailable("solar date mismatch")
                    start = instant - timedelta(hours=1) if before else instant
                    end = instant if before else instant + timedelta(hours=1)
                    windows.append({"label": label, "start": start.strftime("%H:%M"), "end": end.strftime("%H:%M")})
            code = first("weather_code")
            hourly = data.get("hourly", {})
            if not isinstance(hourly, dict):
                hourly = {}
            hours = []
            for i, value in enumerate(hourly.get("time", [])[:24]):
                if not isinstance(value, str) or len(value) > 40:
                    continue
                if windows and not any(w["start"][:2] <= value[11:13] <= w["end"][:2] for w in windows):
                    continue
                row = {"time": value}
                for key in ("precipitation_probability", "cloud_cover", "wind_speed_10m"):
                    values = hourly.get(key, [])
                    row[key] = _number(values[i], 0, 400) if isinstance(values, list) and i < len(values) else None
                hours.append(row)
                if len(hours) == 6:
                    break
            result = {"location": location["name"] + (" · " + location["region"] if location["region"] else ""),
                      "day": selected.isoformat(), "timezone": location["timezone"],
                      "sunrise": sunrise, "sunset": sunset, "weather": WEATHER.get(code, "暂无天气描述"),
                      "rain_probability": _number(first("precipitation_probability_max"), 0, 100),
                      "wind_kmh": _number(first("wind_speed_10m_max"), 0, 400),
                      "temperature_min": _number(first("temperature_2m_min"), -100, 70),
                      "temperature_max": _number(first("temperature_2m_max"), -100, 70),
                      "light_windows": windows, "hours": hours,
                      "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      "source": "Open-Meteo", "source_url": "https://open-meteo.com/",
                      "note": "预报会变化；建议时段只是日出后/日落前约1小时的粗略拍摄窗口，不保证金色光线、晚霞或安全海况。"}
            if len(self.cache) >= 16:
                self.cache.pop(next(iter(self.cache)))
            self.cache[cache_key] = (time.monotonic(), result)
            return result
        except (OutdoorUnavailable, TypeError, ValueError, KeyError):
            return {"error": "天气服务暂时不可用，未取得该日期的可靠预报；可以先给通用拍法，不能编造天气或日落时间。"}
