import base64
import contextlib
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")

import cv2
import numpy as np
import pymupdf
import requests

_OCR_ENGINE = None


def _get_ocr_engine():
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        with contextlib.redirect_stdout(sys.stderr):
            from rapidocr_onnxruntime import RapidOCR
            _OCR_ENGINE = RapidOCR()
    return _OCR_ENGINE


def _sanitize_field_id(label: str, idx: int) -> str:
    low = re.sub(r"[^a-zA-Z0-9\s]+", " ", str(label or "")).strip().lower()
    if any(k in low for k in ["khoji no", "khoji number", "roll", "badge no", "sr no", "reg no", "no"]):
        if "name" not in low:
            return "khoji_no"
    if any(k in low for k in ["khoji name", "participant", "seeker", "full name", "name"]):
        return "khoji_name"
    if any(k in low for k in ["zone", "tejasthan", "center", "centre", "location", "city", "branch"]):
        return "zone"
    if any(k in low for k in ["phone", "mobile", "contact"]):
        return "phone"
    if any(k in low for k in ["date", "dob"]):
        return "date"
    if any(k in low for k in ["email", "mail"]):
        return "email"
    slug = re.sub(r"\s+", "_", low).strip("_")
    return slug or f"field_{idx + 1}"


def _detect_grid_from_image(img_bgr: np.ndarray) -> Tuple[int, int]:
    """Detects rows x cols card grid by counting strong full-span horizontal and vertical lines."""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    edges = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 15, 8)

    # Strong horizontal lines (>= 65% of page width)
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, int(w * 0.25)), 1))
    h_lines = cv2.morphologyEx(edges, cv2.MORPH_OPEN, h_kernel, iterations=1)
    h_proj = np.sum(h_lines > 0, axis=1)
    h_hits = np.where(h_proj > w * 0.55)[0]

    # Cluster nearby y indices
    h_clusters = _cluster_indices(h_hits, min_gap=max(20, int(h * 0.08)))
    # Filter out outer page edges to count internal splits
    inner_h = [y for y in h_clusters if h * 0.08 < y < h * 0.92]

    # Strong vertical lines (>= 65% of page height)
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, int(h * 0.25))))
    v_lines = cv2.morphologyEx(edges, cv2.MORPH_OPEN, v_kernel, iterations=1)
    v_proj = np.sum(v_lines > 0, axis=0)
    v_hits = np.where(v_proj > h * 0.55)[0]
    v_clusters = _cluster_indices(v_hits, min_gap=max(20, int(w * 0.12)))
    inner_v = [x for x in v_clusters if w * 0.12 < x < w * 0.88]

    rows = min(8, len(inner_h) + 1)
    cols = min(4, len(inner_v) + 1)
    return max(1, rows), max(1, cols)


def _cluster_indices(indices: np.ndarray, min_gap: int = 20) -> List[int]:
    if len(indices) == 0:
        return []
    clusters = [[int(indices[0])]]
    for val in indices[1:]:
        v = int(val)
        if v - clusters[-1][-1] <= min_gap:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return [int(np.mean(c)) for c in clusters]


