# دليل سريع لمبرمج الجوال (React Native + Expo) — المستفيد Beneficiary

## المسارات الأساسية
- تسجيل الدخول (OTP ثابت 0000):
  - `POST /api/auth/login`
  - body: `{ "national_id": "<id>", "otp": "0000" }`
- حالة/توثيق الهوية المكانية:
  - `GET /api/location/verify-status?national_id=<id>`
  - `POST /api/location/verify` — تفعيل وتسجيل أول إحداثيات.
  - `PUT /api/location/update` — تحديث الإحداثيات أو حالة التفعيل.
- بيانات المستفيد:
  - `GET /api/users/{national_id}`
- سجلات التتبع:
  - `GET /api/tracking/logs?national_id=<id>`

## تدفق الشاشات المقترح
1) شاشة تسجيل الدخول (OTP ثابت 0000).
2) شاشة رئيسية:
   - جلب حالة التفعيل عبر `verify-status`.
   - زر طلب التفعيل → يرسل `location/verify` مع إحداثيات GPS (expo-location).
3) شاشة إدارة الهوية المكانية:
   - تعديل الإحداثيات/التفعيل عبر `PUT /api/location/update`.
4) شاشة السجلات:
   - عرض `GET /api/tracking/logs` للطلبات التي شملته وسجلاتها.

## أمثلة Payload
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

## مثال استهلاك (axios + Expo)
```js
import axios from 'axios';
const API = 'http://127.0.0.1:8000';

export async function login(nationalId) {
  const { data } = await axios.post(`${API}/api/auth/login`, { national_id: nationalId, otp: '0000' });
  return data.access_token;
}

export async function getVerifyStatus(nationalId) {
  const { data } = await axios.get(`${API}/api/location/verify-status`, { params: { national_id: nationalId } });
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
- GPS: استخدم `expo-location` للحصول على `latitude/longitude/accuracy/altitude`.
- التوكن تجريبي؛ خزّنه محلياً حسب الحاجة فقط. لا يوجد JWT حقيقي الآن.
- CORS مفتوح، يمكنك استدعاء الـAPI مباشرة أثناء التطوير.
