"""Run this package's single-node HDFS using per-user local storage."""

import hashlib
import json
import msvcrt
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request
import getpass
import winreg
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
HADOOP = ROOT / "bigdata" / "hadoop-3.3.6"
JAVA = ROOT / "bigdata" / "jdk-11.0.32.1+1"
with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography",
                    0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as registry:
    machine_id = winreg.QueryValueEx(registry, "MachineGuid")[0]
identity = f"{machine_id}:{getpass.getuser().casefold()}"
KEY = hashlib.sha256(identity.encode()).hexdigest()[:12]
STATE = ROOT / "bigdata" / "portable_state" / KEY
TEMP_DIR = STATE / "temp"
CONF = STATE / "conf"
PORTS = STATE / "ports.json"
STOP = STATE / "stop"
RAW = "/ecommerce/raw/online_retail_raw.csv"
LOCAL_RAW = ROOT / "ecommerce_rfm" / "data" / "raw" / "online_retail_raw.csv"
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
HIDDEN = subprocess.CREATE_NO_WINDOW


def port_for(preferred):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind(("127.0.0.1", preferred))
        except OSError:
            sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def probe(ports):
    try:
        url = f"http://127.0.0.1:{ports['http']}/webhdfs/v1{RAW}?op=GETFILESTATUS"
        with HTTP.open(url, timeout=2) as response:
            return json.load(response)["FileStatus"]["length"] == LOCAL_RAW.stat().st_size
    except (OSError, ValueError, KeyError):
        return False


def status():
    try:
        ports = json.loads(PORTS.read_text(encoding="utf-8"))
        return ports if probe(ports) else None
    except (OSError, ValueError, KeyError):
        return None


def configure(rpc, http):
    CONF.mkdir(parents=True, exist_ok=True)
    for name, values in {
        "core-site.xml": {
            "fs.defaultFS": f"hdfs://127.0.0.1:{rpc}",
            "hadoop.tmp.dir": (STATE / "tmp").as_uri(),
        },
        "hdfs-site.xml": {
            "dfs.namenode.name.dir": (STATE / "namenode").as_uri(),
            "dfs.datanode.data.dir": (STATE / "datanode").as_uri(),
            "dfs.replication": "1",
            "dfs.namenode.http-address": f"127.0.0.1:{http}",
            "dfs.namenode.safemode.min.datanodes": "1",
            "dfs.datanode.address": "127.0.0.1:0",
            "dfs.datanode.http.address": "127.0.0.1:0",
            "dfs.datanode.ipc.address": "127.0.0.1:0",
            "dfs.datanode.hostname": "127.0.0.1",
        },
    }.items():
        xml = ET.Element("configuration")
        for key, value in values.items():
            prop = ET.SubElement(xml, "property")
            ET.SubElement(prop, "name").text = key
            ET.SubElement(prop, "value").text = value
        ET.ElementTree(xml).write(CONF / name, encoding="utf-8", xml_declaration=True)


def env_for(java=JAVA):
    env = os.environ.copy()
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    env.update(TEMP=str(TEMP_DIR), TMP=str(TEMP_DIR), SPARK_LOCAL_DIRS=str(TEMP_DIR / "spark"))
    env.update(JAVA_HOME=str(java), HADOOP_HOME=str(HADOOP), HADOOP_CONF_DIR=str(CONF))
    env["PATH"] = os.pathsep.join((str(java / "bin"), str(HADOOP / "bin"), env["PATH"]))
    return env


def kill_tree(proc):
    if proc.poll() is None:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       capture_output=True, creationflags=HIDDEN)


