"""PDF-rapport på svenska, BYGGFÄLLAN-profil: mörk kolgrå / antikguld / vitt.
Genereras ALLTID från strukturerad Analysis, aldrig från fri LLM-text."""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ai_engine import Analysis

DARK = colors.HexColor("#1A1D23")
GOLD = colors.HexColor("#C9A86A")
WHITE = colors.white
GREY = colors.HexColor("#555555")

TITLE = ParagraphStyle("title", fontSize=22, leading=26, textColor=DARK, spaceAfter=4 * mm)
SUB = ParagraphStyle("sub", fontSize=11, leading=14, textColor=GOLD, spaceAfter=8 * mm)
H2 = ParagraphStyle("h2", fontSize=14, leading=17, textColor=DARK, spaceBefore=6 * mm, spaceAfter=3 * mm)
BODY = ParagraphStyle("body", fontSize=10.5, leading=15, textColor=DARK, spaceAfter=3 * mm)
SMALL = ParagraphStyle("small", fontSize=8.5, leading=11, textColor=GREY, spaceBefore=8 * mm)


def _section(story: list, title: str, findings) -> None:
    story.append(Paragraph(title, H2))
    if not findings:
        story.append(Paragraph("Inga anmärkningar i denna del – eller så saknas underlag i offerten.", BODY))
        return
    for f in findings:
        conf = {"hog": "Hög", "medel": "Medel", "lag": "Låg – osäker"}.get(f.get("konfidens", "medel"), "Medel")
        typ = {"fakta": "FAKTA", "uppskattning": "UPPSKATTNING", "osaker": "OSÄKER"}.get(f.get("typ", "fakta"), "FAKTA")
        story.append(Paragraph(f"<b>{f['rubrik']}</b> – {typ}, konfidens: {conf}", BODY))
        story.append(Paragraph(f"{f['beskrivning']}<br/><i>Källa: {f['kalla']}</i>", BODY))
        if f.get("citat"):
            story.append(Paragraph(f"Citat: “{f['citat']}”", BODY))


def _firms_section(story: list, firms: list) -> None:
    """Sektionen 'Firmor i din närhet' (2026-12-13). Visas bara när uppslagningen
    faktiskt hittade firmor – tom lista ger ingen sektion alls. Byggfällan är
    oberoende: listan är praktisk hjälp för mot-offerter, ingen rekommendation."""
    if not firms:
        return
    story.append(Paragraph("Firmor i din närhet – begär gärna mot-offerter", H2))
    story.append(Paragraph(
        "Byggfällan är oberoende och rekommenderar inte någon specifik firma. "
        "Listan nedan är bara praktisk hjälp så att du enkelt kan hämta in "
        "mot-offerter att jämföra med den du skickat in. Uppgifterna kommer från "
        "offentliga register/kartdata och har inte kontrollerats av Byggfällan.", BODY))
    for firm in firms:
        story.append(Paragraph(f"<b>{firm['namn']}</b>", BODY))
        details = []
        if firm.get("adress"):
            details.append(f"Adress: {firm['adress']}")
        if firm.get("telefon"):
            details.append(f"Telefon: {firm['telefon']}")
        if firm.get("webbplats"):
            details.append(f"Webbplats: {firm['webbplats']}")
        if firm.get("betyg") is not None:
            details.append(f"Betyg hos Google: {firm['betyg']} av 5")
        if details:
            story.append(Paragraph("<br/>".join(details), BODY))


