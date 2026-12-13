"""Command-line prediction for one place, using the same engine as the web app.

    python -m ml_pipeline.predict 13.08 80.27
"""
import sys

from app import create_app
from app.models import Location
from app.services.prediction import predict


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    lat, lon = float(sys.argv[1]), float(sys.argv[2])
    with create_app().app_context():
        report = predict(Location(name="CLI", country="", latitude=lat, longitude=lon), save=False)
    print(f"Climate risk index: {report['climate_risk_index']}/100  ({report['generated_at']})")
    for item in report["predictions"]:
        score = "n/a" if item["score"] is None else f"{item['score']:.3f}"
        print(f"{item['label']:24} {item['level']:9} score={score:6} method={item['method']} "
              f"date={item['target_date']}")
    for warning in report["data"]["warnings"]:
        print("warning:", warning)


if __name__ == "__main__":
    main()