def _detect_underlines_and_boxes(card_bgr: np.ndarray, card_w_pt: float, card_h_pt: float) -> Tuple[List[List[float]], List[List[float]]]:
    """Detects horizontal underlines [x0, y, x1] and empty input boxes [x0, y0, x1, y1] in card PDF points."""
    h, w = card_bgr.shape[:2]
    sx = card_w_pt / max(1.0, float(w))
    sy = card_h_pt / max(1.0, float(h))

    gray = cv2.cvtColor(card_bgr, cv2.COLOR_BGR2GRAY)
    thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 15, 10)

    # 1. Underlines
    h_len = max(25, int(w * 0.12))
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1))
    h_mask = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, h_kernel, iterations=1)
    contours, _ = cv2.findContours(h_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    underlines: List[List[float]] = []
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        # Skip card outer borders and thick symbol strokes
        if bh <= max(5, int(h * 0.025)) and bw >= h_len and (card_h_pt * 0.12 < y * sy < card_h_pt * 0.98):
            underlines.append([round(x * sx, 1), round((y + bh * 0.5) * sy, 1), round((x + bw) * sx, 1)])

    # Deduplicate close underlines
    underlines.sort(key=lambda u: (round(u[1], 0), u[0]))
    dedup_ul: List[List[float]] = []
    for u in underlines:
        if any(abs(u[1] - e[1]) < 6.0 and abs(u[0] - e[0]) < 15.0 for e in dedup_ul):
            continue
        dedup_ul.append(u)

    # 2. Input rectangles (boxes)
    boxes: List[List[float]] = []
    rect_cnts, _ = cv2.findContours(thresh, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    for cnt in rect_cnts:
        x, y, bw, bh = cv2.boundingRect(cnt)
        bw_pt, bh_pt = bw * sx, bh * sy
        if (28.0 <= bw_pt <= card_w_pt * 0.85) and (12.0 <= bh_pt <= 38.0):
            area = cv2.contourArea(cnt)
            if area / max(1.0, bw * bh) > 0.72:
                # Filter duplicate close boxes
                if not any(abs(x * sx - b[0]) < 8 and abs(y * sy - b[1]) < 8 for b in boxes):
                    boxes.append([round(x * sx, 1), round(y * sy, 1), round((x + bw) * sx, 1), round((y + bh) * sy, 1)])

    return dedup_ul, boxes


def _run_rapidocr_on_card(card_bgr: np.ndarray, card_w_pt: float, card_h_pt: float) -> List[Dict[str, Any]]:
    h, w = card_bgr.shape[:2]
    sx = card_w_pt / max(1.0, float(w))
    sy = card_h_pt / max(1.0, float(h))

    ocr = _get_ocr_engine()
    with contextlib.redirect_stdout(sys.stderr):
        res, _ = ocr(card_bgr)
    items: List[Dict[str, Any]] = []
    if not res:
        return items
    for entry in res:
        poly, text, score = entry[0], str(entry[1] or "").strip(), float(entry[2] or 0.0)
        if not text:
            continue
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        x0, y0, x1, y1 = min(xs) * sx, min(ys) * sy, max(xs) * sx, max(ys) * sy
        items.append({
            "text": text,
            "rect": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
            "confidence": round(score, 2),
            "source": "ocr",
        })
    return items


def _extract_vector_text_on_card(pdf_page, card_rect_pt: pymupdf.Rect) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    data = pdf_page.get_text("dict", clip=card_rect_pt)
    for b in data.get("blocks", []):
        if b.get("type") != 0:
            continue
        for line in b.get("lines", []):
            txt = "".join(sp.get("text", "") for sp in line.get("spans", [])).strip()
            if not txt:
                continue
            bx0, by0, bx1, by1 = line["bbox"]
            items.append({
                "text": txt,
                "rect": [
                    round(bx0 - card_rect_pt.x0, 1),
                    round(by0 - card_rect_pt.y0, 1),
                    round(bx1 - card_rect_pt.x0, 1),
                    round(by1 - card_rect_pt.y0, 1),
                ],
                "confidence": 0.99,
                "source": "vector",
            })
    return items


def _call_gemini_vision(card_png_bytes: bytes, card_w_pt: float, card_h_pt: float, api_key: str) -> Optional[Dict[str, Any]]:
    """Optional AI Vision enhancement using Gemini 2.0 Flash on a single blank card thumbnail."""
    b64 = base64.b64encode(card_png_bytes).decode("ascii")
    prompt = (
        f"You are analyzing a single blank form/badge card measuring {card_w_pt:.1f} x {card_h_pt:.1f} PDF points. "
        "Identify every fillable field label and its corresponding blank underline or input box. "
        "Return STRICT JSON with keys: "
        '{"fields": [{"label": "Khoji No.", "start_x": 50, "baseline_y": 154, "max_width": 70, "underline": [48, 158, 122], "align": "center"}], '
        '"symbol_zone": [84, 10, 276, 124], "notes": "..."}. No markdown fences.'
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={api_key}"
    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/png", "data": b64}},
            ]
        }]
    }
    try:
        resp = requests.post(url, json=payload, timeout=20)
        if resp.status_code != 200:
            return None
        cand_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        cand_text = re.sub(r"^```json\s*|\s*```$", "", cand_text, flags=re.IGNORECASE).strip()
        return json.loads(cand_text)
    except Exception:
        return None


