const { app, BrowserWindow } = require("electron");
const { spawn } = require("node:child_process");
const path = require("node:path");

const isDev = !app.isPackaged;
const repoRoot = path.resolve(__dirname, "..", "..", "..");

let runtimeProcess = null;

function startRuntime() {
  if (process.env.VIRTUALAI_NO_RUNTIME === "1" || runtimeProcess) {
    return;
  }

  const command = process.env.VIRTUALAI_RUNTIME_CMD;
  const defaultArgs = [
    "-m",
    "uvicorn",
    "app.main:app",
    "--host",
    "127.0.0.1",
    "--port",
    "8765",
    "--app-dir",
    "services/runtime"
  ];

  runtimeProcess = command
    ? spawn(command, {
        cwd: repoRoot,
        shell: true,
        env: process.env
      })
    : spawn("python", defaultArgs, {
        cwd: repoRoot,
        shell: false,
        env: process.env
      });

  runtimeProcess.stdout?.on("data", (chunk) => {
    process.stdout.write(`[runtime] ${chunk}`);
  });

  runtimeProcess.stderr?.on("data", (chunk) => {
    process.stderr.write(`[runtime] ${chunk}`);
  });

  runtimeProcess.on("exit", () => {
    runtimeProcess = null;
  });
}

function createMainWindow() {
  const window = new BrowserWindow({
    width: 1460,
    height: 960,
    minWidth: 1080,
    minHeight: 720,
    title: "VirtualAI",
    backgroundColor: "#0b1014",
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false
    }
  });

  if (isDev) {
    window.loadURL("http://127.0.0.1:5173");
    window.webContents.openDevTools({ mode: "detach" });
  } else {
    window.loadFile(path.join(__dirname, "..", "dist", "index.html"));
  }
}

app.whenReady().then(() => {
  startRuntime();
  createMainWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createMainWindow();
    }
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});

app.on("before-quit", () => {
  if (runtimeProcess) {
    runtimeProcess.kill();
    runtimeProcess = null;
  }
});
