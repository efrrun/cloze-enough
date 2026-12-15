"""Where orders and deck files are kept.

Two interchangeable backends, so the same app runs in both places:
- SQLite and a folder of .apkg files, for local runs, tests and Docker.
- Cloudflare D1 (orders) and Workers KV (deck files), on Cloudflare Workers.
"""
from contextlib import closing
from pathlib import Path


class SQLiteStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def _connect(self):
        import sqlite3  # not loaded on Workers, which use D1

        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    async def run(self, sql: str, params=()) -> int:
        """Run one statement; return the number of rows it changed."""
        with closing(self._connect()) as conn, conn:
            return conn.execute(sql, params).rowcount

    async def one(self, sql: str, params=()) -> dict | None:
        with closing(self._connect()) as conn:
            row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None

    async def all(self, sql: str, params=()) -> list[dict]:
        with closing(self._connect()) as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def executescript(self, sql: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.executescript(sql)


def _to_py(value):
    """Convert a value coming back from JavaScript into plain Python."""
    if hasattr(value, "to_py"):
        value = value.to_py()
    if isinstance(value, dict):
        # Older runtimes turn SQL NULL into an empty object.
        return {k: (None if v == {} else v) for k, v in value.items()}
    return value


def _js_params(params):
    """D1 rejects JavaScript `undefined`, which a bare Python None can turn into."""
    try:
        from pyodide.ffi import jsnull
    except ImportError:  # not running on Workers (tests), or the SDK converts None itself
        return list(params)
    return [jsnull if p is None else p for p in params]


def _field(obj, name):
    """Read a field from a D1 result, whether it arrives as a dict or a JS object."""
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


class D1Store:
    def __init__(self, binding):
        self.db = binding

    def _stmt(self, sql, params):
        stmt = self.db.prepare(sql)
        return stmt.bind(*_js_params(params)) if params else stmt

    async def run(self, sql: str, params=()) -> int:
        result = await self._stmt(sql, params).run()
        return int(_field(_to_py(_field(result, "meta")), "changes"))

    async def one(self, sql: str, params=()) -> dict | None:
        row = await self._stmt(sql, params).first()
        row = _to_py(row)
        return row or None

    async def all(self, sql: str, params=()) -> list[dict]:
        result = await self._stmt(sql, params).all()
        return [_to_py(r) for r in _to_py(_field(result, "results"))]


class DirFiles:
    def __init__(self, folder: Path):
        self.folder = Path(folder)

    async def get(self, name: str) -> bytes | None:
        path = (self.folder / name).resolve()
        if self.folder.resolve() not in path.parents or not path.is_file():
            return None
        return path.read_bytes()


class KVFiles:
    def __init__(self, binding):
        self.kv = binding

    async def get(self, name: str) -> bytes | None:
        buf = await self.kv.get(name, "arrayBuffer")
        if buf is None:
            return None
        return bytes(buf.to_py()) if hasattr(buf, "to_py") else bytes(buf)


# Set by db.init_db() (SQLite and a folder) or by the Worker entry point (D1 and KV).
store = None
files = None
