"""Downloadable PDF risk report (English)."""
import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

LEVEL_COLORS = {"Low": "#2e9e5b", "Moderate": "#e3b505", "High": "#e8710a", "Critical": "#d32f2f",
                "Unknown": "#8a8f98"}


def build_pdf(report: dict, current: dict | None) -> io.BytesIO:
    styles = getSampleStyleSheet()
    buffer = io.BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, title="Disaster risk report")
    location = report["location"]
    text = lambda value, style="BodyText": Paragraph(escape(str(value)), styles[style])

    story = [text("AI Climate Guardian - Nepal Disaster Risk Report", "Title"),
             text(f"{location['name']}, {location['country']} "
                  f"({location['latitude']}, {location['longitude']})", "Heading2"),
             text(f"Generated {report['generated_at']} (UTC). {report['disclaimer']}"),
             text(f"Climate risk index: {report['climate_risk_index']} / 100"), Spacer(1, 10)]
    if current:
        story += [text("Current conditions", "Heading3"),
                  text(f"{current['conditions']}, {current['temperature']} °C, humidity {current['humidity']} %, "
                       f"wind {current['wind_speed']} km/h, pressure {current['pressure']} hPa. "
                       f"Source: {current['source']}, {current['data_kind']}."), Spacer(1, 10)]

    rows = [["Hazard", "Level", "Model score", "Date", "Method"]]
    style = [("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
             ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b1f3a")),
             ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
    for index, item in enumerate(report["predictions"], 1):
        rows.append([item["label"], item["level"],
                     "-" if item["score"] is None else f"{item['score']:.2f}",
                     item["target_date"] or "-", {"ml": "ML", "rule": "Rule", "history": "History"}[item["method"]]])
        style.append(("TEXTCOLOR", (1, index), (1, index), colors.HexColor(LEVEL_COLORS[item["level"]])))
    table = Table(rows, repeatRows=1)
    table.setStyle(TableStyle(style))
    story += [table, Spacer(1, 14)]

    for item in report["predictions"]:
        if item["level"] in ("Low", "Unknown"):
            continue
        story.append(text(f"{item['label']} - {item['level']}", "Heading3"))
        story += [text(f"• {measure}") for measure in item["measures"]]
        story.append(text(f"Evacuation: {item['evacuation']}"))
        story += [text(f"Note: {note}") for note in item["notes"]]
        story += [text(f"Historical record: {fact}") for fact in item.get("history", [])]

    story += [Spacer(1, 14), text(f"Data: {report['data']['source']}."),
              text("Follow official instructions from local disaster-management authorities.")]
    story += [text(f"Warning: {warning}") for warning in report["data"]["warnings"]]
    document.build(story)
    buffer.seek(0)
    return buffer
