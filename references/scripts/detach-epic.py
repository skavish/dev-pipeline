"""Launch the validated epic in its own session, outside the calling tool's process group."""
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys


def launch(logdir, manifest):
    # Serialize the live check and PID publication across concurrent launch requests.
    pidfile = logdir / "run.pid"
    with (logdir / "launch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if pidfile.exists():
            raw = pidfile.read_text().strip()
            if not raw.isdecimal() or not 0 < int(raw) < 2**31:
                sys.exit(f"Invalid driver PID in {pidfile}")
            pid = int(raw)
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                pass
            else:
                sys.exit(f"Driver already running (pid {pid}). Check {logdir}/epic.log")

        driver = Path(__file__).with_name("run-epic.sh")
        pending = logdir / "run.pid.tmp"
        with (logdir / "run.out").open("ab") as output, pending.open("w") as pid_output:
            # Preflight can fail before the new run writes its start line.
            with (logdir / "epic.log").open("a") as history:
                history.write(f"launch manifest: {manifest}\n")
            proc = subprocess.Popen(
                ["bash", str(driver), manifest], start_new_session=True,
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
            )
            try:
                pid_output.write(f"{proc.pid}\n")
                pid_output.flush()
                pending.replace(pidfile)
            except OSError:
                os.killpg(proc.pid, signal.SIGTERM)
                raise

    try:
        status = proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        print(f"Driver running (pid {proc.pid}). Logs in {logdir}")
        return 0
    print(f"Driver exited with status {status}. See {logdir}/run.out", file=sys.stderr)
    return status


if __name__ == "__main__":
    sys.exit(launch(Path(sys.argv[1]), sys.argv[2]))
