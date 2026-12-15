import hashlib
import json
import os
import socket
import struct
from lupa import LuaRuntime
from neo4j import GraphDatabase

NEO4J_URI = "bolt://localhost:7687"
NEO4J_AUTH = ("neo4j", "JAc-81106C:)(")
SAVE_DIR = "/home/ubuntu/project/received_files"


class TransferNeo4jLogger:
    def __init__(self, uri: str, auth: tuple):
        self.driver = GraphDatabase.driver(uri, auth=auth)

    def log_transfer(self, client_ip: str, server_ip: str, filename: str,
                     file_size: int, status: str, checksum: str, summary: str):
        query = """
        MERGE (c:Client {public_ip: $client_ip})
        MERGE (s:Server {public_ip: $server_ip})
        CREATE (f:File {
            filename: $filename,
            size_bytes: $file_size,
            checksum: $checksum
        })
        CREATE (te:TransferEvent {
            status: $status,
            summary: $summary,
            timestamp: datetime()
        })
        CREATE (c)-[:SENT]->(f)
        CREATE (f)-[:RECEIVED_BY]->(s)
        CREATE (te)-[:RECORDED_FOR]->(f)
   """
        try:
            with self.driver.session() as session:
                session.run(
                    query,
                    client_ip=client_ip,
                    server_ip=server_ip,
                    filename=filename,
                    file_size=file_size,
                    status=status,
                    checksum=checksum,
                    summary=summary,
                )
            print("[Neo4j] Public IP transfer event recorded.")
        except Exception as e:
            print(f"[Neo4j Warning] Failed to log transfer: {e}")

    def close(self):
        self.driver.close()


def recv_exact(conn: socket.socket, num_bytes: int) -> bytes:
    buf = bytearray()
    while len(buf) < num_bytes:
        chunk = conn.recv(min(65536, num_bytes - len(buf)))
        if not chunk:
            raise ConnectionError("Incomplete transfer: connection closed prematurely.")
        buf.extend(chunk)
    return bytes(buf)


def load_lua():
    lua = LuaRuntime(unpack_returned_tuples=True)
    with open("/home/ubuntu/project/transfer_config.lua", "r", encoding="utf-8") as f:
        lua.execute(f.read())
      return lua


def start_server():
    os.makedirs(SAVE_DIR, exist_ok=True)
    lua = load_lua()
    cfg = lua.globals().transfer_config
    bind_addr = cfg.bind_address
    server_public_ip = cfg.server_public_ip
    port = int(cfg.port)

    db = TransferNeo4jLogger(NEO4J_URI, NEO4J_AUTH)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((bind_addr, port))
        srv.listen(5)
        print(f"[Server] Listening on {bind_addr}:{port} (Public IP: {server_public_ip})...")

        try:
            while True:
                conn, addr = srv.accept()
                client_public_ip = addr[0]
                print(f"\n[Server] Public connection from {client_public_ip}:{addr[1]}")

                lua = load_lua()
                meta = {}

                with conn:
                    try:
                        raw_hdr_len = recv_exact(conn, 4)
                        (hdr_len,) = struct.unpack("!I", raw_hdr_len)
                        meta = json.loads(recv_exact(conn, hdr_len).decode("utf-8"))

                        orig_name = os.path.basename(meta["filename"])
                        file_size = int(meta["file_size"])
                      expected_sha256 = meta["checksum"]


                        is_valid, result_msg = lua.globals().validate_transfer(orig_name, file_size, client_public_ip)
                        if not is_valid:
                            print(f"[Lua Validation] {result_msg}")
                            conn.sendall(f"ERR: {result_msg}".encode("utf-8"))
                            summary = lua.globals().prepare_neo4j_record("REJECTED", orig_name, file_size, expected_sha256)
                            db.log_transfer(client_public_ip, server_public_ip, orig_name, file_size, "REJECTED", expected_sha256, summary)
                            continue

                        dest_filename = result_msg
                        conn.sendall(b"OK")

                        file_bytes = recv_exact(conn, file_size)
                        actual_sha256 = hashlib.sha256(file_bytes).hexdigest()

                        if actual_sha256 != expected_sha256:
                            raise ValueError("Checksum mismatch: file corrupted in transit.")

                        dest_path = os.path.join(SAVE_DIR, dest_filename)
                        with open(dest_path, "wb") as out_f:
                            out_f.write(file_bytes)

                        print(f"[Server] Saved '{dest_filename}' ({file_size} bytes) from {client_public_ip}")
                        conn.sendall(f"SUCCESS: Saved as {dest_filename}".encode("utf-8"))

                        summary = lua.globals().prepare_neo4j_record("SUCCESS", dest_filename, file_size, actual_sha256)
                        db.log_transfer(client_public_ip, server_public_ip, dest_filename, file_size, "SUCCESS", actual_sha256, summary)

                    except Exception as e:
                        print(f"[Server Error] {e}")
                        try:
                            conn.sendall(f"ERR: {e}".encode("utf-8"))
                        except Exception:
                           pass
                        summary = lua.globals().prepare_neo4j_record("FAILED", meta.get("filename", "unknown"), meta.get("file_size", 0), "none")
                        db.log_transfer(client_public_ip, server_public_ip, meta.get("filename", "unknown"), meta.get("file_size", 0), "FAILED", "none", summary)
        except KeyboardInterrupt:
            print("\n[Server] Shutting down.")
        finally:
            db.close()


if __name__ == "__main__":
    start_server()
