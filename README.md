# ⚡ ChargeSpot — Electric Vehicle Charging Station Management System
**CS 1350 — Software Engineering 1 | Imam Mohammad Ibn Saud Islamic University (CCIS)**

منصة متكاملة لإدارة محطات شحن السيارات الكهربائية مبنية وفق **المعمارية الطبقية (Layered Architecture — Figure 6)** ونموذج البيانات في **Class Diagram (Figure 9)**، ومحققة بالكامل لجميع الـ **40 User Story (`US-01` إلى `US-40`)** مع واجهة عربية RTL بخط **IBM Plex Sans Arabic** وتصميم مستلهم من نظافة وتجربة تطبيق **ساسكو** بما يخدم السيارات الكهربائية حصراً.

---

## التشغيل الفوري (بدون أي تثبيت إضافي!)

يعمل المشروع مباشرة باستخدام **Python 3** و **SQLite 3** المثبتين مسبقاً:

```bash
cd /Users/mohd3354icloud.com/.gemini/antigravity/scratch/chargespot
python3 run.py
```

بعد التشغيل افتح الروابط التالية:
- **تطبيق الجوال للسائقين (Driver App — PWA على iOS / Android / المتصفح):** `http://localhost:8080/driver/`
- **لوحة تحكم الإدارة (Admin Web Dashboard):** `http://localhost:8080/admin/`
- **فحص صحة الـ API:** `http://localhost:8080/api/health`

> لتجربة التطبيق من جوالك (iPhone / Android) على نفس شبكة الواي فاي، افتح رابط الشبكة المحلية الذي يطبعه الأمر `python3 run.py` واضغط **Add to Home Screen (إضافة إلى الشاشة الرئيسية)** ليشتغل كتطبيق جوال مستقل.

### حسابات التجربة الجاهزة (Seeded Demo Accounts)
| الدور | البريد الإلكتروني | كلمة المرور |
| :--- | :--- | :--- |
| **سائق (Driver)** | `driver@chargespot.sa` | `Driver@123` |
| **مشرف (System Admin)** | `admin@chargespot.sa` | `Admin@123` |

---

## تشغيل الاختبارات الآلية (`US-40`)

```bash
python3 -m unittest discover -s tests -v
```

---

## المعمارية الطبقية (Figure 6) وقرارات القسم 6.5 المعتمدة

- **Presentation Layer:** تطبيق السائقين (`/driver/`) + لوحة تحكم الأدمن (`/admin/`) متصلان بـ REST API مشترك.
- **API / Request Handling Layer:** `backend/api_server.py` + `backend/security.py` (HMAC-SHA256 Bearer Tokens + RBAC) + `backend/validators.py`.
- **Business Logic Layer (6 Services):** `account_service`, `station_service`, `reservation_service`, `charging_service`, `payment_service`, `reporting_service`.
- **Integration Adapters:** `maps_adapter` (Haversine + إحداثيات الرياض), `payment_adapter` (Tokenized), `iot_adapter` (محاكاة حساسات الشحن `US-35`).
- **Data Access Layer & Storage:** 5 Repositories + SQLite 3 مع معاملات ذرية (`BEGIN IMMEDIATE`) لمنع الحجز المتداخل + `Backup & Restore` حقيقي (`US-37`).
- **قرارات القسم 6.5 المعتمدة:**
  1. **مهلة الـ Check-in:** 15 دقيقة (`CHECKIN_GRACE_PERIOD_MINUTES = 15`).
  2. **التوقف التلقائي للشحن:** عند امتلاء البطارية 100% أو انتهاء وقت الحجز (أيهما أولاً).
  3. **توقيت الدفع:** بعد انتهاء الجلسة بناءً على الطاقة المستهلكة (`energyKWh × appliedRatePerKWh`).

---

## مصفوفة التحقق الكاملة للـ 40 User Story (Traceability Matrix)

