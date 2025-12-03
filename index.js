// index.js
const express = require("express");
const cors = require("cors");
const http = require("http");
const WebSocket = require("ws");

const app = express();
const PORT = 3001;

// ===== Middleware =====
app.use(cors());
app.use(express.json());

// ===== API ENDPOINTS =====
let running = false;

app.get("/api/control", (req, res) => {
  const action = req.query.action;
  if (action === "start") {
    running = true;
    console.log("Inspection STARTED");
    res.json({ status: "started" });
  } else if (action === "stop") {
    running = false;
    console.log("Inspection STOPPED");
    res.json({ status: "stopped" });
  } else {
    res.status(400).json({ error: "Invalid action" });
  }
});

app.get("/api/reset_data", (req, res) => {
  // Reset server-side counters if needed
  console.log("Data reset requested");
  res.json({ status: "reset" });
});

// ===== HTTP Server =====
const server = http.createServer(app);

// ===== WebSocket Server =====
const wssESP = new WebSocket.Server({ server, port: 3002 });
const wssLidar = new WebSocket.Server({ server, port: 3003 });

wssESP.on("connection", (ws) => {
  console.log("ESP32 WS connected");
  ws.on("close", () => console.log("ESP32 WS disconnected"));
  ws.on("message", (msg) => {
    console.log("ESP32 message:", msg.toString());
  });
});

wssLidar.on("connection", (ws) => {
  console.log("LIDAR WS connected");
  ws.on("close", () => console.log("LIDAR WS disconnected"));
  ws.on("message", (msg) => {
    console.log("LIDAR message:", msg.toString());
  });
});

// ===== Start Server =====
server.listen(PORT, () => {
  console.log(`TrackEye Node.js server running at http://localhost:${PORT}`);
});

