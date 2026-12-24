// PDF Form Studio — Main Renderer Controller
const state = {
  currentStep: 1,
  profiles: [],
  activeProfile: null,
  dirty: false,
  symbols: [],
  dataFile: null,
  dataFileName: 'Sample CSV',
  columns: [],
  allRecords: [],
  filteredIndices: [],
  tablePage: 1,
  tablePageSize: 25,
  fieldMapping: {},
  mappingSuggestions: {},
  unmatchedBatches: [],
  previewTimer: null,
  // PDF Kit state
  generatedPdfPath: '',
  pdfMeta: null,
  pdfPage: 1,
  pdfZoom: 'fit',
  pdfViewMode: 'interactive',
  selectedCardSlot: null
};

const STEP_HINTS = {
  1: 'Step 1 of 4 — Select a saved template or upload a PDF/image for AI OCR field detection',
  2: 'Step 2 of 4 — Import CSV/Excel/Numbers data, verify AI column matches, or edit cells inline',
  3: 'Step 3 of 4 — Adjust typography, 17 batch colors/symbols, labels, white-paper mode & print margins',
  4: 'Step 4 of 4 — Preview interactive cards, click any card to edit values, print, or save PDF'
};

// ---------------- Utilities ----------------
function toast(msg, type = 'info', ms = 3600) {
  const wrap = document.getElementById('toast-container');
  if (!wrap) return;
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.textContent = msg;
  wrap.appendChild(el);
  setTimeout(() => el.remove(), ms);
}

function showProgress(title, msg, pct = 0) {
  const modal = document.getElementById('progress-modal');
  modal.classList.add('show');
  document.getElementById('progress-title').textContent = title;
  document.getElementById('progress-msg').textContent = msg;
  document.getElementById('progress-fill').style.width = `${Math.max(4, Math.min(100, pct))}%`;
}

function hideProgress() {
  document.getElementById('progress-modal').classList.remove('show');
}