| Story ID | الوصف | مكان التنفيذ والتحقق | الحالة |
| :---: | :--- | :--- | :---: |
| `US-01` | تسجيل سائق وإنشاء حساب | `POST /api/auth/register` + شاشة التسجيل في `/driver/` | ✅ |
| `US-02` | دخول آمن للسائق ومصادقة | `POST /api/auth/login` (PBKDF2 + JWT) | ✅ |
| `US-03` | دخول المشرف وصلاحيات الأدوار | `POST /api/auth/admin/login` + `/admin/` | ✅ |
| `US-04` | إدارة الملف الشخصي للسائق | `GET/PUT /api/driver/profile` + المزيد > تعديل الملف | ✅ |
| `US-05` | إدارة بيانات المركبات الكهربائية | `CRUD /api/driver/vehicles` + سياراتي | ✅ |
| `US-06` | إدارة وسيلة الدفع المحفوظة (Token) | `POST/DELETE /api/driver/payment-method` | ✅ |
| `US-07` | إنشاء وتعديل وأرشفة المحطات | `CRUD /api/admin/stations` + لوحة الأدمن | ✅ |
| `US-08` | تسجيل منافذ الشحن الفردية | `POST /api/admin/stations/:id/chargers` | ✅ |
| `US-09` | تحديث مواصفات وأسعار الشاحن | `PUT /api/admin/chargers/:id` | ✅ |
| `US-10` | إدارة حالة الشاحن (4 حالات) | `PATCH /api/admin/chargers/:id/status` | ✅ |
| `US-11` | الاحتفاظ بالسجل التاريخي للمحطات والشواحن | جدول `station_charger_history` + `GET /api/admin/history` | ✅ |
| `US-12` | البحث عن المحطات القريبة | `GET /api/stations/search` + خريطة الرياض التفاعلية | ✅ |
| `US-13` | فلترة حسب المسافة والمقبض والسعر والتوفر | فلاتر متقدمة واختصار "متوافق مع سيارتي" | ✅ |
| `US-14` | عرض تفاصيل المحطة والشواحن | `GET /api/stations/:id` + بطاقة تفاصيل المحطة | ✅ |
| `US-15` | عرض التوفر المباشر/المحاكى | `GET /api/chargers/:id/slots` + حالات لحظية | ✅ |
| `US-16` | حجز شاحن محدد لفترة زمنية | `POST /api/reservations` (Sequence Fig. 8) | ✅ |
| `US-17` | حجز الشاحن تلقائياً ومنع التداخل | معاملة SQLite `BEGIN IMMEDIATE` + اختبار تزامن | ✅ |
| `US-18` | تحرير الحجز عند تأخر السائق (15 دقيقة) | `BackgroundScheduler` + `POST /api/admin/reservations/expire-noshows` | ✅ |
| `US-19` | تعديل حجز قائم | `PUT /api/reservations/:id` + زر تعديل في حجوزاتي | ✅ |
| `US-20` | إلغاء حجز قائم وتحرير الشاحن | `POST /api/reservations/:id/cancel` | ✅ |
| `US-21` | Check-in وبدء جلسة الشحن | `POST /api/sessions/checkin` (برمز الحجز أو QR المنفذ) | ✅ |
| `US-22` | إنهاء جلسة الشحن تلقائياً | Scheduler + IoT Auto-Stop عند 100% أو نهاية الوقت | ✅ |
| `US-23` | حساب التكلفة من الطاقة المستهلكة | تثبيت `appliedRatePerKWh` وحساب `energyKWh × rate` | ✅ |
| `US-24` | إصدار تأكيد الحجز وإيصال الدفع الرقمي | `bookingCode` + `confirmationCode` + بطاقة الإيصال | ✅ |
| `US-25` | سجل الحجوزات والشحن للسائق | `GET /api/driver/history` + تبويب السجل والإيصالات | ✅ |
| `US-26` | إحصائيات لوحة الإدارة | `GET /api/admin/dashboard` + تبويب النظرة العامة | ✅ |
| `US-27` | مراقبة نسب الإشغال والاستغلال | `GET /api/admin/analytics/utilization` | ✅ |
| `US-28` | تتبع اتجاهات الحجز والإلغاء | `GET /api/admin/analytics/trends` + رسم بياني | ✅ |
| `US-29` | إدارة حسابات السائقين من لوحة الأدمن | `GET /api/admin/drivers` + إيقاف/تفعيل | ✅ |
| `US-30` | إدارة الشواحن المبلّغ عنها وخارج الخدمة | `GET /api/admin/chargers/flagged` + إعادة للخدمة | ✅ |
| `US-31` | تقارير الاستخدام والإيرادات اليومية | `GET /api/admin/reports?period=daily` + CSV | ✅ |
| `US-32` | تقارير الاستخدام والإيرادات الأسبوعية | `GET /api/admin/reports?period=weekly` + CSV | ✅ |
| `US-33` | تقارير الاستخدام والإيرادات الشهرية | `GET /api/admin/reports?period=monthly` + CSV | ✅ |
| `US-34` | تحليل نسب استغلال المحطات والشواحن | جداول وأشرطة الاستغلال لكل محطة ومنفذ | ✅ |
| `US-35` | تكامل محاكي حساسات IoT | `POST /api/iot/telemetry` + لوحة محاكي IoT | ✅ |
| `US-36` | التحقق من البيانات وقيود السلامة | `validators.py` + قيود `CHECK/FK/UNIQUE` بقاعدة البيانات | ✅ |
| `US-37` | النسخ الاحتياطي والاستعادة | `POST /api/admin/backups` + استعادة فورية مع نسخة أمان | ✅ |
| `US-38` | صلاحيات الأدوار الآمنة (RBAC) | فصل كامل بين `DRIVER` و `ADMIN` + فحص ملكية البيانات | ✅ |
| `US-39` | قابلية التوسع لإدارة المحطات والشواحن والسائقين | فهارس DB + Pagination + بنية Stateless API | ✅ |
| `US-40` | اختبار تدفقات الحجز والشحن والإدارة | `tests/test_workflows.py` (اختبارات آلية شاملة) | ✅ |
