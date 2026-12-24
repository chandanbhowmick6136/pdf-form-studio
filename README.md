# PDF Form Studio

Desktop Electron studio for generating print-ready batch cards and filling custom multi-card PDF/image templates from CSV, Excel (`.xlsx`/`.xlsm`), or Apple Numbers (`.numbers`, including Numbers files saved with `.xlsx` extension) spreadsheets.

## Features
- **4-Step Studio Workflow**: Templates & OCR → Data & Mapping → Rules & Styling → PDF Kit & Export
- **Template Scanner & Designer**:
  - Detects multi-card grids (`1×1`, `2×2`, `4×2`), underlines, and boxes using OpenCV
  - Reads vector text via PyMuPDF and scanned text offline via RapidOCR (ONNX)
  - Optional Gemini 2.0 Flash Vision refinement (only when a `GEMINI_API_KEY` is provided; sends a single blank card thumbnail only)
  - Drag-and-drop field designer saved as reusable JSON profiles
- **Smart Data Import**:
  - Loads `.csv`, `.xlsx`, `.xlsm`, and Apple `.numbers` files
  - Fuzzy multilingual header matching (English + Devanagari) with value-type sniffing
  - Inline table editing, search, batch filtering, and unmatched-batch warnings
- **Live Styling & Rules**:
  - Built-in **Tej Gyan 8-Card Grid** profile with 17 batch colors/symbols, Poppins fonts (Latin + Devanagari), 4-digit zero-padded `Khoji No.`, safe print margins, and white-paper mode
  - Optional **Start new page for each batch** toggle (packs continuously 8/8 per page when disabled or when Batch / Color Category is unmapped)
  - Single-card live preview before bulk generation
- **Built-In PDF Kit**:
  - Interactive card view (click any card to override values & regenerate) + native Chromium PDF viewer
  - Jump by batch, export page ranges, Print, Save PDF As, and Show in Finder

## Quick Start

```bash
# 1. Install Node dependencies
npm install

# 2. Set up Python virtual environment
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 3. Launch the desktop app
npm start
```

## Project Structure

```
pdf-form-studio/
├── app/                # Electron main, preload & auto-restarting Python IPC manager
├── src/                # Studio UI (HTML, CSS, interactive designer & controller)
├── backend/
│   ├── cli_ipc.py      # Stdio JSON-RPC backend for Electron
│   ├── server.py       # Optional HTTP fallback server
│   ├── engine/         # Compositor, OCR/CV detector, data loader & column matcher
│   ├── profiles/       # Saved template profiles (default: tej_gyan_8_up_default.json)
│   ├── assets/         # Fonts, logo, batch symbols & reference template PDF
│   └── data/           # Sample & test datasets
├── requirements.txt
└── package.json
```
