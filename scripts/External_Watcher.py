# -*- coding: utf-8 -*-
"""
MAADEN MISR - EXTERNAL WATCHER (FINAL VERSION WITH CONFIG)
Python 2.7 / Windows 10
"""

import os
import sys
import time
import datetime
import subprocess
import traceback

# ✅ NEW: استيراد الإعدادات من config.ini
import config_reader

# ============================================================
# CONFIGURATION (من config.ini)
# ============================================================

# -*- coding: utf-8 -*-
"""
MAADEN MISR - EXTERNAL WATCHER
Python 2.7 / Windows 10

مراقب ملف الإكسيل - شغال في الخلفية ومستني أي حفظ
لما يلاقي تغيير في الإكسيل بيبدأ المزامنة تلقائي
"""

import os
import sys
import time
import datetime
import subprocess
import traceback

# بنجيب الإعدادات من config.ini
import config_reader

# ============================================================
# الإعدادات (من config.ini)
# ============================================================

PYTHON_EXE = config_reader.PYTHON_EXE
PYTHONW_EXE = config_reader.PYTHONW_EXE

EXCEL_PATH = config_reader.EXCEL_PATH
AUTOMATION_DIR = config_reader.AUTOMATION_DIR

RUNNER_SCRIPT = os.path.join(AUTOMATION_DIR, "scripts", "Run_Assay_Sync_And_Promote.py")

MONITOR_SCRIPT = os.path.join(AUTOMATION_DIR, "tools", "Sync_Monitor.py")
MONITOR_SCRIPT = os.path.join(AUTOMATION_DIR, "Tools", "Sync_Monitor.py")

PRODUCTION_SHP = config_reader.PRODUCTION_SHP
LOG_FILE = os.path.join(AUTOMATION_DIR, "logs", "Watcher.log")
RUNNER_LOG = os.path.join(AUTOMATION_DIR, "logs", "Assay_Automation.log")
LOCK_DIR = os.path.join(AUTOMATION_DIR, "temp", ".Assay_Sync_Lock")

# إعدادات المراقبة
WAIT_AFTER_CHANGE = 5      # عدد الثواني اللي بنستناها بعد الحفظ
MIN_INTERVAL = 60          # أقل وقت بين كل مزامنة والتانية
POLL_INTERVAL = 2          # كل كام ثانية بنتفقد الإكسيل
STABLE_CHECKS = 2          # عدد مرات التأكد إن الملف استقر

SHOW_MONITOR = True        # إظهار نافذة المتابعة

CREATE_NEW_CONSOLE = 0x00000010
CREATE_NO_WINDOW = 0x08000000

# ============================================================
# LOGGING
# ============================================================

def log(message):
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = "[%s] %s" % (timestamp, message)
    print(line)

    try:
        stream = open(LOG_FILE, "a")
        stream.write(line + "\n")
        stream.close()
    except Exception as e:
        print("WARNING: Could not write to log: %s" % str(e))


# ============================================================
# MONITOR WINDOW
# ============================================================

def launch_monitor():
    if not SHOW_MONITOR:
        return

    if not os.path.isfile(MONITOR_SCRIPT):
        log("MONITOR SCRIPT NOT FOUND - running without window")
        return

    offset = 0
    try:
        if os.path.isfile(RUNNER_LOG):
            offset = os.path.getsize(RUNNER_LOG)
    except Exception:
        offset = 0

    try:
        subprocess.Popen(
            [PYTHON_EXE, MONITOR_SCRIPT, str(offset)],
            creationflags=CREATE_NEW_CONSOLE
        )
        log("MONITOR WINDOW LAUNCHED")
    except Exception as e:
        log("MONITOR LAUNCH FAILED: %s" % str(e))


# ============================================================
# CHECKS
# ============================================================

def is_locked():
    return os.path.isdir(LOCK_DIR)


def is_production_file_locked():
    try:
        if not os.path.exists(PRODUCTION_SHP):
            log("WARNING: Production file not found: %s" % PRODUCTION_SHP)
            return True

        handle = open(PRODUCTION_SHP, "r+b")
        handle.close()
        return False

    except IOError:
        return True
    except Exception as e:
        log("FILE LOCK CHECK ERROR: %s" % str(e))
        return True


def is_file_stable(path, checks=STABLE_CHECKS, interval=1):
    if not os.path.exists(path):
        return False

    previous_size = None
    previous_mtime = None

    for i in range(checks):
        try:
            stat = os.stat(path)
            current_size = stat.st_size
            current_mtime = stat.st_mtime

            if previous_size is not None:
                if current_size != previous_size or current_mtime != previous_mtime:
                    return False

            previous_size = current_size
            previous_mtime = current_mtime

        except Exception as e:
            log("FILE CHECK ERROR: %s" % str(e))
            return False

        if i < checks - 1:
            time.sleep(interval)

    return True


# ============================================================
# RUN SYNC
# ============================================================

