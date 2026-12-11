# Geological Assay Sync 🌍

نظام أتمتة متكامل لمزامنة بيانات التحاليل الجيولوجية من ملفات Excel إلى Shapefiles في بيئة ArcGIS.

## 🎯 فكرة المشروع

**قبل النظام:**
- عندك ملف Excel فيه بيانات التحاليل الجيولوجية
- عندك Shapefile فيه نفس البيانات
- كل ما تعدل في Excel → لازم تعدل يدوي في الشيبفايل
- **ضياع وقت + احتمال أخطاء بشرية**

**بعد النظام:**
- تعدل في Excel فقط
- النظام بيتابع الحفظ تلقائي
- الشيبفايل بيتحدث لوحده خلال ثواني
- **توفير وقت + صفر أخطاء**

---

## ✨ الميزات الرئيسية

- 🔄 **مزامنة تلقائية:** يكتشف النظام أي حفظ في ملف Excel ويبدأ المزامنة فوراً.
- 🪟 **نافذة متابعة تفاعلية:** تظهر نافذة سوداء تعرض تقدم المزامنة وتغلق تلقائياً عند النجاح.
- 🗑️ **حذف ذكي:** يحذف السجلات من الشيبفايل إذا تم حذفها من الإكسيل.
- 📝 **NSR (No Sample Recovery):** رمز خاص يتكرر بشكل طبيعي في الإكسيل والشيبفايل.
- 🛡️ **حماية البيانات (Rollback):** في حال فشل العملية، يعود النظام لحالته الأصلية تلقائياً.
- 🧹 **تنظيف تلقائي:** يحذف ملفات المرحلة المؤقتة والنسخ الاحتياطية القديمة.
- 🔒 **مراقبة ذكية:** لا يعمل النظام إذا كان الشيبفايل مفتوحاً في ArcMap.

---

## ⚙️ متطلبات التشغيل

### المتطلبات الأساسية
- **Windows 10 أو 11**
- **Esri ArcMap 10.8** (مع ArcPy مدمج)
- **Python 2.7** (المرفق مع ArcMap، المسار الافتراضي: `C:\Python27\ArcGIS10.8\python.exe`)
- **Git** (لاستنساخ المشروع من GitHub)

### المتطلبات الإضافية
- **مساحة قرص:** 50 ميجابايت على الأقل
- **صلاحيات:** Administrator (لتسجيل Task Scheduler)
- **ملفات البيانات:**
  - ملف Excel (.xlsx) يحتوي على بيانات التحاليل
  - File Geodatabase (.gdb) يحتوي على Feature Class من نوع Point
  - Shapefile (.shp) للإنتاج النهائي

---

## 🔄 التوافق مع ArcGIS Pro

> ⚠️ **ملاحظة هامة حول التوافق:**
> 
> هذا النظام مصمم ليعمل في الخلفية باستخدام بيئة **Python 2.7** المرفقة مع **ArcMap 10.8**.
> 
> - يجب أن يكون مسار `C:\Python27\ArcGIS10.8\python.exe` متاحاً على الجهاز لكي يعمل النظام.
> - **ArcGIS Pro** يستخدم Python 3.x، والكود الحالي مكتوب لـ Python 2.7، لذلك لا يعمل مباشرة مع ArcGIS Pro.
> - **الحل:** بعد انتهاء المزامنة بنجاح في الخلفية، يمكنك فتح وعرض البيانات باستخدام **ArcGIS Pro** أو أي برنامج GIS آخر بحرية تامة.
> 
> **الخلاصة:** النظام يشتغل في الخلفية باستخدام ArcMap 10.8، وأنت تقدر تفتح الشيبفايل وتشوف النتيجة في ArcGIS Pro أو أي برنامج GIS تاني.

---

## 🚀 خطوات التثبيت الكاملة

### الخطوة 1: استنساخ المشروع من GitHub

افتح **PowerShell** ونفذ:

```powershell
# انتقل إلى المجلد الذي تريد تثبيت المشروع فيه
cd C:\Your\Project\Folder

# استنسخ المشروع من GitHub
git clone https://github.com/MostafaElferawy/Geological-Assay-Sync.git

# ادخل إلى مجلد المشروع
cd Geological-Assay-Sync
```

### الخطوة 2: إنشاء المجلدات المطلوبة

نفّذ الأمر التالي لإنشاء المجلدات الضرورية:

