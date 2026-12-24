const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('api', {
  ping: () => ipcRenderer.invoke('python-cmd', { command: 'ping' }),
  getProfiles: () => ipcRenderer.invoke('python-cmd', { command: 'get_profiles' }),
  saveProfile: (profile) => ipcRenderer.invoke('python-cmd', { command: 'save_profile', profile }),
  deleteProfile: (profileId) => ipcRenderer.invoke('python-cmd', { command: 'delete_profile', profile_id: profileId }),
  getSymbols: () => ipcRenderer.invoke('python-cmd', { command: 'get_symbols' }),
  uploadSymbol: (filePath) => ipcRenderer.invoke('python-cmd', { command: 'upload_symbol', file_path: filePath }),
  loadData: (filePath) => ipcRenderer.invoke('python-cmd', { command: 'load_data', file_path: filePath }),
  suggestMappings: (payload) => ipcRenderer.invoke('python-cmd', { command: 'suggest_mappings', ...payload }),
  analyzeTemplate: (payload) => ipcRenderer.invoke('python-cmd', { command: 'analyze_template', ...payload }),
  previewCard: (payload) => ipcRenderer.invoke('python-cmd', { command: 'preview_card', ...payload }),
  generate: (payload) => ipcRenderer.invoke('python-cmd', { command: 'generate', ...payload }),
  renderPdfPage: (payload) => ipcRenderer.invoke('python-cmd', { command: 'render_pdf_page', ...payload }),
  exportSubset: (payload) => ipcRenderer.invoke('python-cmd', { command: 'export_subset', ...payload }),
  selectFile: (filters) => ipcRenderer.invoke('select-file', filters),
  savePdfAs: (sourcePath, defaultName) => ipcRenderer.invoke('save-pdf-as', sourcePath, defaultName),
  showInFolder: (targetPath) => ipcRenderer.invoke('show-in-folder', targetPath),
  openPath: (targetPath) => ipcRenderer.invoke('open-path', targetPath),
  pathToFileUrl: (targetPath) => ipcRenderer.invoke('path-to-file-url', targetPath),
  printPdf: (targetPath) => ipcRenderer.invoke('print-pdf', targetPath),
  getPathForFile: (file) => {
    try {
      return webUtils && typeof webUtils.getPathForFile === 'function' ? webUtils.getPathForFile(file) : (file?.path || '');
    } catch (_) {
      return file?.path || '';
    }
  },
  onProgress: (cb) => {
    ipcRenderer.removeAllListeners('python-progress');
    ipcRenderer.on('python-progress', (_event, data) => cb(data));
  }
});
