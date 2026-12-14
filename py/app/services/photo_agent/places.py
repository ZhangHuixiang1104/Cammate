"""固定地图端点；仅处理用户本轮主动提供的位置和本轮搜索到的目标。"""

import json
import logging
import os
import re
import time
import httpx
from .outdoor import OutdoorTools


class MapUnavailable(RuntimeError):
    pass


class _RedactMapKey(logging.Filter):
    def filter(self, record):
        message = record.getMessage()
        if "restapi.amap.com" in message:
            record.msg = re.sub(r"https://restapi\.amap\.com[^\s]+", "https://restapi.amap.com/<redacted>", message)
            record.args = ()
        return True


logging.getLogger("httpx").addFilter(_RedactMapKey())
ALLOWED = {"/v3/assistant/coordinate/convert", "/v3/place/around", "/v3/direction/walking", "/v3/geocode/regeo", "/v3/place/text"}


async def request(path, params):
    key = os.getenv("AMAP_WEB_API_KEY", "").strip()
    if not key:
        raise MapUnavailable("地点服务尚未配置")
    if path not in ALLOWED:
        raise ValueError("unsupported map endpoint")
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=False, trust_env=False) as client:
            async with client.stream("GET", "https://restapi.amap.com" + path,
                                     params={**params, "key": key, "output": "json"}) as response:
                response.raise_for_status()
                body = bytearray()
                async for part in response.aiter_bytes():
                    body.extend(part)
                    if len(body) > 256*1024:
                        raise MapUnavailable("地点返回过大")
        data = json.loads(body)
        if not isinstance(data, dict) or str(data.get("status")) != "1":
            raise MapUnavailable("地图服务暂不可用，请稍后重试")
        return data
    except (httpx.HTTPError, ValueError, TypeError):
        raise MapUnavailable("地图服务暂不可用，请稍后重试") from None


class PlaceTools:
    def __init__(self, location):
        self.location = location
        self.origin = None
        self.calls = 0
        self.places = {}
        self.weather = OutdoorTools()

    async def _request(self, path, params):
        if self.calls >= 6:
            raise MapUnavailable("本轮地图查询已达上限，请缩小范围后再查询")
        self.calls += 1
        return await request(path, params)

    def require_location(self):
        value = self.location
        if value is None:
            raise MapUnavailable("请先点击使用当前位置，或手动说明城市与地点")
        if not -60 <= time.time() - value.captured_at <= 600:
            raise MapUnavailable("位置已过期，请重新获取当前位置")
        return value

    async def _origin(self):
        value = self.require_location()
        if self.origin is None:
            data = await self._request("/v3/assistant/coordinate/convert",
                {"locations": f"{value.longitude},{value.latitude}", "coordsys": "gps"})
            pair = str(data.get("locations", "")).split(",")
            if len(pair) != 2 or not all(re.fullmatch(r"-?\d+(?:\.\d+)?", x) for x in pair):
                raise MapUnavailable("地图坐标转换失败")
            lon, lat = map(float, pair)
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise MapUnavailable("地图坐标无效")
            self.origin = f"{lon},{lat}"
        return self.origin

    async def nearby(self, query="公园", radius_m=2000, city=""):
        if city:
            data = await self._request("/v3/place/text", {"city":city,"citylimit":"true",
                "keywords":query,"offset":5,"page":1,"extensions":"base"})
        else:
            value = self.require_location()
            if value.accuracy_m > radius_m:
                return {"error": "定位精度不足以搜索这个范围，请提高定位精度或手动说明城市"}
            data = await self._request("/v3/place/around", {"location": await self._origin(),
                "keywords": query, "radius": radius_m, "offset": 5, "page": 1, "extensions": "base"})
        items=[]
        for poi in data.get("pois", [])[:5]:
            if not isinstance(poi,dict):continue
            ident=str(poi.get("id","")); position=str(poi.get("location",""))
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",ident):continue
            if not re.fullmatch(r"-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?",position):continue
            lon,lat=map(float,position.split(","))
            if not(-180<=lon<=180 and -90<=lat<=90):continue
            item={"poi_id":ident,"name":str(poi.get("name",""))[:120],
                "address":str(poi.get("address",""))[:180],
                "distance_m":str(poi.get("distance",""))[:20],"coordinate_system":"gcj02",
                "navigation_url":"https://uri.amap.com/navigation?to="+position+"&mode=walk&coordinate=gaode"}
            self.places[ident] = {**item,"position":position}
            items.append(item)
        return {"items":items,"source":"高德地图","source_url":"https://www.amap.com/",
                "note":"地图地点不是已验证摄影机位；距离受定位精度影响，开放时间和现场条件需另行确认"}

    async def walking(self, poi_id):
        if poi_id not in self.places:
            raise MapUnavailable("请先搜索地点，再选择本轮返回的地点编号")
        poi=self.places[poi_id]
        data=await self._request("/v3/direction/walking",{"origin":await self._origin(),"destination":poi["position"]})
        paths=data.get("route",{}).get("paths",[])
        if not paths:return {"error":"未找到可用步行路线"}
        path=paths[0]
        return {"destination":poi["name"],"distance_m":int(path["distance"]),
                "duration_seconds":int(path["duration"]),"source":"高德地图",
                "navigation_url":"https://uri.amap.com/navigation?to="+poi["position"]+"&mode=walk&coordinate=gaode",
                "note":"预计步行时间会随实际路线和通行条件变化"}

    async def conditions(self, day=""):
        # 精确坐标只发送给获授权的高德；天气服务只收到城市名称和城市中心点。
        data=await self._request("/v3/geocode/regeo",{"location":await self._origin(),"extensions":"base"})
        component=data.get("regeocode",{}).get("addressComponent",{})
        city=component.get("city") or component.get("province")
        if not isinstance(city,str) or not 2<=len(city)<=80:
            raise MapUnavailable("未识别到所在城市，请手动输入城市")
        found=await self.weather.search_locations(city,"CN")
        items=found.get("items",[])
        if not items:return {"error":"未找到该城市的天气地点，请手动输入城市查询"}
        return await self.weather.get_shooting_conditions(items[0]["location_id"],day)
