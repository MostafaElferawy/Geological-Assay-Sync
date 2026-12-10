# -*- coding: utf-8 -*-
"""
MAADEN MISR - SYNC ASSAY PRODUCTION
Python 2.7 / ArcGIS 10.8

بيتحكم في عملية المزامنة بين الإكسيل و Production
"""

import arcpy
import os
import sys
import ast
import gc
import shutil
import time
import uuid
import datetime
import re
import subprocess

arcpy.env.overwriteOutput = True

# بنجيب الإعدادات من config.ini
import config_reader

# ============================================================
# الإعدادات (من config.ini)
# ============================================================

PYTHON_EXE = config_reader.PYTHON_EXE
AUTOMATION_DIR = config_reader.AUTOMATION_DIR
SYNC_SCRIPT = config_reader.BUILD_SCRIPT
PRODUCTION_SHP = config_reader.PRODUCTION_SHP
PRODUCTION_DIR = config_reader.PRODUCTION_DIR
LOG_FILE = config_reader.LOG_FILE
LOCK_DIR = config_reader.LOCK_DIR
BACKUP_SUCCESS_DIR = config_reader.BACKUP_SUCCESS_DIR

# عدد النسخ اللي هنحتفظ بيها (مهم جداً عشان دوال التنظيف تشتغل)
KEEP_LAST = 1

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
        print("WARNING: Could not write to log file: " + str(e))


# ============================================================
# LOCK MANAGEMENT
# ============================================================

LOCK_TOKEN = None

def acquire_lock():
    global LOCK_TOKEN
    LOCK_TOKEN = uuid.uuid4().hex

    try:
        os.mkdir(LOCK_DIR)
    except OSError:
        raise Exception(
            "Another synchronization may be running, "
            "or a previous lock requires manual verification: " + LOCK_DIR
        )

    owner_file = os.path.join(LOCK_DIR, "owner.txt")
    try:
        stream = open(owner_file, "w")
        stream.write(LOCK_TOKEN)
        stream.close()
    except Exception:
        try:
            os.rmdir(LOCK_DIR)
        except Exception:
            pass
        raise

    log("LOCK ACQUIRED")


def release_lock():
    global LOCK_TOKEN
    if not LOCK_TOKEN:
        return

    owner_file = os.path.join(LOCK_DIR, "owner.txt")
    try:
        if not os.path.isfile(owner_file):
            log("WARNING: Lock owner file missing.")
            return

        stream = open(owner_file, "r")
        current_token = stream.read().strip()
        stream.close()

        if current_token != LOCK_TOKEN:
            log("WARNING: Lock ownership mismatch.")
            return

        os.remove(owner_file)
        os.rmdir(LOCK_DIR)
        log("LOCK RELEASED")
    except Exception as error:
        log("WARNING: Could not release lock: " + str(error))


# ============================================================
# UTILITIES
# ============================================================

def release_workspace():
    gc.collect()
    try:
        arcpy.ClearWorkspaceCache_management()
    except Exception:
        pass
    gc.collect()


def count_records(dataset):
    return int(arcpy.GetCount_management(dataset).getOutput(0))


def geometry_counts(dataset):
    valid = 0
    nulls = 0
    with arcpy.da.SearchCursor(dataset, ["SHAPE@"]) as cursor:
        for row in cursor:
            if row[0] is None:
                nulls += 1
            else:
                valid += 1
    return valid, nulls


def validate_dataset(dataset):
    count = count_records(dataset)
    valid, nulls = geometry_counts(dataset)
    if count <= 0:
        raise Exception("Dataset is empty.")
    if valid + nulls != count:
        raise Exception("Geometry count mismatch.")
    return count, valid, nulls


def check_required_files():
    required = [PYTHON_EXE, SYNC_SCRIPT, PRODUCTION_SHP]
    for path in required:
        if not os.path.exists(path):
            raise Exception("Required file not found: " + path)


def shapefile_components(shp_path):
    base = os.path.splitext(shp_path)[0]
    folder = os.path.dirname(shp_path)
    name = os.path.basename(base)
    extensions = [".shp", ".shx", ".dbf", ".prj", ".cpg", ".sbn", ".sbx", ".shp.xml"]
    result = []
    for ext in extensions:
        path = os.path.join(folder, name + ext)
        if os.path.isfile(path):
            result.append(path)
    return result


