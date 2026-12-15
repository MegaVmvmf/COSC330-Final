import signal
import sys
import time
import logging
from lupa import LuaRuntime
from neo4j import GraphDatabase
from mylib import add, subtract, product

NEO4J_URI = "bolt://localhost:7687"
NEO4J_AUTH = ("neo4j", "JAc-81106C:)(")

running = True


def handle_sigterm(signum, frame):
    global running
    running = False


signal.signal(signal.SIGTERM, handle_sigterm)
signal.signal(signal.SIGINT, handle_sigterm)


class ServiceNeo4jLogger:
    def __init__(self, uri: str, auth: tuple):
        self.driver = GraphDatabase.driver(uri, auth=auth)

    def record_event(self, service_name: str, event_type: str, status: str, message: str, critical: bool):
        query = """
        MERGE (s:Service {name: $service_name})
        CREATE (e:ServiceEvent {
            type: $event_type,
            status: $status,
            message: $message,
            critical: $critical,
            timestamp: datetime()
        })
        CREATE (s)-[:GENERATED]->(e)
        """
        try:
            with self.driver.session() as session:
                session.run(
                    query,
                    service_name=service_name,
                    event_type=event_type,
                    status=status,
                    message=message,
                    critical=critical,
                )
        except Exception as exc:
            logging.error(f"Neo4j write failed: {exc}")

    def close(self):
        self.driver.close()


def load_lua_config():
    lua = LuaRuntime(unpack_returned_tuples=True)
    with open("/home/ubuntu/project/service_config.lua", "r", encoding="utf-8") as f:
        lua.execute(f.read())
    return lua


def emit_event(lua, db, svc_name: str, event_type: str, status: str, raw_msg: str):
    enriched_msg, is_critical = lua.globals().process_service_event(event_type, status, raw_msg)
    logging.info(enriched_msg)
    db.record_event(svc_name, event_type, status, enriched_msg, bool(is_critical))


def main():
  lua = load_lua_config()
    cfg = lua.globals().service_config
    svc_name = cfg.service_name

    logging.basicConfig(
        level=getattr(logging, cfg.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )

    db = ServiceNeo4jLogger(NEO4J_URI, NEO4J_AUTH)
    emit_event(lua, db, svc_name, "STARTUP", "SUCCESS", "Background service initialized via systemd.")

    try:
        while running:

            lua = load_lua_config()
            cfg = lua.globals().service_config
            mode = cfg.operation_mode
            a, b = int(cfg.operand_a), int(cfg.operand_b)

            try:
                if mode == "add":
                    res = add(a, b)
                elif mode == "subtract":
                    res = subtract(a, b)
                elif mode == "multiply":
                    res = product(a, b)
                else:
                    raise ValueError(f"Unsupported operation_mode in Lua config: {mode}")

                emit_event(lua, db, svc_name, "TASK_EXECUTION", "SUCCESS", f"Mode={mode} ({a}, {b}) -> Result={res}")
            except Exception as op_err:
                emit_event(lua, db, svc_name, "ERROR", "FAILED", str(op_err))
              
            for _ in range(int(cfg.interval_seconds)):
                if not running:
                    break
                time.sleep(1)
    finally:
        emit_event(lua, db, svc_name, "SHUTDOWN", "SUCCESS", "Service stopped cleanly.")
        db.close()


if __name__ == "__main__":
    main()
