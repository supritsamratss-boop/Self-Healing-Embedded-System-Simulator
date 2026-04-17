"""
Server — HTTP + WebSocket Server
==================================
Entry point for the Self-Healing Embedded System Simulator.
Serves the dashboard files and provides REST API endpoints
plus a WebSocket for real-time state updates.
"""

import os
import sys
import json
import time
import hashlib
import struct
import threading
import socket
from http.server import HTTPServer, SimpleHTTPRequestHandler
from config import SERVER_HOST, SERVER_PORT, WEBSOCKET_PORT, DASHBOARD_UPDATE_INTERVAL_MS
from simulation.engine import SimulationEngine
from api.routes import handle_api_request
from core.event_logger import logger

# Global simulation engine
engine = SimulationEngine()

# Connected WebSocket clients
ws_clients = []
ws_lock = threading.Lock()


class SimulatorHTTPHandler(SimpleHTTPRequestHandler):
    """HTTP request handler for dashboard and API."""

    def __init__(self, *args, **kwargs):
        self.directory = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dashboard')
        super().__init__(*args, directory=self.directory, **kwargs)

    def do_GET(self):
        if self.path.startswith("/api/"):
            self._handle_api("GET")
        else:
            # Serve dashboard files
            if self.path == "/":
                self.path = "/index.html"
            super().do_GET()

    def do_POST(self):
        if self.path.startswith("/api/"):
            self._handle_api("POST")
        else:
            self.send_error(404)

    def _handle_api(self, method):
        """Handle API requests."""
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length) if content_length > 0 else b''

        status, response = handle_api_request(method, self.path, body, engine)

        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(json.dumps(response, default=str).encode('utf-8'))

    def do_OPTIONS(self):
        """Handle CORS preflight."""
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def log_message(self, format, *args):
        """Suppress default HTTP logging."""
        pass


# ─── WebSocket Server ────────────────────────────────────────────────

def websocket_handshake(client_socket, headers):
    """Perform WebSocket handshake."""
    import base64
    key = None
    for line in headers.split('\r\n'):
        if line.lower().startswith('sec-websocket-key:'):
            key = line.split(':', 1)[1].strip()
            break

    if not key:
        return False

    magic = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
    accept_key = base64.b64encode(
        hashlib.sha1((key + magic).encode('utf-8')).digest()
    ).decode('utf-8')

    response = (
        "HTTP/1.1 101 Switching Protocols\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Accept: {accept_key}\r\n"
        "\r\n"
    )
    client_socket.send(response.encode('utf-8'))
    return True


def ws_send_frame(client_socket, message):
    """Send a WebSocket text frame."""
    data = message.encode('utf-8')
    frame = bytearray()
    frame.append(0x81)  # Text frame, FIN bit set

    length = len(data)
    if length <= 125:
        frame.append(length)
    elif length <= 65535:
        frame.append(126)
        frame.extend(struct.pack('>H', length))
    else:
        frame.append(127)
        frame.extend(struct.pack('>Q', length))

    frame.extend(data)
    client_socket.sendall(bytes(frame))


def ws_receive_frame(client_socket):
    """Receive and decode a WebSocket frame. Returns None on close."""
    try:
        header = client_socket.recv(2)
        if len(header) < 2:
            return None

        opcode = header[0] & 0x0F
        if opcode == 0x8:  # Close frame
            return None

        masked = (header[1] & 0x80) != 0
        length = header[1] & 0x7F

        if length == 126:
            length = struct.unpack('>H', client_socket.recv(2))[0]
        elif length == 127:
            length = struct.unpack('>Q', client_socket.recv(8))[0]

        mask = client_socket.recv(4) if masked else None
        data = bytearray(client_socket.recv(length))

        if masked and mask:
            for i in range(len(data)):
                data[i] ^= mask[i % 4]

        return data.decode('utf-8')
    except Exception:
        return None