def daemon():
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "daemon.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return
        STOP.unlink(missing_ok=True)
        PORTS.unlink(missing_ok=True)
        rpc, http = port_for(9000), port_for(9870)
        configure(rpc, http)
        env = env_for()
        hdfs = str(HADOOP / "bin" / "hdfs.cmd")
        with (STATE / "setup.log").open("wb") as log:
            def call(*args, timeout=65):
                subprocess.run([hdfs, *args], env=env, stdout=log, stderr=log,
                               check=True, timeout=timeout, creationflags=HIDDEN)

            metadata = STATE / "namenode"
            if not (metadata / "current" / "VERSION").exists():
                if metadata.exists() and any(metadata.iterdir()):
                    raise RuntimeError(f"Existing HDFS metadata needs inspection: {metadata}")
                call("namenode", "-format", "-nonInteractive")
            procs = []
            try:
                for role in ("namenode", "datanode"):
                    with (STATE / f"{role}.log").open("wb") as logfile:
                        procs.append(subprocess.Popen([hdfs, role], env=env, stdout=logfile,
                                                      stderr=logfile, creationflags=HIDDEN))
                    if role == "namenode":
                        for _ in range(40):
                            if procs[0].poll() is not None:
                                raise RuntimeError("NameNode exited; see namenode.log")
                            try:
                                with socket.create_connection(("127.0.0.1", rpc), timeout=1):
                                    break
                            except OSError:
                                time.sleep(1)
                        else:
                            raise RuntimeError("NameNode RPC did not start")
                call("dfsadmin", "-safemode", "wait")
                ports = {"rpc": rpc, "http": http}
                if not probe(ports):
                    call("dfs", "-mkdir", "-p", "/ecommerce/raw")
                    call("dfs", "-put", "-f", str(LOCAL_RAW), RAW)
                if not probe(ports):
                    raise RuntimeError("Raw file verification failed")
                PORTS.write_text(json.dumps(ports), encoding="utf-8")
                while not STOP.exists() and all(proc.poll() is None for proc in procs):
                    time.sleep(1)
            finally:
                PORTS.unlink(missing_ok=True)
                for proc in reversed(procs):
                    kill_tree(proc)


def ensure():
    ports = status()
    if ports:
        return ports
    if not LOCAL_RAW.is_file():
        raise FileNotFoundError(f"Raw CSV missing: {LOCAL_RAW}")
    STATE.mkdir(parents=True, exist_ok=True)
    print(f"Starting HDFS. Logs: {STATE}", flush=True)
    with (STATE / "launcher.log").open("ab") as log:
        proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "daemon"],
                                stdout=log, stderr=log,
                                creationflags=HIDDEN | subprocess.CREATE_NEW_PROCESS_GROUP)
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        ports = status()
        if ports:
            return ports
        if proc.poll() not in (None, 0):
            break
        time.sleep(1)
    raise RuntimeError(f"HDFS did not become ready. See {STATE}")


def spark_env(ports):
    env = env_for(ROOT / "bigdata" / "jdk-17.0.20.1+1")
    env["HDFS_URI"] = f"hdfs://127.0.0.1:{ports['rpc']}"
    env["PYSPARK_PYTHON"] = str(ROOT / "python_env" / "Scripts" / "python.exe")
    env["PYSPARK_DRIVER_PYTHON"] = env["PYSPARK_PYTHON"]
    return env


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "daemon":
        daemon()
    elif action == "stop":
        if STATE.exists():
            STOP.touch()
            for _ in range(45):
                try:
                    with (STATE / "daemon.lock").open("a+b") as lock:
                        lock.seek(0)
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(1)
            else:
                raise RuntimeError("HDFS is still stopping. Check the logs before ejecting.")
        print("HDFS stopped.", flush=True)
    else:
        ports = ensure()
        print(f"HDFS ready: hdfs://127.0.0.1:{ports['rpc']}  UI: http://127.0.0.1:{ports['http']}")
        if action == "smoke":
            spark = ROOT / "bigdata" / "spark-4.3.0-bin-hadoop3" / "bin" / "spark-submit.cmd"
            script = ROOT / "ecommerce_rfm" / "scripts" / "13_spark_smoketest.py"
            sys.exit(subprocess.call([str(spark), script.as_uri()], env=spark_env(ports)))