```powershell
New-Item -ItemType Directory -Path "logs" -Force
New-Item -ItemType Directory -Path "temp" -Force
New-Item -ItemType Directory -Path "data" -Force
```

### الخطوة 3: إعداد قاعدة البيانات (GDB) والشيبفايل

هذه الخطوة **مهمة جداً** ويجب تنفيذها في **ArcCatalog**:

#### 3.1 إنشاء File Geodatabase
1. افتح **ArcCatalog**
2. انتقل إلى مجلد `data` داخل مجلد المشروع
3. كليك يمين → **New** → **File Geodatabase**
4. سمّه: `Sync_Production.gdb`

#### 3.2 إنشاء Feature Class
1. داخل `Sync_Production.gdb`، كليك يمين → **New** → **Feature Class**
2. اسم Feature Class: `Assay_Production`
3. اختر **Point** كنوع الهندسة
4. **Coordinate System**: اختر `WGS 1984 UTM Zone 36N` (EPSG: 32636)
5. أضف الحقول التالية:

| اسم الحقل | النوع | الطول |
|---|---|---|
| Sample_ID | Text | 50 |
| From_ | Double | - |
| To | Double | - |
| x | Double | - |
| y | Double | - |
| Trench_Cha | Text | 50 |
| Sample_Typ | Text | 50 |
| Descriptio | Text | 255 |
| Au_ppm | Double | - |
| Num | Long | - |
| Lithology | Text | 100 |
| Alteration | Text | 100 |

**مهم:** تأكد أن جميع الحقول **Nullable = Yes** (يمكن أن تكون فارغة).

#### 3.3 تصدير Feature Class إلى Shapefile (مهم جداً!)

النظام يحتاج إلى **Shapefile موجود مسبقاً** ليقوم بتحديثه. لإنشاء الشيبفايل الأولي:

1. في **ArcCatalog**، كليك يمين على `Assay_Production` داخل `Sync_Production.gdb`
2. اختر **Export** → **To Shapefile (single)**
3. في نافذة التصدير:
   - **Output Feature Class**: انتقل إلى مجلد `data` واختر اسم `Data_Assay.shp`
   - تأكد أن **Coordinate System** هو `WGS 1984 UTM Zone 36N`
4. اضغط **OK** للتصدير

**النتيجة:** ستجد في مجلد `data` ملف `Data_Assay.shp` مع كل الملفات المرتبطة به (`.shx`, `.dbf`, `.prj`, إلخ).

**ملاحظة:** هذا الشيبفايل سيكون **فارغاً** في البداية، وسيقوم النظام بملئه تلقائياً عند أول مزامنة مع ملف الإكسيل.

### الخطوة 4: تعديل ملف الإعدادات

1. انسخ ملف المثال:
   ```powershell
   copy config.ini.example config.ini
   ```

2. افتح `config.ini` بأي محرر نصوص:
   ```powershell
   notepad config.ini
   ```

3. عدّل المسارات حسب جهازك:
   ```ini
   [Paths]
   # المسار الرئيسي للمشروع (غيّره حسب موقعك)
   automation_dir = C:\Your\Path\Geological-Assay-Sync
   
   # مسارات المجلدات الداخلية
   scripts_dir = C:\Your\Path\Geological-Assay-Sync\scripts
   tools_dir = C:\Your\Path\Geological-Assay-Sync\tools
   data_dir = C:\Your\Path\Geological-Assay-Sync\data
   temp_dir = C:\Your\Path\Geological-Assay-Sync\temp
   logs_dir = C:\Your\Path\Geological-Assay-Sync\logs
   
   # ⚠️ هام: مسار ملف الإكسيل الخاص بك (يجب أن يكون موجوداً مسبقاً)
   excel_path = C:\Your\Path\Database.xlsx
   
   # ⚠️ هام: مسار شيبفايل الإنتاج النهائي
   # هذا الشيبفايل تم إنشاؤه في الخطوة 3.3 من Feature Class
   # النظام سيقوم بتحديثه تلقائياً عند كل مزامنة مع الإكسيل
   production_shp = C:\Your\Path\Geological-Assay-Sync\data\Data_Assay.shp
   
   [Python]
   # مسار Python (لا تغيره إذا كان ArcMap مثبت في المسار الافتراضي)
   python_exe = C:\Python27\ArcGIS10.8\python.exe
   pythonw_exe = C:\Python27\ArcGIS10.8\pythonw.exe
   ```