def _infer_grid_from_underlines(underlines: List[List[float]], page_w_pt: float, page_h_pt: float) -> Tuple[int, int]:
    """Fallback grid detector for borderless/dashed templates using repeated underline X/Y positions."""
    if len(underlines) < 2:
        return 1, 1
    # Check x-column clusters (left starts grouped loosely within 10% of page width)
    xs = np.array(sorted(u[0] for u in underlines))
    x_cols = _cluster_indices(xs, min_gap=max(30, int(page_w_pt * 0.14)))
    cols = max(1, min(4, len(x_cols)))

    # Filter underlines belonging to the first column to count repeating row cycles
    first_col_uls = sorted([u for u in underlines if abs(u[0] - x_cols[0]) < page_w_pt * 0.14], key=lambda u: u[1])
    if len(first_col_uls) < 2:
        return 1, cols

    # Group underlines by card y-periodicity using gaps larger than normal intra-card spacing
    ys = [u[1] for u in first_col_uls]
    gaps = [ys[i + 1] - ys[i] for i in range(len(ys) - 1)]
    if not gaps:
        return 1, cols
    min_gap = min(gaps)
    # If there is a clear repeating large gap (> 2x intra-card line gap, or > 12% page height)
    row_breaks = [g for g in gaps if g > max(min_gap * 2.1, page_h_pt * 0.12)]
    rows = min(8, len(row_breaks) + 1) if row_breaks else 1
    return max(1, rows), cols


def _pair_labels_with_targets(
    labels: List[Dict[str, Any]],
    underlines: List[List[float]],
    boxes: List[List[float]],
    card_w_pt: float,
    card_h_pt: float,
) -> List[Dict[str, Any]]:
    fields: List[Dict[str, Any]] = []
    used_ids = set()
    used_ul_idx = set()

    logo_noise = ("happy", "thought", "tej gyan", "thetej", "gyar", "gyat", "the tej")
    # Ignore watermark/logo OCR noise and non-Latin gibberish from Latin-only fallback
    clean_labels = []
    for lbl in labels:
        raw_t = lbl["text"].strip()
        low_t = raw_t.lower()
        if len(raw_t) < 2:
            continue
        if any(skip in low_t for skip in logo_noise):
            continue
        if sum(1 for ch in raw_t if "\u4e00" <= ch <= "\u9fff") > 0:
            continue
        if lbl["confidence"] < 0.55 and re.fullmatch(r"[:\-\._\sA-Za-z]{1,4}", raw_t):
            continue
        clean_labels.append(lbl)

    clean_labels.sort(key=lambda l: (round(l["rect"][1] / 12.0), l["rect"][0]))

    for idx, lbl in enumerate(clean_labels):
        lx0, ly0, lx1, ly1 = lbl["rect"]
        l_mid_y = (ly0 + ly1) / 2.0
        fid = _sanitize_field_id(lbl["text"], idx)
        if fid in used_ids:
            fid = f"{fid}_{idx + 1}"

        matched_box = None
        for b in boxes:
            bx0, by0, bx1, by1 = b
            if bx0 >= lx1 - 8 and abs((by0 + by1) / 2.0 - l_mid_y) < 18:
                if matched_box is None or bx0 < matched_box[0]:
                    matched_box = b

        matched_ul = None
        matched_ul_idx = None
        if matched_box is None:
            for ui, u in enumerate(underlines):
                ux0, uy, ux1 = u
                if ui in used_ul_idx:
                    continue
                if ux0 >= lx1 - 16 and abs(uy - ly1) < 16:
                    if matched_ul is None or ux0 < matched_ul[0]:
                        matched_ul = u
                        matched_ul_idx = ui

        if matched_box:
            bx0, by0, bx1, by1 = matched_box
            fields.append({
                "id": fid,
                "label": lbl["text"].rstrip(":").strip(),
                "aliases": [lbl["text"].rstrip(":").strip()],
                "start_x": round(bx0 + 3.0, 1),
                "baseline_y": round(by1 - 4.0, 1),
                "max_width": round(max(30.0, (bx1 - bx0) - 6.0), 1),
                "underline": None,
                "fontsize": 14.0,
                "min_fontsize": 7.0,
                "allow_wrap": False,
                "bold": True,
                "border_width": 0.0,
                "capitalize": True,
                "align": "center",
                "min_digits": 4 if fid == "khoji_no" else 0,
                "extend_underline": False,
                "confidence": round(min(0.99, lbl["confidence"]), 2),
                "source": lbl["source"] + "+box",
            })
            used_ids.add(fid)
        elif matched_ul:
            ux0, uy, ux1 = matched_ul
            used_ul_idx.add(matched_ul_idx)
            fields.append({
                "id": fid,
                "label": lbl["text"].rstrip(":").strip(),
                "aliases": [lbl["text"].rstrip(":").strip()],
                "start_x": round(ux0 + 3.0, 1),
                "baseline_y": round(uy - 4.0, 1),
                "max_width": round(max(40.0, (ux1 - ux0) - 5.0), 1),
                "underline": [round(ux0, 1), round(uy, 1), round(ux1, 1)],
                "fontsize": 14.0,
                "min_fontsize": 7.0,
                "allow_wrap": True,
                "bold": True,
                "border_width": 0.0,
                "capitalize": True,
                "align": "left",
                "min_digits": 4 if fid == "khoji_no" else 0,
                "extend_underline": True,
                "confidence": round(min(0.99, lbl["confidence"]), 2),
                "source": lbl["source"] + "+line",
            })
            used_ids.add(fid)

    # Always emit unmatched detected underlines so Hindi/rasterized templates are still editable right away!
    for ui, u in enumerate(underlines):
        if ui in used_ul_idx:
            continue
        ux0, uy, ux1 = u
        fnum = len(fields) + 1
        fid = f"field_{fnum}"
        while fid in used_ids:
            fnum += 1
            fid = f"field_{fnum}"
        fields.append({
            "id": fid,
            "label": f"Field {fnum}",
            "aliases": [f"Field {fnum}"],
            "start_x": round(ux0 + 3.0, 1),
            "baseline_y": round(uy - 4.0, 1),
            "max_width": round(max(40.0, (ux1 - ux0) - 5.0), 1),
            "underline": [round(ux0, 1), round(uy, 1), round(ux1, 1)],
            "fontsize": 13.0,
            "min_fontsize": 7.0,
            "allow_wrap": True,
            "bold": True,
            "border_width": 0.0,
            "capitalize": True,
            "align": "left",
            "min_digits": 0,
            "extend_underline": True,
            "confidence": 0.60,
            "source": "underline_auto",
        })
        used_ids.add(fid)

    fields.sort(key=lambda f: (round(f["baseline_y"] / 12.0), f["start_x"]))
    return fields


