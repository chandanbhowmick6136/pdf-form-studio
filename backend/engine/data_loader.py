import csv
import os
import shutil
import tempfile
import zipfile
from typing import List, Dict, Any
import openpyxl

def _is_apple_numbers_archive(file_path: str) -> bool:
    """Returns True if the file is a ZIP-based Apple Numbers archive (contains Index/Document.iwa)."""
    try:
        if not zipfile.is_zipfile(file_path):
            return False
        with zipfile.ZipFile(file_path, "r") as zf:
            names = zf.namelist()
            return "Index/Document.iwa" in names or any(n.startswith("Index/Tables/") for n in names)
    except Exception:
        return False

def _clean_cell_value(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val).strip()

def _load_numbers(file_path: str) -> List[Dict[str, Any]]:
    import numbers_parser
    tmp_path = None
    try:
        target_path = file_path
        # numbers_parser expects a .numbers path when opening iWork archives
        if not file_path.lower().endswith(".numbers"):
            fd, tmp_path = tempfile.mkstemp(suffix=".numbers")
            os.close(fd)
            shutil.copy2(file_path, tmp_path)
            target_path = tmp_path

        doc = numbers_parser.Document(target_path)
        if not doc.sheets or not doc.sheets[0].tables:
            return []

        table = doc.sheets[0].tables[0]
        if table.num_rows < 2:
            return []

        raw_headers = [table.cell(0, c).value for c in range(table.num_cols)]
        # Trim trailing empty columns
        last_valid_col = len(raw_headers) - 1
        while last_valid_col >= 0 and (raw_headers[last_valid_col] is None or str(raw_headers[last_valid_col]).strip() == ""):
            last_valid_col -= 1
        col_count = last_valid_col + 1
        if col_count <= 0:
            return []

        headers = [
            str(raw_headers[c]).strip() if raw_headers[c] is not None and str(raw_headers[c]).strip() else f"col_{c}"
            for c in range(col_count)
        ]

        records = []
        for r in range(1, table.num_rows):
            row_vals = [table.cell(r, c).value for c in range(col_count)]
            if all(v is None or str(v).strip() == "" for v in row_vals):
                continue
            record = {h: _clean_cell_value(v) for h, v in zip(headers, row_vals)}
            records.append(record)
        return records
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass

def load_dataset(file_path: str) -> List[Dict[str, Any]]:
    """
    Loads data from CSV, Excel (.xlsx/.xlsm), or Apple Numbers (.numbers or Numbers-saved .xlsx).
    """
    ext = os.path.splitext(file_path)[1].lower()
    records = []
    
    if ext == ".csv":
        with open(file_path, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for row in reader:
                clean_row = {str(k).strip(): str(v).strip() for k, v in row.items() if k is not None}
                records.append(clean_row)

    elif ext == ".numbers" or _is_apple_numbers_archive(file_path):
        return _load_numbers(file_path)
                
    elif ext in [".xlsx", ".xlsm"]:
        wb = openpyxl.load_workbook(file_path, data_only=True)
        sheet = wb.active
        all_rows = list(sheet.iter_rows())
        if not all_rows:
            return []

        raw_headers = [cell.value for cell in all_rows[0]]
        last_valid_col = len(raw_headers) - 1
        while last_valid_col >= 0 and (raw_headers[last_valid_col] is None or str(raw_headers[last_valid_col]).strip() == ""):
            last_valid_col -= 1
        col_count = last_valid_col + 1
        if col_count <= 0:
            return []

        headers = [
            str(raw_headers[i]).strip() if raw_headers[i] is not None and str(raw_headers[i]).strip() else f"col_{i}"
            for i in range(col_count)
        ]
        for row in all_rows[1:]:
            row_cells = row[:col_count]
            if all(cell.value is None for cell in row_cells):
                continue
            record = {}
            for h, cell in zip(headers, row_cells):
                val = _clean_cell_value(cell.value)
                # If text value is empty, check if cell has a background fill color
                if not val and ("color" in h.lower() or "batch" in h.lower()):
                    if cell.fill and hasattr(cell.fill, "start_color") and cell.fill.start_color:
                        rgb = getattr(cell.fill.start_color, "rgb", None)
                        if rgb and isinstance(rgb, str) and len(rgb) in (6, 8):
                            val = "#" + rgb[-6:]
                record[h] = val
            records.append(record)
            
    else:
        raise ValueError(f"Unsupported file format: {ext}. Please upload .csv, .xlsx, or .numbers")
        
    return records