4. احفظ الملف (`Ctrl + S`).

### الخطوة 5: اختبار النظام يدوياً

قبل تشغيل المراقبة التلقائية، تأكد أن النظام يعمل:

```powershell
cd C:\Your\Path\Geological-Assay-Sync\scripts
C:\Python27\ArcGIS10.8\python.exe Run_Assay_Sync_And_Promote.py --build-only
```

**النتيجة المتوقعة:** `FINAL STATUS: SUCCESS`

### الخطوة 6: تثبيت المراقبة التلقائية (مهم جداً!)

هذه الخطوة تجعل النظام يعمل **تلقائياً** عند الحفظ في الإكسيل.

#### 6.1 افتح PowerShell كمسؤول (Administrator)
1. اضغط على زر **Start** في الويندوز
2. اكتب `PowerShell`
3. كليك يمين على **Windows PowerShell**
4. اختار **Run as administrator**

#### 6.2 نفّذ الأمر التالي

**مهم:** استبدل `C:\Your\Path\Geological-Assay-Sync` بالمسار الفعلي للمشروع على جهازك.

```powershell
# إعداد المهمة
$Action = New-ScheduledTaskAction -Execute "C:\Python27\ArcGIS10.8\pythonw.exe" -Argument "`"C:\Your\Path\Geological-Assay-Sync\scripts\External_Watcher.py`"" -WorkingDirectory "C:\Your\Path\Geological-Assay-Sync\scripts"
$Trigger = New-ScheduledTaskTrigger -AtLogOn
$Principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Highest
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Days 0) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew

# تسجيل المهمة
Register-ScheduledTask -TaskName "GIS_Automation_Watcher" -Action $Action -Trigger $Trigger -Principal $Principal -Settings $Settings -Force

# تشغيلها فوراً
Start-ScheduledTask -TaskName "GIS_Automation_Watcher"

Write-Host "تم تثبيت المراقب التلقائي بنجاح!" -ForegroundColor Green
```

#### 6.3 التحقق من نجاح التثبيت

```powershell
Get-ScheduledTask -TaskName "GIS_Automation_Watcher" | Select-Object TaskName, State
```

يجب أن تظهر:
```
TaskName                State
--------                -----
GIS_Automation_Watcher  Running
```

---

## 🎯 تجربة النظام

بعد تثبيت كل شيء، جرب الخطوات التالية:

### 1. افتح ملف Excel المحدد في `config.ini`
### 2. عدّل أي قيمة (مثلاً غيّر قيمة `Au_ppm` لأي سجل)
### 3. اضغط **Ctrl + S** (حفظ)

### النتيجة المتوقعة:
- خلال 5-10 ثواني، ستظهر **نافذة سوداء** تعرض تقدم المزامنة
- النافذة ستعرض شريط تقدم من 5% إلى 100%
- النافذة ستصل إلى 100% وتغلق تلقائياً بعد 8 ثوانٍ
- الشيبفايل سيتم تحديثه تلقائياً

### التحقق من التحديث:
1. افتح **ArcMap** أو **ArcGIS Pro**
2. أضف شيبفايل `Data_Assay.shp`
3. افتح **Attribute Table**
4. ابحث عن السجل الذي عدّلته
5. يجب أن تجد القيمة الجديدة

---

## ⚠️ ملاحظات هامة

### القاعدة الذهبية
> **دائماً اقفل ArcMap (أو شيل الطبقة) قبل ما تحفظ في Excel.**

لو الطبقة محملة في ArcMap:
- النظام هيشتغل بنجاح
- النافذة هتوصل لـ 100%
- لكن التعديل **مش هيظهر** إلا لما تشيل الطبقة وتضيفها تاني

### رمز NSR (No Sample Recovery)
- رمز NSR يعني "ما فيش عينة"
- بيتكرر بشكل طبيعي في الإكسيل والشيبفايل
- النظام بيتعامل معاه بشكل خاص ويحافظ على ترتيب ظهوره

### الحذف الذكي
- لو مسحت سجل من الإكسيل → يتشال تلقائياً من الشيبفايل
- لو مسحت NSR من الإكسيل → يتشال من الشيبفايل
- النظام بيحافظ على نسخة احتياطية قبل أي حذف

### التوافق مع ArcGIS Pro
- النظام بيشتغل في الخلفية باستخدام ArcMap 10.8
- بعد ما النظام يخلص، تقدر تفتح الشيبفايل في ArcGIS Pro عادي
- لو عايز تستخدم ArcGIS Pro بس (بدون ArcMap)، محتاج ترقية الكود لـ Python 3

---

## 🐛 حل المشاكل الشائعة

### المشكلة: النافذة السوداء لا تظهر
**السبب:** المراقب (Watcher) مش شغال في الخلفية.

**الحل:**
```powershell
# تحقق من حالة المهمة
Get-ScheduledTask -TaskName "GIS_Automation_Watcher" | Select-Object TaskName, State

