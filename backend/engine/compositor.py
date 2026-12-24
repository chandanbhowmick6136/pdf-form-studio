import base64
import copy
import json
import os
from typing import Any, Callable, Dict, List, Optional, Tuple

import pymupdf

ASSETS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
FONTS_DIR = os.path.join(ASSETS_DIR, "fonts")
_FALLBACK_FONT = (
    "/Library/Fonts/Arial Unicode.ttf"
    if os.path.exists("/Library/Fonts/Arial Unicode.ttf")
    else "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"
)

FONT_REGULAR_PATH = (
    os.path.join(FONTS_DIR, "Poppins-Regular.ttf")
    if os.path.exists(os.path.join(FONTS_DIR, "Poppins-Regular.ttf"))
    else _FALLBACK_FONT
)
FONT_SEMIBOLD_PATH = (
    os.path.join(FONTS_DIR, "Poppins-SemiBold.ttf")
    if os.path.exists(os.path.join(FONTS_DIR, "Poppins-SemiBold.ttf"))
    else FONT_REGULAR_PATH
)
FONT_BOLD_PATH = (
    os.path.join(FONTS_DIR, "Poppins-Bold.ttf")
    if os.path.exists(os.path.join(FONTS_DIR, "Poppins-Bold.ttf"))
    else FONT_REGULAR_PATH
)

# Backwards-compatible defaults (used only when profile JSON lacks a section)
PAGE_W = 595.28
PAGE_H = 841.89
CARD_W = 297.64
CARD_H = 210.47
FORCE_WHITE_BACKGROUND = False
PRINT_MARGINS = {"top": 18.0, "bottom": 52.0, "left": 14.0, "right": 14.0}

TYPOGRAPHY_CONFIG = {
    "khoji_no": {"fontsize": 25.0, "bold": True, "border_width": 0.006, "capitalize": True, "align": "center", "min_digits": 4},
    "zone": {"fontsize": 16.0, "bold": True, "border_width": 0.002, "capitalize": True, "align": "left"},
    "khoji_name": {"fontsize": 16.0, "bold": True, "border_width": 0.002, "capitalize": True, "align": "center"},
}


def hex_to_rgb_tuple(hex_color: str, fallback: Tuple[float, float, float] = (0.31, 0.72, 0.74)) -> Tuple[float, float, float]:
    s = str(hex_color or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)
    except ValueError:
        return fallback


def rgb_tuple_to_hex(rgb: Tuple[float, float, float]) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        max(0, min(255, int(round(rgb[0] * 255)))),
        max(0, min(255, int(round(rgb[1] * 255)))),
        max(0, min(255, int(round(rgb[2] * 255)))),
    )


PAGE_MAP = {
    "blue_hook":             {"symbol_file": "sunrise_7v.png",    "color": hex_to_rgb_tuple("#4FB8BD"), "name": "Blue Hook"},
    "orange_triangle":       {"symbol_file": "mountain_7v.png",   "color": hex_to_rgb_tuple("#FCB84D"), "name": "Orange Triangle"},
    "yellow_wave":           {"symbol_file": "waves_7v.png",      "color": hex_to_rgb_tuple("#F2EB73"), "name": "Yellow Wave"},
    "black_knot":            {"symbol_file": "ankh_cross_7v.png", "white_symbol_file": "ankh_cross_white_7v.png", "color": hex_to_rgb_tuple("#323538"), "is_dark": True, "name": "Black Knot"},
    "light_yellow_football": {"symbol_file": "football_7v.png",   "color": hex_to_rgb_tuple("#E6E6BD"), "name": "Light Yellow Football"},
    "dark_pink_wave":        {"symbol_file": "waves_7v.png",      "color": hex_to_rgb_tuple("#FC7ABA"), "name": "Dark Pink Wave"},
    "dark_green_football":   {"symbol_file": "football_7v.png",   "color": hex_to_rgb_tuple("#57D173"), "name": "Dark Green Football"},
    "khaki_square":          {"symbol_file": "arch_gate_7v.png",  "color": hex_to_rgb_tuple("#CCB38F"), "name": "Khaki Square"},
    "digital_football":      {"symbol_file": "football_7v.png",   "bg_image": "digital_rainbow_bg.png", "color": hex_to_rgb_tuple("#D9F0FA"), "name": "Digital Football"},
    "light_green_loop":      {"symbol_file": "double_arc_7v.png", "color": hex_to_rgb_tuple("#BAE357"), "name": "Light Green Loop"},
    "red_hook":              {"symbol_file": "sunrise_7v.png",    "color": hex_to_rgb_tuple("#EB5C5C"), "name": "Red Hook"},
    "black_logo":            {"symbol_file": "",                  "symbol_is_logo": True, "color": hex_to_rgb_tuple("#323538"), "is_dark": True, "name": "Black Logo"},
    "light_pink_knot":       {"symbol_file": "ankh_cross_7v.png", "color": hex_to_rgb_tuple("#F5D1E3"), "name": "Light Pink Knot"},
    "brown_triangle":        {"symbol_file": "mountain_7v.png",   "color": hex_to_rgb_tuple("#D9825E"), "name": "Brown Triangle"},
    "purple_loop":           {"symbol_file": "double_arc_7v.png", "color": hex_to_rgb_tuple("#A373CC"), "name": "Purple Loop"},
    "light_blue_square":     {"symbol_file": "arch_gate_7v.png",  "color": hex_to_rgb_tuple("#70DEEB"), "name": "Light Blue Square"},
    "sky_blue_square":       {"symbol_file": "arch_gate_7v.png",  "color": hex_to_rgb_tuple("#CCEBEB"), "name": "Sky Blue Square"},
}


