# -*- coding: utf-8 -*-
"""
Build_Assay_Stage.py

بيقرأ الإكسيل وبيعمل GDB Build جديد
مش بيعدل Production خالص

NSR = No Sample Recovery (مفيش عينة) - بتتكرر عادي
Excel هو المصدر الوحيد للبيانات
"""

import arcpy
import os
import sys
import datetime
import re
import math
from collections import Counter

arcpy.env.overwriteOutput = False

import config_reader

BASE = config_reader.AUTOMATION_DIR
EXCEL = config_reader.EXCEL_PATH
SHEET = "Rock Sample Assay"
GDB = config_reader.GDB
PRODUCTION_GDB = os.path.join(GDB, "Assay_Production")
EXPECTED_WKID = 32636
PROTECTED_IDS = set()
NSR_ID = "NSR"

FIELD_MAP = {
    "Sample_ID": "Sample_ID",
    "From_": "From_",
    "To": "To",
    "East_x": "x",
    "North_y": "y",
    "Trench_Channel_ID": "Trench_Cha",
    "Sample_Type": "Sample_Typ",
    "Description": "Descriptio",
    "Au_ppm": "Au_ppm",
    "Lithology": "Lithology",
    "Alteration": "Alteration"
}

TARGET_FIELDS = [
    "Sample_ID", "From_", "To", "x", "y",
    "Trench_Cha", "Sample_Typ", "Descriptio",
    "Au_ppm", "Num", "Lithology", "Alteration"
]

def log(message):
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print("[%s] %s" % (timestamp, message))

def get_count(path):
    return int(arcpy.GetCount_management(path).getOutput(0))

def normalize_id(value):
    if value is None:
        return ""
    value = unicode(value).strip()
    if not value:
        return ""
    if value.upper() == NSR_ID:
        return ""
    if re.match(r"^\d+\.0+$", value):
        value = value.split(".")[0]
    return value

def is_nsr(value):
    if value is None:
        return False
    return unicode(value).strip().upper() == NSR_ID

def valid_id(value):
    return bool(re.match(r"^\d+$", value) or re.match(r"^ME-\d+$", value))

def clean(value):
    if value is None:
        return None
    if isinstance(value, basestring):
        value = value.strip()
        if value == "":
            return None
    return value

def valid_coordinate(value):
    if value is None:
        return False
    try:
        number = float(value)
        if math.isnan(number) or math.isinf(number):
            return False
        return number != 0
    except:
        return False

def make_geometry(east, north):
    if not valid_coordinate(east):
        return None
    if not valid_coordinate(north):
        return None
    point = arcpy.Point(float(east), float(north))
    return arcpy.PointGeometry(point, arcpy.Describe(PRODUCTION_GDB).spatialReference)

def get_null_counts(path):
    result = dict((name, 0) for name in TARGET_FIELDS)
    cursor = arcpy.da.SearchCursor(path, TARGET_FIELDS)
    try:
        for row in cursor:
            for index, name in enumerate(TARGET_FIELDS):
                if row[index] is None:
                    result[name] += 1
    finally:
        del cursor
    return result

def get_geometry_counts(path):
    valid = 0
    nulls = 0
    cursor = arcpy.da.SearchCursor(path, ["SHAPE@"])
    try:
        for row in cursor:
            if row[0] is None:
                nulls += 1
            else:
                valid += 1
    finally:
        del cursor
    return valid, nulls

def get_id_counts(path):
    result = Counter()
    cursor = arcpy.da.SearchCursor(path, ["Sample_ID"])
    try:
        for row in cursor:
            sid = normalize_id(row[0])
            if sid:
                result[sid] += 1
    finally:
        del cursor
    return result

def get_field_dictionary(path):
    result = {}
    for field in arcpy.ListFields(path):
        if field.name in TARGET_FIELDS:
            result[field.name] = field
    return result

