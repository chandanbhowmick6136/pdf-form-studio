const { app, BrowserWindow, ipcMain, dialog, shell } = require('electron');
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
const PythonManager = require('./python-manager');

let mainWindow;
let pythonManager;

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1400,
    height: 920,
    minWidth: 1080,
    minHeight: 720,
    title: 'PDF Form Studio - Tej Gyan Edition',
    titleBarStyle: 'hiddenInset',
    trafficLightPosition: { x: 16, y: 21 },
    backgroundColor: '#0b1220',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      nodeIntegration: false,
      contextIsolation: true
    }
  });

  mainWindow.loadFile(path.join(__dirname, '..', 'src', 'index.html'));

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

app.whenReady().then(() => {
  const rootPath = path.join(__dirname, '..');
  pythonManager = new PythonManager(rootPath);
  pythonManager.onProgress((msg) => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('python-progress', msg);
    }
  });
  pythonManager.start();

  createWindow();

  ipcMain.handle('python-cmd', async (event, payload) => {
    try {
      return await pythonManager.send(payload);
    } catch (err) {
      return { success: false, error: err.message };
    }
  });

  ipcMain.handle('select-file', async (event, filters) => {
    const res = await dialog.showOpenDialog(mainWindow, {
      properties: ['openFile'],
      filters: filters || [
        { name: 'Data Files (CSV, Excel, Numbers)', extensions: ['csv', 'xlsx', 'xlsm', 'xls', 'numbers'] },
        { name: 'Template Files (PDF, Images)', extensions: ['pdf', 'png', 'jpg', 'jpeg', 'webp'] },
        { name: 'All Files', extensions: ['*'] }
      ]
    });
    if (res.canceled || res.filePaths.length === 0) return null;
    return res.filePaths[0];
  });

  ipcMain.handle('save-pdf-as', async (event, sourcePath, defaultName) => {
    if (!sourcePath || !fs.existsSync(sourcePath)) {
      return { success: false, error: 'Generated PDF not found.' };
    }
    const res = await dialog.showSaveDialog(mainWindow, {
      title: 'Save PDF As',
      defaultPath: defaultName || 'filled_cards.pdf',
      filters: [{ name: 'PDF Document', extensions: ['pdf'] }]
    });
    if (res.canceled || !res.filePath) {
      return { success: false, canceled: true };
    }
    try {
      fs.copyFileSync(sourcePath, res.filePath);
      return { success: true, saved_path: res.filePath };
    } catch (err) {
      return { success: false, error: err.message };
    }
  });

  ipcMain.handle('show-in-folder', async (event, targetPath) => {
    if (targetPath && fs.existsSync(targetPath)) {
      shell.showItemInFolder(targetPath);
      return true;
    }
    return false;
  });

  ipcMain.handle('open-path', async (event, targetPath) => {
    if (targetPath && fs.existsSync(targetPath)) {
      await shell.openPath(targetPath);
      return true;
    }
    return false;
  });

  ipcMain.handle('path-to-file-url', async (event, targetPath) => {
    if (!targetPath) return '';
    return pathToFileURL(targetPath).href;
  });

  ipcMain.handle('print-pdf', async (event, targetPath) => {
    if (!targetPath || !fs.existsSync(targetPath)) {
      return { success: false, error: 'PDF file not found.' };
    }
    try {
      // Open in system PDF viewer or trigger dedicated print dialog
      const printWin = new BrowserWindow({
        show: true,
        width: 960,
        height: 760,
        title: 'Print Preview — PDF Form Studio'
      });
      await printWin.loadURL(pathToFileURL(targetPath).href);
      return { success: true };
    } catch (err) {
      return { success: false, error: err.message };
    }
  });

  app.on('activate', () => {
    if (pythonManager) pythonManager.ensureRunning();
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    if (pythonManager) pythonManager.stop();
    app.quit();
  }
});

app.on('before-quit', () => {
  if (pythonManager) pythonManager.stop();
});
