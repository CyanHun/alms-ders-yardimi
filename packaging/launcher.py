"""One recovery attempt after an unexpected Windows process exit."""
import multiprocessing
import os
import subprocess
import sys


def launch():
    if sys.argv[1:] in ([], ["--startup"]) and getattr(sys, "frozen", False) and "CYAN_WORKER" not in os.environ:
        env = dict(os.environ, CYAN_WORKER=str(os.getpid()), PYINSTALLER_RESET_ENVIRONMENT="1")
        args = sys.argv[1:]
        while True:
            code = subprocess.call([sys.executable, *args], env=env)
            if code == 75:  # requested by the user after the app lock is released
                args = []
                env.pop("CYAN_SAFE_MODE", None)
                continue
            if code in (0, 130, 0xC000013A) or env.get("CYAN_SAFE_MODE"):
                return code
            env["CYAN_SAFE_MODE"] = "1"
            args = []
    from desktop.app import main
    main()
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(launch())