def handle_ws_client(client_socket, addr):
    """Handle a single WebSocket client."""
    try:
        # Read HTTP upgrade request
        request = client_socket.recv(4096).decode('utf-8')
        if not websocket_handshake(client_socket, request):
            client_socket.close()
            return

        with ws_lock:
            ws_clients.append(client_socket)

        logger.info("WebSocket", f"Client connected: {addr}")

        # Listen for messages from client
        while True:
            message = ws_receive_frame(client_socket)
            if message is None:
                break

            # Handle client commands
            try:
                cmd = json.loads(message)
                action = cmd.get("action")
                if action == "inject":
                    fault_type = cmd.get("fault_type", "CRASH")
                    task_id = cmd.get("task_id")
                    from config import FaultType
                    ft_map = {"CRASH": FaultType.CRASH, "OVERLOAD": FaultType.OVERLOAD,
                              "TIMEOUT": FaultType.TIMEOUT, "DEADLOCK": FaultType.DEADLOCK}
                    ft = ft_map.get(fault_type.upper())
                    if ft:
                        engine.inject_fault(ft, task_id)
                elif action == "pause":
                    engine.pause()
                elif action == "speed":
                    engine.set_speed(cmd.get("speed", 1.0))
            except json.JSONDecodeError:
                pass

    except Exception as e:
        logger.debug("WebSocket", f"Client error: {e}")
    finally:
        with ws_lock:
            if client_socket in ws_clients:
                ws_clients.remove(client_socket)
        try:
            client_socket.close()
        except Exception:
            pass
        logger.info("WebSocket", f"Client disconnected: {addr}")


def ws_broadcast(message):
    """Broadcast a message to all connected WebSocket clients."""
    with ws_lock:
        dead = []
        for client in ws_clients:
            try:
                ws_send_frame(client, message)
            except Exception:
                dead.append(client)
        for client in dead:
            ws_clients.remove(client)
            try:
                client.close()
            except Exception:
                pass


def run_websocket_server():
    """Run the WebSocket server in a dedicated thread."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((SERVER_HOST, WEBSOCKET_PORT))
    server.listen(5)
    server.settimeout(1.0)

    logger.info("WebSocket", f"WebSocket server on ws://{SERVER_HOST}:{WEBSOCKET_PORT}")

    while True:
        try:
            client, addr = server.accept()
            t = threading.Thread(target=handle_ws_client, args=(client, addr), daemon=True)
            t.start()
        except socket.timeout:
            continue
        except Exception as e:
            logger.error("WebSocket", f"Accept error: {e}")


def state_broadcaster():
    """Periodically broadcast simulation state to all WebSocket clients."""
    while True:
        time.sleep(DASHBOARD_UPDATE_INTERVAL_MS / 1000.0)
        if ws_clients:
            try:
                state = engine.get_state()
                ws_broadcast(json.dumps(state, default=str))
            except Exception as e:
                logger.debug("Broadcaster", f"Broadcast error: {e}")


def main():
    """Start the simulator server."""
    print("\n" + "=" * 60)
    print("  Self-Healing Embedded System Simulator")
    print("=" * 60)

    # Engine will be initialized via dashboard 'Initialize' button

    # Start WebSocket server thread
    ws_thread = threading.Thread(target=run_websocket_server, daemon=True)
    ws_thread.start()

    # Start state broadcaster thread
    bc_thread = threading.Thread(target=state_broadcaster, daemon=True)
    bc_thread.start()

    # Start HTTP server
    httpd = HTTPServer((SERVER_HOST, SERVER_PORT), SimulatorHTTPHandler)
    print(f"\n  Dashboard:  http://{SERVER_HOST}:{SERVER_PORT}")
    print(f"  WebSocket:  ws://{SERVER_HOST}:{WEBSOCKET_PORT}")
    print(f"  API:        http://{SERVER_HOST}:{SERVER_PORT}/api/state")
    print(f"\n  Press Ctrl+C to stop\n")
    print("=" * 60 + "\n")

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        engine.stop()
        httpd.shutdown()


if __name__ == "__main__":
    main()
