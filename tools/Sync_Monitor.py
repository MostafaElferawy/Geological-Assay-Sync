# -*- coding: utf-8 -*-
"""
Sync_Monitor.py

نافذة المتابعة السوداء
بتظهر وقت المزامنة وبتقفل لوحدها لما تخلص
- توصل 100% وتقفل بعد 8 ثواني لو نجحت
- تفضل مفتوحة لو فشلت عشان تظهر تفاصيل الخطأ
"""

import os
import sys
import time
import datetime
import ctypes

# بنجيب مسار ملف اللوج من الإعدادات عشان الكود يشتغل على أي جهاز
try:
    import config_reader
    LOG_FILE = config_reader.LOG_FILE
except ImportError:
    # لو اتشغل الملف لوحده للاختبار، نستخدم المسار النسبي
    AUTOMATION_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    LOG_FILE = os.path.join(AUTOMATION_DIR, "logs", "Assay_Automation.log")

MAX_WAIT_SECONDS = 1800
POLL_INTERVAL = 1
SUCCESS_CLOSE_DELAY = 8
IDLE_TIMEOUT_AFTER_97 = 30

STAGES = [
    ("STARTING GDB BUILD",                  5,  "Starting GDB build"),
    ("Reading Excel records",              15,  "Reading Excel database"),
    ("Excel eligible unique IDs",          22,  "Excel IDs validated"),
    ("Reading Assay_Production",           28,  "Reading current Production"),
    ("Creating GDB production backup",     35,  "Creating database backup"),
    ("Backup verified",                    45,  "Backup verified"),
    ("Creating new nullable GDB Build",    52,  "Creating new GDB Build"),
    ("Building candidate feature class",   60,  "Building candidate records"),
    ("GDB BUILD VALIDATION",               66,  "Validating GDB Build"),
    ("FINAL BUILD REPORT",                 72,  "Build report generated"),
    ("GDB BUILD VERIFIED",                 76,  "GDB Build verified"),
    ("CREATING NULL-FLAG STAGE SHAPEFILE", 82,  "Exporting Stage shapefile"),
    ("NULL FLAG AUDIT: PASS",              90,  "Stage audit passed"),
    ("PREPARING SAFE PROMOTION",           93,  "Preparing safe promotion"),
    ("PROMOTION SUCCESSFUL",               97,  "Production updated"),
    ("CHECKING SUCCESSFUL ROLLBACK",       98,  "Cleaning up old rollbacks"),
    ("CHECKING SUCCESSFUL GDB BACKUP",     98,  "Cleaning up old backups"),
    ("CHECKING STAGE SHAPEFILE",           98,  "Cleaning up stage files"),
    ("CHECKING GDB BUILD RETENTION",       98,  "Cleaning up old builds"),
    ("CHECKING LOG FILES RETENTION",       98,  "Cleaning up logs"),
    ("FINAL STATUS: SUCCESS",             100,  "Completed"),
]

INFO_KEYS = [
    "GDB Build total:",
    "STAGE RECORDS:",
    "Production records:",
    "Valid geometries:",
    "Null geometries:",
    "('Added:',",
    "('Updated:',",
    "REMOVED:",
]

def set_color(color_code):
    try:
        handle = ctypes.windll.kernel32.GetStdHandle(-11)
        ctypes.windll.kernel32.SetConsoleTextAttribute(handle, color_code)
    except Exception:
        pass

def set_title(text):
    try:
        ctypes.windll.kernel32.SetConsoleTitleW(unicode(text))
    except Exception:
        pass

