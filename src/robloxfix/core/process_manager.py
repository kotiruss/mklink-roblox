import subprocess
import time

PROCESSES = [
    "RobloxPlayerBeta.exe",
    "RobloxStudioBeta.exe",
    "RobloxPlayerBeacon.exe",
    "RobloxCrashHandler.exe",
    "RobloxPlayerLauncher.exe",
    "RobloxStudioLauncherBeta.exe",
    "RobloxStudioLauncher.exe",
    "RobloxPlayerInstaller.exe",
    "RobloxStudioInstaller.exe",
]


class ProcessManager:
    def __init__(self, logger):
        self.logger = logger

    @staticmethod
    def _running_names():
        """Один вызов tasklist на весь список процессов."""
        result = subprocess.run(
            "tasklist /fo csv /nh", shell=True, capture_output=True, text=True)
        names = set()
        if result.returncode == 0:
            for line in result.stdout.splitlines():
                if line.startswith('"'):
                    parts = line.split('"')
                    if len(parts) >= 2:
                        names.add(parts[1].lower())
        return names

    def running_processes(self):
        names = self._running_names()
        return [proc for proc in PROCESSES if proc.lower() in names]

    def kill_processes(self):
        killed = []
        for proc in PROCESSES:
            result = subprocess.run(
                f'taskkill /f /t /im "{proc}" 2>nul',
                shell=True, capture_output=True, text=True)
            if result.returncode == 0:
                killed.append(proc)
        if killed:
            self.logger.info(f"[OK] Killed processes: {', '.join(killed)}")
        else:
            self.logger.info("No processes to kill.")
        # Ждём фактического завершения: taskkill возвращается раньше, чем
        # Windows отпускает файловые дескрипторы убитого процесса.
        for _ in range(20):
            if not self.running_processes():
                break
            time.sleep(0.5)
        return True

    def check_processes(self, after_nuke=False):
        title = "CHECK PROCESSES" + (" (AFTER NUKE)" if after_nuke else "")
        self.logger.info(f"[STEP] {title}")
        self.logger.info("-" * 60)
        names = self._running_names()
        running = []
        for proc in PROCESSES:
            if proc.lower() in names:
                running.append(proc)
                self.logger.warning(f"{proc} - RUNNING")
            else:
                self.logger.info(f"{proc} - not running")
        if running:
            self.logger.error(f"Running processes: {', '.join(running)}")
            return False
        self.logger.info("[OK] All processes stopped.")
        return True