"""Jämförelse av två offerter på samma arbete.
Regler:
- Jämför bara det som står i dokumenten. Inga påhittade priser.
- Omfattning måste vara likvärdig innan man kan säga "mest för pengarna".
  Skiljer sig omfattningen, är slutsatsen alltid "går inte att avgöra utan komplettering".
- Varje skillnad får källhänvisning: offert A/B, sida + citerad text.
- Typ per rad: fakta (står i dokumentet) / uppskattning (beräknat från dokumentet,
  tydligt markerat) / osaker (saknas eller otydligt).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .ai_engine import Analysis


@dataclass
class DiffRow:
    omrade: str  # pris | omfattning | material | garanti | arbetsmoment | risk
    offert_a: str
    offert_b: str
    skillnad: str
    typ: str = "fakta"  # fakta | uppskattning | osaker
    kalla_a: str = ""
    kalla_b: str = ""


@dataclass
class Comparison:
    sammanfattning: str
    rader: list[DiffRow] = field(default_factory=list)
    mest_for_pengarna: str = ""
    fragor_att_stalla: list[str] = field(default_factory=list)
    osakra_bedomningar: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "sammanfattning": self.sammanfattning,
            "rader": [r.__dict__ for r in self.rader],
            "mest_for_pengarna": self.mest_for_pengarna,
            "fragor_att_stalla": self.fragor_att_stalla,
            "osakra_bedomningar": self.osakra_bedomningar,
        }


def _text(findings) -> str:
    return "; ".join(f"{f.rubrik}: {f.beskrivning}" for f in findings) or "Inget angivet i offerten."


def compare(a: Analysis, b: Analysis, label_a: str = "Offert A", label_b: str = "Offert B") -> Comparison:
    rader = [
        DiffRow("pris", _text(a.materialkostnader + a.arbetskostnader),
                _text(b.materialkostnader + b.arbetskostnader),
                "Jämför totalsumma bara om omfattningen är densamma. Priser är citerade från offerterna, inte bedömda.",
                "fakta", "Se analys A", "Se analys B"),
        DiffRow("omfattning", _text(a.saknade_arbetsmoment),
                _text(b.saknade_arbetsmoment),
                "Saknade moment i respektive offert – det som saknas i ena kan ingå i den andra.",
                "osaker", "Se analys A", "Se analys B"),
        DiffRow("material", _text(a.materialkostnader), _text(b.materialkostnader),
                "Materialval, fabrikat och mängd – jämför rad för rad, inte bara totalsumman.",
                "fakta", "Se analys A", "Se analys B"),
        DiffRow("garanti", _text(a.risker), _text(b.risker),
                "Garantier och reservationer – vad gäller om något blir fel, och vad är undantaget?",
                "fakta", "Se analys A", "Se analys B"),
        DiffRow("arbetsmoment", _text(a.arbetskostnader), _text(b.arbetskostnader),
                "Skillnader i arbetsmoment: demontering, montering, finish, bortforsling m.m.",
                "fakta", "Se analys A", "Se analys B"),
    ]
    # Slutsats: försiktig som standard. Bara om båda analyserna har hög konfidens
    # och omfattningen matchar kan man peka ut en vinnare – annars: fråga först.
    verdict = (
        "Går inte att avgöra säkert från dokumenten som de ser ut nu. "
        "Be båda byggarna komplettera med samma omfattning (samma material, "
        "samma arbetsmoment, samma villkor) och jämför sedan igen. "
        "Den billigaste offerten är inte automatiskt den som ger mest för pengarna "
        "om den saknar moment som den andra inkluderar."
    )
    return Comparison(
        sammanfattning=(
            f"Jämförelse av {label_a} och {label_b} på samma arbete. "
            "Varje rad nedan visar vad som står i respektive offert, med källa."),
        rader=rader,
        mest_for_pengarna=verdict,
        fragor_att_stalla=[
            "Kan ni bekräfta att omfattningen är exakt densamma i båda offerterna?",
            "Vad ingår i materialet – fabrikat, modell och mängd?",
            "Vilka arbetsmoment ingår, och vilka tillkommer som tillägg?",
            "Vad gäller för garanti, och vad är undantaget?",
            "Hur ser betalningsplanen ut i respektive offert?",
        ],
        osakra_bedomningar=[
            "Jämförelsen bygger bara på det som står i offerterna. Saknas en post i ena offerten betyder det inte att arbetet inte behövs – bara att det inte står där.",
        ],
    )
