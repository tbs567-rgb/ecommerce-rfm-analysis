"""Start package-local MySQL and Streamlit with per-user state."""

import json
import msvcrt
import os
import subprocess
import sys
import time
from pathlib import Path

from portable_hdfs import HIDDEN, ROOT, STATE, TEMP_DIR, kill_tree, port_for

MYSQL = ROOT / "mysql_portable"
DB = STATE / "mysql"
DATA = DB / "data"
PORT = DB / "port.json"
READY = DB / "imported"
DUMP = ROOT / "db_backup" / "ecommerce_rfm_backup.sql"
PASSWORD = "123456"
PYTHON = ROOT / "python_env" / "Scripts" / "python.exe"


def connect_args(port):
    return [str(MYSQL / "bin" / "mysql.exe"), "--no-defaults", "--protocol=TCP",
            "--host=127.0.0.1", f"--port={port}", "--user=root",
            "--connect-timeout=2", "--default-character-set=utf8mb4", "--batch",
            "--skip-column-names"]


def query(port, sql, password=PASSWORD):
    env = dict(os.environ, MYSQL_PWD=password)
    return subprocess.run([*connect_args(port), "-e", sql], env=env,
                          capture_output=True, timeout=8, creationflags=HIDDEN)


def status():
    try:
        port = json.loads(PORT.read_text(encoding="utf-8"))["port"]
        if READY.exists() and query(port, "SELECT 1 FROM ecommerce_rfm.customer_segments LIMIT 1").stdout.strip() == b"1":
            return port
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        pass
    return None


def daemon():
    DB.mkdir(parents=True, exist_ok=True)
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    with (DB / "daemon.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return
        PORT.unlink(missing_ok=True)
        port = port_for(3307)
        cmd = [str(MYSQL / "bin" / "mysqld.exe"), "--no-defaults",
               f"--basedir={MYSQL}", f"--datadir={DATA}", f"--tmpdir={TEMP_DIR}",
               "--character-set-server=utf8mb4", "--default-authentication-plugin=mysql_native_password",
               "--skip-log-bin", "--mysqlx=OFF", "--bind-address=127.0.0.1",
               f"--port={port}", "--console"]
        with (DB / "mysql.log").open("ab") as log:
            if not (DATA / "mysql").is_dir():
                if DATA.exists() and any(DATA.iterdir()):
                    raise RuntimeError(f"Existing database files need inspection: {DATA}")
                if not DUMP.is_file():
                    raise FileNotFoundError(DUMP)
                subprocess.run([*cmd, "--initialize-insecure"], stdout=log, stderr=log,
                               check=True, timeout=90, creationflags=HIDDEN)
            proc = subprocess.Popen(cmd, stdout=log, stderr=log, creationflags=HIDDEN)
            try:
                for _ in range(45):
                    if proc.poll() is not None:
                        raise RuntimeError("MySQL exited during startup")
                    if query(port, "SELECT 1").returncode == 0:
                        break
                    if not READY.exists() and query(port, "SELECT 1", "").returncode == 0:
                        query(port, "ALTER USER 'root'@'localhost' IDENTIFIED BY '123456';", "").check_returncode()
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError("MySQL did not accept a local connection")
                if not READY.exists():
                    env = dict(os.environ, MYSQL_PWD=PASSWORD)
                    with DUMP.open("rb") as dump:
                        subprocess.run(connect_args(port), env=env, stdin=dump, stdout=log, stderr=log,
                                       check=True, timeout=240, creationflags=HIDDEN)
                    READY.touch()
                PORT.write_text(json.dumps({"port": port}), encoding="utf-8")
                proc.wait()
            finally:
                PORT.unlink(missing_ok=True)
                kill_tree(proc)


def ensure():
    port = status()
    if port:
        return port
    DB.mkdir(parents=True, exist_ok=True)
    print(f"Starting MySQL. Logs: {DB}", flush=True)
    with (DB / "launcher.log").open("ab") as log:
        proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "daemon"],
                                stdout=log, stderr=log,
                                creationflags=HIDDEN | subprocess.CREATE_NEW_PROCESS_GROUP)
    deadline = time.monotonic() + 360
    while time.monotonic() < deadline:
        port = status()
        if port:
            return port
        if proc.poll() not in (None, 0):
            break
        time.sleep(1)
    raise RuntimeError(f"MySQL did not become ready. See {DB}")


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "daemon":
        daemon()
    elif action == "stop":
        port = status()
        if port:
            subprocess.run([str(MYSQL / "bin" / "mysqladmin.exe"), "--no-defaults",
                            "-h", "127.0.0.1", "-P", str(port), "-uroot", "shutdown"],
                           env=dict(os.environ, MYSQL_PWD=PASSWORD), check=True, timeout=45)
        print("MySQL stopped.", flush=True)
    else:
        port = ensure()
        print(f"MySQL ready: 127.0.0.1:{port}", flush=True)
        if action == "web":
            web = port_for(8501)
            env = dict(os.environ, RFM_DB_PORT=str(port), STREAMLIT_BROWSER_GATHER_USAGE_STATS="false",
                       TEMP=str(TEMP_DIR), TMP=str(TEMP_DIR))
            print(f"Streamlit: http://127.0.0.1:{web}", flush=True)
            sys.exit(subprocess.call(
                [str(PYTHON), "-m", "streamlit", "run", str(ROOT / "ecommerce_rfm" / "app.py"),
                 "--server.address", "127.0.0.1", "--server.port", str(web),
                 "--server.headless", "true"], cwd=ROOT, env=env))
