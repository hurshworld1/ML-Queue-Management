#!/usr/bin/env python3
"""
QueueVision, the ML queue management system.

    python run.py            start the app and open it in the browser
    python run.py demo       start it with a simulation already running
    python run.py setup      create the database and train the models
    python run.py train      train the models again on fresh simulated data
    python run.py test       run the tests
    python run.py camera     camera monitor in its own window
    python run.py connect    send this webcam's count to your online website
    python run.py roi        draw camera zones in its own window

Options for starting the app:
    --lan           let phones on the same Wi-Fi open it (needs your own password in .env)
    --port 8080     use a different port
    --no-browser    do not open the browser
    --dev           restart when the Python code changes
"""
import os
import subprocess
import sys

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(PROJECT_ROOT)
sys.path.insert(0, PROJECT_ROOT)


def heading(text):
    print(f"\n  {text}\n  {'-' * len(text)}")


def ensure_database():
    from backend.seed import ensure_database as prepare
    prepare()


def cmd_setup():
    heading("Setting up")
    ensure_database()
    cmd_train()
    print("\n  Ready. Start the app with: python run.py")


def cmd_train():
    from ml.generate_demo_data import generate_demo_data
    from ml.train import train_and_evaluate_all

    heading("Training on simulated customers")
    path = os.path.join(PROJECT_ROOT, "ml", "data", "demo_queue_data.csv")
    generate_demo_data(n_samples=6000, output_path=path)
    _, results = train_and_evaluate_all(path)
    heading("Average error on customers the models had not seen")
    for name, m in sorted(results.items(), key=lambda x: x[1]["MAE"]):
        print(f"  {name:20s} {m['MAE']:6.1f} seconds   R2 {m['R2']:.2f}")


def lan_address():
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return None


def free_port(first):
    """The first unused port, in case another program already has this one."""
    import socket
    for port in range(first, first + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return first


def open_when_ready(port):
    """Open the browser once the app answers, not before."""
    import time
    import urllib.request
    import webbrowser
    url = f"http://127.0.0.1:{port}"
    for _ in range(240):
        try:
            urllib.request.urlopen(url + "/api/health", timeout=1)
            print("  Ready. Opening your browser.", flush=True)
            webbrowser.open(url)
            return
        except OSError:
            time.sleep(0.5)


def cmd_server(demo=False):
    import threading

    if demo:
        os.environ["AUTO_SIMULATE"] = "1"  # must be set before the settings are read
    import uvicorn
    from backend import config

    args = sys.argv[1:]
    port = int(args[args.index("--port") + 1]) if "--port" in args else 8000
    wanted, port = port, free_port(port)
    if port != wanted:
        print(f"\n  Port {wanted} is in use by another program, so port {port} is used instead.")
    lan = "--lan" in args
    if lan and config.USING_DEFAULT_PASSWORD:
        print("\n  Before sharing on Wi-Fi, set your own admin password:")
        print("  copy .env.example to .env and change ADMIN_PASSWORD, then try again.\n")
        sys.exit(1)
    ensure_database()
    heading("QueueVision is starting")
    print(f"  Open  http://127.0.0.1:{port}")
    if lan and lan_address():
        print(f"  Phone http://{lan_address()}:{port}")
    if config.USING_DEFAULT_PASSWORD:
        print("  Admin sign-in is admin / admin123. Change it in .env before real use.")
    print("  Press Ctrl+C to stop.\n")
    if "--no-browser" not in args:
        threading.Thread(target=open_when_ready, args=(port,), daemon=True).start()
    uvicorn.run("backend.main:app", host="0.0.0.0" if lan else "127.0.0.1", port=port,
                reload="--dev" in args, reload_dirs=["backend", "ml", "vision"] if "--dev" in args else None,
                log_level="warning", timeout_graceful_shutdown=3)


def cmd_test():
    sys.exit(subprocess.run([sys.executable, "-m", "pytest", "tests", "-q"], cwd=PROJECT_ROOT).returncode)


def cmd_camera(extra=()):
    print("  Start the app in another window first: python run.py")
    subprocess.run([sys.executable, "-m", "vision.camera_runner", *extra, *sys.argv[2:]], cwd=PROJECT_ROOT)


COMMANDS = {
    "server": cmd_server, "demo": lambda: cmd_server(demo=True), "setup": cmd_setup, "train": cmd_train,
    "connect": lambda: subprocess.run([sys.executable, "-m", "vision.remote_camera", *sys.argv[2:]]),
    "test": cmd_test, "camera": cmd_camera, "roi": lambda: cmd_camera(["--setup"]),
}

if __name__ == "__main__":
    first = sys.argv[1] if len(sys.argv) > 1 else "server"
    command = "server" if first.startswith("--") and first != "--help" else first
    if command not in COMMANDS:
        print(__doc__)
        sys.exit(0 if command in ("--help", "-h", "help") else 1)
    try:
        COMMANDS[command]()
    except ModuleNotFoundError as error:
        print(f"\n  A package is missing: {error.name}")
        print("  On Windows, use start.bat, which finds or installs the packages for you.")
        print("  Otherwise run: python -m pip install -r requirements.txt")
        sys.exit(1)
    except Exception:
        import traceback
        with open(os.path.join(PROJECT_ROOT, "start_log.txt"), "a", encoding="utf-8") as log:
            traceback.print_exc(file=log)
        raise
