const { spawn } = require('child_process');
const fs = require('fs');
const path = require('path');
const readline = require('readline');

class PythonManager {
  constructor(appPath) {
    this.appPath = appPath;
    this.pythonProcess = null;
    this.pendingCallbacks = new Map();
    this.reqIdCounter = 1;
    this.rl = null;
    this.progressHandler = null;
    this.stopping = false;
    this.logPath = path.join(this.appPath, 'backend', 'output', 'ipc.log');
  }

  _log(msg) {
    try {
      fs.mkdirSync(path.dirname(this.logPath), { recursive: true });
      const ts = new Date().toISOString();
      fs.appendFileSync(this.logPath, `[${ts}] ${msg}\n`, 'utf8');
    } catch (_) {
      // Ignore logging errors
    }
  }

  onProgress(handler) {
    this.progressHandler = handler;
  }

  isRunning() {
    return !!(
      this.pythonProcess &&
      !this.pythonProcess.killed &&
      this.pythonProcess.exitCode === null &&
      this.pythonProcess.signalCode === null &&
      this.pythonProcess.stdin &&
      !this.pythonProcess.stdin.destroyed
    );
  }

  ensureRunning() {
    if (!this.isRunning()) {
      this._log('Python IPC not running; starting process.');
      this.start();
    }
  }

  start() {
    if (this.isRunning()) return;
    this.stopping = false;

    const venvPython = path.join(this.appPath, 'venv', 'bin', 'python');
    const scriptPath = path.join(this.appPath, 'backend', 'cli_ipc.py');

    const startMsg = `Spawning Python IPC: ${venvPython} ${scriptPath}`;
    console.log(startMsg);
    this._log(startMsg);

    const proc = spawn(venvPython, [scriptPath], {
      cwd: this.appPath,
      stdio: ['pipe', 'pipe', 'pipe'],
      env: {
        ...process.env,
        PYTHONUNBUFFERED: '1',
        ORT_DISABLE_TELEMETRY: '1'
      }
    });
    this.pythonProcess = proc;

    proc.stderr.on('data', (chunk) => {
      const text = chunk.toString('utf8').trim();
      if (!text) return;
      console.error('[Python stderr]', text);
      this._log(`[stderr] ${text}`);
    });

    const rl = readline.createInterface({
      input: proc.stdout,
      terminal: false
    });
    this.rl = rl;

    rl.on('line', (line) => {
      line = line.trim();
      if (!line) return;
      let msg;
      try {
        msg = JSON.parse(line);
      } catch (err) {
        const preview = line.length > 240 ? line.slice(0, 240) + '…' : line;
        console.error('Error parsing Python output:', err.message, preview);
        this._log(`[parse-error] ${err.message} :: ${preview}`);
        return;
      }

      if (msg.event === 'progress') {
        if (this.progressHandler) {
          this.progressHandler(msg);
        }
        return;
      }

      const reqId = msg.request_id;
      if (reqId !== undefined && this.pendingCallbacks.has(reqId)) {
        const entry = this.pendingCallbacks.get(reqId);
        this.pendingCallbacks.delete(reqId);
        clearTimeout(entry.timer);
        entry.resolve(msg);
      } else if (this.pendingCallbacks.size === 1) {
        // Fallback if backend returned without request_id
        const [onlyKey, entry] = this.pendingCallbacks.entries().next().value;
        this.pendingCallbacks.delete(onlyKey);
        clearTimeout(entry.timer);
        entry.resolve(msg);
      }
    });

    proc.on('close', (code, signal) => {
      const exitMsg = `Python process exited (code=${code}, signal=${signal})`;
      console.log(exitMsg);
      this._log(exitMsg);

      if (this.pythonProcess === proc) {
        this.pythonProcess = null;
        this.rl = null;
        for (const [, entry] of this.pendingCallbacks.entries()) {
          clearTimeout(entry.timer);
          entry.reject(new Error(`Python engine exited (code ${code ?? signal ?? 'unknown'})`));
        }
        this.pendingCallbacks.clear();
      }
    });

    proc.on('error', (err) => {
      console.error('Python process error:', err);
      this._log(`[proc-error] ${err.message}`);
      if (this.pythonProcess === proc) {
        for (const [, entry] of this.pendingCallbacks.entries()) {
          clearTimeout(entry.timer);
          entry.reject(err);
        }
        this.pendingCallbacks.clear();
      }
    });
  }

  send(commandPayload, timeoutMs = 120000) {
    return new Promise((resolve, reject) => {
      if (!this.stopping) {
        this.ensureRunning();
      }
      if (!this.isRunning()) {
        return reject(new Error('Python engine is not running'));
      }

      const reqId = this.reqIdCounter++;
      const payload = { ...commandPayload, request_id: reqId };

      const timer = setTimeout(() => {
        if (this.pendingCallbacks.has(reqId)) {
          this.pendingCallbacks.delete(reqId);
          this._log(`[timeout] command=${commandPayload.command} reqId=${reqId}`);
          reject(new Error(`Backend request timed out (${commandPayload.command})`));
        }
      }, timeoutMs);

      this.pendingCallbacks.set(reqId, { resolve, reject, timer });

      try {
        this.pythonProcess.stdin.write(JSON.stringify(payload) + '\n');
      } catch (err) {
        clearTimeout(timer);
        this.pendingCallbacks.delete(reqId);
        this._log(`[write-error] command=${commandPayload.command} err=${err.message}`);
        reject(err);
      }
    });
  }

  stop() {
    this.stopping = true;
    if (this.pythonProcess) {
      try {
        this.pythonProcess.kill();
      } catch (_) {
        // Ignore kill errors
      }
      this.pythonProcess = null;
      this.rl = null;
    }
  }
}

module.exports = PythonManager;