# لو الحالة Ready أو غير موجودة، شغلها يدوياً
Start-ScheduledTask -TaskName "GIS_Automation_Watcher"
```

### المشكلة: "PRODUCTION FILE IS LOCKED"
**السبب:** ArcMap مفتوح والطبقة محملة.

**الحل:** اقفل ArcMap تماماً، أو شيل طبقة `Data_Assay` منه.

### المشكلة: "Access is denied" عند تسجيل المهمة
**السبب:** PowerShell مش شغال كـ Administrator.

**الحل:** افتح PowerShell كـ Administrator (كليك يمين → Run as administrator).

### المشكلة: "config.ini مش موجود"
**السبب:** ملف الإعدادات غير موجود.

**الحل:**
```powershell
cd C:\Your\Path\Geological-Assay-Sync
copy config.ini.example config.ini
notepad config.ini
```
ثم عدّل المسارات واحفظ.

### المشكلة: "Duplicate production ID"
**السبب:** فيه تكرار في Sample_ID في الشيبفايل أو الإكسيل.

**الحل:** راجع البيانات واحذف التكرار يدوياً.

### المشكلة: "ImportError: No module named arcpy"
**السبب:** ArcMap 10.8 مش مثبت على الجهاز.

**الحل:** 
- ثبّت ArcMap 10.8
- تأكد إن المسار `C:\Python27\ArcGIS10.8\python.exe` موجود

---

## 📂 هيكل المشروع

```
Geological-Assay-Sync/
├── scripts/                    ← السكريبتات الرئيسية
│   ├── Build_Assay_Stage.py         ← بيقرأ الإكسيل وبيعمل GDB Build
│   ├── Run_Assay_Sync_And_Promote.py ← الملف الرئيسي (Build + Promote)
│   ├── Sync_Assay_Production.py     ← سكريبت قديم (غير مستخدم)
│   ├── External_Watcher.py          ← مراقب الإكسيل (الخلفية)
│   └── config_reader.py             ← قارئ الإعدادات
├── tools/                      ← أدوات مساعدة
│   └── Sync_Monitor.py              ← نافذة المتابعة السوداء
├── data/                       ← البيانات (يتم إنشاؤها)
│   └── Sync_Production.gdb/
├── temp/                       ← ملفات مؤقتة (يتم إنشاؤها)
├── logs/                       ← السجلات (يتم إنشاؤها)
├── config.ini                  ← الإعدادات (يجب إنشاؤه)
├── config.ini.example          ← نموذج الإعدادات
├── README.md                   ← هذا الملف
├── LICENSE                     ← رخصة MIT
└── .gitignore                  ← ملفات مستثناة من Git
```

---

## 🔧 الاستخدام اليدوي (اختياري)

إذا أردت تشغيل النظام يدوياً (بدون المراقبة التلقائية):

```powershell
# تشغيل المزامنة الكاملة (Build + Promote)
C:\Python27\ArcGIS10.8\python.exe scripts\Run_Assay_Sync_And_Promote.py

# أو للتجربة فقط (بدون تحديث Production)
C:\Python27\ArcGIS10.8\python.exe scripts\Run_Assay_Sync_And_Promote.py --build-only
```

---

## 📄 الرخصة

هذا المشروع مرخص تحت رخصة MIT.

## 🤝 المساهمة

إذا وجدت أي مشكلة أو لديك اقتراح للتحسين، يرجى فتح Issue على GitHub.

## 📞 الدعم

للمساعدة أو الاستفسارات، يرجى التواصل عبر:
- GitHub Issues: https://github.com/MostapaElferawy/Geological-Assay-Sync/issues