def run_sync():
    log("=" * 60)
    log("STARTING SYNCHRONIZATION + PROMOTE")
    log("=" * 60)

    if is_locked():
        log("LOCK DETECTED - SKIPPING (another process running)")
        return False

    if is_production_file_locked():
        log("PRODUCTION FILE IS LOCKED - SKIPPING")
        log("Please close ArcMap/QGIS or remove the Data_Assay layer")
        return False

    try:
        log("Executing: %s %s (WITH PROMOTE)" % (PYTHON_EXE, RUNNER_SCRIPT))

        launch_monitor()

        devnull = open(os.devnull, 'w')

        process = subprocess.Popen(
            [PYTHON_EXE, RUNNER_SCRIPT],
            stdout=devnull,
            stderr=devnull,
            creationflags=CREATE_NO_WINDOW
        )

        log("Process started, waiting for completion...")

        process.wait()
        devnull.close()

        log("Process completed with exit code: %s" % process.returncode)

        if process.returncode == 0:
            log("[OK] SYNCHRONIZATION + PROMOTE COMPLETED SUCCESSFULLY")
            return True
        else:
            log("[FAIL] SYNCHRONIZATION FAILED - Exit code: %s" % process.returncode)
            log("Check Assay_Automation.log for details")
            return False

    except Exception as e:
        log("[ERROR] SYNCHRONIZATION ERROR: %s" % str(e))
        log(traceback.format_exc())
        return False


# ============================================================
# WATCHER
# ============================================================

def watch_file():
    if not os.path.exists(EXCEL_PATH):
        log("ERROR: Excel file not found: %s" % EXCEL_PATH)
        return

    log("=" * 60)
    log("EXCEL WATCHER STARTED (WITH PROGRESS WINDOW)")
    log("Watching: %s" % EXCEL_PATH)
    log("Mode: BUILD + PROMOTE")
    log("Progress window: %s" % ("ENABLED" if SHOW_MONITOR else "DISABLED"))
    log("Poll: %ss | Wait: %ss | Min interval: %ss | Stable checks: %s"
        % (POLL_INTERVAL, WAIT_AFTER_CHANGE, MIN_INTERVAL, STABLE_CHECKS))
    log("=" * 60)

    try:
        stat = os.stat(EXCEL_PATH)
        last_size = stat.st_size
        last_mtime = stat.st_mtime
    except Exception as e:
        log("ERROR: Cannot read initial file state: %s" % str(e))
        return

    last_run_time = 0

    try:
        while True:
            time.sleep(POLL_INTERVAL)

            try:
                if not os.path.exists(EXCEL_PATH):
                    continue

                stat = os.stat(EXCEL_PATH)
                current_size = stat.st_size
                current_mtime = stat.st_mtime

                if current_size == last_size and current_mtime == last_mtime:
                    continue

                log("CHANGE DETECTED in Excel file")
                log("  Size: %s -> %s bytes" % (last_size, current_size))

                last_size = current_size
                last_mtime = current_mtime

                current_time = time.time()
                if current_time - last_run_time < MIN_INTERVAL:
                    remaining = int(MIN_INTERVAL - (current_time - last_run_time))
                    log("TOO SOON - Next sync available in %s seconds" % remaining)
                    continue

                if is_locked():
                    log("LOCK DETECTED - SKIPPING")
                    continue

                if is_production_file_locked():
                    log("PRODUCTION FILE IS LOCKED - WAITING")
                    log("Please close ArcMap/QGIS or remove the Data_Assay layer")
                    continue

                log("WAITING %s SECONDS FOR FILE STABILITY..." % WAIT_AFTER_CHANGE)
                time.sleep(WAIT_AFTER_CHANGE)

                if not is_file_stable(EXCEL_PATH):
                    log("FILE STILL CHANGING - SKIPPING")
                    continue

                if is_locked():
                    log("LOCK DETECTED AFTER WAIT - SKIPPING")
                    continue

                if is_production_file_locked():
                    log("PRODUCTION FILE LOCKED DURING WAIT - SKIPPING")
                    continue

                success = run_sync()

                if success:
                    last_run_time = time.time()
                    log("NEXT SYNC AVAILABLE AFTER %s SECONDS" % MIN_INTERVAL)
                else:
                    log("SYNC FAILED OR SKIPPED - WILL RETRY ON NEXT CHANGE")

            except KeyboardInterrupt:
                raise
            except Exception as e:
                log("WATCH LOOP ERROR: %s" % str(e))
                log(traceback.format_exc())
                time.sleep(POLL_INTERVAL)

    except KeyboardInterrupt:
        log("WATCHER STOPPED BY USER (Ctrl+C)")
    except Exception as e:
        log("WATCHER FATAL ERROR: %s" % str(e))
        log(traceback.format_exc())


if __name__ == "__main__":
    try:
        watch_file()
    except Exception as e:
        log("MAIN ERROR: %s" % str(e))
        sys.exit(1)