def validate_production_schema():
    if not arcpy.Exists(PRODUCTION_GDB):
        raise Exception("ASSAY_PRODUCTION NOT FOUND")
    desc = arcpy.Describe(PRODUCTION_GDB)
    if desc.shapeType != "Point":
        raise Exception("Production geometry is not POINT")
    wkid = desc.spatialReference.factoryCode
    if wkid != EXPECTED_WKID:
        raise Exception("Production CRS mismatch. Expected EPSG:32636")
    source_fields = get_field_dictionary(PRODUCTION_GDB)
    for name in TARGET_FIELDS:
        if name not in source_fields:
            raise Exception("Production field missing: " + name)
        if not source_fields[name].isNullable:
            raise Exception("Production field is not nullable: " + name)
    log("Production schema: PASS")
    log("Production CRS: EPSG: %s" % wkid)
    return source_fields

def safe_backup():
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_name = "Backup_" + timestamp
    backup_path = os.path.join(GDB, backup_name)
    if arcpy.Exists(backup_path):
        raise Exception("Backup already exists. Stop.")
    source_count = get_count(PRODUCTION_GDB)
    source_nulls = get_null_counts(PRODUCTION_GDB)
    source_geometry = get_geometry_counts(PRODUCTION_GDB)
    source_ids = get_id_counts(PRODUCTION_GDB)
    log("Creating GDB production backup...")
    arcpy.CopyFeatures_management(PRODUCTION_GDB, backup_path)
    if not arcpy.Exists(backup_path):
        raise Exception("Backup creation failed")
    if get_count(backup_path) != source_count:
        raise Exception("Backup record count mismatch")
    if get_null_counts(backup_path) != source_nulls:
        raise Exception("Backup NULL values mismatch")
    if get_geometry_counts(backup_path) != source_geometry:
        raise Exception("Backup geometry mismatch")
    if get_id_counts(backup_path) != source_ids:
        raise Exception("Backup Sample_ID mismatch")
    log("Backup count: PASS")
    log("Backup NULL validation: PASS")
    log("Backup geometry validation: PASS")
    log("Backup ID validation: PASS")
    return backup_path

def create_nullable_featureclass(fc_name, source_fields):
    fc = os.path.join(GDB, fc_name)
    source_desc = arcpy.Describe(PRODUCTION_GDB)
    arcpy.CreateFeatureclass_management(
        GDB, fc_name, "POINT", "", "DISABLED", "DISABLED",
        source_desc.spatialReference
    )
    type_map = {
        "String": "TEXT", "Double": "DOUBLE", "Single": "FLOAT",
        "Integer": "LONG", "SmallInteger": "SHORT"
    }
    for name in TARGET_FIELDS:
        source = source_fields[name]
        if source.type not in type_map:
            raise Exception("Unsupported field type: " + name)
        field_type = type_map[source.type]
        length = None if field_type != "TEXT" else source.length
        arcpy.AddField_management(
            fc, name, field_type, source.precision, source.scale,
            length, source.aliasName, "NULLABLE", "NON_REQUIRED"
        )
    output_fields = get_field_dictionary(fc)
    for name in TARGET_FIELDS:
        if name not in output_fields:
            raise Exception("Build field missing: " + name)
        if not output_fields[name].isNullable:
            raise Exception("Build field is not nullable: " + name)
        if output_fields[name].type != source_fields[name].type:
            raise Exception("Build field type mismatch: " + name)
    log("Nullable Build schema: PASS")
    return fc

def prepare_value(value, field):
    value = clean(value)
    if value is None:
        return None
    if field.type in ("Double", "Single"):
        return float(value)
    if field.type in ("Integer", "SmallInteger"):
        return int(float(value))
    if field.type == "String":
        return unicode(value)
    return value

def insert_record(record, geometry, cursor, output_fields):
    values = []
    for name in TARGET_FIELDS:
        value = prepare_value(record.get(name), output_fields[name])
        values.append(value)
    cursor.insertRow([geometry] + values)

def insert_record_exact(record, geometry, cursor):
    values = [record.get(name) for name in TARGET_FIELDS]
    cursor.insertRow([geometry] + values)

