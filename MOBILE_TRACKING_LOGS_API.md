# إرسال سجلات التتبع من تطبيق الجوال

هذا الدليل يشرح كيفية إرسال إحداثيات المستفيد من تطبيق الموبايل إلى خادم SLID، إما عبر REST أو عبر WebSocket.

## عبر REST

- **المسار:** `POST /api/tracking-requests/{request_id}/logs`
- **المحتوى:** JSON
- **مثال طلب:**
  ```http
  POST /api/tracking-requests/4/logs
  Content-Type: application/json

  {
    "latitude": 24.7136,
    "longitude": 46.6753,
    "accuracy_m": 5,
    "altitude_m": 612,
    "captured_at": "2025-12-02T12:00:00Z"
  }
  ```
- **استجابة النجاح (200):**
  ```json
  {
    "id": 17,
    "tracking_request_id": 4,
    "latitude": 24.7136,
    "longitude": 46.6753,
    "accuracy_m": 5.0,
    "altitude_m": 612.0,
    "captured_at": "2025-12-02T12:00:00Z",
    "beneficiary_id": 2
  }
  ```
- الملاحظات:
  - `request_id` يجب أن يكون طلب تتبع قائم وحالته `new` أو `in_progress`.
  - `captured_at` بتوقيت UTC (ISO 8601).
  - في حال فشل الإدخال ستأتي استجابة 400 مع تفاصيل الخطأ.

## عبر WebSocket (مفضل للبث الحي)

- **المسار:** `ws://<host>/ws/tracking-requests/{request_id}` أو `wss://` للبيئة المؤمنة.
- بعد الاتصال ستصلك رسالة `init` تحتوي الطلب والسجلات الحالية.
- لإرسال إحداثيات جديدة، أرسل JSON بالصيغة:
  ```json
  {
    "event": "location_update",
    "data": {
      "latitude": 24.7136,
      "longitude": 46.6753,
      "accuracy_m": 5,
      "altitude_m": 612,
      "captured_at": "2025-12-02T12:00:00Z"
    }
  }
  ```
- استجابات متوقعة:
  - `ack`: تأكيد مع نسخة السجل الذي تم تخزينه.
  - `log_added`: بث إلى جميع المشتركين بنفس البيانات.
  - `error`: إذا كان هناك خطأ في الحقول أو في قاعدة البيانات (مثل عدم وجود الطلب).

## التحقق السريع (للمطور)

1) تأكد أن هناك طلب تتبع صالح (مثلاً ID=4) عبر:
```
GET /api/tracking-requests
```
2) جرّب REST بإرسال سجل كما في المثال أعلاه. إن عاد 200 فالمسار يعمل.
3) جرّب WebSocket: افتح اتصال على `/ws/tracking-requests/4`، تأكد من استقبال `init`، ثم أرسل `location_update` وتأكد من وصول `ack` و`log_added`.

## أخطاء شائعة

- 400 مع رسالة `Insert tracking log error`: عادة بسبب غياب جدول `tracking_logs` أو عدم تطابق الأعمدة. تأكد من وجود الجدول وفق سكيمة المشروع.
- 404: `request_id` غير موجود أو الطلب مغلق (`done`/`rejected`).
- لا يصل `ack` في WebSocket: تأكد أنك ترسل `event: "location_update"` وأن الحقول رقمية وصحيحة.