function escapeHtml(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function markDirty(isDirty = true) {
  state.dirty = isDirty;
  document.getElementById('ctx-unsaved-pill').style.display = isDirty ? 'inline-flex' : 'none';
}

function updateContextStrip(statusMsg = null) {
  document.getElementById('ctx-template-name').textContent = state.activeProfile?.name || 'None';
  document.getElementById('ctx-data-name').textContent = `${state.dataFileName} (${state.allRecords.length} rows)`;
  if (statusMsg !== null) {
    document.getElementById('ctx-status-text').textContent = statusMsg;
  }
}

function goToStep(step) {
  state.currentStep = Math.max(1, Math.min(4, step));
  document.querySelectorAll('.step-btn').forEach((b) => {
    const s = parseInt(b.dataset.step);
    b.classList.toggle('active', s === state.currentStep);
    b.classList.toggle('done', s < state.currentStep);
  });
  document.querySelectorAll('.panel').forEach((p, idx) => {
    p.classList.toggle('active', idx + 1 === state.currentStep);
  });
  document.getElementById('footer-hint').textContent = STEP_HINTS[state.currentStep];
  document.getElementById('btn-wizard-prev').disabled = state.currentStep === 1;
  document.getElementById('btn-wizard-next').textContent = state.currentStep === 4 ? 'Save PDF As…' : 'Next Step →';

  if (state.currentStep === 3) {
    renderStyleStudio();
    scheduleLiveCardPreview();
  } else if (state.currentStep === 4 && state.generatedPdfPath) {
    renderCurrentPdfView();
  }
}

// ---------------- Step 1: Profiles & OCR Template Designer ----------------
async function loadProfiles(selectId = null) {
  const res = await window.api.getProfiles();
  if (!res?.success) {
    toast('Failed to load profiles: ' + (res?.error || ''), 'error');
    return;
  }
  state.profiles = res.profiles || [];
  const targetId = selectId || state.activeProfile?.profile_id || 'tej_gyan_8_up_default';
  state.activeProfile = state.profiles.find((p) => p.profile_id === targetId) || state.profiles[0] || null;
  renderTemplatesGrid();
  updateContextStrip();
}

function renderTemplatesGrid() {
  const grid = document.getElementById('templates-grid');
  if (!grid) return;
  grid.innerHTML = '';

  state.profiles.forEach((p) => {
    const isSel = state.activeProfile?.profile_id === p.profile_id;
    const card = document.createElement('div');
    card.className = `template-card ${isSel ? 'selected' : ''}`;
    const modeLabel = p.background?.source_file ? 'Custom PDF/Image' : 'Dynamic Programmatic';
    card.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
        <strong style="font-size:14px;">${escapeHtml(p.name)}</strong>
        ${isSel ? '<span class="badge badge-success">Active</span>' : ''}
      </div>
      <p class="muted">${escapeHtml(p.description || `${p.grid.rows}×${p.grid.cols} grid with ${(p.fields || []).length} fields`)}</p>
      <div style="display:flex; gap:6px; flex-wrap:wrap;">
        <span class="badge">${p.grid.rows}×${p.grid.cols} Grid</span>
        <span class="badge">${(p.fields || []).length} Fields</span>
        <span class="badge badge-accent">${modeLabel}</span>
      </div>
      <div class="template-card-actions">
        <button class="btn btn-secondary btn-sm" data-edit="${escapeHtml(p.profile_id)}">Edit Layout</button>
        ${!p.is_builtin && p.profile_id !== 'tej_gyan_8_up_default'
          ? `<button class="btn btn-danger btn-sm" data-del="${escapeHtml(p.profile_id)}">Delete</button>`
          : ''}
      </div>
    `;

    card.addEventListener('click', (ev) => {
      if (ev.target.closest('button')) return;
      state.activeProfile = JSON.parse(JSON.stringify(p));
      markDirty(false);
      renderTemplatesGrid();
      renderMappingGrid();
      updateContextStrip(`Selected "${p.name}"`);
      toast(`Active template: ${p.name}`, 'info', 2200);
    });

    card.querySelector('[data-edit]')?.addEventListener('click', async (ev) => {
      ev.stopPropagation();
      state.activeProfile = JSON.parse(JSON.stringify(p));
      await openDesignerForProfile(state.activeProfile);
    });

    card.querySelector('[data-del]')?.addEventListener('click', async (ev) => {
      ev.stopPropagation();
      const delRes = await window.api.deleteProfile(p.profile_id);
      if (delRes?.success) {
        toast(`Deleted template "${p.name}"`, 'success');
        await loadProfiles('tej_gyan_8_up_default');
      } else {
        toast(delRes?.error || 'Could not delete template', 'error');
      }
    });

    grid.appendChild(card);
  });
}

async function openDesignerForProfile(profile) {
  updateContextStrip('Rendering template card preview…');
  const prevRes = await window.api.previewCard({
    profile,
    record: state.allRecords[0] || undefined,
    dpi: 150
  });
  updateContextStrip('Ready');
  if (prevRes?.success) {
    window.TemplateDesigner.open(profile, prevRes.image_data_uri, profile.background?.source_file ? 'custom_saved' : 'profile_editor');
  } else {
    toast('Could not open designer: ' + (prevRes?.error || ''), 'error');
  }
}

async function scanAndOpenNewTemplate(filePath) {
  if (!filePath) return;
  showProgress('Scanning Template with AI / OCR…', 'Detecting card grid, underlines, boxes & field labels…', 35);
  const geminiKey = document.getElementById('des-gemini-key')?.value.trim() || '';
  let res;
  try {
    res = await window.api.analyzeTemplate({ file_path: filePath, use_ocr: true, gemini_api_key: geminiKey });
  } catch (err) {
    res = { success: false, error: err?.message || String(err) };
  } finally {
    hideProgress();
  }

  if (!res?.success) {
    console.error('Template scan failed:', res);
    toast('Template scan failed: ' + (res?.error || 'Unknown error'), 'error', 6500);
    return;
  }

  const baseName = filePath.split(/[\\/]/).pop().replace(/\.[^.]+$/, '');
  const newProfile = {
    profile_id: baseName.toLowerCase().replace(/[^a-z0-9]+/g, '_'),
    name: `${baseName} (Custom)`,
    description: `Scanned via ${res.engine_used} (${res.grid.rows}×${res.grid.cols} grid)`,
    mode: 'custom_background',
    is_builtin: false,
    group_by_batch: false,
    page: {
      width: res.page.width,
      height: res.page.height,
      margins: { top: 14.0, bottom: 20.0, left: 14.0, right: 14.0 }
    },
    grid: {
      rows: res.grid.rows,
      cols: res.grid.cols,
      card_width: res.grid.card_width,
      card_height: res.grid.card_height,
      border_width: 0.4
    },
    background: {
      source_file: res.source_file,
      source_page: res.page.page_index || 0,
      force_white: false,
      show_labels: false,
      show_underlines: false,
      show_symbol: false,
      show_logo: false
    },
    fields: res.fields || [],
    static_labels: [],
    batch_field: 'category',
    batch_rules: state.activeProfile?.batch_rules || []
  };

  window.TemplateDesigner.open(newProfile, res.card_preview_data_uri, res.engine_used);
  toast(`Detected ${res.grid.rows}×${res.grid.cols} grid & ${(res.fields || []).length} fields (${res.engine_used})`, 'success', 4500);
}

// ---------------- Step 2: Data Import, AI Smart Mapping & Editable Table ----------------
async function loadDataFile(filePath = null) {
  showProgress('Loading Dataset…', 'Parsing CSV / Excel / Numbers records and running AI column match…', 40);
  const res = await window.api.loadData(filePath);
  hideProgress();

  if (!res?.success) {
    toast('Failed to load file: ' + (res?.error || 'Unknown error'), 'error', 5000);
    return;
  }

  state.dataFile = res.file_path || filePath;
  state.dataFileName = state.dataFile ? state.dataFile.split(/[\\/]/).pop() : 'sample_participants.csv';
  state.columns = res.columns || [];
  state.allRecords = res.records || [];
  state.mappingSuggestions = res.suggestions || {};
  state.unmatchedBatches = res.unmatched_batches || [];
  state.tablePage = 1;

  // Apply AI smart suggestions into fieldMapping
  state.fieldMapping = {};
  Object.entries(state.mappingSuggestions).forEach(([fid, info]) => {
    if (info?.column) state.fieldMapping[fid] = info.column;
  });

  renderMappingGrid();
  populateBatchFilter();
  renderUnmatchedAlert();
  applyTableFilters();
  updateContextStrip(`Loaded ${state.allRecords.length} rows`);
  toast(`Loaded ${state.allRecords.length} records from ${state.dataFileName}`, 'success');
}

function renderMappingGrid() {
  const grid = document.getElementById('mapping-grid');
  if (!grid || !state.activeProfile) return;

  const targetDefs = [...(state.activeProfile.fields || [])];
  if (!targetDefs.some((f) => f.id === 'category')) {
    targetDefs.push({ id: 'category', label: 'Batch / Color Category' });
  }

  grid.innerHTML = '';
  targetDefs.forEach((f) => {
    const sugg = state.mappingSuggestions[f.id] || {};
    const conf = Number(sugg.confidence || 0);
    const badgeCls = conf >= 0.8 ? 'badge-success' : conf >= 0.45 ? 'badge-warning' : '';
    const badgeTxt = conf > 0 ? `${Math.round(conf * 100)}% AI` : 'Manual';
    const currentCol = state.fieldMapping[f.id] || sugg.column || '';

    const card = document.createElement('div');
    card.className = 'mapping-card';
    card.innerHTML = `
      <div class="mapping-card-head">
        <strong>${escapeHtml(f.label || f.id)}</strong>
        <span class="badge ${badgeCls}" title="${escapeHtml(sugg.reason || '')}">${badgeTxt}</span>
      </div>
      <select data-map-field="${escapeHtml(f.id)}">
        <option value="">-- Not Mapped --</option>
        ${state.columns.map((c) => `<option value="${escapeHtml(c)}" ${c === currentCol ? 'selected' : ''}>${escapeHtml(c)}</option>`).join('')}
      </select>
      <div class="muted" style="font-size:11px;">${escapeHtml(sugg.reason || 'Choose matching spreadsheet column')}</div>
    `;

    card.querySelector('select').addEventListener('change', (ev) => {
      state.fieldMapping[f.id] = ev.target.value;
      if (f.id === 'category') {
        populateBatchFilter();
        recomputeUnmatched();
      }
    });
    grid.appendChild(card);
  });
}

function recomputeUnmatched() {
  const bCol = state.fieldMapping.category;
  if (!bCol || !state.activeProfile) {
    state.unmatchedBatches = [];
    renderUnmatchedAlert();
    return;
  }
  const known = new Set();
  (state.activeProfile.batch_rules || []).forEach((r) => {
    known.add(String(r.key || '').toLowerCase());
    known.add(String(r.name || '').toLowerCase());
    (r.match_values || []).forEach((mv) => known.add(String(mv).toLowerCase()));
  });
  const counts = {};
  state.allRecords.forEach((r) => {
    const v = String(r[bCol] || '').trim();
    if (!v) return;
    const vl = v.toLowerCase();
    if (!known.has(vl)) counts[v] = (counts[v] || 0) + 1;
  });
  state.unmatchedBatches = Object.entries(counts)
    .filter(([, c]) => c > 0)
    .map(([value, count]) => ({ value, count }));
  renderUnmatchedAlert();
}

function renderUnmatchedAlert() {
  const banner = document.getElementById('unmatched-alert');
  if (!banner) return;
  if (!state.unmatchedBatches.length) {
    banner.style.display = 'none';
    return;
  }
  const listStr = state.unmatchedBatches.slice(0, 5).map((u) => `"${u.value}" (${u.count})`).join(', ');
  banner.style.display = 'flex';
  banner.innerHTML = `
    <span>⚠️ <strong>${state.unmatchedBatches.length} batch value(s)</strong> need review in Rules: ${escapeHtml(listStr)}</span>
    <button id="btn-jump-rules" class="btn btn-secondary btn-sm">Review in Rules →</button>
  `;
  banner.querySelector('#btn-jump-rules')?.addEventListener('click', () => goToStep(3));
}

function populateBatchFilter() {
  const sel = document.getElementById('data-filter-batch');
  if (!sel) return;
  const bCol = state.fieldMapping.category;
  const vals = new Set();
  if (bCol) {
    state.allRecords.forEach((r) => {
      const v = String(r[bCol] || '').trim();
      if (v) vals.add(v);
    });
  }
  sel.innerHTML = '<option value="">All Batches</option>' +
    [...vals].sort().map((v) => `<option value="${escapeHtml(v)}">${escapeHtml(v)}</option>`).join('');
}

function applyTableFilters() {
  const q = (document.getElementById('data-search')?.value || '').trim().toLowerCase();
  const batchFilter = document.getElementById('data-filter-batch')?.value || '';
  const bCol = state.fieldMapping.category;

  state.filteredIndices = [];
  state.allRecords.forEach((r, idx) => {
    if (batchFilter && bCol && String(r[bCol] || '').trim() !== batchFilter) return;
    if (q) {
      const hit = state.columns.some((c) => String(r[c] || '').toLowerCase().includes(q));
      if (!hit) return;
    }
    state.filteredIndices.push(idx);
  });

  state.tablePage = 1;
  renderDataTablePage();
}

function renderDataTablePage() {
  const countEl = document.getElementById('data-count');
  const headTr = document.getElementById('table-headers');
  const tbody = document.getElementById('table-body');
  const infoEl = document.getElementById('table-page-info');

  if (countEl) countEl.textContent = state.allRecords.length;
  headTr.innerHTML = '<th>#</th>' + state.columns.map((c) => `<th>${escapeHtml(c)}</th>`).join('');

  const total = state.filteredIndices.length;
  const totalPages = Math.max(1, Math.ceil(total / state.tablePageSize));
  state.tablePage = Math.max(1, Math.min(totalPages, state.tablePage));

  const start = (state.tablePage - 1) * state.tablePageSize;
  const slice = state.filteredIndices.slice(start, start + state.tablePageSize);

  tbody.innerHTML = '';
  slice.forEach((recIdx) => {
    const rec = state.allRecords[recIdx];
    const tr = document.createElement('tr');
    const idxTd = document.createElement('td');
    idxTd.className = 'muted';
    idxTd.textContent = recIdx + 1;
    tr.appendChild(idxTd);

    state.columns.forEach((col) => {
      const td = document.createElement('td');
      td.contentEditable = 'true';
      td.textContent = rec[col] ?? '';
      td.addEventListener('blur', () => {
        const newVal = td.textContent.trim();
        if (state.allRecords[recIdx][col] !== newVal) {
          state.allRecords[recIdx][col] = newVal;
          updateContextStrip('Edited record #' + (recIdx + 1));
        }
      });
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });

  if (infoEl) {
    infoEl.textContent = total
      ? `Showing ${start + 1}–${Math.min(total, start + state.tablePageSize)} of ${total} matching rows (Page ${state.tablePage}/${totalPages})`
      : 'No matching rows';
  }
}

// ---------------- Step 3: Live Rules, Typography & Styling Studio ----------------
function renderStyleStudio() {
  if (!state.activeProfile) return;
  const p = state.activeProfile;
  const bg = p.background || {};
  const margins = p.page?.margins || { top: 18, bottom: 52, left: 14, right: 14 };

  document.getElementById('opt-force-white').checked = !!bg.force_white;
  document.getElementById('opt-show-border').checked = Number(p.grid?.border_width ?? 0.6) > 0;
  document.getElementById('opt-group-by-batch').checked = p.group_by_batch !== undefined ? !!p.group_by_batch : !bg.source_file;
  document.getElementById('opt-show-labels').checked = bg.show_labels !== false;
  document.getElementById('opt-show-underlines').checked = bg.show_underlines !== false;
  document.getElementById('opt-show-symbol').checked = bg.show_symbol !== false;
  document.getElementById('opt-show-logo').checked = bg.show_logo !== false;

  document.getElementById('margin-top').value = margins.top;
  document.getElementById('margin-bottom').value = margins.bottom;
  document.getElementById('margin-left').value = margins.left;
  document.getElementById('margin-right').value = margins.right;
  updateMarginHint();

  // Populate live preview batch selector
  const prevSel = document.getElementById('live-preview-batch-select');
  const prevVal = prevSel.value;
  prevSel.innerHTML = (p.batch_rules || []).map((r) => `<option value="${escapeHtml(r.key)}">${escapeHtml(r.name)}</option>`).join('');
  if (prevVal && [...prevSel.options].some((o) => o.value === prevVal)) prevSel.value = prevVal;

  renderTypographyFields();
  renderRulesEditor();
  renderStaticLabelsEditor();
}

function updateMarginHint() {
  const m = state.activeProfile?.page?.margins || {};
  const toMm = (pt) => (Number(pt || 0) / 2.8346).toFixed(1);
  document.getElementById('margins-mm-hint').textContent =
    `Top: ${toMm(m.top)} mm · Bottom: ${toMm(m.bottom)} mm · Left: ${toMm(m.left)} mm · Right: ${toMm(m.right)} mm`;
}

function renderTypographyFields() {
  const wrap = document.getElementById('typography-fields-container');
  wrap.innerHTML = '';
  (state.activeProfile.fields || []).forEach((f, idx) => {
    const card = document.createElement('div');
    card.className = 'rule-card';
    card.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <strong>${escapeHtml(f.label || f.id)}</strong>
        <span class="badge">${escapeHtml(f.id)}</span>
      </div>
      <div class="field-grid-4">
        <label class="ctrl-label">Size (pt)<input type="number" step="0.5" min="6" max="42" data-prop="fontsize" value="${f.fontsize}"></label>
        <label class="ctrl-label">Stroke<input type="number" step="0.002" min="0" max="0.08" data-prop="border_width" value="${f.border_width || 0}"></label>
        <label class="ctrl-label">Zero Pad<input type="number" min="0" max="8" data-prop="min_digits" value="${f.min_digits || 0}"></label>
        <label class="ctrl-label" style="justify-content:center;">Bold<input type="checkbox" data-prop="bold" ${f.bold !== false ? 'checked' : ''} style="margin-top:4px;"></label>
      </div>
      <div class="field-grid">
        <label class="ctrl-label">Casing
          <select data-prop="capitalize">
            <option value="upper" ${f.capitalize === true || f.capitalize === 'upper' ? 'selected' : ''}>UPPERCASE</option>
            <option value="title" ${f.capitalize === 'title' ? 'selected' : ''}>Title Case</option>
            <option value="none" ${f.capitalize === false || f.capitalize === 'none' ? 'selected' : ''}>Original</option>
          </select>
        </label>
        <div class="ctrl-label">Alignment
          <div class="segmented" data-align-group="${idx}">
            <button type="button" data-align="left" class="${f.align === 'left' ? 'active' : ''}">L</button>
            <button type="button" data-align="center" class="${f.align === 'center' ? 'active' : ''}">C</button>
            <button type="button" data-align="right" class="${f.align === 'right' ? 'active' : ''}">R</button>
          </div>
        </div>
      </div>
    `;

    card.querySelectorAll('input, select').forEach((inp) => {
      inp.addEventListener('input', () => {
        const prop = inp.dataset.prop;
        if (inp.type === 'checkbox') f[prop] = inp.checked;
        else if (inp.type === 'number') f[prop] = parseFloat(inp.value) || 0;
        else if (prop === 'capitalize') f[prop] = inp.value === 'upper' ? true : inp.value === 'none' ? false : 'title';
        else f[prop] = inp.value;
        markDirty(true);
        scheduleLiveCardPreview();
      });
    });

    card.querySelectorAll('[data-align]').forEach((btn) => {
      btn.addEventListener('click', () => {
        f.align = btn.dataset.align;
        card.querySelectorAll('[data-align]').forEach((b) => b.classList.toggle('active', b === btn));
        markDirty(true);
        scheduleLiveCardPreview();
      });
    });

    wrap.appendChild(card);
  });
}

function renderRulesEditor() {
  const list = document.getElementById('rules-editor-list');
  const rules = state.activeProfile.batch_rules || [];
  document.getElementById('rules-count').textContent = rules.length;
  list.innerHTML = '';

  const symOptions = [
    { val: '', label: '(None)' },
    ...state.symbols.map((s) => ({ val: s.name, label: s.name }))
  ];

  rules.forEach((r, idx) => {
    const card = document.createElement('div');
    card.className = 'rule-card';
    card.innerHTML = `
      <div class="rule-card-top">
        <input type="color" data-prop="color" value="${escapeHtml(r.color || '#4FB8BD')}">
        <input type="text" data-prop="name" value="${escapeHtml(r.name || '')}" placeholder="Rule Name" style="flex:1; font-weight:600;">
        <label class="muted" style="display:flex; align-items:center; gap:4px; font-size:11px;">
          <input type="checkbox" data-prop="is_dark" ${r.is_dark ? 'checked' : ''}> Dark
        </label>
        <button class="btn btn-danger btn-sm btn-icon" data-del="${idx}">✕</button>
      </div>
      <div class="rule-card-bottom">
        <input type="text" data-prop="match_values" value="${escapeHtml((r.match_values || []).join(', '))}" placeholder="Match keywords (comma-sep)" style="flex:1; min-width:140px;">
        <select data-prop="symbol_file" style="max-width:165px;">
          ${symOptions.map((o) => `<option value="${escapeHtml(o.val)}" ${o.val === (r.symbol_file || '') ? 'selected' : ''}>${escapeHtml(o.label)}</option>`).join('')}
        </select>
      </div>
    `;

    card.querySelectorAll('input, select').forEach((inp) => {
      inp.addEventListener('input', () => {
        const prop = inp.dataset.prop;
        if (inp.type === 'checkbox') r[prop] = inp.checked;
        else if (prop === 'match_values') r.match_values = inp.value.split(',').map((s) => s.trim()).filter(Boolean);
        else r[prop] = inp.value;
        markDirty(true);
        scheduleLiveCardPreview();
      });
    });

    card.querySelector('[data-del]').addEventListener('click', () => {
      rules.splice(idx, 1);
      markDirty(true);
      renderRulesEditor();
      scheduleLiveCardPreview();
    });

    list.appendChild(card);
  });
}

function renderStaticLabelsEditor() {
  const wrap = document.getElementById('static-labels-list');
  const labels = state.activeProfile.static_labels || [];
  wrap.innerHTML = '';
  labels.forEach((l) => {
    const row = document.createElement('div');
    row.className = 'rule-card-top';
    row.innerHTML = `
      <input type="text" value="${escapeHtml(l.text)}" style="flex:1;">
      <input type="number" step="0.5" value="${l.fontsize || 10.5}" style="width:62px;" title="Font size">
    `;
    const [txtInp, szInp] = row.querySelectorAll('input');
    txtInp.addEventListener('input', () => { l.text = txtInp.value; markDirty(true); scheduleLiveCardPreview(); });
    szInp.addEventListener('input', () => { l.fontsize = parseFloat(szInp.value) || 10.5; markDirty(true); scheduleLiveCardPreview(); });
    wrap.appendChild(row);
  });
}

function scheduleLiveCardPreview() {
  clearTimeout(state.previewTimer);
  state.previewTimer = setTimeout(refreshLiveCardPreview, 120);
}

async function refreshLiveCardPreview() {
  if (!state.activeProfile) return;
  const selBatch = document.getElementById('live-preview-batch-select')?.value || '';
  const sample = state.allRecords[0] ? { ...state.allRecords[0] } : {
    khoji_no: '101',
    zone: 'Ahilyanagar',
    khoji_name: 'Badve Kavita Rahul'
  };
  Object.entries(state.fieldMapping).forEach(([fid, col]) => {
    if (col && sample[col] !== undefined) sample[fid] = sample[col];
  });
  if (selBatch) sample.category = selBatch;

  const res = await window.api.previewCard({ profile: state.activeProfile, record: sample, dpi: 150 });
  if (res?.success) {
    document.getElementById('live-single-card-img').src = res.image_data_uri;
  }
}

async function saveActiveProfile() {
  if (!state.activeProfile) return;
  const res = await window.api.saveProfile(state.activeProfile);
  if (res?.success) {
    markDirty(false);
    toast(`Saved template "${state.activeProfile.name}"`, 'success');
    await loadProfiles(res.profile_id);
  } else {
    toast('Failed to save template: ' + (res?.error || ''), 'error');
  }
}

// ---------------- Step 4: Generation & Built-In PDF Kit ----------------
async function runGenerate() {
  if (!state.activeProfile) {
    toast('Please select a template first.', 'warning');
    return;
  }
  showProgress('Generating Print-Ready PDF…', 'Composing vector cards with safe print margins…', 10);

  const mappedRecords = state.allRecords.map((r) => {
    const nr = { ...r };
    Object.entries(state.fieldMapping).forEach(([fid, col]) => {
      if (col && r[col] !== undefined) nr[fid] = r[col];
    });
    return nr;
  });

  const res = await window.api.generate({
    profile: state.activeProfile,
    records: mappedRecords,
    field_mapping: state.fieldMapping,
    group_by_batch: state.activeProfile.group_by_batch !== undefined ? !!state.activeProfile.group_by_batch : !state.activeProfile.background?.source_file,
    render_all_previews: false
  });
  hideProgress();

  if (!res?.success) {
    toast('Generation error: ' + (res?.error || 'Unknown error'), 'error', 5000);
    return;
  }

  state.generatedPdfPath = res.pdf_path;
  state.pdfMeta = res;
  state.pdfPage = 1;
  state.selectedCardSlot = null;
  document.getElementById('card-override-drawer').style.display = 'none';

  renderBatchRail();
  goToStep(4);
  await renderCurrentPdfView();
  toast(`Generated ${res.pages_count} pages (${res.total_records} cards)!`, 'success', 4000);
}

function renderBatchRail() {
  const rail = document.getElementById('batch-rail-list');
  if (!rail || !state.pdfMeta?.pages) return;
  rail.innerHTML = '';

  const groups = {};
  state.pdfMeta.pages.forEach((p) => {
    if (!groups[p.category_key]) {
      groups[p.category_key] = { name: p.category_name, color: p.color, firstPage: p.page_number, pages: 0, cards: 0 };
    }
    groups[p.category_key].pages++;
    groups[p.category_key].cards += p.count;
  });

  Object.entries(groups).forEach(([key, g]) => {
    const item = document.createElement('div');
    item.className = 'batch-rail-item';
    const curPg = state.pdfMeta.pages[state.pdfPage - 1];
    if (curPg && curPg.category_key === key) item.classList.add('active');
    item.innerHTML = `
      <span class="color-dot" style="background:${escapeHtml(g.color)};"></span>
      <div style="flex:1; min-width:0;">
        <div style="font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(g.name)}</div>
        <div class="muted" style="font-size:10.5px;">p.${g.firstPage} · ${g.pages} pg · ${g.cards} cards</div>
      </div>
    `;
    item.addEventListener('click', () => {
      state.pdfPage = g.firstPage;
      renderBatchRail();
      renderCurrentPdfView();
    });
    rail.appendChild(item);
  });
}

async function renderCurrentPdfView() {
  if (!state.generatedPdfPath || !state.pdfMeta) return;
  const total = state.pdfMeta.pages_count || 1;
  state.pdfPage = Math.max(1, Math.min(total, state.pdfPage));
  document.getElementById('pdf-page-input').value = state.pdfPage;
  document.getElementById('page-total-label').textContent = `/ ${total}`;

  const stage = document.getElementById('pdf-interactive-stage');
  const frame = document.getElementById('pdf-native-frame');
  const nav = document.getElementById('pdf-nav-controls');

  if (state.pdfViewMode === 'native') {
    stage.style.display = 'none';
    frame.style.display = 'block';
    nav.style.visibility = 'hidden';
    const url = await window.api.pathToFileUrl(state.generatedPdfPath);
    frame.src = `${url}#page=${state.pdfPage}`;
    return;
  }

  frame.style.display = 'none';
  stage.style.display = 'flex';
  nav.style.visibility = 'visible';
  document.getElementById('pdf-empty-state').style.display = 'none';

  const dpi = state.pdfZoom === 'fit' ? 140 : Math.round(110 * Number(state.pdfZoom));
  const res = await window.api.renderPdfPage({
    pdf_path: state.generatedPdfPath,
    page_number: state.pdfPage,
    dpi
  });
  if (!res?.success) {
    toast('Preview error: ' + (res?.error || ''), 'error');
    return;
  }

  const wrap = document.getElementById('pdf-page-wrap');
  const img = document.getElementById('pdf-page-img');
  wrap.style.display = 'inline-block';

  img.onload = () => {
    if (state.pdfZoom === 'fit') {
      const maxH = Math.max(300, stage.clientHeight - 40);
      img.style.height = `${maxH}px`;
      img.style.width = 'auto';
    } else {
      img.style.height = 'auto';
      img.style.width = `${Math.round(595.28 * Number(state.pdfZoom))}px`;
    }
    renderCardHotspots();
  };
  img.src = res.image_data_uri;
}

function renderCardHotspots() {
  const layer = document.getElementById('pdf-hotspots');
  const img = document.getElementById('pdf-page-img');
  layer.innerHTML = '';
  const pgMeta = state.pdfMeta?.pages?.[state.pdfPage - 1];
  if (!pgMeta || !img.clientWidth) return;

  const pw = state.pdfMeta.page.width;
  const ph = state.pdfMeta.page.height;
  const [tx0, ty0, tx1, ty1] = state.pdfMeta.target_rect || [0, 0, pw, ph];
  const rows = state.pdfMeta.grid.rows;
  const cols = state.pdfMeta.grid.cols;
  const cellW = (tx1 - tx0) / cols;
  const cellH = (ty1 - ty0) / rows;
  const sx = img.clientWidth / pw;
  const sy = img.clientHeight / ph;

  (pgMeta.slots || []).forEach((s) => {
    const hs = document.createElement('div');
    hs.className = 'card-hotspot';
    if (state.selectedCardSlot === s.record_index) hs.classList.add('selected');
    hs.style.left = `${(tx0 + s.col * cellW) * sx}px`;
    hs.style.top = `${(ty0 + s.row * cellH) * sy}px`;
    hs.style.width = `${cellW * sx}px`;
    hs.style.height = `${cellH * sy}px`;
    hs.title = 'Click to edit this card value';
    hs.addEventListener('click', () => openOverrideDrawer(s, pgMeta));
    layer.appendChild(hs);
  });
}

function openOverrideDrawer(slot, pgMeta) {
  state.selectedCardSlot = slot.record_index;
  renderCardHotspots();
  const drawer = document.getElementById('card-override-drawer');
  drawer.style.display = 'flex';
  document.getElementById('drawer-slot-label').textContent = `Page ${pgMeta.page_number}, Row ${slot.row + 1}, Col ${slot.col + 1} (Record #${slot.record_index + 1})`;

  const rec = state.allRecords[slot.record_index] || slot.record;
  const fieldsBox = document.getElementById('drawer-fields');
  fieldsBox.innerHTML = '';

  (state.activeProfile.fields || []).forEach((f) => {
    const mappedCol = state.fieldMapping[f.id] || f.id;
    const val = rec[mappedCol] ?? rec[f.id] ?? '';
    const lbl = document.createElement('label');
    lbl.className = 'ctrl-label';
    lbl.innerHTML = `${escapeHtml(f.label || f.id)}<input type="text" data-edit-col="${escapeHtml(mappedCol)}" value="${escapeHtml(val)}">`;
    fieldsBox.appendChild(lbl);
  });

  const bSel = document.getElementById('drawer-batch-select');
  const bCol = state.fieldMapping.category || 'category';
  bSel.innerHTML = (state.activeProfile.batch_rules || []).map((r) => `<option value="${escapeHtml(r.name)}">${escapeHtml(r.name)}</option>`).join('');
  const curVal = rec[bCol] || pgMeta.category_name;
  const optMatch = [...bSel.options].find((o) => o.value.toLowerCase() === String(curVal).toLowerCase());
  if (optMatch) bSel.value = optMatch.value;
}

// ---------------- Drag-and-Drop Wiring ----------------
function wireDropzone(id, onDropFile) {
  const el = document.getElementById(id);
  if (!el) return;
  el.addEventListener('dragover', (e) => { e.preventDefault(); el.classList.add('dragover'); });
  el.addEventListener('dragleave', () => el.classList.remove('dragover'));
  el.addEventListener('drop', (e) => {
    e.preventDefault();
    el.classList.remove('dragover');
    const file = e.dataTransfer?.files?.[0];
    if (!file) return;
    const filePath = window.api?.getPathForFile ? window.api.getPathForFile(file) : (file.path || '');
    if (filePath) {
      onDropFile(filePath);
    } else {
      toast('Could not read dropped file path — please use the Upload button.', 'warning', 4500);
    }
  });
}

// ---------------- Event Bindings ----------------
function bindEvents() {
  // Stepper & footer navigation
  document.querySelectorAll('.step-btn').forEach((btn) => {
    btn.addEventListener('click', () => goToStep(parseInt(btn.dataset.step)));
  });
  document.getElementById('btn-wizard-prev').addEventListener('click', () => goToStep(state.currentStep - 1));
  document.getElementById('btn-wizard-next').addEventListener('click', () => {
    if (state.currentStep < 4) goToStep(state.currentStep + 1);
    else document.getElementById('btn-save-pdf-as').click();
  });

  // Header actions
  document.getElementById('btn-quick-generate').addEventListener('click', runGenerate);
  document.getElementById('btn-save-template-global').addEventListener('click', saveActiveProfile);

  // Step 1: Upload & Designer
  const pickTemplate = async () => {
    const f = await window.api.selectFile([
      { name: 'Templates (PDF, Images)', extensions: ['pdf', 'png', 'jpg', 'jpeg', 'webp'] }
    ]);
    if (f) scanAndOpenNewTemplate(f);
  };
  document.getElementById('btn-upload-template').addEventListener('click', pickTemplate);
  document.getElementById('template-dropzone').addEventListener('click', pickTemplate);
  wireDropzone('template-dropzone', scanAndOpenNewTemplate);

  document.getElementById('btn-open-designer-current').addEventListener('click', () => {
    if (state.activeProfile) openDesignerForProfile(state.activeProfile);
  });
  document.getElementById('btn-close-designer').addEventListener('click', () => window.TemplateDesigner.close());
  document.getElementById('btn-add-field').addEventListener('click', () => window.TemplateDesigner.addField());
  document.getElementById('btn-rescan-ocr').addEventListener('click', async () => {
    const wp = window.TemplateDesigner.getWorking();
    const src = wp?.background?.source_file;
    if (!src) {
      toast('Re-scan is available for uploaded PDF/image templates.', 'warning');
      return;
    }
    await scanAndOpenNewTemplate(src);
  });
  document.getElementById('btn-save-designed-template').addEventListener('click', async () => {
    const updated = window.TemplateDesigner.getUpdatedProfile();
    if (!updated) return;
    const res = await window.api.saveProfile(updated);
    if (res?.success) {
      toast(`Template "${updated.name}" saved!`, 'success');
      window.TemplateDesigner.close();
      await loadProfiles(res.profile_id);
      renderMappingGrid();
      markDirty(false);
    } else {
      toast('Failed to save template: ' + (res?.error || ''), 'error');
    }
  });

  // Step 2: Data Import & Table
  const pickData = async () => {
    const f = await window.api.selectFile([
      { name: 'Data Files (CSV, Excel, Numbers)', extensions: ['csv', 'xlsx', 'xlsm', 'xls', 'numbers'] }
    ]);
    if (f) loadDataFile(f);
  };
  document.getElementById('btn-choose-data-file').addEventListener('click', pickData);
  document.getElementById('data-dropzone').addEventListener('click', pickData);
  wireDropzone('data-dropzone', loadDataFile);
  document.getElementById('btn-load-sample-data').addEventListener('click', () => loadDataFile(null));
  document.getElementById('btn-auto-map').addEventListener('click', async () => {
    const res = await window.api.suggestMappings({
      columns: state.columns,
      sample_rows: state.allRecords.slice(0, 50),
      fields: state.activeProfile?.fields || []
    });
    if (res?.success) {
      state.mappingSuggestions = res.suggestions;
      state.fieldMapping = {};
      Object.entries(res.suggestions).forEach(([fid, info]) => { if (info?.column) state.fieldMapping[fid] = info.column; });
      renderMappingGrid();
      populateBatchFilter();
      recomputeUnmatched();
      toast('AI column mapping refreshed!', 'success');
    }
  });
  document.getElementById('data-search').addEventListener('input', applyTableFilters);
  document.getElementById('data-filter-batch').addEventListener('change', applyTableFilters);
  document.getElementById('data-page-size').addEventListener('change', (e) => {
    state.tablePageSize = parseInt(e.target.value) || 25;
    applyTableFilters();
  });
  document.getElementById('btn-table-prev').addEventListener('click', () => { state.tablePage--; renderDataTablePage(); });
  document.getElementById('btn-table-next').addEventListener('click', () => { state.tablePage++; renderDataTablePage(); });

  // Step 3: Tabs & Controls
  document.querySelectorAll('[data-style-tab]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = btn.dataset.styleTab;
      document.querySelectorAll('[data-style-tab]').forEach((b) => b.classList.toggle('active', b === btn));
      document.querySelectorAll('.tab-content').forEach((tc) => tc.classList.toggle('active', tc.id === `tab-${target}`));
    });
  });

  ['opt-force-white', 'opt-show-border', 'opt-group-by-batch', 'opt-show-labels', 'opt-show-underlines', 'opt-show-symbol', 'opt-show-logo'].forEach((id) => {
    document.getElementById(id).addEventListener('change', (e) => {
      const p = state.activeProfile;
      if (!p) return;
      if (id === 'opt-force-white') p.background.force_white = e.target.checked;
      else if (id === 'opt-show-border') p.grid.border_width = e.target.checked ? 0.6 : 0.0;
      else if (id === 'opt-group-by-batch') p.group_by_batch = e.target.checked;
      else if (id === 'opt-show-labels') p.background.show_labels = e.target.checked;
      else if (id === 'opt-show-underlines') p.background.show_underlines = e.target.checked;
      else if (id === 'opt-show-symbol') p.background.show_symbol = e.target.checked;
      else if (id === 'opt-show-logo') p.background.show_logo = e.target.checked;
      markDirty(true);
      scheduleLiveCardPreview();
    });
  });

  ['top', 'bottom', 'left', 'right'].forEach((side) => {
    document.getElementById(`margin-${side}`).addEventListener('input', (e) => {
      if (!state.activeProfile) return;
      state.activeProfile.page.margins[side] = Math.max(0, parseFloat(e.target.value) || 0);
      updateMarginHint();
      markDirty(true);
    });
  });

  document.getElementById('live-preview-batch-select').addEventListener('change', scheduleLiveCardPreview);
  document.getElementById('btn-save-style-profile').addEventListener('click', saveActiveProfile);

  document.getElementById('btn-add-rule').addEventListener('click', () => {
    if (!state.activeProfile) return;
    const n = (state.activeProfile.batch_rules || []).length + 1;
    state.activeProfile.batch_rules.push({
      key: `custom_rule_${n}`,
      name: `New Batch ${n}`,
      match_values: [`New Batch ${n}`],
      color: '#4FB8BD',
      symbol_file: state.symbols[0]?.name || '',
      is_dark: false
    });
    markDirty(true);
    renderRulesEditor();
  });

  document.getElementById('btn-upload-symbol').addEventListener('click', async () => {
    const f = await window.api.selectFile([{ name: 'Images', extensions: ['png', 'jpg', 'jpeg', 'webp'] }]);
    if (!f) return;
    const res = await window.api.uploadSymbol(f);
    if (res?.success) {
      const syms = await window.api.getSymbols();
      if (syms?.success) state.symbols = syms.symbols;
      renderRulesEditor();
      toast(`Added symbol "${res.name}"`, 'success');
    } else {
      toast(res?.error || 'Upload failed', 'error');
    }
  });

  // Step 4: PDF Kit Controls
  document.getElementById('btn-run-generate').addEventListener('click', runGenerate);
  document.getElementById('view-mode-interactive').addEventListener('click', () => {
    state.pdfViewMode = 'interactive';
    document.getElementById('view-mode-interactive').classList.add('active');
    document.getElementById('view-mode-native').classList.remove('active');
    renderCurrentPdfView();
  });
  document.getElementById('view-mode-native').addEventListener('click', () => {
    state.pdfViewMode = 'native';
    document.getElementById('view-mode-native').classList.add('active');
    document.getElementById('view-mode-interactive').classList.remove('active');
    renderCurrentPdfView();
  });
  document.getElementById('btn-prev-page').addEventListener('click', () => { state.pdfPage--; renderBatchRail(); renderCurrentPdfView(); });
  document.getElementById('btn-next-page').addEventListener('click', () => { state.pdfPage++; renderBatchRail(); renderCurrentPdfView(); });
  document.getElementById('pdf-page-input').addEventListener('change', (e) => {
    state.pdfPage = parseInt(e.target.value) || 1;
    renderBatchRail();
    renderCurrentPdfView();
  });
  document.getElementById('pdf-zoom-select').addEventListener('change', (e) => {
    state.pdfZoom = e.target.value;
    renderCurrentPdfView();
  });
  document.getElementById('btn-save-pdf-as').addEventListener('click', async () => {
    if (!state.generatedPdfPath) { toast('Generate a PDF first.', 'warning'); return; }
    const res = await window.api.savePdfAs(state.generatedPdfPath, 'filled_cards.pdf');
    if (res?.success) toast(`Saved PDF to ${res.saved_path}`, 'success', 4500);
    else if (!res?.canceled) toast(res?.error || 'Could not save PDF', 'error');
  });
  document.getElementById('btn-print-pdf').addEventListener('click', async () => {
    if (!state.generatedPdfPath) { toast('Generate a PDF first.', 'warning'); return; }
    const res = await window.api.printPdf(state.generatedPdfPath);
    if (!res?.success) toast(res?.error || 'Print window failed', 'error');
  });
  document.getElementById('btn-show-in-folder').addEventListener('click', async () => {
    if (!state.generatedPdfPath) { toast('Generate a PDF first.', 'warning'); return; }
    const ok = await window.api.showInFolder(state.generatedPdfPath);
    if (!ok) toast('PDF file not found on disk.', 'warning');
  });
  document.getElementById('btn-export-range').addEventListener('click', async () => {
    const rangeStr = document.getElementById('export-range-input').value.trim();
    if (!state.generatedPdfPath) { toast('Generate a PDF first.', 'warning'); return; }
    if (!rangeStr) { toast('Enter a page range like 1-5, 8', 'warning'); return; }
    const sub = await window.api.exportSubset({ pdf_path: state.generatedPdfPath, page_range: rangeStr });
    if (!sub?.success) { toast(sub?.error || 'Export failed', 'error'); return; }
    const saved = await window.api.savePdfAs(sub.pdf_path, `cards_pages_${rangeStr.replace(/[^0-9-]/g, '_')}.pdf`);
    if (saved?.success) toast(`Exported ${sub.pages_count} pages!`, 'success');
  });

  // Override Drawer
  document.getElementById('btn-close-drawer').addEventListener('click', () => {
    document.getElementById('card-override-drawer').style.display = 'none';
    state.selectedCardSlot = null;
    renderCardHotspots();
  });
  document.getElementById('btn-apply-card-edit').addEventListener('click', async () => {
    if (state.selectedCardSlot === null) return;
    const rec = state.allRecords[state.selectedCardSlot];
    if (!rec) return;
    document.querySelectorAll('#drawer-fields [data-edit-col]').forEach((inp) => {
      rec[inp.dataset.editCol] = inp.value.trim();
    });
    const bCol = state.fieldMapping.category || 'category';
    rec[bCol] = document.getElementById('drawer-batch-select').value;
    applyTableFilters();
    toast(`Updated Record #${state.selectedCardSlot + 1} — regenerating PDF…`, 'info');
    await runGenerate();
  });
  document.getElementById('btn-edit-template-from-drawer').addEventListener('click', () => goToStep(3));

  // Streaming progress listener from Python IPC
  if (window.api?.onProgress) {
    window.api.onProgress((ev) => {
      const pct = ev.total ? Math.round((ev.current / ev.total) * 100) : 50;
      showProgress('Generating Print-Ready PDF…', ev.message || 'Working…', pct);
    });
  }
}

// ---------------- Boot ----------------
window.addEventListener('DOMContentLoaded', async () => {
  if (!window.api) {
    toast('Desktop IPC bridge not detected. Launch via npm start (Electron).', 'error', 8000);
    return;
  }
  bindEvents();
  const symRes = await window.api.getSymbols();
  if (symRes?.success) state.symbols = symRes.symbols || [];
  await loadProfiles();
  await loadDataFile(null);
  goToStep(1);
});
