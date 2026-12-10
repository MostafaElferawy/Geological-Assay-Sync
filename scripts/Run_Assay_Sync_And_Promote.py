# -*- coding: utf-8 -*-
"""
MAADEN MISR - RUN ASSAY SYNC AND PROMOTE
Python 2.7 / ArcGIS 10.8

الملف الرئيسي اللي بيجمع كل حاجة:
- بيشغل Builder
- بيعمل Stage Shapefile
- بيعمل Promote آمن
- بينظف الملفات القديمة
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
from collections import Counter

arcpy.env.overwriteOutput = True

# بنجيب الإعدادات من config.ini
import config_reader

# ============================================================
# الإعدادات (من config.ini)
# ============================================================

PYTHON_EXE = config_reader.PYTHON_EXE
AUTOMATION_DIR = config_reader.AUTOMATION_DIR
SYNC_SCRIPT = config_reader.SYNC_SCRIPT
PRODUCTION_SHP = config_reader.PRODUCTION_SHP
PRODUCTION_DIR = config_reader.PRODUCTION_DIR
LOG_FILE = config_reader.LOG_FILE
LOCK_DIR = config_reader.LOCK_DIR
BACKUP_SUCCESS_DIR = config_reader.BACKUP_SUCCESS_DIR
STAGE_FOLDER = config_reader.STAGE_FOLDER
GDB = config_reader.GDB

# إعدادات الاحتفاظ بالنسخ
KEEP_LAST = 1
MAX_LOG_LINES = 500

TARGET_FIELDS = [
    "Sample_ID", "From_", "To", "x", "y",
    "Trench_Cha", "Sample_Typ", "Descriptio",
    "Au_ppm", "Num", "Lithology", "Alteration"
]

NULLABLE_NUMERIC_FIELDS = [
    "From_", "To", "x", "y", "Au_ppm", "Num"
]

NULL_FLAG_FIELDS = {
    "From_": "From_Null",
    "To": "To_Null",
    "x": "x_Null",
    "y": "y_Null",
    "Au_ppm": "Au_Null",
    "Num": "Num_Null"
}

NULL_FLAG_ORDER = [
    "From_Null", "To_Null", "x_Null", "y_Null", "Au_Null", "Num_Null"
]

FLOAT_TOLERANCE = 1e-5
MAX_LOG_MISMATCHES = 10

LOCK_TOKEN = None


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


def trim_log_file(log_path, max_lines=MAX_LOG_LINES):
    if not os.path.exists(log_path):
        return

    try:
        stream = open(log_path, "r")
        lines = stream.readlines()
        stream.close()

        if len(lines) <= max_lines:
            return

        kept_lines = lines[-max_lines:]
        header = "[%s] === LOG TRIMMED - KEPT LAST %s LINES ===\n" % (
            datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            max_lines
        )

        stream = open(log_path, "w")
        stream.write(header)
        stream.writelines(kept_lines)
        stream.close()

    except Exception as e:
        print("WARNING: Could not trim log file: " + str(e))


# ============================================================
# LOCK MANAGEMENT
# ============================================================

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
# GDB BUILD -> SHAPEFILE EXPORT WITH NULL FLAGS
# ============================================================

def get_build_field_map(build_path):
    result = {}
    for field in arcpy.ListFields(build_path):
        result[field.name] = field
    for name in TARGET_FIELDS:
        if name not in result:
            raise Exception("GDB Build field missing: " + name)
    return result


def export_build_to_shapefile(build_path):
    if not arcpy.Exists(build_path):
        raise Exception("GDB Build does not exist: " + build_path)

    if not os.path.isdir(STAGE_FOLDER):
        os.makedirs(STAGE_FOLDER)

    build_desc = arcpy.Describe(build_path)
    if build_desc.shapeType != "Point":
        raise Exception("GDB Build geometry must be POINT.")
    if build_desc.spatialReference.factoryCode != 32636:
        raise Exception("GDB Build CRS must be EPSG:32636.")

    source_fields = get_build_field_map(build_path)
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    output_name = "Data_Assay_Build_NULLFLAGS_" + timestamp
    output_shp = os.path.join(STAGE_FOLDER, output_name + ".shp")

    if arcpy.Exists(output_shp) or os.path.exists(output_shp):
        raise Exception("Stage Shapefile already exists: " + output_shp)

    log("CREATING NULL-FLAG STAGE SHAPEFILE")
    arcpy.CreateFeatureclass_management(
        STAGE_FOLDER, output_name, "POINT", "",
        "DISABLED", "DISABLED", build_desc.spatialReference
    )

    type_map = {
        "String": "TEXT", "Double": "DOUBLE", "Single": "FLOAT",
        "Integer": "LONG", "SmallInteger": "SHORT"
    }

    for name in TARGET_FIELDS:
        source_field = source_fields[name]
        if source_field.type not in type_map:
            raise Exception("Unsupported GDB Build field type: %s (%s)" % (name, source_field.type))
        field_type = type_map[source_field.type]
        length = source_field.length if field_type == "TEXT" else None
        arcpy.AddField_management(
            output_shp, name, field_type,
            source_field.precision, source_field.scale, length,
            name, "NON_NULLABLE", "NON_REQUIRED"
        )

    for flag_name in NULL_FLAG_ORDER:
        arcpy.AddField_management(
            output_shp, flag_name, "SHORT", 1, 0, None,
            flag_name, "NON_NULLABLE", "NON_REQUIRED"
        )

    insert_fields = ["SHAPE@"] + TARGET_FIELDS + NULL_FLAG_ORDER
    source_cursor = arcpy.da.SearchCursor(build_path, ["SHAPE@"] + TARGET_FIELDS)
    insert_cursor = arcpy.da.InsertCursor(output_shp, insert_fields)

    source_count = 0
    null_counts = dict((name, 0) for name in NULLABLE_NUMERIC_FIELDS)

    try:
        for row in source_cursor:
            geometry = row[0]
            source_values = list(row[1:])
            values_by_name = dict(zip(TARGET_FIELDS, source_values))
            output_values = []
            flags = []

            for name in TARGET_FIELDS:
                value = values_by_name[name]
                if name in NULLABLE_NUMERIC_FIELDS:
                    if value is None:
                        null_counts[name] += 1
                        output_values.append(0)
                        flags.append(1)
                    else:
                        output_values.append(value)
                        flags.append(0)
                else:
                    if value is None:
                        output_values.append("")
                    else:
                        output_values.append(value)

            insert_cursor.insertRow([geometry] + output_values + flags)
            source_count += 1
    finally:
        del insert_cursor
        del source_cursor

    output_count = count_records(output_shp)
    if output_count != source_count:
        raise Exception("Stage export count mismatch: source %s / output %s" % (source_count, output_count))

    log("STAGE SHAPEFILE CREATED: " + output_shp)
    log("STAGE RECORDS: " + str(output_count))
    for name in NULLABLE_NUMERIC_FIELDS:
        log("NULL FLAGS %s: %s" % (NULL_FLAG_FIELDS[name], null_counts[name]))

    validate_null_flag_stage(build_path, output_shp, null_counts)
    return output_shp


def normalize_for_audit(value):
    if value is None:
        return None
    if isinstance(value, basestring):
        value = value.strip()
        if value == "":
            return None
        return unicode(value)
    if isinstance(value, (int, long, float)):
        return round(float(value), 6)
    return value


def values_equal(v1, v2):
    n1 = normalize_for_audit(v1)
    n2 = normalize_for_audit(v2)
    if n1 is None and n2 is None:
        return True
    if n1 is None or n2 is None:
        return False
    if isinstance(n1, (int, long, float)) and isinstance(n2, (int, long, float)):
        return abs(float(n1) - float(n2)) < FLOAT_TOLERANCE
    return n1 == n2


def validate_null_flag_stage(build_path, stage_path, expected_null_counts=None):
    log("RUNNING GDB BUILD / SHAPEFILE NULL-FLAG AUDIT")

    build_fields = get_build_field_map(build_path)
    stage_fields = dict((field.name, field) for field in arcpy.ListFields(stage_path))

    required_fields = TARGET_FIELDS + NULL_FLAG_ORDER
    for name in required_fields:
        if name not in stage_fields:
            raise Exception("Stage field missing: " + name)

    build_rows = []
    stage_rows = []
    build_null_counts = dict((name, 0) for name in NULLABLE_NUMERIC_FIELDS)
    stage_flag_counts = dict((name, 0) for name in NULLABLE_NUMERIC_FIELDS)
    build_geometry = [0, 0]
    stage_geometry = [0, 0]

    with arcpy.da.SearchCursor(build_path, ["SHAPE@"] + TARGET_FIELDS) as cursor:
        for row in cursor:
            geometry = row[0]
            values = dict(zip(TARGET_FIELDS, row[1:]))
            for name in TARGET_FIELDS:
                value = values[name]
                if name in NULLABLE_NUMERIC_FIELDS and value is None:
                    build_null_counts[name] += 1
            if geometry is None:
                build_geometry[1] += 1
            else:
                build_geometry[0] += 1
            build_rows.append((values, geometry))

    stage_cursor_fields = ["SHAPE@"] + TARGET_FIELDS + NULL_FLAG_ORDER
    with arcpy.da.SearchCursor(stage_path, stage_cursor_fields) as cursor:
        for row in cursor:
            geometry = row[0]
            values = dict(zip(TARGET_FIELDS, row[1:1 + len(TARGET_FIELDS)]))
            flags = dict(zip(NULL_FLAG_ORDER, row[1 + len(TARGET_FIELDS):]))

            for name in TARGET_FIELDS:
                value = values[name]
                if name in NULLABLE_NUMERIC_FIELDS:
                    flag = flags[NULL_FLAG_FIELDS[name]]
                    if flag not in (0, 1):
                        raise Exception("Invalid NULL flag %s for %s" % (flag, name))
                    if flag == 1:
                        if value not in (0, 0.0):
                            raise Exception("NULL flag/value mismatch: %s is flagged NULL but is not zero" % name)
                        stage_flag_counts[name] += 1
                        values[name] = None
                    elif value is None:
                        raise Exception("Stage contains NULL without NULL flag: " + name)

            if geometry is None:
                stage_geometry[1] += 1
            else:
                stage_geometry[0] += 1
            stage_rows.append((values, geometry))

    if len(build_rows) != len(stage_rows):
        raise Exception("GDB Build / Stage record count mismatch")
    if build_geometry != stage_geometry:
        raise Exception("GDB Build / Stage geometry count mismatch")

    mismatch_count = 0
    logged_mismatches = 0

    for i in range(len(build_rows)):
        b_values, b_geom = build_rows[i]
        s_values, s_geom = stage_rows[i]

        for name in TARGET_FIELDS:
            if not values_equal(b_values[name], s_values[name]):
                mismatch_count += 1
                if logged_mismatches < MAX_LOG_MISMATCHES:
                    log("MISMATCH in %s: Build=%s Stage=%s" % (name, repr(b_values[name]), repr(s_values[name])))
                    logged_mismatches += 1

        if b_geom is None and s_geom is None:
            continue
        if b_geom is None or s_geom is None:
            mismatch_count += 1
            continue

        b_point = b_geom.firstPoint
        s_point = s_geom.firstPoint
        if abs(b_point.X - s_point.X) > FLOAT_TOLERANCE or abs(b_point.Y - s_point.Y) > FLOAT_TOLERANCE:
            mismatch_count += 1
            if logged_mismatches < MAX_LOG_MISMATCHES:
                log("GEOMETRY MISMATCH: Build=(%s,%s) Stage=(%s,%s)" % (b_point.X, b_point.Y, s_point.X, s_point.Y))
                logged_mismatches += 1

    if logged_mismatches < mismatch_count:
        log("... and %s more mismatches (truncated)" % (mismatch_count - logged_mismatches))

    if mismatch_count > 0:
        raise Exception("GDB Build / Stage attribute or geometry mismatch: %s differences" % mismatch_count)

    for name in NULLABLE_NUMERIC_FIELDS:
        if stage_flag_counts[name] != build_null_counts[name]:
            raise Exception("NULL flag count mismatch for %s: GDB NULL=%s / Stage flag=%s" % (name, build_null_counts[name], stage_flag_counts[name]))

    stage_desc = arcpy.Describe(stage_path)
    if stage_desc.spatialReference.factoryCode != 32636:
        raise Exception("Stage Shapefile CRS mismatch; expected EPSG:32636")

    log("GDB / SHAPEFILE RECORD COUNT: PASS")
    log("GDB / SHAPEFILE ATTRIBUTE VALUES: PASS")
    log("GDB / SHAPEFILE GEOMETRY: PASS")
    log("NULL FLAG COUNTS: PASS")
    log("NULL FLAG AUDIT: PASS")
    return True


def validate_stage_flags_before_promotion(stage_path):
    fields = set(field.name for field in arcpy.ListFields(stage_path))
    for flag_name in NULL_FLAG_FIELDS.values():
        if flag_name not in fields:
            raise Exception("Promotion refused. Missing NULL flag: " + flag_name)

    read_fields = NULL_FLAG_ORDER + NULLABLE_NUMERIC_FIELDS
    with arcpy.da.SearchCursor(stage_path, read_fields) as cursor:
        for row in cursor:
            flags = row[:len(NULL_FLAG_FIELDS)]
            values = row[len(NULL_FLAG_FIELDS):]
            for index, name in enumerate(NULLABLE_NUMERIC_FIELDS):
                flag = flags[index]
                value = values[index]
                if flag not in (0, 1):
                    raise Exception("Promotion refused. Invalid NULL flag: " + NULL_FLAG_FIELDS[name])
                if flag == 1 and value not in (0, 0.0):
                    raise Exception("Promotion refused. NULL flag/value mismatch: " + name)
                if flag == 0 and value is None:
                    raise Exception("Promotion refused. Unflagged NULL value: " + name)

    log("PRE-PROMOTION NULL FLAG CHECK: PASS")


# ============================================================
# BUILD STAGING - الجزء المهم اللي كان فيه المشكلة
# ============================================================

def run_sync():
    log("STARTING GDB BUILD")
    release_workspace()

    # هنا بنشغل Sync_Assay_Production.py مع --build-only و --external-lock
    process = subprocess.Popen(
        [PYTHON_EXE, SYNC_SCRIPT, "--build-only", "--external-lock"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True
    )

    output, unused = process.communicate()

    for line in output.splitlines():
        log("BUILDER: " + line)

    if process.returncode != 0:
        raise Exception("GDB Build failed. Exit code: %s" % process.returncode)

    build_path = None
    backup_path = None

    for line in output.splitlines():
        try:
            item = ast.literal_eval(line.strip())
            if isinstance(item, tuple) and len(item) == 2:
                if item[0] == "GDB OUTPUT:":
                    build_path = item[1]
                elif item[0] == "BACKUP:":
                    backup_path = item[1]
        except Exception:
            pass

    if not build_path or not backup_path:
        raise Exception("GDB OUTPUT or BACKUP path not found in Build_Assay_Stage.py output.")

    if not arcpy.Exists(build_path):
        raise Exception("GDB Build does not exist: " + build_path)

    if not arcpy.Exists(backup_path):
        raise Exception("GDB Backup does not exist: " + backup_path)

    log("GDB BUILD VERIFIED: " + build_path)
    log("DATABASE BACKUP VERIFIED: " + backup_path)

    stage_path = export_build_to_shapefile(build_path)

    log("NULL-FLAG STAGE VERIFIED: " + stage_path)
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

    candidates = []
    for name in os.listdir(AUTOMATION_DIR):
        folder = os.path.join(AUTOMATION_DIR, name)
        if not os.path.isdir(folder) or not name.startswith("Rollback_"):
            continue

        marker = os.path.join(folder, ".SUCCESS")
        shp = os.path.join(folder, "Data_Assay.shp")

        if not os.path.isfile(marker):
            try:
                shutil.rmtree(folder)
                log("FAILED ROLLBACK REMOVED: " + folder)
            except Exception as error:
                log("WARNING: ROLLBACK RETENTION FAILED: " + folder + " | " + str(error))
            continue

        try:
            if not arcpy.Exists(shp):
                shutil.rmtree(folder)
                log("CORRUPTED ROLLBACK REMOVED: " + folder)
                continue

            count = count_records(shp)
            if count <= 0:
                shutil.rmtree(folder)
                log("EMPTY ROLLBACK REMOVED: " + folder)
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


def cleanup_stage_shapefiles():
    log("CHECKING STAGE SHAPEFILE RETENTION")
    if not os.path.isdir(STAGE_FOLDER):
        return

    pattern = re.compile(r"^Data_Assay_Build_NULLFLAGS_\d{8}_\d{6}\.shp$")
    candidates = []

    for filename in os.listdir(STAGE_FOLDER):
        if not pattern.match(filename):
            continue

        shp_path = os.path.join(STAGE_FOLDER, filename)
        try:
            if not arcpy.Exists(shp_path):
                continue
            count = count_records(shp_path)
            if count <= 0:
                continue
            candidates.append((os.path.getmtime(shp_path), shp_path))
        except Exception as error:
            log("STAGE RETENTION SKIPPED: " + filename + " | " + str(error))

    candidates.sort(key=lambda item: item[0], reverse=True)

    for item in candidates[KEEP_LAST:]:
        shp_path = item[1]
        try:
            remove_shapefile_components(shp_path)
            log("OLD STAGE SHAPEFILE REMOVED: " + os.path.basename(shp_path))
        except Exception as error:
            log("WARNING: STAGE RETENTION FAILED: " + shp_path + " | " + str(error))


def cleanup_old_gdb_builds():
    log("CHECKING GDB BUILD RETENTION")
    try:
        arcpy.env.workspace = GDB
        builds = []
        for fc in arcpy.ListFeatureClasses("Assay_Build_*") or []:
            fc_path = os.path.join(GDB, fc)
            try:
                desc = arcpy.Describe(fc_path)
                builds.append((fc_path, fc))
            except Exception:
                pass

        if len(builds) <= KEEP_LAST:
            return

        builds.sort(key=lambda x: x[1], reverse=True)
        for fc_path, fc_name in builds[KEEP_LAST:]:
            try:
                release_workspace()
                arcpy.Delete_management(fc_path)
                log("OLD GDB BUILD REMOVED: " + fc_name)
            except Exception as error:
                log("WARNING: GDB BUILD RETENTION FAILED: " + fc_name + " | " + str(error))

        arcpy.env.workspace = None
    except Exception as error:
        log("WARNING: GDB BUILD CLEANUP ERROR: " + str(error))


def cleanup_old_gdb_backups_unmarked():
    log("CHECKING UNMARKED GDB BACKUP RETENTION")
    try:
        arcpy.env.workspace = GDB
        marked_backups = set()
        if os.path.isdir(BACKUP_SUCCESS_DIR):
            for marker_file in os.listdir(BACKUP_SUCCESS_DIR):
                if marker_file.endswith(".SUCCESS"):
                    marker_path = os.path.join(BACKUP_SUCCESS_DIR, marker_file)
                    try:
                        stream = open(marker_path, "r")
                        content = stream.read()
                        stream.close()
                        for line in content.splitlines():
                            if line.startswith("BACKUP="):
                                marked_backups.add(line.split("=", 1)[1].strip())
                    except Exception:
                        pass

        for fc in arcpy.ListFeatureClasses("Backup_*") or []:
            fc_path = os.path.join(GDB, fc)
            if fc_path not in marked_backups:
                try:
                    release_workspace()
                    arcpy.Delete_management(fc_path)
                    log("UNMARKED GDB BACKUP REMOVED: " + fc)
                except Exception as error:
                    log("WARNING: UNMARKED BACKUP RETENTION FAILED: " + fc + " | " + str(error))

        arcpy.env.workspace = None
    except Exception as error:
        log("WARNING: UNMARKED BACKUP CLEANUP ERROR: " + str(error))


def cleanup_all_logs():
    log("CHECKING LOG FILES RETENTION")
    log_files = [LOG_FILE, os.path.join(AUTOMATION_DIR, "Watcher.log")]
    for log_path in log_files:
        if os.path.exists(log_path):
            try:
                trim_log_file(log_path, MAX_LOG_LINES)
            except Exception as error:
                log("WARNING: LOG TRIM FAILED: " + log_path + " | " + str(error))


# ============================================================
# SAFE FILE SWAP WITH ROLLBACK
# ============================================================

def safe_promote(stage_path, backup_path):
    log("PREPARING SAFE PROMOTION")
    validate_stage_flags_before_promotion(stage_path)

    stage_count, stage_valid, stage_null = validate_dataset(stage_path)

    if stage_count == 0:
        raise Exception("CRITICAL: PROMOTION REFUSED - Stage shapefile is empty (0 records). This would wipe out Production. Aborting.")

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

        validate_stage_flags_before_promotion(temp_shp)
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

    log("=" * 60)
    log("ASSAY AUTOMATION STARTED")

    if build_only:
        log("MODE: BUILD ONLY - PRODUCTION WILL NOT BE REPLACED")
    else:
        log("MODE: PRODUCTION PROMOTION")

    acquire_lock()

    try:
        check_required_files()
        stage, backup = run_sync()

        if build_only:
            log("BUILD-ONLY COMPLETED SUCCESSFULLY")
            log("NULL-FLAG STAGE SHAPEFILE: " + stage)
            log("GDB BACKUP: " + backup)
            log("PRODUCTION SHAPEFILE WAS NOT MODIFIED")

            try:
                cleanup_stage_shapefiles()
                cleanup_old_gdb_builds()
                cleanup_old_gdb_backups_unmarked()
                cleanup_all_logs()
            except Exception as error:
                log("WARNING: CLEANUP ERROR: " + str(error))

            return 0

        stage_count = count_records(stage)
        if stage_count == 0:
            raise Exception("CRITICAL: Stage is empty! Refusing to promote. This would wipe out Production.")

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

        try:
            cleanup_stage_shapefiles()
        except Exception as error:
            log("WARNING: STAGE RETENTION ERROR: " + str(error))

        try:
            cleanup_old_gdb_builds()
        except Exception as error:
            log("WARNING: GDB BUILD CLEANUP ERROR: " + str(error))

        try:
            cleanup_old_gdb_backups_unmarked()
        except Exception as error:
            log("WARNING: UNMARKED BACKUP CLEANUP ERROR: " + str(error))

        try:
            cleanup_all_logs()
        except Exception as error:
            log("WARNING: LOG CLEANUP ERROR: " + str(error))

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
        release_lock()


if __name__ == "__main__":
    sys.exit(main())