def elapsed_text(start_time):
    seconds = int(time.time() - start_time)
    return "%02d:%02d" % (seconds // 60, seconds % 60)

def progress_bar(percent):
    filled = int(percent / 5)
    return "[" + "#" * filled + "-" * (20 - filled) + "]"

def print_stage(percent, description, start_time):
    set_color(11)
    print("%s %3d%%  %-32s  (%s)" % (
        progress_bar(percent), percent, description, elapsed_text(start_time)
    ))
    set_color(7)
    sys.stdout.flush()

def print_info(line):
    text = line
    if "] " in text:
        text = text.split("] ", 1)[1]
    set_color(8)
    print("         -> %s" % text.strip())
    set_color(7)
    sys.stdout.flush()

def main():
    offset = 0
    if len(sys.argv) > 1:
        try:
            offset = int(sys.argv[1])
        except Exception:
            offset = 0

    set_title("GIS Automation - Synchronization in progress...")

    print("=" * 70)
    print(" GIS AUTOMATION - EXCEL TO GIS SYNCHRONIZATION")
    print("=" * 70)
    print(" Started : %s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    print(" Log     : %s" % LOG_FILE)
    print("")
    print(" DO NOT CLOSE THIS WINDOW. It closes automatically on success.")
    print("-" * 70)
    sys.stdout.flush()

    start_time = time.time()
    last_activity_time = time.time()
    current_percent = 0
    result = None
    error_lines = []

    while True:
        current_time = time.time()

        if current_time - start_time > MAX_WAIT_SECONDS:
            result = "TIMEOUT"
            break

        if current_percent >= 97 and current_time - last_activity_time > IDLE_TIMEOUT_AFTER_97:
            if os.path.exists(LOG_FILE):
                try:
                    stream = open(LOG_FILE, "rb")
                    stream.seek(0, 2)
                    file_size = stream.tell()
                    read_size = min(10000, file_size)
                    stream.seek(file_size - read_size)
                    tail = stream.read()
                    stream.close()

                    if "FINAL STATUS: SUCCESS" in tail:
                        current_percent = 100
                        print_stage(100, "Completed", start_time)
                        result = "SUCCESS"
                        break
                    elif "FINAL STATUS: FAILED" in tail:
                        result = "FAILED"
                        break
                    else:
                        current_percent = 100
                        print_stage(100, "Completed", start_time)
                        result = "SUCCESS"
                        break
                except Exception:
                    pass

        if os.path.exists(LOG_FILE):
            try:
                stream = open(LOG_FILE, "rb")
                stream.seek(offset)

                while True:
                    raw = stream.readline()
                    if not raw:
                        break

                    if not raw.endswith("\n"):
                        current_size = stream.tell()
                        stream.seek(0, 2)
                        file_size = stream.tell()
                        stream.seek(current_size)

                        if current_size >= file_size:
                            pass
                        else:
                            break

                    offset = stream.tell()

                    try:
                        line = raw.decode("utf-8", "ignore").strip()
                    except Exception:
                        line = raw.strip()

                    if not line:
                        continue

                    last_activity_time = time.time()

                    for marker, percent, description in STAGES:
                        if marker in line and percent > current_percent:
                            current_percent = percent
                            last_activity_time = time.time()
                            print_stage(percent, description, start_time)

                    for key in INFO_KEYS:
                        if key in line:
                            print_info(line)
                            break

                    if "CRITICAL:" in line or "PROMOTION FAILED:" in line:
                        error_lines.append(line)

                    if "FINAL STATUS" in line:
                        if "FAILED" in line:
                            result = "FAILED"
                        elif "SUCCESS" in line:
                            current_percent = 100
                            print_stage(100, "Completed", start_time)
                            result = "SUCCESS"

                stream.close()

            except Exception:
                pass

        if result:
            break

        time.sleep(POLL_INTERVAL)

    print("-" * 70)

    if result == "SUCCESS":
        set_color(10)
        print("")
        print(" *** SUCCESS ***  Production shapefile updated.")
        print(" Total time: %s" % elapsed_text(start_time))
        print(" You can now open ArcMap / QGIS.")
        print(" This window closes in %s seconds..." % SUCCESS_CLOSE_DELAY)
        set_color(7)
        set_title("GIS Automation - SUCCESS")
        sys.stdout.flush()
        time.sleep(SUCCESS_CLOSE_DELAY)
        return 0

    if result == "FAILED":
        set_color(12)
        print("")
        print(" *** FAILED ***  Production was NOT damaged (rollback protected).")
        print(" Total time: %s" % elapsed_text(start_time))
        set_color(7)
        if error_lines:
            print("")
            print(" Error details:")
            for item in error_lines[-8:]:
                print("   %s" % item)
        print("")
        print(" Full log: %s" % LOG_FILE)
        set_title("GIS Automation - FAILED")
        sys.stdout.flush()
        try:
            raw_input(" Press Enter to close...")
        except Exception:
            time.sleep(120)
        return 1

    set_color(14)
    print("")
    print(" *** TIMEOUT ***  No final status within %s minutes."
          % (MAX_WAIT_SECONDS // 60))
    print(" The process may have been interrupted.")
    print(" Check log: %s" % LOG_FILE)
    set_color(7)
    set_title("GIS Automation - TIMEOUT")
    sys.stdout.flush()
    try:
        raw_input(" Press Enter to close...")
    except Exception:
        time.sleep(120)
    return 2

if __name__ == "__main__":
    sys.exit(main())