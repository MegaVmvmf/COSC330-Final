import hashlib
import json
import os
import socket
import struct
import sys
from lupa import LuaRuntime

def load_lua():
    lua = LuaRuntime(unpack_returned_tuples=True)
    with open("/home/ubuntu/project/transfer_config.lua", "r", encoding="utf-8") as f:
        lua.execute(f.read())
    return lua

def send_file(filepath: str):
    if not os.path.isfile(filepath):
        print(f"[Client Error] File not found: {filepath}")
        return

    lua = load_lua()
    cfg = lua.globals().transfer_config
    server_public_ip = cfg.server_public_ip
    port = int(cfg.port)

    filename = os.path.basename(filepath)
    file_size = os.path.getsize(filepath)

    # Validate file and target IP via Lua
    valid, msg = lua.globals().validate_transfer(filename, file_size, server_public_ip)
    if not valid:
        print(f"[Client Lua Pre-Check] {msg}")
        return

    with open(filepath, "rb") as f:
        data = f.read()

    checksum = hashlib.sha256(data).hexdigest()
    header = json.dumps({
        "filename": filename,
        "file_size": file_size,
        "checksum": checksum
    }).encode("utf-8")

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(15.0)
            print(f"[Client] Connecting to Public IP {server_public_ip}:{port}...")
            sock.connect((server_public_ip, port))

            sock.sendall(struct.pack("!I", len(header)) + header)

            ack = sock.recv(1024).decode("utf-8")
            if ack != "OK":
                print(f"[Server Rejected Transfer] {ack}")
                return

            sock.sendall(data)
            final_resp = sock.recv(1024).decode("utf-8")
            print(f"[Server Response] {final_resp}")

    except ConnectionRefusedError:
        print(f"[Client Error] Connection refused by {server_public_ip}:{port}. Is server.py running?")
    except socket.timeout:
        print("[Client Error] Connection timed out. Ensure Security Group allows inbound TCP 9000 from Client Public IP.")
    except Exception as e:
        print(f"[Client Error] Transfer failed: {e}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 client.py <path_to_file>")
        sys.exit(1)
    send_file(sys.argv[1])
