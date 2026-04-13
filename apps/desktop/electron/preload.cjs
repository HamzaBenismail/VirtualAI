const { contextBridge } = require("electron");

contextBridge.exposeInMainWorld("virtualAI", {
  platform: process.platform,
  runtimeUrl: process.env.VIRTUALAI_RUNTIME_URL || "http://127.0.0.1:8765"
});