class FormCompositor:
    """Profile-driven multi-form PDF compositor supporting both programmatic cards and custom PDF/image backgrounds."""

    def __init__(
        self,
        profile_path: Optional[str] = None,
        master_template_path: Optional[str] = None,
        symbols_dir: Optional[str] = None,
        profile_data: Optional[Dict[str, Any]] = None,
    ):
        self.profile_path = profile_path
        self.symbols_dir = symbols_dir or os.path.join(ASSETS_DIR, "symbols")
        self.master_template_path = master_template_path or os.path.join(ASSETS_DIR, "template_8_up_master.jpg")

        self.profile = self._load_profile(profile_path, profile_data)

        self.font_regular = pymupdf.Font(fontfile=FONT_REGULAR_PATH)
        self.font_semibold = pymupdf.Font(fontfile=FONT_SEMIBOLD_PATH)
        self.font_bold = pymupdf.Font(fontfile=FONT_BOLD_PATH)
        self.font = self.font_bold

        self.logo_path = self._resolve_logo_path()
        self.page_map = self._build_page_map_from_profile(self.profile)
        self.custom_rules_list: List[Dict[str, Any]] = list(self.profile.get("batch_rules") or [])
        self._cached_bg_stream: Dict[Tuple[Any, ...], bytes] = {}

    def _load_profile(self, profile_path: Optional[str], profile_data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        loaded: Dict[str, Any] = {}
        if profile_data and isinstance(profile_data, dict):
            loaded = copy.deepcopy(profile_data)
        elif profile_path and os.path.exists(profile_path):
            with open(profile_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)

        # Ensure safe structural defaults
        loaded.setdefault("profile_id", "custom_profile")
        loaded.setdefault("name", "Custom Template")
        loaded.setdefault("mode", "programmatic")
        is_custom_bg = bool((loaded.get("background") or {}).get("source_file"))
        loaded.setdefault("group_by_batch", not is_custom_bg)
        page = loaded.setdefault("page", {})
        page.setdefault("width", PAGE_W)
        page.setdefault("height", PAGE_H)
        margins = page.setdefault("margins", {})
        for k, v in PRINT_MARGINS.items():
            margins.setdefault(k, v)

        grid = loaded.setdefault("grid", {})
        rows = max(1, int(grid.get("rows", 4)))
        cols = max(1, int(grid.get("cols", 2)))
        grid["rows"] = rows
        grid["cols"] = cols
        grid.setdefault("card_width", float(page["width"]) / cols)
        grid.setdefault("card_height", float(page["height"]) / rows)
        grid.setdefault("border_width", 0.6)

        bg = loaded.setdefault("background", {})
        bg.setdefault("source_file", None)
        bg.setdefault("source_page", 0)
        bg.setdefault("force_white", FORCE_WHITE_BACKGROUND)
        bg.setdefault("show_labels", True)
        bg.setdefault("show_underlines", True)
        bg.setdefault("show_symbol", True)
        bg.setdefault("show_logo", True)

        if "batch_rules" not in loaded:
            loaded["batch_rules"] = [
                {
                    "key": k,
                    "name": v.get("name", k),
                    "match_values": [v.get("name", k)],
                    "color": rgb_tuple_to_hex(v["color"]),
                    "symbol_file": v.get("symbol_file", ""),
                    "white_symbol_file": v.get("white_symbol_file", ""),
                    "bg_image": v.get("bg_image", ""),
                    "symbol_is_logo": bool(v.get("symbol_is_logo", False)),
                    "is_dark": bool(v.get("is_dark", False)),
                }
                for k, v in PAGE_MAP.items()
            ]
        return loaded

    def _resolve_logo_path(self) -> str:
        logo_cfg = self.profile.get("logo") or {}
        custom_asset = logo_cfg.get("asset")
        if custom_asset:
            cand = custom_asset if os.path.isabs(custom_asset) else os.path.join(ASSETS_DIR, custom_asset)
            if os.path.exists(cand):
                return cand
        tight = os.path.join(ASSETS_DIR, "logo_colorful_tight.png")
        if os.path.exists(tight):
            return tight
        raw = os.path.join(ASSETS_DIR, "logo_colorful.png")
        return raw if os.path.exists(raw) else ""

    def _build_page_map_from_profile(self, profile: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        pmap: Dict[str, Dict[str, Any]] = {}
        for rule in profile.get("batch_rules") or []:
            key = str(rule.get("key") or rule.get("name") or "").strip().lower().replace(" ", "_")
            if not key:
                continue
            color_val = rule.get("color") or rule.get("background_color") or "#4FB8BD"
            rgb = tuple(color_val) if isinstance(color_val, (list, tuple)) and len(color_val) == 3 else hex_to_rgb_tuple(str(color_val))
            pmap[key] = {
                "key": key,
                "name": rule.get("name", key),
                "match_values": rule.get("match_values") or ([rule["match_value"]] if rule.get("match_value") else [rule.get("name", key)]),
                "color": rgb,
                "color_hex": rgb_tuple_to_hex(rgb),
                "symbol_file": rule.get("symbol_file") or "",
                "white_symbol_file": rule.get("white_symbol_file") or "",
                "bg_image": rule.get("bg_image") or "",
                "symbol_is_logo": bool(rule.get("symbol_is_logo", False)),
                "is_dark": bool(rule.get("is_dark", False)),
            }
        if not pmap:
            return copy.deepcopy(PAGE_MAP)
        return pmap

    def apply_override_rules(self, rules: Optional[List[Dict[str, Any]]]):
        if not rules:
            return
        self.custom_rules_list = list(rules)
        self.profile["batch_rules"] = list(rules)
        self.page_map = self._build_page_map_from_profile(self.profile)

    def _get_font_bundle(self, bold: bool = True, weight: Optional[str] = None):
        w = str(weight or ("bold" if bold else "regular")).strip().lower()
        if w == "semibold":
            return self.font_semibold, FONT_SEMIBOLD_PATH, "poppins_sb"
        if w == "bold" or bold:
            return self.font_bold, FONT_BOLD_PATH, "poppins_bold"
        return self.font_regular, FONT_REGULAR_PATH, "poppins_reg"

    @staticmethod
    def format_khoji_no(raw_val: str, cfg: Dict[str, Any]) -> str:
        val = str(raw_val or "").strip()
        if not val:
            return ""
        min_digits = int(cfg.get("min_digits") or 0)
        if min_digits > 0:
            if val.endswith(".0") and val[:-2].isdigit():
                val = val[:-2]
            if val.isdigit():
                val = val.zfill(min_digits)
        return val

    @staticmethod
    def apply_casing(text: str, cfg: Dict[str, Any]) -> str:
        if not text:
            return ""
        mode = cfg.get("capitalize") if "capitalize" in cfg else cfg.get("uppercase", False)
        if mode is True or mode in ("upper", "uppercase", "all_caps"):
            return text.upper()
        if mode in ("title", "capitalize", "titlecase"):
            return text.title()
        if mode in ("lower", "lowercase"):
            return text.lower()
        return text

    def draw_auto_fitted_text(
        self,
        page,
        text: str,
        start_x: float,
        baseline_y: float,
        max_width: float,
        base_fontsize: float = 10.5,
        min_single_line_fontsize: float = 6.8,
        allow_wrap: bool = True,
        bold: bool = True,
        border_width: float = 0.0,
        align: str = "left",
        text_color: Tuple[float, float, float] = (0, 0, 0),
        underline_end_x: Optional[float] = None,
        underline_y: Optional[float] = None,
        weight: Optional[str] = None,
    ):
        if not text:
            return

        active_font, active_fontfile, active_fontname = self._get_font_bundle(bold=bold, weight=weight)
        w = active_font.text_length(text, fontsize=base_fontsize)
        stroke_extra = border_width if (bold and border_width > 0) else 0.0
        effective_max = max(10.0, max_width - stroke_extra)
        align_mode = str(align or "left").strip().lower()

        def _aligned_x(txt: str, fsize: float) -> float:
            txt_len = active_font.text_length(txt, fontsize=fsize)
            if align_mode == "center":
                return start_x + max(0.0, (max_width - txt_len) / 2.0)
            if align_mode == "right":
                return start_x + max(0.0, max_width - txt_len)
            return start_x

        def _get_bold_kwargs(fsize: float):
            if not bold or border_width <= 0:
                return {"color": text_color}
            scaled_bw = border_width * (fsize / max(base_fontsize, 1.0))
            return {
                "render_mode": 2,
                "border_width": max(0.01, scaled_bw),
                "color": text_color,
                "fill": text_color,
            }

        def _extend_underline_if_needed(x_pos: float, fsize: float):
            if underline_end_x is not None and underline_y is not None:
                text_len = active_font.text_length(text, fontsize=fsize)
                end_x = x_pos + text_len
                if end_x > underline_end_x:
                    page.draw_line(
                        pymupdf.Point(underline_end_x - 0.5, underline_y),
                        pymupdf.Point(end_x + 3.0, underline_y),
                        color=text_color,
                        width=0.75,
                    )

        # 1. Standard single line
        if w <= effective_max:
            x_pos = _aligned_x(text, base_fontsize)
            page.insert_text(
                pymupdf.Point(x_pos, baseline_y),
                text,
                fontname=active_fontname,
                fontfile=active_fontfile,
                fontsize=base_fontsize,
                **_get_bold_kwargs(base_fontsize),
            )
            _extend_underline_if_needed(x_pos, base_fontsize)
            return

        # 2. Scaled single line
        scaled_size = base_fontsize * (effective_max / w)
        if scaled_size >= min_single_line_fontsize or not allow_wrap:
            y_adj = baseline_y + (base_fontsize - scaled_size) * 0.22
            x_pos = _aligned_x(text, scaled_size)
            page.insert_text(
                pymupdf.Point(x_pos, y_adj),
                text,
                fontname=active_fontname,
                fontfile=active_fontfile,
                fontsize=scaled_size,
                **_get_bold_kwargs(scaled_size),
            )
            _extend_underline_if_needed(x_pos, scaled_size)
            return

        # 3. 2-line word wrap above underline
        words = text.split()
        if len(words) > 1:
            mid = len(words) // 2
            line1 = " ".join(words[:mid])
            line2 = " ".join(words[mid:])
            w1 = active_font.text_length(line1, fontsize=8.0)
            w2 = active_font.text_length(line2, fontsize=8.0)
            s1 = 8.0 * (effective_max / w1) if w1 > effective_max else 8.0
            s2 = 8.0 * (effective_max / w2) if w2 > effective_max else 8.0
            use_size = max(5.8, min(s1, s2, 8.0))
            page.insert_text(
                pymupdf.Point(_aligned_x(line1, use_size), baseline_y - 7.5),
                line1,
                fontname=active_fontname,
                fontfile=active_fontfile,
                fontsize=use_size,
                **_get_bold_kwargs(use_size),
            )
            page.insert_text(
                pymupdf.Point(_aligned_x(line2, use_size), baseline_y + 1.0),
                line2,
                fontname=active_fontname,
                fontfile=active_fontfile,
                fontsize=use_size,
                **_get_bold_kwargs(use_size),
            )
        else:
            fit_size = max(5.5, base_fontsize * (effective_max / w))
            x_pos = _aligned_x(text, fit_size)
            page.insert_text(
                pymupdf.Point(x_pos, baseline_y + 1.0),
                text,
                fontname=active_fontname,
                fontfile=active_fontfile,
                fontsize=fit_size,
                **_get_bold_kwargs(fit_size),
            )

    def normalize_category(self, raw_value: str) -> str:
        val = " ".join(str(raw_value or "").strip().lower().split())
        if not val:
            return next(iter(self.page_map.keys()), "blue_hook")

        # 1. Exact key match in active profile's rules
        key_guess = val.replace(" ", "_")
        if key_guess in self.page_map:
            return key_guess

        # 2. Match against explicit match_values configured in the profile rules
        for key, cfg in self.page_map.items():
            for mv in cfg.get("match_values") or []:
                mv_norm = " ".join(str(mv or "").strip().lower().split())
                if mv_norm and (val == mv_norm):
                    return key

        for key, cfg in self.page_map.items():
            for mv in cfg.get("match_values") or []:
                mv_norm = " ".join(str(mv or "").strip().lower().split())
                if mv_norm and len(mv_norm) >= 3 and mv_norm in val:
                    return key

        # 3. Fuzzy / typo-resilient fallback mapping to official Tej Gyan batches
        def _pick(target_key: str) -> str:
            return target_key if target_key in self.page_map else next(iter(self.page_map.keys()), target_key)

        if ("digital" in val and "football" in val) or val == "digital":
            return _pick("digital_football")
        if ("dark" in val and "green" in val) or ("green" in val and "football" in val):
            return _pick("dark_green_football")
        if ("light" in val and "yellow" in val) or ("yellow" in val and "football" in val):
            return _pick("light_yellow_football")
        if "football" in val:
            return _pick("dark_green_football")

        if "blue" in val and "hook" in val:
            return _pick("blue_hook")
        if "red" in val and "hook" in val:
            return _pick("red_hook")
        if "hook" in val or "sun" in val or "sunrise" in val:
            return _pick("blue_hook")

        if "orange" in val and ("tringle" in val or "triangle" in val or "mountain" in val):
            return _pick("orange_triangle")
        if "brown" in val and ("tringle" in val or "triangle" in val or "mountain" in val):
            return _pick("brown_triangle")
        if "tringle" in val or "triangle" in val or "mountain" in val or "pyramid" in val:
            return _pick("orange_triangle")

        if ("dark" in val and "pink" in val and "wave" in val) or ("pink" in val and "wave" in val):
            return _pick("dark_pink_wave")
        if "yellow" in val and "wave" in val:
            return _pick("yellow_wave")
        if "wave" in val:
            return _pick("yellow_wave")

        if "black" in val and "knot" in val:
            return _pick("black_knot")
        if ("light" in val and "pink" in val) or ("pink" in val and "knot" in val) or "knot" in val or "ankh" in val:
            return _pick("light_pink_knot")

        if ("light" in val and "green" in val) or ("green" in val and "loop" in val):
            return _pick("light_green_loop")
        if ("purple" in val and "loop" in val) or "loop" in val or "arc" in val or "bow" in val:
            return _pick("purple_loop")

        if ("khaki" in val and "square" in val) or "khaki" in val:
            return _pick("khaki_square")
        if "light" in val and "blue" in val and "square" in val:
            return _pick("light_blue_square")
        if ("sky" in val or "bhue" in val or "blue" in val) and "square" in val:
            return _pick("sky_blue_square")
        if "square" in val or "gate" in val or "arch" in val:
            return _pick("light_blue_square")

        if ("black" in val and "logo" in val) or val == "black":
            return _pick("black_logo")

        if val in ["1", "v1", "variant 1", "variant1"]:
            return _pick("dark_green_football")
        if val in ["2", "v2", "variant 2", "variant2"]:
            return _pick("yellow_wave")
        if val in ["3", "v3", "variant 3", "variant3"]:
            return _pick("light_pink_knot")
        if val in ["4", "v4", "variant 4", "variant4"]:
            return _pick("blue_hook")
        if val in ["5", "v5", "variant 5", "variant5"]:
            return _pick("orange_triangle")
        if val in ["6", "v6", "variant 6", "variant6"]:
            return _pick("purple_loop")
        if val in ["7", "v7", "variant 7", "variant7"]:
            return _pick("light_blue_square")

        if "dark pink" in val:
            return _pick("dark_pink_wave")
        if "pink" in val or "rose" in val or "magenta" in val or "pitch" in val:
            return _pick("light_pink_knot")
        if "red" in val:
            return _pick("red_hook")
        if "light green" in val or "pista" in val:
            return _pick("light_green_loop")
        if "green" in val:
            return _pick("dark_green_football")
        if "light yellow" in val:
            return _pick("light_yellow_football")
        if "yellow" in val:
            return _pick("yellow_wave")
        if "sky" in val or "bhue" in val:
            return _pick("sky_blue_square")
        if "light blue" in val or "cyan" in val:
            return _pick("light_blue_square")
        if "blue" in val or "ble" in val:
            return _pick("blue_hook")
        if "orange" in val or "amber" in val:
            return _pick("orange_triangle")
        if "brown" in val or "tan" in val:
            return _pick("brown_triangle")
        if "purple" in val or "violet" in val or "lavender" in val:
            return _pick("purple_loop")

        return "__unmatched__"

    def _get_field_value(self, rec: Dict[str, Any], field_cfg: Dict[str, Any]) -> str:
        fid = field_cfg.get("id", "")
        if fid in rec and str(rec[fid]).strip():
            return str(rec[fid]).strip()
        for alias in field_cfg.get("aliases") or []:
            if alias in rec and str(rec[alias]).strip():
                return str(rec[alias]).strip()
        # Case-insensitive fallback
        lower_map = {str(k).strip().lower(): str(v).strip() for k, v in rec.items() if v is not None}
        for key in [fid] + list(field_cfg.get("aliases") or []):
            lk = str(key).strip().lower()
            if lk in lower_map and lower_map[lk]:
                return lower_map[lk]
        return ""

    def _extract_raw_batch(self, rec: Dict[str, Any]) -> str:
        if rec.get("_batch_disabled"):
            return ""
        batch_key = self.profile.get("batch_field") or "category"
        for k in [batch_key, "category", "Category", "Batch Color", "batch_color", "BatchColor", "Batches", "batches", "Batch", "batch", "Color", "color"]:
            val = rec.get(k)
            if val is not None and str(val).strip():
                return str(val).strip()
        return ""

    def find_unmatched_batches(self, records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        counts: Dict[str, int] = {}
        for r in records:
            raw = self._extract_raw_batch(r)
            if not raw:
                continue
            if self.normalize_category(raw) == "__unmatched__":
                counts[raw] = counts.get(raw, 0) + 1
        return [{"value": k, "count": v} for k, v in sorted(counts.items(), key=lambda x: -x[1])]

    def _get_source_card_clip(self, src_page, grid: Dict[str, Any], bg_cfg: Dict[str, Any]) -> Optional[pymupdf.Rect]:
        explicit_clip = bg_cfg.get("clip_rect")
        if isinstance(explicit_clip, (list, tuple)) and len(explicit_clip) == 4:
            return pymupdf.Rect(
                float(explicit_clip[0]),
                float(explicit_clip[1]),
                float(explicit_clip[2]),
                float(explicit_clip[3]),
            )
        rows = max(1, int(grid.get("rows", 1)))
        cols = max(1, int(grid.get("cols", 1)))
        if bg_cfg.get("clip_to_first_card", True) and (rows > 1 or cols > 1):
            src_rect = src_page.rect
            return pymupdf.Rect(
                src_rect.x0,
                src_rect.y0,
                src_rect.x0 + src_rect.width / cols,
                src_rect.y0 + src_rect.height / rows,
            )
        return None

    def _get_source_image_card_stream(self, source_file: str, grid: Dict[str, Any], bg_cfg: Dict[str, Any]) -> Optional[bytes]:
        rows = max(1, int(grid.get("rows", 1)))
        cols = max(1, int(grid.get("cols", 1)))
        if not (bg_cfg.get("clip_to_first_card", True) and (rows > 1 or cols > 1)):
            return None
        cache_key = (source_file, rows, cols, tuple(bg_cfg.get("clip_rect") or ()))
        if cache_key in self._cached_bg_stream:
            return self._cached_bg_stream[cache_key]
        try:
            import cv2
            import numpy as np
            raw = np.fromfile(source_file, dtype=np.uint8)
            img = cv2.imdecode(raw, cv2.IMREAD_UNCHANGED) if raw.size else None
            if img is None:
                return None
            ih, iw = img.shape[:2]
            explicit_clip = bg_cfg.get("clip_rect")
            if isinstance(explicit_clip, (list, tuple)) and len(explicit_clip) == 4:
                x0, y0, x1, y1 = [int(round(v)) for v in explicit_clip]
                crop = img[max(0, y0):min(ih, y1), max(0, x0):min(iw, x1)]
            else:
                crop = img[0:max(1, ih // rows), 0:max(1, iw // cols)]
            ok, buf = cv2.imencode(".png", crop)
            if ok:
                data = buf.tobytes()
                self._cached_bg_stream[cache_key] = data
                return data
        except Exception:
            return None
        return None

    def _draw_card_base(self, page, ox: float, oy: float, cfg: Dict[str, Any], source_doc: Optional[Any] = None):
        grid = self.profile["grid"]
        bg_cfg = self.profile["background"]
        cw = float(grid["card_width"])
        ch = float(grid["card_height"])
        card_rect = pymupdf.Rect(ox, oy, ox + cw, oy + ch)

        force_white = bool(bg_cfg.get("force_white", False))
        is_dark = bool(cfg.get("is_dark", False)) and not force_white and not bg_cfg.get("source_file")

        # 1. Card background (white / custom uploaded template / digital image / solid batch color)
        source_file = bg_cfg.get("source_file")
        bg_image = cfg.get("bg_image")
        if source_doc is not None:
            src_page_idx = min(int(bg_cfg.get("source_page", 0)), len(source_doc) - 1)
            clip_rect = self._get_source_card_clip(source_doc[src_page_idx], grid, bg_cfg)
            page.show_pdf_page(card_rect, source_doc, src_page_idx, clip=clip_rect, keep_proportion=False, overlay=True)
        elif source_file and os.path.exists(source_file) and source_file.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            cropped_stream = self._get_source_image_card_stream(source_file, grid, bg_cfg)
            if cropped_stream:
                page.insert_image(card_rect, stream=cropped_stream, keep_proportion=False, overlay=True)
            else:
                page.insert_image(card_rect, filename=source_file, keep_proportion=False, overlay=True)
        elif force_white:
            page.draw_rect(card_rect, color=None, fill=(1.0, 1.0, 1.0), fill_opacity=1.0, overlay=True)
        elif bg_image and os.path.exists(os.path.join(ASSETS_DIR, bg_image)):
            page.insert_image(card_rect, filename=os.path.join(ASSETS_DIR, bg_image), keep_proportion=False, overlay=True)
        else:
            page.draw_rect(card_rect, color=None, fill=cfg["color"], fill_opacity=1.0, overlay=True)

        # Card border
        b_width = float(grid.get("border_width", 0.6))
        if b_width > 0:
            border_col = (0.45, 0.45, 0.45) if is_dark else (0.15, 0.15, 0.15)
            page.draw_rect(card_rect, color=border_col, width=b_width, fill=None, overlay=True)

        # 2. Logo & Symbol (programmatic mode or explicitly enabled)
        if bg_cfg.get("show_symbol", True) or bg_cfg.get("show_logo", True):
            logo_cfg = self.profile.get("logo") or {}
            sym_zone = (self.profile.get("symbol_zone") or {}).get("rect") or [84.0, 10.0, 276.0, 124.0]
            if cfg.get("symbol_is_logo") and bg_cfg.get("show_logo", True):
                if self.logo_path and os.path.exists(self.logo_path):
                    big_r = logo_cfg.get("large_rect") or [95.0, 12.0, 205.0, 120.0]
                    page.insert_image(
                        pymupdf.Rect(ox + big_r[0], oy + big_r[1], ox + big_r[2], oy + big_r[3]),
                        filename=self.logo_path,
                        keep_proportion=True,
                        overlay=True,
                    )
            else:
                if bg_cfg.get("show_logo", True) and self.logo_path and os.path.exists(self.logo_path):
                    lr = logo_cfg.get("rect") or [18.0, 14.0, 64.0, 57.0]
                    page.insert_image(
                        pymupdf.Rect(ox + lr[0], oy + lr[1], ox + lr[2], oy + lr[3]),
                        filename=self.logo_path,
                        keep_proportion=True,
                        overlay=True,
                    )
                if bg_cfg.get("show_symbol", True):
                    sym_file = cfg.get("white_symbol_file") if (is_dark and cfg.get("white_symbol_file")) else cfg.get("symbol_file", "")
                    if sym_file:
                        sym_path = sym_file if os.path.isabs(sym_file) else os.path.join(self.symbols_dir, sym_file)
                        if os.path.exists(sym_path):
                            page.insert_image(
                                pymupdf.Rect(ox + sym_zone[0], oy + sym_zone[1], ox + sym_zone[2], oy + sym_zone[3]),
                                filename=sym_path,
                                keep_proportion=True,
                                overlay=True,
                            )

        # 3. Static text labels
        label_color = (0.96, 0.96, 0.96) if is_dark else (0.08, 0.08, 0.08)
        line_color = (0.92, 0.92, 0.92) if is_dark else (0.12, 0.12, 0.12)

        if bg_cfg.get("show_labels", True):
            for lbl in self.profile.get("static_labels") or []:
                lfont, lfile, lname = self._get_font_bundle(bold=bool(lbl.get("bold", False)))
                page.insert_text(
                    pymupdf.Point(ox + float(lbl.get("x", 0)), oy + float(lbl.get("y", 0))),
                    str(lbl.get("text", "")),
                    fontname=lname,
                    fontfile=lfile,
                    fontsize=float(lbl.get("fontsize", 10.5)),
                    color=hex_to_rgb_tuple(lbl["color"]) if lbl.get("color") else label_color,
                )

        # 4. Field underlines
        if bg_cfg.get("show_underlines", True):
            for fcfg in self.profile.get("fields") or []:
                ul = fcfg.get("underline")
                if ul and len(ul) == 3:
                    x0, uy, x1 = float(ul[0]), float(ul[1]), float(ul[2])
                    page.draw_line(
                        pymupdf.Point(ox + x0, oy + uy),
                        pymupdf.Point(ox + x1, oy + uy),
                        color=line_color,
                        width=0.75,
                    )

    def _draw_record_fields(self, page, ox: float, oy: float, rec: Dict[str, Any], cfg: Dict[str, Any]):
        force_white = bool(self.profile["background"].get("force_white", False))
        is_dark = bool(cfg.get("is_dark", False)) and not force_white and not self.profile["background"].get("source_file")
        txt_col = (1.0, 1.0, 1.0) if is_dark else (0.0, 0.0, 0.0)

        for fcfg in self.profile.get("fields") or []:
            val = self._get_field_value(rec, fcfg)
            if not val:
                continue
            val = self.format_khoji_no(val, fcfg)
            val = self.apply_casing(val, fcfg)
            ul = fcfg.get("underline")
            ul_end_x = (ox + float(ul[2])) if (ul and len(ul) == 3 and fcfg.get("extend_underline", True)) else None
            ul_y = (oy + float(ul[1])) if (ul and len(ul) == 3 and fcfg.get("extend_underline", True)) else None
            field_color = hex_to_rgb_tuple(fcfg["color"]) if fcfg.get("color") else txt_col

            self.draw_auto_fitted_text(
                page=page,
                text=val,
                start_x=ox + float(fcfg.get("start_x", 10.0)),
                baseline_y=oy + float(fcfg.get("baseline_y", 30.0)),
                max_width=float(fcfg.get("max_width", 100.0)),
                base_fontsize=float(fcfg.get("fontsize", 12.0)),
                min_single_line_fontsize=float(fcfg.get("min_fontsize", 6.8)),
                allow_wrap=bool(fcfg.get("allow_wrap", True)),
                bold=bool(fcfg.get("bold", True)),
                border_width=float(fcfg.get("border_width", 0.0)),
                align=str(fcfg.get("align", "left")),
                text_color=field_color,
                underline_end_x=ul_end_x,
                underline_y=ul_y,
            )

    def render_single_card_base64(self, record: Optional[Dict[str, Any]] = None, dpi: int = 160) -> str:
        grid = self.profile["grid"]
        cw = float(grid["card_width"])
        ch = float(grid["card_height"])

        rec = record or {"khoji_no": "101", "zone": "Ahilyanagar", "khoji_name": "Badve Kavita Rahul", "category": "Blue Hook"}
        raw_cat = self._extract_raw_batch(rec)
        cat_key = self.normalize_category(raw_cat)
        if cat_key == "__unmatched__":
            cat_key = next(iter(self.page_map.keys()), "blue_hook")
        cfg = self.page_map.get(cat_key, next(iter(self.page_map.values())))

        doc = pymupdf.open()
        page = doc.new_page(width=cw, height=ch)
        src_doc = None
        src_file = self.profile["background"].get("source_file")
        if src_file and os.path.exists(src_file) and src_file.lower().endswith(".pdf"):
            src_doc = pymupdf.open(src_file)

        try:
            self._draw_card_base(page, 0.0, 0.0, cfg, source_doc=src_doc)
            self._draw_record_fields(page, 0.0, 0.0, rec, cfg)
            pix = page.get_pixmap(dpi=dpi)
            return "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode("ascii")
        finally:
            if src_doc is not None:
                src_doc.close()
            doc.close()

    def _compute_target_rect(self) -> Optional[pymupdf.Rect]:
        page_cfg = self.profile["page"]
        pw = float(page_cfg["width"])
        ph = float(page_cfg["height"])
        margins = page_cfg.get("margins") or {}
        top_m = float(margins.get("top", 0.0))
        bot_m = float(margins.get("bottom", 0.0))
        left_m = float(margins.get("left", 0.0))
        right_m = float(margins.get("right", 0.0))
        if not any(m > 0 for m in (top_m, bot_m, left_m, right_m)):
            return None
        avail_w = max(100.0, pw - left_m - right_m)
        avail_h = max(100.0, ph - top_m - bot_m)
        scale = min(avail_w / pw, avail_h / ph)
        scaled_w = pw * scale
        scaled_h = ph * scale
        off_x = left_m + (avail_w - scaled_w) / 2.0
        off_y = top_m
        return pymupdf.Rect(off_x, off_y, off_x + scaled_w, off_y + scaled_h)

    def render_batch(
        self,
        records: List[Dict[str, Any]],
        output_pdf_path: str,
        preview_dir: Optional[str] = None,
        progress_cb: Optional[Callable[[int, int, str], None]] = None,
        export_batches: Optional[List[str]] = None,
        render_all_previews: bool = True,
    ) -> List[str]:
        result = self.render_batch_detailed(
            records=records,
            output_pdf_path=output_pdf_path,
            preview_dir=preview_dir,
            progress_cb=progress_cb,
            export_batches=export_batches,
            render_all_previews=render_all_previews,
        )
        return result["preview_paths"]

    def render_batch_detailed(
        self,
        records: List[Dict[str, Any]],
        output_pdf_path: str,
        preview_dir: Optional[str] = None,
        progress_cb: Optional[Callable[[int, int, str], None]] = None,
        export_batches: Optional[List[str]] = None,
        render_all_previews: bool = False,
        group_by_batch: Optional[bool] = None,
        use_batch_rules: bool = True,
    ) -> Dict[str, Any]:
        page_cfg = self.profile["page"]
        grid = self.profile["grid"]
        pw = float(page_cfg["width"])
        ph = float(page_cfg["height"])
        rows = max(1, int(grid["rows"]))
        cols = max(1, int(grid["cols"]))
        cw = float(grid["card_width"])
        ch = float(grid["card_height"])
        per_page = rows * cols

        default_key = next(iter(self.page_map.keys()), "blue_hook")
        allowed_set = set(export_batches) if export_batches else None
        if group_by_batch is None:
            group_by_batch = bool(self.profile.get("group_by_batch", not bool(self.profile["background"].get("source_file"))))

        unmatched_counts: Dict[str, int] = {}
        # Build flat list of (orig_idx, record, resolved_cat_key)
        resolved_items: List[Tuple[int, Dict[str, Any], str]] = []
        has_any_batch_value = False
        for orig_idx, r in enumerate(records):
            if not use_batch_rules or r.get("_batch_disabled"):
                cat = default_key
            else:
                raw_cat = self._extract_raw_batch(r)
                if raw_cat:
                    has_any_batch_value = True
                cat = self.normalize_category(raw_cat)
                if cat == "__unmatched__":
                    if raw_cat:
                        unmatched_counts[raw_cat] = unmatched_counts.get(raw_cat, 0) + 1
                    cat = default_key
            if allowed_set and cat not in allowed_set:
                continue
            resolved_items.append((orig_idx, r, cat))

        # Automatically pack continuously when batch grouping is off or no batch values exist
        effective_group = bool(group_by_batch and use_batch_rules and has_any_batch_value)

        src_doc = None
        src_file = self.profile["background"].get("source_file")
        if src_file and os.path.exists(src_file) and src_file.lower().endswith(".pdf"):
            src_doc = pymupdf.open(src_file)

        out_doc = pymupdf.open()
        pages_meta: List[Dict[str, Any]] = []
        preview_files: List[str] = []

        try:
            if effective_group:
                grouped: Dict[str, List[Tuple[int, Dict[str, Any], str]]] = {}
                for item in resolved_items:
                    grouped.setdefault(item[2], []).append(item)
                page_batches = list(grouped.items())
            else:
                page_batches = [("all_packed", resolved_items)]

            total_groups = max(1, len(page_batches))
            for g_idx, (group_key, items_in_group) in enumerate(page_batches, start=1):
                if effective_group:
                    g_cfg = self.page_map.get(group_key, self.page_map[default_key])
                    g_label = g_cfg.get("name", group_key)
                else:
                    g_cfg = self.page_map[default_key]
                    g_label = "All Cards"
                if progress_cb:
                    progress_cb(g_idx, total_groups, f"Rendering {g_label} ({len(items_in_group)} cards)...")

                chunks = [items_in_group[i:i + per_page] for i in range(0, len(items_in_group), per_page)]
                for chunk in chunks:
                    page = out_doc.new_page(width=pw, height=ph)
                    # Determine page card base for empty trailing slots
                    default_slot_cfg = g_cfg if effective_group else self.page_map[default_key]
                    for slot_idx in range(per_page):
                        s_row = slot_idx // cols
                        s_col = slot_idx % cols
                        if slot_idx < len(chunk):
                            slot_cat = chunk[slot_idx][2]
                            slot_cfg = self.page_map.get(slot_cat, default_slot_cfg)
                        else:
                            slot_cfg = default_slot_cfg
                        self._draw_card_base(page, s_col * cw, s_row * ch, slot_cfg, source_doc=src_doc)

                    slot_records: List[Dict[str, Any]] = []
                    cats_on_page = set()
                    for slot_idx, (orig_idx, rec, slot_cat) in enumerate(chunk):
                        r_row = slot_idx // cols
                        r_col = slot_idx % cols
                        slot_cfg = self.page_map.get(slot_cat, default_slot_cfg)
                        cats_on_page.add(slot_cat)
                        self._draw_record_fields(page, r_col * cw, r_row * ch, rec, slot_cfg)
                        slot_records.append({
                            "slot_idx": slot_idx,
                            "row": r_row,
                            "col": r_col,
                            "record_index": orig_idx,
                            "record": rec,
                        })

                    if effective_group or len(cats_on_page) == 1:
                        only_cat = group_key if effective_group else next(iter(cats_on_page), default_key)
                        p_cfg = self.page_map.get(only_cat, self.page_map[default_key])
                        meta_key = only_cat
                        meta_name = p_cfg.get("name", only_cat) if (effective_group or (use_batch_rules and has_any_batch_value)) else "All Cards"
                        meta_color = p_cfg.get("color_hex", rgb_tuple_to_hex(p_cfg["color"]))
                        meta_dark = bool(p_cfg.get("is_dark", False))
                    else:
                        meta_key = "all_packed"
                        meta_name = "All Cards (Packed)"
                        meta_color = "#64748B"
                        meta_dark = False

                    pages_meta.append({
                        "page_number": len(pages_meta) + 1,
                        "category_key": meta_key,
                        "category_name": meta_name,
                        "color": meta_color,
                        "is_dark": meta_dark,
                        "count": len(chunk),
                        "slots": slot_records,
                    })

            target_rect = self._compute_target_rect()
            if target_rect is not None and len(out_doc) > 0:
                final_doc = pymupdf.open()
                for p_idx in range(len(out_doc)):
                    fp = final_doc.new_page(width=pw, height=ph)
                    fp.show_pdf_page(target_rect, out_doc, p_idx)
                out_doc.close()
                out_doc = final_doc

            os.makedirs(os.path.dirname(output_pdf_path), exist_ok=True)
            out_doc.save(output_pdf_path, garbage=3, deflate=True)

            # Save manifest sidecar for fast page metadata & click-a-card editing
            manifest_path = output_pdf_path + ".meta.json"
            manifest = {
                "profile_id": self.profile.get("profile_id"),
                "page": {"width": pw, "height": ph},
                "grid": {"rows": rows, "cols": cols, "card_width": cw, "card_height": ch},
                "target_rect": [target_rect.x0, target_rect.y0, target_rect.x1, target_rect.y1] if target_rect else [0, 0, pw, ph],
                "pages_count": len(pages_meta),
                "total_records": sum(p["count"] for p in pages_meta),
                "unmatched_batches": [{"value": k, "count": v} for k, v in sorted(unmatched_counts.items(), key=lambda x: -x[1])],
                "pages": pages_meta,
            }
            with open(manifest_path, "w", encoding="utf-8") as mf:
                json.dump(manifest, mf, ensure_ascii=False)

            if preview_dir and render_all_previews:
                os.makedirs(preview_dir, exist_ok=True)
                for fname in os.listdir(preview_dir):
                    if fname.startswith("page_") and fname.endswith("_preview.png"):
                        os.remove(os.path.join(preview_dir, fname))
                for i, p in enumerate(out_doc):
                    pix = p.get_pixmap(dpi=150)
                    dest = os.path.join(preview_dir, f"page_{i+1}_preview.png")
                    pix.save(dest)
                    preview_files.append(dest)

            return {
                "pdf_path": output_pdf_path,
                "manifest_path": manifest_path,
                "preview_paths": preview_files,
                "pages_count": len(pages_meta),
                "total_records": sum(p["count"] for p in pages_meta),
                "unmatched_batches": manifest["unmatched_batches"],
                "grid": manifest["grid"],
                "page": manifest["page"],
                "target_rect": manifest["target_rect"],
                "pages": [
                    {
                        "page_number": p["page_number"],
                        "category_key": p["category_key"],
                        "category_name": p["category_name"],
                        "color": p["color"],
                        "count": p["count"],
                        "slots": [
                            {"slot_idx": s["slot_idx"], "row": s["row"], "col": s["col"], "record_index": s["record_index"], "record": s["record"]}
                            for s in p["slots"]
                        ],
                    }
                    for p in pages_meta
                ],
            }
        finally:
            if src_doc is not None:
                src_doc.close()
            out_doc.close()
