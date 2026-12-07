#!/usr/bin/env python3
"""Lanza un comando desacoplado de la terminal, con log, PID y estado.

    run_detached.py start --dir RUN [--env-file .env --env CH_PASSWORD=CH_ETL_PASSWORD] -- CMD...
    run_detached.py status --dir RUN

En RUN quedan run.log (salida del comando), pid (del supervisor) y state.json
(running → finished/failed, con código de salida). Las contraseñas pasan por variables de entorno,
nunca por argumentos.
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _write_state(run, **fields):
    path = run / "state.json"
    state = json.loads(path.read_text()) if path.exists() else {}
    state.update(fields)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2))
    tmp.replace(path)


def _env(env_file, mappings):
    env = dict(os.environ)
    if not env_file:
        return env
    values = {}
    for line in Path(env_file).read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip()
    for m in mappings:
        dst, src = m.split("=", 1)
        if src not in values:
            sys.exit(f"{src} no está en {env_file}")
        env[dst] = values[src]
    return env


def start(a):
    run = Path(a.dir).resolve()
    run.mkdir(parents=True, exist_ok=True)
    if (run / "state.json").exists():
        sys.exit(f"{run} ya tiene una corrida")
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd:
        sys.exit("falta el comando")
    if "/" in cmd[0]:  # el supervisor corre en RUN: rutas relativas se fijan aquí
        cmd[0] = os.path.abspath(cmd[0])
    _write_state(run, status="starting", cmd=cmd, created=_now())
    with open(run / "run.log", "ab") as log:
        p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "_supervise",
                              "--dir", str(run), "--", *cmd],
                             env=_env(a.env_file, a.env), stdin=subprocess.DEVNULL,
                             stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                             cwd=run)
    (run / "pid").write_text(f"{p.pid}\n")
    print(f"pid {p.pid}\nlog: tail -f {run / 'run.log'}\nestado: {run / 'state.json'}")


def supervise(a):
    run = Path(a.dir)
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    try:
        child = subprocess.Popen(cmd, stdin=subprocess.DEVNULL)
    except OSError as e:
        _write_state(run, status="failed", error=str(e), ended=_now())
        raise
    _write_state(run, status="running", supervisor_pid=os.getpid(), child_pid=child.pid,
                 started=_now())
    code = child.wait()
    _write_state(run, status="finished" if code == 0 else "failed", returncode=code,
                 ended=_now())


def status(a):
    run = Path(a.dir)
    state = json.loads((run / "state.json").read_text())
    pid = state.get("supervisor_pid")
    alive = False
    if pid:
        try:
            os.kill(pid, 0)
            alive = True
        except OSError:
            pass
    state["alive"] = alive
    print(json.dumps(state, ensure_ascii=False, indent=2))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="op", required=True)
    for name in ("start", "_supervise", "status"):
        sp = sub.add_parser(name)
        sp.add_argument("--dir", required=True)
        if name != "status":
            sp.add_argument("cmd", nargs=argparse.REMAINDER)
        if name == "start":
            sp.add_argument("--env-file")
            sp.add_argument("--env", action="append", default=[], help="DESTINO=ORIGEN del env-file")
    a = p.parse_args()
    {"start": start, "_supervise": supervise, "status": status}[a.op](a)


if __name__ == "__main__":
    main()