def generate_report(analysis: Analysis, out_path: Path, job_id: str = "",
                    firms: list | None = None) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(out_path), pagesize=A4,
                            topMargin=18 * mm, bottomMargin=18 * mm,
                            leftMargin=18 * mm, rightMargin=18 * mm,
                            title="BYGGFÄLLAN – Offertgranskning")
    story: list = []
    story.append(Paragraph("BYGGFÄLLAN", TITLE))
    story.append(Paragraph("GRANSKNING AV BYGGOFFERT", SUB))
    if job_id:
        story.append(Paragraph(f"Ärende: {job_id}", BODY))
    story.append(Paragraph(analysis.sammanfattning, BODY))
    _section(story, "Materialkostnader", [f for f in analysis.to_dict()["materialkostnader"]])
    _section(story, "Arbetskostnader", [f for f in analysis.to_dict()["arbetskostnader"]])
    _section(story, "Saknade arbetsmoment", [f for f in analysis.to_dict()["saknade_arbetsmoment"]])
    _section(story, "Risker", [f for f in analysis.to_dict()["risker"]])
    story.append(Paragraph("Frågor att ställa till byggaren", H2))
    for q in analysis.to_dict()["fragor_att_stalla"]:
        story.append(Paragraph(f"• {q}", BODY))
    if analysis.to_dict()["osakra_bedomningar"]:
        story.append(Paragraph("Osäkra bedömningar", H2))
        for o in analysis.to_dict()["osakra_bedomningar"]:
            story.append(Paragraph(f"⚠️ {o}", BODY))
    _firms_section(story, firms or [])
    story.append(Paragraph(
        "Ansvarsfriskrivning: Detta är en hjälp att förstå offerten, inte juridisk "
        "rådgivning, besiktning eller ett bindande prisutlåtande. Vid tvist eller "
        "större beslut, ta hjälp av jurist eller besiktningsman.", SMALL))
    doc.build(story)
    return out_path


OMRADEN = {
    "pris": "Pris",
    "omfattning": "Omfattning – vad som saknas",
    "material": "Material",
    "garanti": "Garantier och risker",
    "arbetsmoment": "Arbetsmoment",
    "risk": "Risker",
}


def generate_comparison_report(comparison, out_path: Path,
                               job_id_a: str = "", job_id_b: str = "") -> Path:
    """Jämförelse-PDF för två offerter (2026-12-13), samma visuella stil som
    granskningsrapporten. Byggs alltid från compare()s strukturerade resultat –
    aldrig fri text, aldrig påhittade priser."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(out_path), pagesize=A4,
                            topMargin=18 * mm, bottomMargin=18 * mm,
                            leftMargin=18 * mm, rightMargin=18 * mm,
                            title="BYGGFÄLLAN – Jämförelse av två offerter")
    data = comparison.to_dict()
    story: list = []
    story.append(Paragraph("BYGGFÄLLAN", TITLE))
    story.append(Paragraph("JÄMFÖRELSE AV TVÅ OFFERTER", SUB))
    if job_id_a or job_id_b:
        story.append(Paragraph(f"Ärenden: {job_id_a} och {job_id_b}", BODY))
    story.append(Paragraph(data["sammanfattning"], BODY))
    for row in data["rader"]:
        rubrik = OMRADEN.get(row["omrade"], row["omrade"].capitalize())
        typ = {"fakta": "FAKTA", "uppskattning": "UPPSKATTNING",
               "osaker": "OSÄKER"}.get(row.get("typ", "fakta"), "FAKTA")
        story.append(Paragraph(f"{rubrik} – {typ}", H2))
        story.append(Paragraph(f"<b>Din första offert:</b> {row['offert_a']}", BODY))
        story.append(Paragraph(f"<b>Din andra offert:</b> {row['offert_b']}", BODY))
        story.append(Paragraph(f"<i>Skillnad: {row['skillnad']}</i>", BODY))
    if data["mest_for_pengarna"]:
        story.append(Paragraph("Vilken offert ger mest för pengarna?", H2))
        story.append(Paragraph(data["mest_for_pengarna"], BODY))
    if data["fragor_att_stalla"]:
        story.append(Paragraph("Frågor att ställa till byggarna", H2))
        for q in data["fragor_att_stalla"]:
            story.append(Paragraph(f"• {q}", BODY))
    if data["osakra_bedomningar"]:
        story.append(Paragraph("Osäkra bedömningar", H2))
        for o in data["osakra_bedomningar"]:
            story.append(Paragraph(f"⚠️ {o}", BODY))
    story.append(Paragraph(
        "Ansvarsfriskrivning: Jämförelsen bygger bara på det som står i de två "
        "offerterna, inte juridisk rådgivning, besiktning eller ett bindande "
        "prisutlåtande. Vid tvist eller större beslut, ta hjälp av jurist eller "
        "besiktningsman.", SMALL))
    doc.build(story)
    return out_path
