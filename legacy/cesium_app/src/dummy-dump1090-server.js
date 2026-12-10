import fs from "node:fs";
import { WebSocketServer } from "ws";
import { fileURLToPath } from "url";
import path from "path";

const PORT = 8080; // ws://localhost:8080/ws
const ENDPOINT = "/ws";
const FILE = path.join(
  path.dirname(fileURLToPath(import.meta.url)),
  "test.txt"
);
const TICK_MS = 750; // slower = fewer UI updates
const CHUNK_SIZE = 20; // aircraft per push

/* ----------------------------------------------------- */

/* ---- read + parse the file once at start-up --------- */
const rawLines = fs.readFileSync(FILE, "utf8").split(/\r?\n/).filter(Boolean);

const lines = rawLines
  .map((line) => {
    try {
      /* handle both plain JSON objects and lines wrapped in quotes */
      if (line.startsWith('"') && line.endsWith('"')) {
        line = line.slice(1, -1).replace(/\\"/g, '"');
      }
      return JSON.parse(line);
    } catch {
      return null; // skip malformed lines
    }
  })
  .filter(Boolean);

const wss = new WebSocketServer({ port: PORT, path: ENDPOINT });
console.log(
  `🛩  Dummy Dump1090 WS listening on ws://localhost:${PORT}${ENDPOINT}`
);

wss.on("connection", (ws) => {
  console.log("🔗 client connected");

  let i = 0;
  const timer = setInterval(() => {
    if (ws.readyState !== ws.OPEN) return;

    const slice = lines.slice(i, i + CHUNK_SIZE);
    i = (i + CHUNK_SIZE) % lines.length; // loop forever

    ws.send(
      JSON.stringify({
        topic: "aircraft",
        data: { aircraft: slice }, // <-- no “now” field
      })
    );
  }, TICK_MS);

  ws.on("message", (raw) => {
    try {
      const msg = JSON.parse(raw);
      if (msg.type === "ping") {
        ws.send(JSON.stringify({ type: "pong", data: {} }));
      }
    } catch { }
  });

  ws.on("close", () => clearInterval(timer));
});
