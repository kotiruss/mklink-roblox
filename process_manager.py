import subprocess
import time

class ProcessManager:
    def __init__(self, logger):
        self.logger = logger

    def kill_processes(self):
        processes = ["RobloxPlayerBeta.exe", "RobloxStudioBeta.exe", "RobloxPlayerBeacon.exe"]
        killed = []
        for proc in processes:
            result = subprocess.run(f'taskkill /f /im "{proc}" 2>nul', shell=True, capture_output=True, text=True)
            if result.returncode == 0:
                killed.append(proc)
        if killed:
            self.logger.info(f"[OK] Killed processes: {', '.join(killed)}")
            time.sleep(1)
        else:
            self.logger.info("No processes to kill.")
        return True

    def check_processes(self, after_nuke=False):
        title = "CHECK PROCESSES" + (" (AFTER NUKE)" if after_nuke else "")
        self.logger.info(f"[STEP] {title}")
        self.logger.info("-" * 60)
        processes = ["RobloxPlayerBeta.exe", "RobloxStudioBeta.exe", "RobloxPlayerBeacon.exe"]
        running = []
        for proc in processes:
            cmd = f'tasklist /fi "imagename eq {proc}" /fo csv /nh'
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
            if result.returncode == 0 and proc.lower() in result.stdout.lower():
                running.append(proc)
                self.logger.warning(f"{proc} - RUNNING")
            else:
                self.logger.info(f"{proc} - not running")
        if running:
            self.logger.error(f"Running processes: {', '.join(running)}")
            return False
        self.logger.info("[OK] All processes stopped.")
        return True