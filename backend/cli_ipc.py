import base64
import json
import os
import re
import shutil
import sys
import traceback
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")

import pymupdf

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from backend.engine.column_matcher import suggest_field_mappings
from backend.engine.compositor import FormCompositor
from backend.engine.data_loader import load_dataset
from backend.engine.ocr_detector import analyze_template_file

PROFILES_DIR = os.path.join(BASE_DIR, "backend", "profiles")
SYMBOLS_DIR = os.path.join(BASE_DIR, "backend", "assets", "symbols")
TEMPLATES_DIR = os.path.join(BASE_DIR, "backend", "assets", "templates")
OUTPUT_DIR = os.path.join(BASE_DIR, "backend", "output")
PREVIEW_DIR = os.path.join(OUTPUT_DIR, "previews")

for _d in (PROFILES_DIR, SYMBOLS_DIR, TEMPLATES_DIR, OUTPUT_DIR, PREVIEW_DIR):
    os.makedirs(_d, exist_ok=True)


def _safe_id(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(name or "").strip().lower()).strip("_")
    return cleaned or "custom_template"


def _parse_page_range(range_str: str, max_pages: int) -> List[int]:
    """Parses strings like '1-3, 5, 8-10' into sorted 0-based page indices."""
    indices = set()
    for part in str(range_str or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_s, b_s = part.split("-", 1)
            if a_s.strip().isdigit() and b_s.strip().isdigit():
                a, b = int(a_s.strip()), int(b_s.strip())
                for p in range(max(1, min(a, b)), min(max_pages, max(a, b)) + 1):
                    indices.add(p - 1)
        elif part.isdigit():
            p = int(part)
            if 1 <= p <= max_pages:
                indices.add(p - 1)
    return sorted(indices)


def _apply_field_mapping(records: List[Dict[str, Any]], field_mapping: Dict[str, str]) -> List[Dict[str, Any]]:
    if not field_mapping:
        return records
    batch_explicitly_off = ("category" in field_mapping) and (not str(field_mapping.get("category") or "").strip())
    mapped_records = []
    for r in records:
        new_r = dict(r)
        for target_field, src_col in field_mapping.items():
            if src_col and src_col in r:
                new_r[target_field] = r[src_col]
        if batch_explicitly_off:
            new_r["_batch_disabled"] = True
        mapped_records.append(new_r)
    return mapped_records


def handle_request(req: Dict[str, Any], emit_progress: Optional[Callable[[int, int, str], None]] = None) -> Dict[str, Any]:
    cmd = req.get("command")

    if cmd == "ping":
        return {"success": True, "message": "pong"}

    elif cmd == "get_profiles":
        profiles = []
        for fname in sorted(os.listdir(PROFILES_DIR)):
            if fname.endswith(".json"):
                fpath = os.path.join(PROFILES_DIR, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        p = json.load(f)
                        p.setdefault("profile_id", os.path.splitext(fname)[0])
                        profiles.append(p)
                except Exception:
                    continue
        return {"success": True, "profiles": profiles}

    elif cmd == "save_profile":
        profile_data = req.get("profile")
        if not isinstance(profile_data, dict):
            return {"success": False, "error": "Invalid profile object"}
        pid = _safe_id(profile_data.get("profile_id") or profile_data.get("name"))
        profile_data["profile_id"] = pid
        target_path = os.path.join(PROFILES_DIR, f"{pid}.json")
        with open(target_path, "w", encoding="utf-8") as f:
            json.dump(profile_data, f, indent=2, ensure_ascii=False)
        return {"success": True, "profile_id": pid, "saved_path": target_path, "profile": profile_data}

    elif cmd == "delete_profile":
        pid = _safe_id(req.get("profile_id", ""))
        if pid == "tej_gyan_8_up_default":
            return {"success": False, "error": "Cannot delete the built-in default template."}
        target_path = os.path.join(PROFILES_DIR, f"{pid}.json")
        if os.path.exists(target_path):
            os.remove(target_path)
            return {"success": True, "deleted": pid}
        return {"success": False, "error": f"Profile not found: {pid}"}

    elif cmd == "get_symbols":
        symbols = []
        for fname in sorted(os.listdir(SYMBOLS_DIR)):
            if fname.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                fpath = os.path.join(SYMBOLS_DIR, fname)
                data_uri = ""
                try:
                    with open(fpath, "rb") as f:
                        b64 = base64.b64encode(f.read()).decode("ascii")
                    ext = os.path.splitext(fname)[1].lower().lstrip(".")
                    mime = "jpeg" if ext == "jpg" else ext
                    data_uri = f"data:image/{mime};base64,{b64}"
                except Exception:
                    pass
                symbols.append({"name": fname, "path": fpath, "data_uri": data_uri})
        return {"success": True, "symbols": symbols}

    elif cmd == "upload_symbol":
        src = req.get("file_path")
        if not src or not os.path.exists(src):
            return {"success": False, "error": "Symbol file not found."}
        ext = os.path.splitext(src)[1].lower()
        base = _safe_id(os.path.splitext(os.path.basename(src))[0]) + ext
        dest = os.path.join(SYMBOLS_DIR, base)
        shutil.copy2(src, dest)
        return {"success": True, "name": base, "path": dest}

    elif cmd == "load_data":
        file_path = req.get("file_path")
        if not file_path:
            file_path = os.path.join(BASE_DIR, "backend", "data", "sample_participants.csv")
        if not os.path.exists(file_path):
            return {"success": False, "error": f"File not found: {file_path}"}
        records = load_dataset(file_path)
        columns = list(records[0].keys()) if records else []
        fields = req.get("fields") or [
            {"id": "khoji_no", "label": "Khoji No."},
            {"id": "zone", "label": "Zone"},
            {"id": "khoji_name", "label": "Khoji Name"},
        ]
        suggestions = suggest_field_mappings(columns, records[:50], fields)

        # Compute batch distribution and unmatched values using active profile
        profile_id = req.get("profile_id", "tej_gyan_8_up_default")
        profile_path = os.path.join(PROFILES_DIR, f"{profile_id}.json")
        comp = FormCompositor(profile_path=profile_path, symbols_dir=SYMBOLS_DIR)
        batch_col = suggestions.get("category", {}).get("column")
        batch_summary = []
        unmatched = []
        if batch_col:
            counts: Dict[str, int] = {}
            for r in records:
                raw = str(r.get(batch_col, "")).strip()
                if not raw:
                    continue
                counts[raw] = counts.get(raw, 0) + 1
            for val, cnt in sorted(counts.items(), key=lambda x: -x[1]):
                mapped_key = comp.normalize_category(val)
                item = {"value": val, "count": cnt, "mapped_key": mapped_key}
                batch_summary.append(item)
                if mapped_key == "__unmatched__":
                    unmatched.append(item)

        return {
            "success": True,
            "file_path": file_path,
            "total_records": len(records),
            "columns": columns,
            "records": records,
            "preview": records[:25],
            "suggestions": suggestions,
            "batch_summary": batch_summary,
            "unmatched_batches": unmatched,
        }

    elif cmd == "suggest_mappings":
        columns = req.get("columns") or []
        sample_rows = req.get("sample_rows") or []
        fields = req.get("fields") or []
        return {"success": True, "suggestions": suggest_field_mappings(columns, sample_rows, fields)}

    elif cmd == "analyze_template":
        src_path = req.get("file_path")
        if not src_path or not os.path.exists(src_path):
            return {"success": False, "error": f"Template file not found: {src_path or '(empty path)'}"}
        # Copy template into managed templates dir so profile remains portable
        ext = os.path.splitext(src_path)[1].lower()
        safe_name = _safe_id(os.path.splitext(os.path.basename(src_path))[0]) + ext
        managed_path = os.path.join(TEMPLATES_DIR, safe_name)
        try:
            same = os.path.exists(managed_path) and os.path.samefile(src_path, managed_path)
            if not same:
                shutil.copy2(src_path, managed_path)
            target_path = managed_path
        except shutil.SameFileError:
            target_path = managed_path
        except Exception:
            target_path = src_path

        gemini_key = req.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY")
        use_ocr = bool(req.get("use_ocr", True))
        include_full_preview = bool(req.get("include_full_preview", False))
        analysis = analyze_template_file(
            file_path=target_path,
            page_index=int(req.get("page_index", 0)),
            use_ocr=use_ocr,
            gemini_api_key=gemini_key,
            include_full_preview=include_full_preview,
        )
        analysis["source_file"] = target_path
        analysis["file_name"] = safe_name
        return {"success": True, **analysis}

    elif cmd == "preview_card":
        profile_data = req.get("profile")
        profile_id = req.get("profile_id", "tej_gyan_8_up_default")
        profile_path = os.path.join(PROFILES_DIR, f"{profile_id}.json")
        comp = FormCompositor(
            profile_path=profile_path if not profile_data else None,
            symbols_dir=SYMBOLS_DIR,
            profile_data=profile_data,
        )
        record = req.get("record") or {
            "khoji_no": "101",
            "zone": "Ahilyanagar",
            "khoji_name": "Badve Kavita Rahul",
            "category": "Blue Hook",
        }
        data_uri = comp.render_single_card_base64(record=record, dpi=int(req.get("dpi", 150)))
        return {"success": True, "image_data_uri": data_uri}

    elif cmd == "generate":
        profile_id = req.get("profile_id", "tej_gyan_8_up_default")
        profile_data = req.get("profile")
        file_path = req.get("file_path")
        records = req.get("records")
        custom_rules = req.get("rules")
        field_mapping = req.get("field_mapping") or {}
        export_batches = req.get("export_batches")
        render_all_previews = bool(req.get("render_all_previews", False))
        batch_explicitly_off = ("category" in field_mapping) and (not str(field_mapping.get("category") or "").strip())
        group_by_batch = req.get("group_by_batch")

        if not records:
            if not file_path:
                file_path = os.path.join(BASE_DIR, "backend", "data", "sample_participants.csv")
            records = load_dataset(file_path)

        records = _apply_field_mapping(records, field_mapping)

        profile_path = os.path.join(PROFILES_DIR, f"{profile_id}.json")
        output_pdf = os.path.join(OUTPUT_DIR, "filled_cards.pdf")

        compositor = FormCompositor(
            profile_path=profile_path if not profile_data else None,
            symbols_dir=SYMBOLS_DIR,
            profile_data=profile_data,
        )
        if custom_rules:
            compositor.apply_override_rules(custom_rules)

        result = compositor.render_batch_detailed(
            records=records,
            output_pdf_path=output_pdf,
            preview_dir=PREVIEW_DIR,
            progress_cb=emit_progress,
            export_batches=export_batches,
            render_all_previews=render_all_previews,
            group_by_batch=False if batch_explicitly_off else group_by_batch,
            use_batch_rules=not batch_explicitly_off,
        )
        return {"success": True, **result}

    elif cmd == "render_pdf_page":
        pdf_path = req.get("pdf_path") or os.path.join(OUTPUT_DIR, "filled_cards.pdf")
        if not os.path.exists(pdf_path):
            return {"success": False, "error": f"PDF not found: {pdf_path}"}
        page_num = max(1, int(req.get("page_number", 1)))
        dpi = max(60, min(260, int(req.get("dpi", 150))))
        doc = pymupdf.open(pdf_path)
        try:
            total = len(doc)
            if total == 0:
                return {"success": False, "error": "PDF has 0 pages."}
            idx = min(total - 1, page_num - 1)
            pix = doc[idx].get_pixmap(dpi=dpi)
            data_uri = "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode("ascii")
            return {"success": True, "page_number": idx + 1, "pages_count": total, "image_data_uri": data_uri}
        finally:
            doc.close()

    elif cmd == "export_subset":
        pdf_path = req.get("pdf_path") or os.path.join(OUTPUT_DIR, "filled_cards.pdf")
        if not os.path.exists(pdf_path):
            return {"success": False, "error": "Generate a PDF first."}
        range_str = req.get("page_range", "")
        batch_keys = req.get("batch_keys") or []
        dest_pdf = os.path.join(OUTPUT_DIR, "exported_subset.pdf")

        src = pymupdf.open(pdf_path)
        dst = pymupdf.open()
        try:
            selected: List[int] = []
            if batch_keys and os.path.exists(pdf_path + ".meta.json"):
                with open(pdf_path + ".meta.json", "r", encoding="utf-8") as mf:
                    meta = json.load(mf)
                allowed = set(batch_keys)
                selected = [p["page_number"] - 1 for p in meta.get("pages", []) if p.get("category_key") in allowed]
            elif range_str:
                selected = _parse_page_range(range_str, len(src))
            else:
                selected = list(range(len(src)))

            if not selected:
                return {"success": False, "error": "No pages matched your export selection."}
            for idx in selected:
                dst.insert_pdf(src, from_page=idx, to_page=idx)
            dst.save(dest_pdf, garbage=3, deflate=True)
            return {"success": True, "pdf_path": dest_pdf, "pages_count": len(selected)}
        finally:
            src.close()
            dst.close()

    else:
        return {"success": False, "error": f"Unknown command: {cmd}"}


def main():
    if len(sys.argv) > 1 and sys.argv[1].startswith("{"):
        try:
            req = json.loads(sys.argv[1])
            res = handle_request(req)
            print(json.dumps(res, ensure_ascii=False))
            return
        except Exception as e:
            print(json.dumps({"success": False, "error": str(e)}))
            return

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req_id = None
        try:
            req = json.loads(line)
            req_id = req.get("request_id")

            def _emit_progress(current: int, total: int, message: str):
                ev = {
                    "event": "progress",
                    "request_id": req_id,
                    "current": current,
                    "total": total,
                    "message": message,
                }
                sys.stdout.write(json.dumps(ev, ensure_ascii=False) + "\n")
                sys.stdout.flush()

            res = handle_request(req, emit_progress=_emit_progress)
            if req_id is not None:
                res["request_id"] = req_id
            sys.stdout.write(json.dumps(res, ensure_ascii=False) + "\n")
            sys.stdout.flush()
        except BrokenPipeError:
            return
        except Exception as e:
            log_path = os.path.join(OUTPUT_DIR, "ipc.log")
            try:
                with open(log_path, "a", encoding="utf-8") as lf:
                    lf.write(f"[{datetime.now().isoformat()}] [python-error] cmd={line[:120]}\n{traceback.format_exc()}\n")
            except Exception:
                pass
            err = {"success": False, "error": str(e)}
            if req_id is not None:
                err["request_id"] = req_id
            try:
                sys.stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
                sys.stdout.flush()
            except BrokenPipeError:
                return


if __name__ == "__main__":
    main()
