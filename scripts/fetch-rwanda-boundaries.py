#!/usr/bin/env python3
"""Fetch public boundary assets only; no facility or patient data is transmitted."""
import json
import pathlib
import urllib.request

root = pathlib.Path(__file__).resolve().parents[1] / "public" / "boundaries"
root.mkdir(parents=True, exist_ok=True)
for level, count in (("ADM1", 5), ("ADM2", 30)):
    def fetch(url):
        with urllib.request.urlopen(url, timeout=90) as response:
            return json.loads(response.read(20_000_000))
    meta = fetch(f"https://www.geoboundaries.org/api/current/gbOpen/RWA/{level}/")
    data = fetch(meta["simplifiedGeometryGeoJSON"])
    features = data["features"]
    if data["type"] != "FeatureCollection" or len(features) != count:
        raise RuntimeError(f"Unexpected {level} feature count")
    if any(f["geometry"]["type"] not in ("Polygon", "MultiPolygon") or not f["properties"].get("shapeName") for f in features):
        raise RuntimeError(f"Invalid {level} geometry")
    target = root / f"rwanda-{level}.geojson"
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    temp.replace(target)
    (root / f"rwanda-{level}-source.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(level, ":", ", ".join(f["properties"]["shapeName"] for f in features))
    print("Source:", meta.get("boundarySource"), "License:", meta.get("boundaryLicense"))
