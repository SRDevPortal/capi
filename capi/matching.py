"""Normalize customer information once; no raw values in diagnostics."""
import hashlib
import re
import unicodedata
import phonenumbers


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def letters(value):
    return "".join(c for c in unicodedata.normalize("NFC", value.lower())
                   if c.isalpha())


def normalize(key, value, country=None):
    value = str(value or "").strip()
    if not value:
        return None
    if key == "em":
        value = value.lower()
        return value if re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value) else None
    if key == "ph":
        # A national number needs an explicitly known billing country.
        try:
            parsed = phonenumbers.parse(value, (country or "").upper() or None)
            if not phonenumbers.is_valid_number(parsed):
                return None
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)[1:]
        except phonenumbers.NumberParseException:
            return None
    if key in {"fn", "ln", "ct"}:
        return letters(value) or None
    if key == "st":
        result = letters(value)
        if country == "us" and len(result) != 2:
            return None
        return result or None
    if key == "zp":
        result = re.sub(r"[\s-]", "", value.lower())
        if country == "us":
            return result[:5] if re.fullmatch(r"\d{5}(\d{4})?", result) else None
        return result if result.isalnum() else None
    if key == "country":
        return value.lower() if re.fullmatch(r"[a-zA-Z]{2}", value) else None
    if key == "external_id":
        return value
    return None


def build_matching(raw, enabled):
    result, diagnostics = {}, []
    country = normalize("country", raw.get("country"))
    for key in ("ph", "em", "fn", "ln", "ct", "st", "zp", "country", "external_id"):
        if key not in enabled:
            diagnostics.append({"field": key, "reason": "Disabled"})
            continue
        normalized = normalize(key, raw.get(key), country)
        if normalized:
            result[key] = [digest(normalized)]
        else:
            diagnostics.append({"field": key, "reason": "Missing or invalid source"})
    return result, diagnostics
