// Interactive OCR Template Designer Canvas
window.TemplateDesigner = (function () {
  let workingProfile = null;
  let cardPreviewUri = '';
  let activeFieldIdx = -1;
  let dragState = null;

  function getScale() {
    const img = document.getElementById('designer-card-img');
    if (!img || !workingProfile || !img.clientWidth || !img.clientHeight) {
      return { sx: 1, sy: 1 };
    }
    return {
      sx: img.clientWidth / workingProfile.grid.card_width,
      sy: img.clientHeight / workingProfile.grid.card_height
    };
  }

  function renderOverlay() {
    const overlay = document.getElementById('designer-overlay');
    const img = document.getElementById('designer-card-img');
    if (!overlay || !workingProfile || !img.clientWidth) return;

    const { sx, sy } = getScale();
    overlay.innerHTML = '';
    (workingProfile.fields || []).forEach((f, idx) => {
      const fs = Number(f.fontsize || 14);
      const boxH = Math.max(18, fs * 1.25);
      const topPt = Number(f.baseline_y || 40) - fs * 0.95;
      const leftPx = Number(f.start_x || 20) * sx;
      const topPx = topPt * sy;
      const widthPx = Math.max(36, Number(f.max_width || 80) * sx);
      const heightPx = Math.max(18, boxH * sy);

      const el = document.createElement('div');
      el.className = 'designer-box';
      if (idx === activeFieldIdx) el.classList.add('active');
      if (f.confidence !== undefined && f.confidence < 0.75) el.classList.add('low-conf');
      el.style.left = `${leftPx}px`;
      el.style.top = `${topPx}px`;
      el.style.width = `${widthPx}px`;
      el.style.height = `${heightPx}px`;

      const lbl = document.createElement('span');
      lbl.className = 'box-label';
      lbl.textContent = f.label || f.id;
      el.appendChild(lbl);

      const handle = document.createElement('div');
      handle.className = 'designer-resize';
      handle.addEventListener('mousedown', (ev) => {
        ev.stopPropagation();
        activeFieldIdx = idx;
        dragState = {
          mode: 'resize',
          idx,
          startMouseX: ev.clientX,
          startMouseY: ev.clientY,
          origW: Number(f.max_width || 80),
          origFs: Number(f.fontsize || 14)
        };
        renderOverlay();
        renderFieldList();
      });
      el.appendChild(handle);

      el.addEventListener('mousedown', (ev) => {
        ev.stopPropagation();
        activeFieldIdx = idx;
        dragState = {
          mode: 'move',
          idx,
          startMouseX: ev.clientX,
          startMouseY: ev.clientY,
          origX: Number(f.start_x || 20),
          origY: Number(f.baseline_y || 40)
        };
        renderOverlay();
        renderFieldList();
      });

      overlay.appendChild(el);
    });
  }

  function renderFieldList() {
    const list = document.getElementById('designer-fields-list');
    if (!list || !workingProfile) return;

    list.innerHTML = '';
    (workingProfile.fields || []).forEach((f, idx) => {
      const card = document.createElement('div');
      card.className = 'rule-card';
      if (idx === activeFieldIdx) {
        card.style.borderColor = '#f59e0b';
      }

      const confBadge = f.confidence !== undefined
        ? `<span class="badge ${f.confidence >= 0.75 ? 'badge-success' : 'badge-warning'}">${Math.round(f.confidence * 100)}% ${f.source || ''}</span>`
        : '';

      card.innerHTML = `
        <div class="rule-card-top" style="justify-content:space-between;">
          <input type="text" data-fidx="${idx}" data-prop="label" value="${escapeAttr(f.label || f.id)}" style="flex:1; font-weight:600;">
          ${confBadge}
          <button class="btn btn-danger btn-sm btn-icon" data-del="${idx}" title="Remove field">✕</button>
        </div>
        <div class="field-grid-4">
          <label class="ctrl-label">ID<input type="text" data-fidx="${idx}" data-prop="id" value="${escapeAttr(f.id)}"></label>
          <label class="ctrl-label">X (pt)<input type="number" step="0.5" data-fidx="${idx}" data-prop="start_x" value="${Number(f.start_x).toFixed(1)}"></label>
          <label class="ctrl-label">Y (pt)<input type="number" step="0.5" data-fidx="${idx}" data-prop="baseline_y" value="${Number(f.baseline_y).toFixed(1)}"></label>
          <label class="ctrl-label">W (pt)<input type="number" step="0.5" data-fidx="${idx}" data-prop="max_width" value="${Number(f.max_width).toFixed(1)}"></label>
        </div>
        <div class="field-grid-4">
          <label class="ctrl-label">Size<input type="number" step="0.5" min="5" max="48" data-fidx="${idx}" data-prop="fontsize" value="${Number(f.fontsize || 14)}"></label>
          <label class="ctrl-label">Align
            <select data-fidx="${idx}" data-prop="align">
              <option value="left" ${f.align === 'left' ? 'selected' : ''}>Left</option>
              <option value="center" ${f.align === 'center' ? 'selected' : ''}>Center</option>
              <option value="right" ${f.align === 'right' ? 'selected' : ''}>Right</option>
            </select>
          </label>
          <label class="ctrl-label">Digits<input type="number" min="0" max="10" data-fidx="${idx}" data-prop="min_digits" value="${Number(f.min_digits || 0)}"></label>
          <label class="ctrl-label" style="justify-content:center;">Bold
            <input type="checkbox" data-fidx="${idx}" data-prop="bold" ${f.bold !== false ? 'checked' : ''} style="margin-top:4px;">
          </label>
        </div>
      `;

      card.addEventListener('click', () => {
        if (activeFieldIdx !== idx) {
          activeFieldIdx = idx;
          renderOverlay();
        }
      });

      card.querySelectorAll('input, select').forEach((inp) => {
        inp.addEventListener('input', () => {
          const prop = inp.dataset.prop;
          if (inp.type === 'checkbox') {
            workingProfile.fields[idx][prop] = inp.checked;
          } else if (inp.type === 'number') {
            workingProfile.fields[idx][prop] = parseFloat(inp.value) || 0;
          } else {
            workingProfile.fields[idx][prop] = inp.value;
          }
          renderOverlay();
        });
      });

      card.querySelector('[data-del]').addEventListener('click', (ev) => {
        ev.stopPropagation();
        workingProfile.fields.splice(idx, 1);
        activeFieldIdx = -1;
        renderOverlay();
        renderFieldList();
      });

      list.appendChild(card);
    });
  }

  function escapeAttr(str) {
    return String(str || '').replace(/"/g, '&quot;').replace(/</g, '&lt;');
  }

  window.addEventListener('mousemove', (ev) => {
    if (!dragState || !workingProfile) return;
    const { sx, sy } = getScale();
    const f = workingProfile.fields[dragState.idx];
    if (!f) return;

    const dxPt = (ev.clientX - dragState.startMouseX) / Math.max(0.01, sx);
    const dyPt = (ev.clientY - dragState.startMouseY) / Math.max(0.01, sy);

    if (dragState.mode === 'move') {
      f.start_x = Math.max(0, Math.min(workingProfile.grid.card_width - 10, Number((dragState.origX + dxPt).toFixed(1))));
      f.baseline_y = Math.max(8, Math.min(workingProfile.grid.card_height - 2, Number((dragState.origY + dyPt).toFixed(1))));
      if (Array.isArray(f.underline)) {
        f.underline = [
          Math.max(0, Number((f.start_x - 2).toFixed(1))),
          Number((f.baseline_y + 4).toFixed(1)),
          Math.min(workingProfile.grid.card_width, Number((f.start_x + f.max_width + 2).toFixed(1)))
        ];
      }
    } else if (dragState.mode === 'resize') {
      f.max_width = Math.max(24, Math.min(workingProfile.grid.card_width - f.start_x, Number((dragState.origW + dxPt).toFixed(1))));
      if (Array.isArray(f.underline)) {
        f.underline[2] = Math.min(workingProfile.grid.card_width, Number((f.start_x + f.max_width + 2).toFixed(1)));
      }
    }

    const ro = document.getElementById('designer-coords-readout');
    if (ro) ro.textContent = `${f.label}: X=${f.start_x} Y=${f.baseline_y} W=${f.max_width}`;
    renderOverlay();
  });

  window.addEventListener('mouseup', () => {
    if (dragState) {
      dragState = null;
      renderFieldList();
    }
  });

  window.addEventListener('resize', () => {
    if (document.getElementById('template-designer-view')?.style.display === 'flex') {
      renderOverlay();
    }
  });

  function open(profile, previewDataUri, engineLabel = 'manual') {
    workingProfile = JSON.parse(JSON.stringify(profile));
    cardPreviewUri = previewDataUri || '';
    activeFieldIdx = workingProfile.fields?.length ? 0 : -1;

    document.getElementById('templates-list-view').style.display = 'none';
    document.getElementById('template-designer-view').style.display = 'flex';
    document.getElementById('designer-title').textContent = `Editing: ${workingProfile.name}`;
    document.getElementById('des-name').value = workingProfile.name || '';
    document.getElementById('des-engine-badge').value = engineLabel;
    document.getElementById('des-rows').value = workingProfile.grid.rows;
    document.getElementById('des-cols').value = workingProfile.grid.cols;
    document.getElementById('des-page-w').value = workingProfile.page.width;
    document.getElementById('des-page-h').value = workingProfile.page.height;

    const img = document.getElementById('designer-card-img');
    img.onload = () => {
      renderOverlay();
      renderFieldList();
    };
    img.src = cardPreviewUri;
    if (img.complete && cardPreviewUri) {
      renderOverlay();
      renderFieldList();
    }
  }

  function close() {
    document.getElementById('template-designer-view').style.display = 'none';
    document.getElementById('templates-list-view').style.display = 'flex';
    workingProfile = null;
  }

  function getUpdatedProfile() {
    if (!workingProfile) return null;
    workingProfile.name = document.getElementById('des-name').value.trim() || 'Custom Template';
    const rows = Math.max(1, parseInt(document.getElementById('des-rows').value) || 1);
    const cols = Math.max(1, parseInt(document.getElementById('des-cols').value) || 1);
    const pw = Math.max(100, parseFloat(document.getElementById('des-page-w').value) || 595.28);
    const ph = Math.max(100, parseFloat(document.getElementById('des-page-h').value) || 841.89);
    workingProfile.page.width = pw;
    workingProfile.page.height = ph;
    workingProfile.grid.rows = rows;
    workingProfile.grid.cols = cols;
    workingProfile.grid.card_width = Number((pw / cols).toFixed(2));
    workingProfile.grid.card_height = Number((ph / rows).toFixed(2));
    return workingProfile;
  }

  function addField() {
    if (!workingProfile) return;
    const n = (workingProfile.fields || []).length + 1;
    workingProfile.fields.push({
      id: `field_${n}`,
      label: `Field ${n}`,
      aliases: [`Field ${n}`],
      start_x: 30.0,
      baseline_y: Math.min(workingProfile.grid.card_height - 14, 30.0 + n * 24),
      max_width: Math.min(140.0, workingProfile.grid.card_width - 50),
      underline: null,
      fontsize: 13.0,
      min_fontsize: 7.0,
      allow_wrap: true,
      bold: true,
      border_width: 0.0,
      capitalize: true,
      align: 'left',
      min_digits: 0,
      extend_underline: false,
      confidence: 1.0,
      source: 'manual'
    });
    activeFieldIdx = workingProfile.fields.length - 1;
    renderOverlay();
    renderFieldList();
  }

  return { open, close, getUpdatedProfile, addField, getWorking: () => workingProfile };
})();