def analyze_template_file(
    file_path: str,
    page_index: int = 0,
    use_ocr: bool = True,
    gemini_api_key: Optional[str] = None,
    include_full_preview: bool = False,
) -> Dict[str, Any]:
    """Analyzes a PDF or image template and returns grid, card dimensions, OCR labels, and editable field definitions."""
    ext = os.path.splitext(file_path)[1].lower()
    is_pdf = ext == ".pdf"

    pdf_doc = None
    try:
        if is_pdf:
            pdf_doc = pymupdf.open(file_path)
            p_idx = min(max(0, page_index), len(pdf_doc) - 1)
            page = pdf_doc[p_idx]
            page_w_pt, page_h_pt = float(page.rect.width), float(page.rect.height)
            pix = page.get_pixmap(dpi=150)
            rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
            if pix.n == 4:
                img_bgr = cv2.cvtColor(rgb, cv2.COLOR_RGBA2BGR)
            elif pix.n == 1:
                img_bgr = cv2.cvtColor(rgb, cv2.COLOR_GRAY2BGR)
            else:
                img_bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
            pages_total = len(pdf_doc)
        else:
            raw_bytes = np.fromfile(file_path, dtype=np.uint8)
            img_bgr = cv2.imdecode(raw_bytes, cv2.IMREAD_COLOR) if raw_bytes.size else None
            if img_bgr is None:
                raise ValueError(f"Could not read image template: {file_path}")
            ih, iw = img_bgr.shape[:2]
            # Normalize to A4 proportions if portrait, else landscape A4
            if iw <= ih:
                page_w_pt, page_h_pt = 595.28, 841.89
            else:
                page_w_pt, page_h_pt = 841.89, 595.28
            pages_total = 1
            p_idx = 0

        # 1. Detect grid (solid lines first, underline periodicity fallback for dashed/borderless sheets)
        rows, cols = _detect_grid_from_image(img_bgr)
        if rows == 1 and cols == 1:
            page_uls, _ = _detect_underlines_and_boxes(img_bgr, page_w_pt, page_h_pt)
            rows, cols = _infer_grid_from_underlines(page_uls, page_w_pt, page_h_pt)
        card_w_pt = round(page_w_pt / cols, 2)
        card_h_pt = round(page_h_pt / rows, 2)

        ih, iw = img_bgr.shape[:2]
        card_px_w = max(1, iw // cols)
        card_px_h = max(1, ih // rows)
        card_bgr = img_bgr[0:card_px_h, 0:card_px_w]

        # 2. Detect underlines & boxes on card 0
        underlines, boxes = _detect_underlines_and_boxes(card_bgr, card_w_pt, card_h_pt)

        # 3. Extract labels (native vector first, then RapidOCR)
        detected_labels: List[Dict[str, Any]] = []
        engine_used = "geometry"
        if is_pdf and pdf_doc is not None:
            card_rect_pt = pymupdf.Rect(0, 0, card_w_pt, card_h_pt)
            detected_labels = _extract_vector_text_on_card(pdf_doc[p_idx], card_rect_pt)
            if detected_labels:
                engine_used = "vector"

        if not detected_labels and use_ocr:
            try:
                detected_labels = _run_rapidocr_on_card(card_bgr, card_w_pt, card_h_pt)
                engine_used = "rapidocr"
            except Exception as ocr_err:
                engine_used = f"ocr_error:{ocr_err}"

        # 4. Pair labels with underlines/boxes
        fields = _pair_labels_with_targets(detected_labels, underlines, boxes, card_w_pt, card_h_pt)

        # 5. Optional Gemini Vision refinement
        ok_png, png_buf = cv2.imencode(".png", card_bgr)
        card_png_bytes = png_buf.tobytes() if ok_png else b""
        if gemini_api_key and card_png_bytes:
            ai_res = _call_gemini_vision(card_png_bytes, card_w_pt, card_h_pt, gemini_api_key)
            if ai_res and isinstance(ai_res.get("fields"), list) and ai_res["fields"]:
                engine_used = "gemini+ocr"
                ai_fields = []
                for i, f in enumerate(ai_res["fields"]):
                    lbl = str(f.get("label") or f"Field {i + 1}")
                    fid = _sanitize_field_id(lbl, i)
                    ul = f.get("underline")
                    ai_fields.append({
                        "id": fid,
                        "label": lbl,
                        "aliases": [lbl],
                        "start_x": float(f.get("start_x", 20.0)),
                        "baseline_y": float(f.get("baseline_y", 40.0)),
                        "max_width": float(f.get("max_width", 120.0)),
                        "underline": ul if isinstance(ul, list) and len(ul) == 3 else None,
                        "fontsize": 14.0,
                        "min_fontsize": 7.0,
                        "allow_wrap": True,
                        "bold": True,
                        "border_width": 0.0,
                        "capitalize": True,
                        "align": str(f.get("align", "left")),
                        "min_digits": 4 if fid == "khoji_no" else 0,
                        "extend_underline": bool(ul),
                        "confidence": 0.95,
                        "source": "gemini_vision",
                    })
                fields = ai_fields

        # Encode card preview as base64 data URI for the interactive designer canvas
        card_preview_uri = (
            "data:image/png;base64," + base64.b64encode(card_png_bytes).decode("ascii")
            if card_png_bytes
            else ""
        )

        # Also encode full page thumbnail only when requested (keeps IPC payloads tiny & fast)
        full_preview_uri = ""
        if include_full_preview:
            ok_full, full_buf = cv2.imencode(".png", img_bgr)
            if ok_full:
                full_preview_uri = "data:image/png;base64," + base64.b64encode(full_buf.tobytes()).decode("ascii")

        return {
            "page": {"width": page_w_pt, "height": page_h_pt, "pages_total": pages_total, "page_index": p_idx},
            "grid": {"rows": rows, "cols": cols, "card_width": card_w_pt, "card_height": card_h_pt},
            "engine_used": engine_used,
            "detected_labels": detected_labels,
            "underlines": underlines,
            "boxes": boxes,
            "fields": fields,
            "card_preview_data_uri": card_preview_uri,
            "full_preview_data_uri": full_preview_uri,
        }
    finally:
        if pdf_doc is not None:
            pdf_doc.close()
