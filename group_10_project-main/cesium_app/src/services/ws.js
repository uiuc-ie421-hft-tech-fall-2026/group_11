/**
 * Opens ws://localhost:8080/ws and calls onAircraft(record)
 * for every JSON object the server streams.
 */
export function attachDump1090Socket({ onAircraft, onConnect, onError }) {
  const ws = new WebSocket("ws://localhost:8080/ws");

  ws.addEventListener("open", () => {
    onConnect?.();
    ws.send(JSON.stringify({ type: "ping", data: {} }));
  });

  ws.addEventListener("message", (evt) => {
    let msg;
    try {
      msg = JSON.parse(evt.data);
    } catch {
      return;
    }
    if (msg.topic === "aircraft" && Array.isArray(msg.data?.aircraft)) {
      msg.data.aircraft.forEach((rec) => onAircraft?.(rec));
    }
  });

  ws.addEventListener("error", (e) => onError?.(e));
  ws.addEventListener("close", () => console.log("WS closed"));
  return ws;
}
