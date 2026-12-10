# -*- coding: utf-8 -*-
import os as _os
from pathlib import Path as _Path
_ROOT = str(_Path(__file__).resolve().parents[2])

"""Submit the course ETL after checking package-managed MySQL and HDFS."""
import os
import subprocess
import sys

ROOT = _ROOT
SPARK_HOME = ROOT + r"\bigdata\spark-4.3.0-bin-hadoop3"
VENV = ROOT + r"\python_env"
JAVA17 = ROOT + r"\bigdata\jdk-17.0.20.1+1"
HADOOP_HOME = ROOT + r"\bigdata\hadoop-3.3.6"
HDFS_DAEMON = ROOT + r"\ecommerce_rfm\scripts\10_hdfs_daemon.py"
ETL_PY = ROOT + r"\ecommerce_rfm\scripts\09_spark_etl.py"
MYSQL_JAR = ROOT + r"\bigdata\jars\mysql-connector-j-8.4.0.jar"
LOG = ROOT + r"\bigdata\_etl_last.log"

def run_with_log(cmd, env):
    """跑 spark-submit，输出既上屏也写日志（按字节转发，不动编码）。"""
    print("submit:", " ".join(cmd), flush=True)
    stdout_bin = getattr(sys.stdout, "buffer", None)
    log = open(LOG, "wb")
    try:
        p = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        reader = getattr(p.stdout, "read1", p.stdout.read)
        while True:
            chunk = reader(4096)
            if not chunk:
                break
            log.write(chunk)
            log.flush()
            if stdout_bin is not None:
                stdout_bin.write(chunk)
                stdout_bin.flush()
        p.wait()
        return p.returncode
    finally:
        log.close()


def main():
    # ---- 预检 0：包所在路径是否适合 MySQL / Hadoop / Java ----
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        from pathguard import check_path, report as report_path_problem
    except Exception:
        check_path = None
    if check_path is not None:
        problems = check_path(ROOT)
        if problems:
            report_path_problem(ROOT, problems)
            return 7

    from portable_hdfs import ensure, spark_env
    from portable_mysql import ensure as ensure_mysql

    mysql_port = ensure_mysql()
    ports = ensure()
    env = spark_env(ports)
    env["MYSQL_PORT"] = str(mysql_port)
    print(f"[OK] MySQL {mysql_port}; HDFS RPC {ports['rpc']}", flush=True)

    cmd = [os.path.join(SPARK_HOME, "bin", "spark-submit.cmd"),
           "--jars", MYSQL_JAR,
           ETL_PY]
    code = run_with_log(cmd, env)
    print("\nspark-submit exit code: %d" % code, flush=True)

    if code == 0:
        print("[OK] 全链路跑通，日志已存：%s" % LOG)
    else:
        print("[失败] Spark 退出码 %d，完整日志：%s" % (code, LOG))
        print("       常见原因：HDFS/MySQL 中途被关、HDFS 里原始 CSV 丢失、端口被占用。")
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n[中断] 用户取消")
        sys.exit(130)
