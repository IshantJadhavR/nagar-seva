"""How the photo and the text are compared. The photo is evidence, never the decider.

  not_checked  no photo model on this server, or the file could not be read
  no_signal    the photo shows no clear problem (class "Unclear") or the model is not confident enough
  agrees       the photo shows the same problem as the text
  disagrees    text and photo name DIFFERENT problems among the four the photo model knows
               -> the complaint goes to a human (force_review)
  hint         the photo shows a problem but the text category is one the photo model has no class for
               (Water Supply, Public Health, Encroachment, Other); shown to the reviewer as a suggestion only
"""
from .. import config

PHOTO_CATEGORIES = {"Roads", "Garbage", "Drainage", "Streetlight"}


def fuse(text_category: str, photo, min_conf=None) -> dict:
    """photo = ImageClassifier.predict(...) result, or None."""
    min_conf = config.IMAGE_MIN_CONF if min_conf is None else min_conf
    out = {"status": "not_checked", "text_category": text_category, "photo_category": None,
           "photo_confidence": None, "force_review": False, "note": "The photo was not analysed."}
    if not photo:
        return out
    label, conf = photo["label"], float(photo["confidence"])
    out.update(photo_category=label, photo_confidence=round(conf, 3))
    if label == "Unclear" or conf < min_conf:
        out.update(status="no_signal", note="The photo does not clearly show a known problem, so it was not used.")
    elif label == text_category:
        out.update(status="agrees", note=f"The photo also shows {label} ({conf:.0%}), same as the text.")
    elif text_category in PHOTO_CATEGORIES:
        out.update(status="disagrees", force_review=True,
                   note=f"Text says {text_category} but the photo looks like {label} ({conf:.0%}). A person should check.")
    else:
        out.update(status="hint",
                   note=f"The photo looks like {label} ({conf:.0%}); the text was classified as {text_category}.")
    return out


# ------------------------------------------------------------------ who decides the category?
TEXT_FLOOR = 0.40            # text this weak is never rescued by a photo, it goes to a person


def decide(text_dec, probs, photo, gate=None) -> dict:
    """Combine the text decision (route_decision output, or None when there is no text) with the photo result.

    Returns category, confidence, mode ("auto" | "review"), reasons, secondary, source ("text" | "photo" | "text+photo")
    and fusion (what fuse() says). The photo can DECIDE only when the text says nothing useful; when the text is
    confident and the photo shows a different known problem, a person looks at both."""
    gate = config.IMAGE_MIN_CONF if gate is None else gate
    label = photo["label"] if photo else None
    pconf = float(photo["confidence"]) if photo else 0.0
    usable = bool(photo) and label in PHOTO_CATEGORIES and pconf >= gate

    if text_dec is None:                                           # photo only
        fus = fuse("Other", photo)
        if usable:
            return {"category": label, "confidence": pconf, "mode": "auto", "secondary": None, "source": "photo",
                    "reasons": [], "fusion": fus, "probs": photo.get("probs", {})}
        why = ("No description was given and the photo does not clearly show a known problem"
               if photo else "No description was given and the photo could not be read")
        return {"category": label if label in PHOTO_CATEGORIES else "Other", "confidence": pconf, "mode": "review",
                "secondary": None, "source": "photo", "reasons": [why], "fusion": fus, "probs": (photo or {}).get("probs", {})}

    out = {**text_dec, "source": "text", "probs": probs}
    out["fusion"] = fus = fuse(text_dec["category"], photo)
    if not usable:
        return out
    ordered = sorted(probs.items(), key=lambda kv: -kv[1])
    (c1, p1), (c2, _) = ordered[0], ordered[1]
    if label == c1:
        if c1 != "Other" and p1 >= TEXT_FLOOR:                      # text and photo agree: that is enough
            out.update(mode="auto", reasons=[], source="text+photo")
        return out
    if text_dec["mode"] == "auto":                                  # confident text vs a different photo
        if c1 in PHOTO_CATEGORIES:
            out.update(mode="review", secondary=label, reasons=out["reasons"] + [fus["note"]])
        return out
    # text is unsure: the photo may settle it (text said Other, or the photo names the runner-up)
    if c1 == "Other" or (label == c2 and p1 >= TEXT_FLOOR):
        out.update(category=label, confidence=pconf, mode="auto", source="photo", secondary=None,
                   reasons=[], probs=probs)
    else:
        out.update(secondary=label, reasons=out["reasons"] + [f"The photo looks like {label} ({pconf:.0%})."])
    return out
