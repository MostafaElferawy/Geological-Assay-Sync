# -*- coding: utf-8 -*-
"""
قارئ الإعدادات من config.ini
Python 2.7

يقرأ المسارات من ملف config.ini بدل ما تكون مكتوبة جوه الكود.
"""

import os
import ConfigParser

# ملف config.ini في المجلد الرئيسي (Automation)
CONFIG_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.ini")


def load_config():
    """يقرأ config.ini ويرجع قاموس بكل الإعدادات"""
    if not os.path.isfile(CONFIG_FILE):
        raise Exception(
            "ملف config.ini مش موجود: %s\n"
            "انسخ config.ini.example باسم config.ini وعدل المسارات."
            % CONFIG_FILE
        )

    config = ConfigParser.ConfigParser()
    config.read(CONFIG_FILE)

    return {
        "AUTOMATION_DIR": config.get("Paths", "automation_dir"),
        "SCRIPTS_DIR": config.get("Paths", "scripts_dir"),
        "TOOLS_DIR": config.get("Paths", "tools_dir"),
        "DATA_DIR": config.get("Paths", "data_dir"),
        "TEMP_DIR": config.get("Paths", "temp_dir"),
        "LOGS_DIR": config.get("Paths", "logs_dir"),
        "EXCEL_PATH": config.get("Paths", "excel_path"),
        "PRODUCTION_SHP": config.get("Paths", "production_shp"),
        "PYTHON_EXE": config.get("Python", "python_exe"),
        "PYTHONW_EXE": config.get("Python", "pythonw_exe"),
    }


# تحميل الإعدادات
CFG = load_config()

# المتغيرات العامة
AUTOMATION_DIR = CFG["AUTOMATION_DIR"]
SCRIPTS_DIR = CFG["SCRIPTS_DIR"]
TOOLS_DIR = CFG["TOOLS_DIR"]
DATA_DIR = CFG["DATA_DIR"]
TEMP_DIR = CFG["TEMP_DIR"]
LOGS_DIR = CFG["LOGS_DIR"]
EXCEL_PATH = CFG["EXCEL_PATH"]
PRODUCTION_SHP = CFG["PRODUCTION_SHP"]
PYTHON_EXE = CFG["PYTHON_EXE"]
PYTHONW_EXE = CFG["PYTHONW_EXE"]

# المسارات المشتقة
SYNC_SCRIPT = os.path.join(SCRIPTS_DIR, "Sync_Assay_Production.py")
BUILD_SCRIPT = os.path.join(SCRIPTS_DIR, "Build_Assay_Stage.py")
PRODUCTION_DIR = os.path.dirname(PRODUCTION_SHP)
LOG_FILE = os.path.join(LOGS_DIR, "Assay_Automation.log")
LOCK_DIR = os.path.join(TEMP_DIR, ".Assay_Sync_Lock")
BACKUP_SUCCESS_DIR = os.path.join(TEMP_DIR, "Backup_Success_Markers")
STAGE_FOLDER = os.path.join(TEMP_DIR, "Production_Stage")
GDB = os.path.join(DATA_DIR, "Sync_Production.gdb")