def main():
    log("=" * 70)
    log("ASSAY BUILD - GDB MASTER PRODUCTION")
    log("BUILD ONLY - PRODUCTION WILL NOT BE MODIFIED")
    log("ALL ELIGIBLE EXCEL RECORDS WILL BE SYNCHRONIZED")
    log("=" * 70)

    for path in [EXCEL, GDB]:
        if not os.path.exists(path):
            raise Exception("Required path missing: " + path)

    if not arcpy.Exists(PRODUCTION_GDB):
        raise Exception("ASSAY_PRODUCTION NOT FOUND - STOP")

    source_fields = validate_production_schema()

    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    OUTPUT_FC_NAME = "Assay_Build_" + timestamp
    OUTPUT_FC = os.path.join(GDB, OUTPUT_FC_NAME)
    TABLE_NAME = "Assay_Input_" + timestamp
    TABLE = os.path.join(GDB, TABLE_NAME)

    if arcpy.Exists(OUTPUT_FC):
        raise Exception("Build feature class already exists")
    if arcpy.Exists(TABLE):
        raise Exception("Excel input table already exists")

    production_count_before = get_count(PRODUCTION_GDB)
    production_nulls_before = get_null_counts(PRODUCTION_GDB)
    production_geometry_before = get_geometry_counts(PRODUCTION_GDB)
    production_ids_before = get_id_counts(PRODUCTION_GDB)

    log("Importing Excel master database...")
    arcpy.ExcelToTable_conversion(EXCEL, TABLE, SHEET)

    excel_fields = [field.name for field in arcpy.ListFields(TABLE)]
    for field in FIELD_MAP.keys():
        if field not in excel_fields:
            raise Exception("Excel field missing: " + field)

    log("Reading Excel records...")
    read_fields = list(FIELD_MAP.keys())
    excel_ordered = []
    excel_rows = {}
    id_counts = Counter()
    blank_ids = 0
    invalid_ids = 0
    nsr_count = 0

    cursor = arcpy.da.SearchCursor(TABLE, read_fields)
    try:
        for row in cursor:
            record = dict(zip(read_fields, row))
            raw_sid = unicode(record["Sample_ID"]).strip() if record["Sample_ID"] else ""
            
            if is_nsr(raw_sid):
                record["Sample_ID"] = NSR_ID
                excel_ordered.append(("NSR", record))
                nsr_count += 1
                continue
            
            sid = normalize_id(record["Sample_ID"])
            if not sid:
                blank_ids += 1
                continue
            record["Sample_ID"] = sid
            if not valid_id(sid):
                invalid_ids += 1
                continue
            id_counts[sid] += 1
            if sid not in excel_rows:
                excel_rows[sid] = record
                excel_ordered.append(("ID", sid))
    finally:
        del cursor

    duplicate_ids = [sid for sid, count in id_counts.items() if count > 1]
    if duplicate_ids:
        raise Exception("Duplicate Excel IDs: " + ", ".join(duplicate_ids))
    if invalid_ids:
        raise Exception("Invalid Excel IDs found: %s" % invalid_ids)

    log("Excel eligible unique IDs: %s" % len(excel_rows))
    log("Excel NSR records: %s" % nsr_count)
    log("Blank Excel IDs: %s" % blank_ids)
    log("Invalid Excel IDs: %s" % invalid_ids)

    log("Reading Assay_Production...")
    source_cursor_fields = TARGET_FIELDS + ["SHAPE@"]
    existing = {}
    nsr_records_in_production = []
    unmatched_records = []

    cursor = arcpy.da.SearchCursor(PRODUCTION_GDB, source_cursor_fields)
    try:
        for row in cursor:
            record = dict(zip(TARGET_FIELDS, row[:-1]))
            record["SHAPE"] = row[-1]
            raw_sid = unicode(record["Sample_ID"]).strip() if record["Sample_ID"] else ""
            
            if is_nsr(raw_sid):
                nsr_records_in_production.append(record)
                continue
            
            sid = normalize_id(record["Sample_ID"])
            if sid:
                if sid in existing:
                    raise Exception("Duplicate production ID: " + sid)
                existing[sid] = record
            else:
                unmatched_records.append(record)
    finally:
        del cursor

    log("Existing identified records: %s" % len(existing))
    log("NSR records in Production: %s" % len(nsr_records_in_production))
    log("Blank/unnamed records: %s" % len(unmatched_records))

    log("Creating independent production backup...")
    backup_path = safe_backup()
    log("Backup verified: %s" % backup_path)

    log("Creating new nullable GDB Build...")
    OUTPUT_FC = create_nullable_featureclass(OUTPUT_FC_NAME, source_fields)
    output_fields = get_field_dictionary(OUTPUT_FC)
    insert_fields = ["SHAPE@"] + TARGET_FIELDS

    updated = 0
    added = 0
    preserved = 0
    deleted = 0
    nsr_added = 0
    valid_geometry = 0
    null_geometry = 0

    log("Building candidate feature class...")
    insert_cursor = arcpy.da.InsertCursor(OUTPUT_FC, insert_fields)

    try:
        for item_type, item_data in excel_ordered:
            if item_type == "NSR":
                source = item_data
                new_record = {
                    "Sample_ID": NSR_ID,
                    "From_": source["From_"],
                    "To": source["To"],
                    "x": source["East_x"],
                    "y": source["North_y"],
                    "Trench_Cha": source["Trench_Channel_ID"],
                    "Sample_Typ": source["Sample_Type"],
                    "Descriptio": source["Description"],
                    "Au_ppm": source["Au_ppm"],
                    "Num": None,
                    "Lithology": source["Lithology"],
                    "Alteration": source["Alteration"]
                }
                geometry = make_geometry(source["East_x"], source["North_y"])
                insert_record(new_record, geometry, insert_cursor, output_fields)
                nsr_added += 1
                if geometry is None:
                    null_geometry += 1
                else:
                    valid_geometry += 1
            else:
                sid = item_data
                source = excel_rows[sid]
                
                if sid in existing:
                    old = existing[sid]
                    new_record = dict(old)
                    
                    for excel_field, shape_field in FIELD_MAP.items():
                        value = clean(source[excel_field])
                        if value is not None:
                            new_record[shape_field] = value
                            
                    geometry = old["SHAPE"]
                    candidate = make_geometry(source["East_x"], source["North_y"])
                    if candidate is not None:
                        geometry = candidate
                        
                    insert_record(new_record, geometry, insert_cursor, output_fields)
                    updated += 1
                    
                    if geometry is None:
                        null_geometry += 1
                    else:
                        valid_geometry += 1
                else:
                    new_record = {
                        "Sample_ID": sid,
                        "From_": source["From_"],
                        "To": source["To"],
                        "x": source["East_x"],
                        "y": source["North_y"],
                        "Trench_Cha": source["Trench_Channel_ID"],
                        "Sample_Typ": source["Sample_Type"],
                        "Descriptio": source["Description"],
                        "Au_ppm": source["Au_ppm"],
                        "Num": None,
                        "Lithology": source["Lithology"],
                        "Alteration": source["Alteration"]
                    }
                    geometry = make_geometry(source["East_x"], source["North_y"])
                    insert_record(new_record, geometry, insert_cursor, output_fields)
                    added += 1
                    if geometry is None:
                        null_geometry += 1
                    else:
                        valid_geometry += 1

        for record in unmatched_records:
            insert_record_exact(record, record["SHAPE"], insert_cursor)
            preserved += 1
            if record["SHAPE"] is None:
                null_geometry += 1
            else:
                valid_geometry += 1

        for sid in existing:
            if sid not in excel_rows:
                log("DELETING RECORD: Sample_ID '%s' removed from Excel." % sid)
                deleted += 1
        
        deleted += len(nsr_records_in_production)
        if nsr_records_in_production:
            log("DELETING %s OLD NSR RECORDS FROM PRODUCTION." % len(nsr_records_in_production))

    finally:
        del insert_cursor

    log("=" * 70)
    log("GDB BUILD VALIDATION")
    log("=" * 70)

    gdb_count = get_count(OUTPUT_FC)
    expected_count = len(excel_rows) + nsr_added + preserved
    if gdb_count != expected_count:
        raise Exception("GDB count mismatch. Expected %s, got %s" % (expected_count, gdb_count))
    log("Record count: PASS")

    output_id_counts = get_id_counts(OUTPUT_FC)
    missing_ids = [sid for sid in excel_rows if output_id_counts.get(sid, 0) != 1]
    if missing_ids:
        raise Exception("Excel IDs missing or duplicated: " + ", ".join(missing_ids))
    log("Excel eligible IDs: PASS")

    lost_existing_ids = [
        sid for sid in existing 
        if sid in excel_rows and output_id_counts.get(sid, 0) != 1
    ]
    if lost_existing_ids:
        raise Exception("Existing production IDs lost or duplicated: " + ", ".join(lost_existing_ids))
    log("Existing production IDs: PASS")

    build_fields = get_field_dictionary(OUTPUT_FC)
    for name in TARGET_FIELDS:
        if not build_fields[name].isNullable:
            raise Exception("Build field is not nullable: " + name)
        if build_fields[name].type != source_fields[name].type:
            raise Exception("Build field type mismatch: " + name)
    log("Schema validation: PASS")

    build_desc = arcpy.Describe(OUTPUT_FC)
    build_wkid = build_desc.spatialReference.factoryCode
    if build_wkid != EXPECTED_WKID:
        raise Exception("Build CRS mismatch")
    log("CRS validation: PASS")

    actual_geometry = get_geometry_counts(OUTPUT_FC)
    if actual_geometry != (valid_geometry, null_geometry):
        raise Exception("Geometry count mismatch")
    log("Geometry validation: PASS")

    production_count_after = get_count(PRODUCTION_GDB)
    production_nulls_after = get_null_counts(PRODUCTION_GDB)
    production_geometry_after = get_geometry_counts(PRODUCTION_GDB)
    production_ids_after = get_id_counts(PRODUCTION_GDB)

    if production_count_after != production_count_before:
        raise Exception("PRODUCTION COUNT CHANGED - STOP")
    if production_nulls_after != production_nulls_before:
        raise Exception("PRODUCTION NULL VALUES CHANGED - STOP")
    if production_geometry_after != production_geometry_before:
        raise Exception("PRODUCTION GEOMETRY CHANGED - STOP")
    if production_ids_after != production_ids_before:
        raise Exception("PRODUCTION IDS CHANGED - STOP")
    log("Production unchanged validation: PASS")

    backup_count = get_count(backup_path)
    if backup_count != production_count_before:
        raise Exception("Backup count validation failed")
    if get_null_counts(backup_path) != production_nulls_before:
        raise Exception("Backup NULL validation failed")
    if get_geometry_counts(backup_path) != production_geometry_before:
        raise Exception("Backup geometry validation failed")
    if get_id_counts(backup_path) != production_ids_before:
        raise Exception("Backup ID validation failed")
    log("Backup validation: PASS")

    log("=" * 70)
    log("FINAL BUILD REPORT")
    log("=" * 70)
    log("Updated: %s" % updated)
    log("Added (regular): %s" % added)
    log("Added (NSR): %s" % nsr_added)
    log("Preserved: %s" % preserved)
    log("Deleted (regular): %s" % (deleted - len(nsr_records_in_production)))
    log("Deleted (old NSR): %s" % len(nsr_records_in_production))
    log("GDB Build total: %s" % gdb_count)
    log("Valid geometries: %s" % valid_geometry)
    log("Null geometries: %s" % null_geometry)
    log("Production count: %s" % production_count_after)
    log("Backup count: %s" % backup_count)
    log("Excel eligible IDs: %s" % len(excel_rows))
    log("Excel NSR records: %s" % nsr_count)
    log("=" * 70)
    log("BUILD COMPLETED - PRODUCTION NOT MODIFIED")
    log("=" * 70)

    print repr(("GDB OUTPUT:", OUTPUT_FC))
    print repr(("BACKUP:", backup_path))
    print repr(("PRODUCTION:", PRODUCTION_GDB))

    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        log("=" * 60)
        log("FINAL STATUS: FAILED")
        log(str(error))
        log("=" * 60)
        sys.exit(1)