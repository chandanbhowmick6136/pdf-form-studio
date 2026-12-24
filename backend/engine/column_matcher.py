import difflib
import re
from typing import Any, Dict, List

FIELD_ALIASES = {
    "khoji_no": [
        "khoji no", "khoji_no", "khojino", "number", "no", "sr no", "s.n.", "sn",
        "roll no", "reg no", "token", "badge no", "card no", "खोजी नं", "क्र"
    ],
    "zone": [
        "zone", "tejasthan", "center", "centre", "location", "branch", "city",
        "area", "place", "tejasthaan", "ज़ोन", "तेजस्थान", "केंद्र"
    ],
    "khoji_name": [
        "khoji name", "khoji_name", "khojiname", "full name", "fullname",
        "participant name", "seeker name", "member name", "name", "नाम", "खोजी नाम"
    ],
    "category": [
        "batches", "batch color", "batch_color", "batchcolor", "batch", "category",
        "group", "symbol", "color", "colour", "card color", "बैच", "रंग", "श्रेणी"
    ],
}

COLOR_WORDS = {
    "green", "yellow", "pink", "blue", "bhue", "sky", "orange", "brown", "purple",
    "red", "black", "white", "khaki", "digital", "football", "wave", "hook",
    "knot", "loop", "triangle", "tringle", "square", "logo", "ankh", "pista"
}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9\u0900-\u097f]+", " ", str(s or "").strip().lower()).strip()


def _sniff_column_type(values: List[str]) -> Dict[str, float]:
    non_empty = [str(v).strip() for v in values if v is not None and str(v).strip()]
    if not non_empty:
        return {"numeric": 0.0, "multiword": 0.0, "batch_like": 0.0, "location_like": 0.0, "empty": 1.0}

    n = len(non_empty)
    num_hits = sum(1 for v in non_empty if re.fullmatch(r"\d+(\.0+)?", v))
    multi_hits = sum(1 for v in non_empty if len(v.split()) >= 2 and not any(ch.isdigit() for ch in v))
    batch_hits = sum(
        1 for v in non_empty
        if any(w in _norm(v).split() for w in COLOR_WORDS)
    )
    unique_ratio = len(set(v.lower() for v in non_empty)) / max(1, n)
    loc_hits = 1.0 if (0.02 <= unique_ratio <= 0.55 and num_hits / n < 0.2 and batch_hits / n < 0.3) else 0.0

    return {
        "numeric": num_hits / n,
        "multiword": multi_hits / n,
        "batch_like": batch_hits / n,
        "location_like": loc_hits,
        "empty": 0.0,
    }


def suggest_field_mappings(
    columns: List[str],
    sample_rows: List[Dict[str, Any]],
    fields: List[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """
    Returns { field_id: { column, confidence (0..1), reason } }
    including the 'category' (batch/color) field automatically.
    """
    if not columns:
        return {}

    col_stats = {
        c: _sniff_column_type([r.get(c, "") for r in sample_rows])
        for c in columns
    }

    target_defs = list(fields or [])
    if not any(f.get("id") == "category" for f in target_defs):
        target_defs.append({"id": "category", "label": "Batch / Color Category"})

    results: Dict[str, Dict[str, Any]] = {}
    used_cols = set()

    for fdef in target_defs:
        fid = str(fdef.get("id", "")).strip()
        flabel = str(fdef.get("label") or fid).strip()
        if not fid:
            continue

        aliases = [_norm(a) for a in (FIELD_ALIASES.get(fid) or [])]
        fid_norm = _norm(fid)
        lbl_norm = _norm(flabel)
        for cand in (fid_norm, lbl_norm):
            if cand and cand not in aliases:
                aliases.append(cand)

        best_col = ""
        best_score = -1.0
        best_reason = ""

        for col in columns:
            c_norm = _norm(col)
            st = col_stats[col]
            if st["empty"] >= 0.99:
                # Heavily penalize empty columns (like empty 'Khoji ID')
                continue

            score = 0.0
            reason = "fuzzy match"

            # Exact / prioritized alias match
            if c_norm == fid_norm or c_norm == lbl_norm:
                score = 0.96
                reason = "exact field match"
            elif fid == "khoji_no" and "khoji" in c_norm and ("no" in c_norm or "num" in c_norm):
                score = 0.95
                reason = "khoji number header"
            elif fid == "khoji_name" and "khoji" in c_norm and "name" in c_norm:
                score = 0.95
                reason = "khoji name header"
            elif fid == "zone" and c_norm == "zone":
                score = 0.95
                reason = "exact zone header"
            elif c_norm in aliases:
                # Secondary aliases (like 'Sr No' or 'Tejasthan') rank just below exact primary matches
                score = 0.80 if (fid == "khoji_no" and c_norm in ("sr no", "s n", "sn", "no")) else 0.86
                reason = "alias header match"
            else:
                best_ratio = max((difflib.SequenceMatcher(None, c_norm, a).ratio() for a in aliases if a), default=0.0)
                if fid == "khoji_no" and c_norm == "khoji id":
                    score = 0.45
                    reason = "fallback ID column"
                elif fid == "category" and ("batch" in c_norm or "color" in c_norm or "colour" in c_norm):
                    score = 0.88
                    reason = "batch/color header"
                elif fid == "zone" and "zone" in c_norm:
                    score = 0.90
                    reason = "zone header"
                elif fid == "zone" and "tejasthan" in c_norm:
                    score = 0.80
                    reason = "tejasthan alias"
                elif best_ratio >= 0.65:
                    score = best_ratio * 0.78
                    reason = f"similar label ({int(best_ratio * 100)}%)"

            # Value-type sniffing boosts
            if fid == "khoji_no":
                if st["numeric"] >= 0.7:
                    score += 0.10
                    reason += " + numeric values"
            elif fid == "khoji_name":
                if st["multiword"] >= 0.6:
                    score += 0.08
                    reason += " + full-name pattern"
            elif fid == "category":
                if st["batch_like"] >= 0.5:
                    score += 0.12
                    reason += " + color/symbol keywords"
            elif fid == "zone":
                if st["location_like"] >= 0.5:
                    score += 0.06
                    reason += " + grouped text values"

            # Avoid reusing same column unless no good alternative
            if col in used_cols:
                score -= 0.25

            if score > best_score:
                best_score = score
                best_col = col
                best_reason = reason

        if best_col and best_score >= 0.35:
            used_cols.add(best_col)
            results[fid] = {
                "column": best_col,
                "confidence": round(min(0.99, max(0.0, best_score)), 2),
                "reason": best_reason.strip(),
            }
        else:
            results[fid] = {"column": "", "confidence": 0.0, "reason": "no confident match"}

    return results