def remove_shapefile_components(shp_path):
    for path in shapefile_components(shp_path):
        try:
            os.remove(path)
        except Exception as error:
            log("WARNING: Could not remove temporary file: " + path + " | " + str(error))


# ============================================================
# BUILD STAGING
# ============================================================

def run_sync():
    log("STARTING SYNCHRONIZATION BUILD")
    release_workspace()

    # بنشوف لو فيه --external-lock في الأوامر اللي اتبعتت
    # لو موجود، نبعتّه لـ Build_Assay_Stage.py عشان ما يحاولش ياخد Lock
    external_lock = "--external-lock" in sys.argv[1:]
    build_only = "--build-only" in sys.argv[1:]

    args = [PYTHON_EXE, SYNC_SCRIPT]
    if build_only:
        args.append("--build-only")
    if external_lock:
        args.append("--external-lock")

    process = subprocess.Popen(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True
    )

    output, unused = process.communicate()

    for line in output.splitlines():
        log("SYNC: " + line)

    if process.returncode != 0:
        raise Exception(
            "Synchronization build failed. Exit code: %s" % process.returncode
        )

    stage_path = None
    backup_path = None

    for line in output.splitlines():
        try:
            item = ast.literal_eval(line.strip())
            if isinstance(item, tuple) and len(item) == 2:
                if item[0] == "GDB OUTPUT:":
                    stage_path = item[1]
                elif item[0] == "BACKUP:":
                    backup_path = item[1]
        except Exception:
            pass

    if not stage_path or not backup_path:
        raise Exception("Stage or backup path not found.")

    if not arcpy.Exists(stage_path):
        raise Exception("Stage does not exist.")
    if not arcpy.Exists(backup_path):
        raise Exception("Backup does not exist.")

    log("STAGE VERIFIED: " + stage_path)
    log("DATABASE BACKUP VERIFIED: " + backup_path)

    print("GDB OUTPUT:", stage_path)
    print("BACKUP:", backup_path)

    return stage_path, backup_path
# ============================================================
# SUCCESS MARKERS
# ============================================================

def write_success_marker(folder, filename, content):
    if not os.path.isdir(folder):
        os.makedirs(folder)

    marker = os.path.join(folder, filename)
    temporary = marker + ".tmp"

    stream = open(temporary, "w")
    stream.write(content)
    stream.close()

    if os.path.exists(marker):
        os.remove(marker)
    os.rename(temporary, marker)
    return marker


