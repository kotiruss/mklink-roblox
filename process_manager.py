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
    def _is_running(proc):
        cmd = f'tasklist /fi "imagename eq {proc}" /fo csv /nh'
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        return result.returncode == 0 and proc.lower() in result.stdout.lower()

    def running_processes(self):
        return [proc for proc in PROCESSES if self._is_running(proc)]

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
        running = []
        for proc in PROCESSES:
            if self._is_running(proc):
                running.append(proc)
                self.logger.warning(f"{proc} - RUNNING")
            else:
                self.logger.info(f"{proc} - not running")
        if running:
            self.logger.error(f"Running processes: {', '.join(running)}")
            return False
        self.logger.info("[OK] All processes stopped.")
        return True