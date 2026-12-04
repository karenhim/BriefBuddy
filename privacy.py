"""Mask personal data before anything is stored or sent on (DSGVO).

Regex-based and deliberately conservative: it masks what it can recognise
(IBAN, tax IDs, file numbers, e-mail, phone, street addresses, postcodes,
names after Herr/Frau, birth dates). It cannot recognise a bare name on its
own line, so the gold set must still be anonymised by hand.

Deadlines and the sender authority are left intact: they are what we extract.
"""
import re

_UPPER = "A-ZÄÖÜ"
_LOWER = "a-zäöüß"
_NAME = rf"[{_UPPER}][{_LOWER}]+(?:-[{_UPPER}][{_LOWER}]+)?"

_ID_LABELS = (
    r"Aktenzeichen|Az\.|Geschäftszeichen|Kundennummer|Beitragsnummer|Versichertennummer"
    r"|Versicherungsnummer|BG-Nummer|Kassenzeichen|Vorgangsnummer|Bedarfsgemeinschaft"
    r"|Identifikationsnummer|Steuer-?ID|Steuernummer|Mitgliedsnummer|Personalausweisnummer"
)

# one ID token: capitals, digits and separators, not running into a lowercase word
_ID_TOKEN = r"[A-Z0-9][A-Z0-9./-]*(?![a-zäöüß])"
_STREET_SUFFIX = r"(?i:straße|strasse|str\.|weg|allee|platz|gasse|damm|ring|ufer|chaussee|dorf|steig|pfad|hof|markt|zeile)"
_STREET = rf"(?:[{_UPPER}][\wäöüß-]*?)?{_STREET_SUFFIX}"

RULES = [
    # labelled identifiers: keep the label, mask the value (must contain a digit)
    (re.compile(rf"\b((?i:{_ID_LABELS}))([ \t]*(?:Nr\.)?[ \t]*:?[ \t]*)(?=[A-Z0-9./ -]*\d)"
                rf"{_ID_TOKEN}(?: {_ID_TOKEN})*"),
     r"\1\2[ID]"),
    (re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,4})?\b"), "[IBAN]"),
    (re.compile(r"\b\d{2,3}/\d{3}/\d{4,5}\b"), "[STEUERNUMMER]"),
    (re.compile(r"\b\d{2} ?\d{3} ?\d{3} ?\d{3}\b"), "[STEUER-ID]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[E-MAIL]"),
    (re.compile(r"(?<![\d.])(?:\+49|0)[\d /-]{7,}\d"), "[TELEFON]"),
    (re.compile(rf"(?i)\b(geb\.|geboren am|Geburtsdatum:?)\s*\d{{1,2}}\.\d{{1,2}}\.\d{{2,4}}"),
     r"\1 [GEBURTSDATUM]"),
    # street + house number, also two-word streets ("Frankfurter Allee 35/37")
    (re.compile(rf"\b(?:[{_UPPER}][{_LOWER}]+ )?{_STREET}[ \t]+\d+(?:[-/]\d+)?(?: ?[a-z])?\b"),
     "[ADRESSE]"),
    (re.compile(rf"\b\d{{5}}[ \t]+(?=[{_UPPER}])"), "[PLZ] "),
    (re.compile(rf"\b(Herrn?|Frau)[ \t]+(?:Dr\.[ \t]+)?{_NAME}(?:[ \t]+{_NAME})?"), r"\1 [NAME]"),
    # recipient block: the lines right after the addressee line are their address
    (re.compile(r"(?m)^((?:Herrn?|Frau) \[NAME\]|An die Bewohner.*)\n((?:[^\n]+\n){1,3}?)"
                r"(?=\s*\n|\[PLZ\])"),
     r"\1\n[ADRESSE]\n"),
]


def mask(text: str) -> str:
    for pattern, replacement in RULES:
        text = pattern.sub(replacement, text)
    return text