def mark_successful_backup(backup_path, final_count):
    backup_name = os.path.basename(backup_path)
    content = (
        "BACKUP=%s\n"
        "FINAL_PRODUCTION_COUNT=%s\n"
        "SUCCESS_TIME=%s\n"
    ) % (backup_path, final_count, datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    
    marker_name = backup_name + ".SUCCESS"
    return write_success_marker(BACKUP_SUCCESS_DIR, marker_name, content)


# ============================================================
# RETENTION
# ============================================================

def cleanup_successful_rollbacks():
    log("CHECKING SUCCESSFUL ROLLBACK RETENTION")
    pattern = re.compile(r"^Rollback_(\d{8}_\d{6}_[0-9a-f]{32})$")
    candidates = []

    for name in os.listdir(AUTOMATION_DIR):
        folder = os.path.join(AUTOMATION_DIR, name)
        if not os.path.isdir(folder) or not pattern.match(name):
            continue

        marker = os.path.join(folder, ".SUCCESS")
        shp = os.path.join(folder, "Data_Assay.shp")

        if not os.path.isfile(marker):
            continue

        try:
            if not arcpy.Exists(shp):
                continue
            count = count_records(shp)
            if count <= 0:
                continue
            candidates.append((os.path.getmtime(marker), folder))
        except Exception as error:
            log("ROLLBACK RETENTION SKIPPED: " + folder + " | " + str(error))

    candidates.sort(key=lambda item: item[0], reverse=True)

    for item in candidates[KEEP_LAST:]:
        folder = item[1]
        try:
            shutil.rmtree(folder)
            log("OLD SUCCESSFUL ROLLBACK REMOVED: " + folder)
        except Exception as error:
            log("WARNING: ROLLBACK RETENTION FAILED: " + folder + " | " + str(error))


def cleanup_successful_gdb_backups():
    log("CHECKING SUCCESSFUL GDB BACKUP RETENTION")
    if not os.path.isdir(BACKUP_SUCCESS_DIR):
        return

    pattern = re.compile(r"^Backup_\d{8}_\d{6}\.SUCCESS$")
    candidates = []

    for filename in os.listdir(BACKUP_SUCCESS_DIR):
        if not pattern.match(filename):
            continue

        marker = os.path.join(BACKUP_SUCCESS_DIR, filename)
        try:
            stream = open(marker, "r")
            content = stream.read()
            stream.close()

            backup_path = None
            for line in content.splitlines():
                if line.startswith("BACKUP="):
                    backup_path = line.split("=", 1)[1].strip()

            if not backup_path or not arcpy.Exists(backup_path):
                continue

            count = count_records(backup_path)
            if count <= 0:
                continue

            candidates.append((os.path.getmtime(marker), marker, backup_path))
        except Exception as error:
            log("GDB BACKUP RETENTION SKIPPED: " + marker + " | " + str(error))

    candidates.sort(key=lambda item: item[0], reverse=True)

    for item in candidates[KEEP_LAST:]:
        marker = item[1]
        backup_path = item[2]
        try:
            release_workspace()
            arcpy.Delete_management(backup_path)
            if arcpy.Exists(backup_path):
                raise Exception("Backup still exists after deletion.")
            os.remove(marker)
            log("OLD SUCCESSFUL GDB BACKUP REMOVED: " + backup_path)
        except Exception as error:
            log("WARNING: GDB BACKUP RETENTION FAILED: " + backup_path + " | " + str(error))


# ============================================================
# SAFE FILE SWAP WITH ROLLBACK
# ============================================================

def safe_promote(stage_path, backup_path):
    log("PREPARING SAFE PROMOTION")
    stage_count, stage_valid, stage_null = validate_dataset(stage_path)
    backup_count = count_records(backup_path)

    token = uuid.uuid4().hex
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    temp_name = "Assay_New_" + token
    temp_shp = os.path.join(PRODUCTION_DIR, temp_name + ".shp")
    rollback_name = "Rollback_" + timestamp + "_" + token
    rollback_dir = os.path.join(AUTOMATION_DIR, rollback_name)

    moved_old = []
    moved_new = []

    try:
        log("CREATING TEMPORARY SHAPEFILE")
        release_workspace()
        arcpy.CopyFeatures_management(stage_path, temp_shp)

        temp_count, temp_valid, temp_null = validate_dataset(temp_shp)
        if temp_count != stage_count or temp_valid != stage_valid or temp_null != stage_null:
            raise Exception("Temporary shapefile validation failed.")

        log("TEMPORARY SHAPEFILE VERIFIED: %s" % temp_count)
        release_workspace()

        old_files = shapefile_components(PRODUCTION_SHP)
        if not old_files:
            raise Exception("Production shapefile components not found.")

        os.mkdir(rollback_dir)

        for old_file in old_files:
            destination = os.path.join(rollback_dir, os.path.basename(old_file))
            os.rename(old_file, destination)
            moved_old.append((destination, old_file))

        log("ORIGINAL PRODUCTION FILES SAVED: " + rollback_dir)

        new_files = shapefile_components(temp_shp)
        required = [".shp", ".shx", ".dbf"]
        new_extensions = [os.path.basename(f)[len(temp_name):].lower() for f in new_files]

        for ext in required:
            if ext not in new_extensions:
                raise Exception("Missing required component: " + ext)

        production_name = os.path.splitext(os.path.basename(PRODUCTION_SHP))[0]
        for new_file in new_files:
            ext = os.path.basename(new_file)[len(temp_name):]
            destination = os.path.join(PRODUCTION_DIR, production_name + ext)
            os.rename(new_file, destination)
            moved_new.append(destination)

        release_workspace()

        final_count, final_valid, final_null = validate_dataset(PRODUCTION_SHP)
        if final_count != stage_count or final_valid != stage_valid or final_null != stage_null:
            raise Exception("Final production verification failed.")

        marker_content = (
            "ROLLBACK=%s\n"
            "PROMOTED_STAGE=%s\n"
            "DATABASE_BACKUP=%s\n"
            "PRODUCTION_COUNT=%s\n"
            "VALID_GEOMETRIES=%s\n"
            "NULL_GEOMETRIES=%s\n"
            "SUCCESS_TIME=%s\n"
        ) % (rollback_dir, stage_path, backup_path, final_count, final_valid, final_null, datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

        write_success_marker(rollback_dir, ".SUCCESS", marker_content)

        log("PROMOTION SUCCESSFUL")
        log("Production records: %s" % final_count)
        log("Valid geometries: %s" % final_valid)
        log("Null geometries: %s" % final_null)
        log("Rollback retained: " + rollback_dir)
        log("Database backup retained: " + backup_path)

        return final_count

    except Exception as error:
        log("PROMOTION FAILED: " + str(error))
        log("ATTEMPTING FILESYSTEM ROLLBACK")
        release_workspace()

        restoration_errors = []
        for new_file in reversed(moved_new):
            try:
                if os.path.exists(new_file):
                    os.remove(new_file)
            except Exception as remove_error:
                restoration_errors.append("REMOVE FAILED: %s | %s" % (new_file, str(remove_error)))

        for saved_file, original_file in reversed(moved_old):
            try:
                if os.path.exists(saved_file):
                    if os.path.exists(original_file):
                        os.remove(original_file)
                    os.rename(saved_file, original_file)
            except Exception as restore_error:
                restoration_errors.append("RESTORE FAILED: %s | %s" % (original_file, str(restore_error)))

        release_workspace()

        if restoration_errors:
            for item in restoration_errors:
                log("CRITICAL: " + item)
            raise Exception("CRITICAL: Rollback encountered errors. Preserve rollback folder: " + rollback_dir)

        if not arcpy.Exists(PRODUCTION_SHP):
            raise Exception("CRITICAL: Original production shapefile could not be restored. Preserve: " + rollback_dir)

        restored_count = count_records(PRODUCTION_SHP)
        if restored_count != backup_count:
            raise Exception("CRITICAL: Restored production count differs from database backup.")

        log("ORIGINAL PRODUCTION RESTORED")
        log("Restored record count: %s" % restored_count)
        raise error

    finally:
        release_workspace()
        remove_shapefile_components(temp_shp)


# ============================================================
# MAIN
# ============================================================

def main():
    build_only = "--build-only" in sys.argv[1:]
    external_lock = "--external-lock" in sys.argv[1:]

    log("=" * 60)
    log("ASSAY AUTOMATION STARTED")

    if build_only:
        log("MODE: BUILD ONLY - PRODUCTION WILL NOT BE REPLACED")
    else:
        log("MODE: PRODUCTION PROMOTION")

    if not external_lock:
        acquire_lock()
    else:
        log("EXTERNAL LOCK DETECTED - SKIPPING LOCK ACQUISITION")

    try:
        check_required_files()
        stage, backup = run_sync()

        if build_only:
            log("BUILD-ONLY COMPLETED SUCCESSFULLY")
            log("Stage: " + stage)
            log("Backup: " + backup)
            log("PRODUCTION SHAPEFILE WAS NOT MODIFIED")
            return 0

        final_count = safe_promote(stage, backup)
        marker = mark_successful_backup(backup, final_count)
        log("GDB BACKUP SUCCESS MARKER: " + marker)

        try:
            cleanup_successful_rollbacks()
        except Exception as error:
            log("WARNING: ROLLBACK RETENTION ERROR: " + str(error))

        try:
            cleanup_successful_gdb_backups()
        except Exception as error:
            log("WARNING: GDB RETENTION ERROR: " + str(error))

        log("=" * 60)
        log("FINAL STATUS: SUCCESS")
        log("=" * 60)
        return 0

    except Exception as error:
        log("=" * 60)
        log("FINAL STATUS: FAILED")
        log(str(error))
        log("=" * 60)
        return 1

    finally:
        release_workspace()
        if not external_lock:
            release_lock()


if __name__ == "__main__":
    sys.exit(main())