"""Save the climate normals of the monitored places into the app.

    python -m ml_pipeline.build_normals

After this, those places need no historical-weather requests, so the provider's
daily limit cannot leave them without climatology. Places already saved are
skipped, so run it again if the limit stops it part-way.
"""
import json

from app import create_app
from app.services import weather
from ml_pipeline.sites import MONITORED


def main() -> None:
    path = weather.NEPAL_NORMALS
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    with create_app().app_context():
        for site in MONITORED:
            key = f"{site['lat']:.2f},{site['lon']:.2f}"
            if key in saved:
                continue
            normals = weather.normals(site["lat"], site["lon"])
            if normals:
                saved[key] = normals
                path.write_text(json.dumps(saved), encoding="utf-8")
                print(f"saved   {site['name']}")
            else:
                print(f"missing {site['name']}")
    have = sum(f"{s['lat']:.2f},{s['lon']:.2f}" in saved for s in MONITORED)
    print(f"{have} of {len(MONITORED)} monitored places saved in {path.name}")


if __name__ == "__main__":
    main()
