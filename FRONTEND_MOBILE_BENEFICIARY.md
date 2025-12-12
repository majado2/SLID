# تعليمات لمبرمج الجوال (React Native + Expo) — قسم Beneficiary

## نظرة عامة
- الـAPI: FastAPI، التوثيق على `/docs`.
- OTP تجريبي ثابت: `0000` (لا حاجة لخدمة إرسال).
- لا يوجد JWT حقيقي، التوكن يعاد كنص تجريبي ويمكن حفظه في حالة التطبيق.
- CORS مفتوح، يمكنك استدعاء الـAPI مباشرة من التطبيق أثناء التطوير.

## المسارات الأساسية
- تسجيل الدخول (OTP):
  - `POST /api/auth/login`
  - body: `{ "national_id": "1234567890", "otp": "0000" }`
  - response: `{ "access_token": "...", "token_type": "bearer", "expires_at": "..." }`
- حالة/توثيق الهوية المكانية:
  - `GET /api/location/verify-status?national_id=...`
  - `POST /api/location/verify` (تفعيل وتسجيل أول إحداثيات)
  - `PUT /api/location/update` (تعديل الإحداثيات أو حالة التفعيل)
- بيانات المستفيد:
  - `GET /api/users/{national_id}`
- سجلات التتبع:
  - `GET /api/tracking/logs?national_id=...`

## تدفق الشاشات المقترح
1) شاشة تسجيل الدخول (OTP ثابت 0000).
2) شاشة رئيسية:
   - جلب حالة التفعيل عبر `verify-status`.
   - زر لطلب التفعيل إذا غير مفعّل → يرسل `location/verify` مع إحداثيات GPS.
3) شاشة توثيق الهوية المكانية:
   - عرض بيانات المستفيد `GET /api/users/{national_id}`.
   - إرسال `POST /api/location/verify` مع الإحداثيات (من GPS).
4) شاشة إدارة الهوية المكانية:
   - تعديل الإحداثيات/التفعيل عبر `PUT /api/location/update`.
5) شاشة السجلات:
   - `GET /api/tracking/logs` لعرض الطلبات التي شملته والسجلات.

## شكل الطلبات/الاستجابات (أمثلة)
- `POST /api/auth/login`
```json
{ "national_id": "1234567890", "otp": "0000" }
```
- `POST /api/location/verify`
```json
{
  "national_id": "1234567890",
  "latitude": 24.7,
  "longitude": 46.67,
  "accuracy_m": 5,
  "altitude_m": 612
}
```
- `PUT /api/location/update`
```json
{
  "national_id": "1234567890",
  "latitude": 24.71,
  "longitude": 46.68,
  "accuracy_m": 4,
  "altitude_m": 610,
  "location_verification": "active"
}
```
- `GET /api/tracking/logs?national_id=1234567890`
```json
[
  {
    "id": 1,
    "tracking_request_id": 1,
    "latitude": 24.7,
    "longitude": 46.67,
    "accuracy_m": 5,
    "altitude_m": 612,
    "captured_at": "2025-01-01T12:00:00Z",
    "beneficiary_id": 1
  }
]
```

## مثال استهلاك سريع (React Native + Expo)
```js
import axios from 'axios';

const API = 'http://127.0.0.1:8000';

export async function login(nationalId) {
  const { data } = await axios.post(`${API}/api/auth/login`, {
    national_id: nationalId,
    otp: '0000',
  });
  return data.access_token;
}

export async function getVerifyStatus(nationalId) {
  const { data } = await axios.get(`${API}/api/location/verify-status`, {
    params: { national_id: nationalId },
  });
  return data;
}

export async function verifyLocation(nationalId, coords) {
  const payload = {
    national_id: nationalId,
    latitude: coords.latitude,
    longitude: coords.longitude,
    accuracy_m: coords.accuracy,
    altitude_m: coords.altitude,
  };
  const { data } = await axios.post(`${API}/api/location/verify`, payload);
  return data;
}
```

## ملاحظات تنفيذية
- GPS: استخدم `expo-location` للحصول على الإحداثيات والـaccuracy والـaltitude.
- إدارة التوكن: يكفي حفظ `access_token` في state أو SecureStore لتجربة الـMVP.
- التعدد اللغوي: النصوص ثابتة هنا؛ يمكنك تجهيز i18n لاحقاً.
- عدم وجود JWT حقيقي: لا حاجة لإرسال Authorization حالياً، لكن أبقه جاهزاً في حال التبديل لاحقاً.
