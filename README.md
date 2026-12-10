# Maaden Misr - GIS Automation

نظام أتمتة لمزامنة بيانات الإكسيل مع ArcGIS/QGIS تلقائي.

## الميزات

- مزامنة تلقائية لما تحفظ في الإكسيل
- حماية البيانات (NULL Flags, Protected IDs)
- نظام Rollback آمن
- تنظيف تلقائي للملفات القديمة
- تشغيل تلقائي عبر Task Scheduler
- مراقبة ذكية لـ ArcMap/QGIS (مش بيشتغل لو الشيبفايل مفتوح)
- نافذة متابعة بتظهر وقت المزامنة

## المتطلبات

- Windows 10 أو 11
- ArcGIS Desktop 10.8 (مع ArcPy)
- Python 2.7 (اللي بيجي مع ArcGIS)
- xlrd 1.2.0
- QGIS 3.x (اختياري)

## التثبيت

### 1. استنساخ المشروع

```powershell
git clone https://github.com/MostafaElferawy/Geological-Assay-Sync.git
cd Geological-Assay-Sync
