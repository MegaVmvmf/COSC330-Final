mport time
from lupa import LuaRuntime
from neo4j import GraphDatabase
from mylib import add, subtract, product

NEO4J_URI = "bolt://localhost:7687"
NEO4J_AUTH = ("neo4j", "JAc-81106C:)(")


class Neo4jLogger:
    def __init__(self, uri: str, auth: tuple):
        self.driver = GraphDatabase.driver(uri, auth=auth)

    def log_operation(self, user: str, op_name: str, inputs: str, result: int, exec_ms: float):
        query = """
        MERGE (u:User {name: $user})
        CREATE (o:Operation {
            name: $op_name,
            inputs: $inputs,
            execution_time_ms: $exec_ms,
            timestamp: datetime()
        })
        CREATE (r:Result {value: $result})
        CREATE (u)-[:PERFORMED]->(o)
        CREATE (o)-[:PRODUCED]->(r)
        """
        try:
            with self.driver.session() as session:
                session.run(
                    query,
                    user=user,
                    op_name=op_name,
                    inputs=inputs,
                    exec_ms=round(exec_ms, 4),
                    result=str(result),
                  )
        except Exception as e:
            print(f"[Neo4j Warning] Failed to record operation: {e}")

    def close(self):
        self.driver.close()


def init_lua() -> LuaRuntime:
    lua = LuaRuntime(unpack_returned_tuples=True)
    g = lua.globals()

    g.py_add = add
    g.py_subtract = subtract
    g.py_product = product

    with open("main.lua", "r", encoding="utf-8") as f:
        lua.execute(f.read())
    with open("ops_extension.lua", "r", encoding="utf-8") as f:
        lua.execute(f.read())

    return lua


def main():
    lua = init_lua()
    db = Neo4jLogger(NEO4J_URI, NEO4J_AUTH)
    username = lua.globals().app_config.username

    try:
        while True:
            print("\nWould you like to: \n1. Add Two Numbers. \n2. Subtract Two Numbers. \n3. Multiply Two Numbers. \n4. Run Lua Batch Test. \n5. Reload Lua Con>  \nor\n6. Exit?")

            try:
                a = int(input())
                except ValueError:
                print("Please enter a valid number.")
                continue

            start = time.perf_counter()

            if a == 1:
                x = int(input("Enter a number: "))
                y = int(input("Enter a number: "))
                res = add(x, y)
                ms = (time.perf_counter() - start) * 1000
                db.log_operation(username, "Addition", f"{x}, {y}", res, ms)

            elif a == 2:
                x = int(input("Enter a number: "))
                y = int(input("Enter a second number: "))
                res = lua.globals().custom_subtract(x, y)
                ms = (time.perf_counter() - start) * 1000
                db.log_operation(username, "Subtract", f"{x}, {y}", res, ms)

            elif a == 3:
                x = int(input("Enter a number: "))
                y = int(input("Enter a second number: "))
                res = lua.globals().custom_product(x, y)
                ms = (time.perf_counter() - start) * 1000
                db.log_operation(username, "Multiply", f"{x}, {y}", res, ms)

            elif a == 4:
                res = lua.globals().run_lua_batch()
                ms = (time.perf_counter() - start) * 1000
                db.log_operation(username, "LuaBatch", "8+4, 20-7, 6*5", res, ms)

            elif a == 5:
                lua = init_lua()
                username = lua.globals().app_config.username
                
            else:
                print("See ya!")
                return 0
    finally:
        db.close()


if __name__ == "__main__":
    main()
