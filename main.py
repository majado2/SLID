from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Sequence

from fastapi import FastAPI, HTTPException
from fastapi import WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

# Database connection placeholders (not used in this in-memory MVP)
DB_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": "",
    "database": "slid",
}


def _get_db_connection():
    """
    إنشاء اتصال MySQL عند الحاجة. إذا لم يتوفر mysql-connector، سيرفع خطأ واضح.
    """
    try:
        import mysql.connector
    except Exception as exc:  # pragma: no cover - غياب السائق في بيئة التطوير
        raise HTTPException(
            status_code=500,
            detail=f"MySQL connector not installed: {exc}",
        )
    try:
        return mysql.connector.connect(
            host=DB_CONFIG["host"],
            user=DB_CONFIG["user"],
            password=DB_CONFIG["password"],
            database=DB_CONFIG["database"],
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"DB connection error: {exc}")


def _hash_password(raw: str) -> str:
    """تشفير بسيط (SHA-256) لكلمة المرور قبل التخزين."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _column_exists(table: str, column: str) -> bool:
    """التحقق من وجود عمود في جدول لتفادي أعطال الإحصاءات."""
    conn = _get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT COUNT(*)
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s AND COLUMN_NAME=%s
            """,
            (DB_CONFIG["database"], table, column),
        )
        return (cur.fetchone() or [0])[0] > 0
    finally:
        cur.close()
        conn.close()

app = FastAPI(
    title="SLID API",
    description="MVP توضيحي لخدمة SLID مع توثيق OpenAPI",
    version="0.1.0",
    openapi_tags=[
        {"name": "Auth", "description": "تسجيل الدخول للمستفيد (OTP ثابت 0000)"},
        {"name": "Beneficiary", "description": "إدارة بيانات المستفيد والهوية المكانية"},
        {"name": "TrackingRequests", "description": "إدارة طلبات وسجلات التتبع المكاني للجهات + دخول/خروج المستخدمين الحكوميين + الإحصاءات"},
    ],
)

# السماح بالطلبات من أي مصدر (CORS مفتوح للـMVP)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# بذرة بيانات للمستفيدين عند الإقلاع إذا كانت قاعدة البيانات فارغة
def _seed_beneficiaries_if_empty():
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT COUNT(*) AS c FROM beneficiaries")
        count = cur.fetchone().get("c", 0)
        if count == 0:
            cur.execute(
                """
                INSERT INTO beneficiaries
                (name, mobile, national_id, password_hash, latitude, longitude, accuracy_m, altitude_m, location_verification, created_at, updated_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW(),NOW())
                """,
                (
                    "Test User",
                    "0500000000",
                    "1234567890",
                    _hash_password("password"),
                    24.7136,
                    46.6753,
                    5.0,
                    612.0,
                    LocationStatus.active.value,
                ),
            )
            conn.commit()
    finally:
        cur.close()
        conn.close()


@app.on_event("startup")
def on_startup_seed():
    # إذا كانت قاعدة البيانات معدة وجداولها جاهزة، سنضيف سجل تجريبي عند الفراغ
    try:
        _seed_beneficiaries_if_empty()
    except Exception:
        # نتجاهل الخطأ حتى لا يمنع إقلاع الـAPI، لكن يبقى بدون بيانات.
        pass


class LocationStatus(str, Enum):
    active = "active"
    inactive = "inactive"


class TrackingStatus(str, Enum):
    new = "new"
    in_progress = "in_progress"
    done = "done"
    rejected = "rejected"


class Beneficiary(BaseModel):
    id: int
    name: str
    mobile: str
    national_id: str
    password_hash: str = Field(default="hashed-password")  # تجريبي
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    accuracy_m: Optional[float] = None
    altitude_m: Optional[float] = None
    location_verification: LocationStatus = LocationStatus.inactive
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class BeneficiaryOut(BaseModel):
    id: int
    name: str
    mobile: str
    national_id: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    accuracy_m: Optional[float] = None
    altitude_m: Optional[float] = None
    location_verification: LocationStatus
    updated_at: datetime


class AuthorityUser(BaseModel):
    id: int
    name: str
    authority_id: int
    mobile: str
    password_hash: str
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Authority(BaseModel):
    id: int
    name: str
    logo: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class BeneficiaryCreate(BaseModel):
    name: str
    mobile: str
    national_id: str
    password: str = Field(default="password")
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    accuracy_m: Optional[float] = None
    altitude_m: Optional[float] = None
    location_verification: LocationStatus = LocationStatus.inactive


class BeneficiaryUpdate(BaseModel):
    name: Optional[str] = None
    mobile: Optional[str] = None
    password: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    accuracy_m: Optional[float] = None
    altitude_m: Optional[float] = None
    location_verification: Optional[LocationStatus] = None


class AuthorityAuthRequest(BaseModel):
    mobile: str
    password: str


class AuthorityAuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    authority_id: int
    user_id: int
    name: str


class BeneficiaryOption(BaseModel):
    id: int
    name: str
    national_id: str


class AuthorityOption(BaseModel):
    id: int
    name: str


class UserStats(BaseModel):
    total_users: int
    active_location_users: int
    inactive_location_users: int
    benefited_users: int
    not_benefited_users: int


class TrackingStats(BaseModel):
    total_requests: int
    requests_by_status: Dict[TrackingStatus, int]


class AuthorityStats(BaseModel):
    total_authorities: int


class DashboardStats(BaseModel):
    users: UserStats
    tracking: TrackingStats
    authorities: AuthorityStats


class TrackingRequestFull(BaseModel):
    request: TrackingRequestOut
    logs: List[TrackingLogOut]


class LocationVerifyRequest(BaseModel):
    national_id: str
    latitude: float
    longitude: float
    accuracy_m: Optional[float] = None
    altitude_m: Optional[float] = None


class LocationUpdateRequest(LocationVerifyRequest):
    location_verification: Optional[LocationStatus] = None


class LocationConsentRequest(BaseModel):
    latitude: float
    longitude: float
    accuracy_m: Optional[float] = None
    altitude_m: Optional[float] = None


class LocationStatusResponse(BaseModel):
    national_id: str
    location_verification: LocationStatus
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    accuracy_m: Optional[float] = None
    altitude_m: Optional[float] = None
    updated_at: datetime


class AuthLoginRequest(BaseModel):
    national_id: str
    otp: str = Field(..., description="OTP تجريبي ثابت: 0000")


class AuthLoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime


class TrackingRequestCreate(BaseModel):
    beneficiary_id: int
    authority_id: int
    channel: str = Field(..., pattern="^(API|SMS)$")


class TrackingRequestOut(BaseModel):
    id: int
    requester_id: int
    beneficiary_id: int
    authority_id: int
    channel: str
    status: TrackingStatus
    created_at: datetime
    expires_at: Optional[datetime] = None
    approved_at: Optional[datetime] = None


class TrackingLogCreate(BaseModel):
    latitude: float
    longitude: float
    accuracy_m: Optional[float] = None
    altitude_m: Optional[float] = None
    captured_at: datetime


class TrackingLogOut(TrackingLogCreate):
    id: int
    tracking_request_id: int


class TrackingStatusUpdate(BaseModel):
    status: TrackingStatus


class TrackingRequestWithAuthority(BaseModel):
    id: int
    beneficiary_id: int
    beneficiary_name: Optional[str] = None
    beneficiary_national_id: Optional[str] = None
    authority_id: int
    authority_name: Optional[str] = None
    authority_logo: Optional[str] = None
    channel: str
    status: TrackingStatus
    created_at: datetime
    expires_at: Optional[datetime] = None
    approved_at: Optional[datetime] = None


class TrackingRequestFullDetails(BaseModel):
    request: TrackingRequestOut
    beneficiary_name: Optional[str] = None
    beneficiary_national_id: Optional[str] = None
    authority_name: Optional[str] = None
    authority_logo: Optional[str] = None
    logs: List[TrackingLogOut]


class SMSCreate(BaseModel):
    to: str
    message: str


class SMSOut(BaseModel):
    id: int
    to: str
    message: str
    status: str
    created_at: datetime


# In-memory stores (MVP)
# السلطات الافتراضية احتياطية إذا فشل الاتصال بقاعدة البيانات
authorities = {
    10: Authority(id=10, name="Interior", logo=None),
    11: Authority(id=11, name="Health", logo=None),
}
authority_users = {
    "0588888888": AuthorityUser(
        id=1,
        name="Gov User",
        authority_id=10,
        mobile="0588888888",
        password_hash="password",  # تجريبي
    ),
    "0530090265": AuthorityUser(
        id=2,
        name="Gov User 2",
        authority_id=11,
        mobile="0530090265",
        password_hash="123",  # كما طلبت
    )
}
tracking_requests = {}
tracking_logs = {}
_tracking_request_seq = 1
_tracking_log_seq = 1
_ws_connections: Dict[int, List[WebSocket]] = {}
WS_KEEPALIVE_SECONDS = 60
SMS_PENDING_STATUS = "pending"
SMS_SENT_STATUS = "sent"
CONSENT_BASE_URL = "https://slid-ksa.netlify.app/consent"


def _row_to_beneficiary(row: Dict) -> Beneficiary:
    return Beneficiary(
        id=row["id"],
        name=row["name"],
        mobile=row["mobile"],
        national_id=row["national_id"],
        password_hash=row.get("password_hash", "") or "",
        latitude=row.get("latitude"),
        longitude=row.get("longitude"),
        accuracy_m=row.get("accuracy_m"),
        altitude_m=row.get("altitude_m"),
        location_verification=LocationStatus(row["location_verification"]),
        created_at=row.get("created_at") or datetime.utcnow(),
        updated_at=row.get("updated_at") or datetime.utcnow(),
    )


def _fetch_beneficiary_by_national_id(national_id: str) -> Optional[Beneficiary]:
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT id, name, mobile, national_id, password_hash, latitude, longitude,
                   accuracy_m, altitude_m, location_verification, created_at, updated_at
            FROM beneficiaries
            WHERE national_id=%s
            """,
            (national_id,),
        )
        row = cur.fetchone()
        if not row:
            return None
        return _row_to_beneficiary(row)
    finally:
        cur.close()
        conn.close()


def _fetch_beneficiary_by_id(beneficiary_id: int) -> Optional[Beneficiary]:
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT id, name, mobile, national_id, password_hash, latitude, longitude,
                   accuracy_m, altitude_m, location_verification, created_at, updated_at
            FROM beneficiaries
            WHERE id=%s
            """,
            (beneficiary_id,),
        )
        row = cur.fetchone()
        if not row:
            return None
        return _row_to_beneficiary(row)
    finally:
        cur.close()
        conn.close()


# --------- Tracking Requests / Logs helpers (DB) ---------
def _row_to_tracking_request(row: Dict) -> TrackingRequestOut:
    return TrackingRequestOut(
        id=row["id"],
        requester_id=row.get("requester_id") or row["authority_id"],
        beneficiary_id=row["beneficiary_id"],
        authority_id=row["authority_id"],
        channel=row["channel"],
        status=TrackingStatus(row["status"]),
        created_at=row.get("created_at") or datetime.utcnow(),
        expires_at=row.get("expires_at"),
        approved_at=row.get("approved_at"),
    )


def _fetch_tracking_request(request_id: int) -> Optional[TrackingRequestOut]:
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT id, requester_id, beneficiary_id, authority_id, channel, status,
                   created_at, expires_at, approved_at
            FROM tracking_requests
            WHERE id=%s
            """,
            (request_id,),
        )
        row = cur.fetchone()
        if not row:
            return None
        return _row_to_tracking_request(row)
    finally:
        cur.close()
        conn.close()


def _list_tracking_requests_db() -> List[TrackingRequestOut]:
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT id, requester_id, beneficiary_id, authority_id, channel, status,
                   created_at, expires_at, approved_at
            FROM tracking_requests
            ORDER BY created_at DESC
            """
        )
        rows = cur.fetchall()
        return [_row_to_tracking_request(r) for r in rows]
    finally:
        cur.close()
        conn.close()


def _create_tracking_request_db(payload: TrackingRequestCreate) -> TrackingRequestOut:
    conn = _get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO tracking_requests
            (requester_id, beneficiary_id, authority_id, channel, status, created_at)
            VALUES (%s, %s, %s, %s, %s, NOW())
            """,
            (
                payload.authority_id,  # نعتبر الجهة هي مقدّم الطلب في هذا الـMVP
                payload.beneficiary_id,
                payload.authority_id,
                payload.channel,
                TrackingStatus.new.value,
            ),
        )
        conn.commit()
        new_id = cur.lastrowid
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=f"Insert tracking request error: {exc}")
    finally:
        cur.close()
        conn.close()
    tr = _fetch_tracking_request(new_id)
    if not tr:
        raise HTTPException(status_code=500, detail="Failed to fetch created tracking request")
    return tr


def _insert_tracking_log_db(
    request_id: int,
    payload: TrackingLogCreate,
    beneficiary_id: int,
) -> Dict:
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)

    def _same_val(a, b) -> bool:
        if a is None and b is None:
            return True
        if a is None or b is None:
            return False
        try:
            return abs(float(a) - float(b)) < 1e-6
        except Exception:
            return False

    try:
        # إذا كانت الإحداثيات مطابقة لآخر سجل، نحدّث وقت الالتقاط فقط
        cur.execute(
            """
            SELECT id, latitude, longitude, accuracy_m, altitude_m, captured_at
            FROM tracking_logs
            WHERE tracking_request_id=%s
            ORDER BY captured_at DESC
            LIMIT 1
            """,
            (request_id,),
        )
        last = cur.fetchone()
        if last and _same_val(last["latitude"], payload.latitude) and _same_val(last["longitude"], payload.longitude) and _same_val(last.get("accuracy_m"), payload.accuracy_m) and _same_val(last.get("altitude_m"), payload.altitude_m):
            cur.execute(
                "UPDATE tracking_logs SET captured_at=%s WHERE id=%s",
                (payload.captured_at, last["id"]),
            )
            conn.commit()
            return {
                "id": last["id"],
                "tracking_request_id": request_id,
                "latitude": float(payload.latitude),
                "longitude": float(payload.longitude),
                "accuracy_m": payload.accuracy_m,
                "altitude_m": payload.altitude_m,
                "captured_at": payload.captured_at,
                "beneficiary_id": beneficiary_id,
            }

        cur.execute(
            """
            INSERT INTO tracking_logs
            (tracking_request_id, latitude, longitude, accuracy_m, altitude_m, captured_at)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                request_id,
                payload.latitude,
                payload.longitude,
                payload.accuracy_m,
                payload.altitude_m,
                payload.captured_at,
            ),
        )
        conn.commit()
        log_id = cur.lastrowid
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=f"Insert tracking log error: {exc}")
    finally:
        cur.close()
        conn.close()
    return {
        "id": log_id,
        "tracking_request_id": request_id,
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "accuracy_m": payload.accuracy_m,
        "altitude_m": payload.altitude_m,
        "captured_at": payload.captured_at,
        "beneficiary_id": beneficiary_id,
    }


def _list_logs_by_request(request_id: int) -> List[Dict]:
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT id, tracking_request_id, latitude, longitude, accuracy_m, altitude_m, captured_at
            FROM tracking_logs
            WHERE tracking_request_id=%s
            ORDER BY captured_at DESC
            """,
            (request_id,),
        )
        rows = cur.fetchall()
        return [
            {
                "id": r["id"],
                "tracking_request_id": r["tracking_request_id"],
                "latitude": r["latitude"],
                "longitude": r["longitude"],
                "accuracy_m": r.get("accuracy_m"),
                "altitude_m": r.get("altitude_m"),
                "captured_at": r["captured_at"],
            }
            for r in rows
        ]
    finally:
        cur.close()
        conn.close()


def _list_tracking_requests_for_beneficiary(beneficiary_id: int) -> List[TrackingRequestWithAuthority]:
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT
                tr.id, tr.beneficiary_id, tr.authority_id, tr.channel, tr.status,
                tr.created_at, tr.expires_at, tr.approved_at,
                a.name AS authority_name, a.logo AS authority_logo
            FROM tracking_requests tr
            LEFT JOIN authorities a ON a.id = tr.authority_id
            WHERE tr.beneficiary_id=%s
            ORDER BY tr.created_at DESC
            """,
            (beneficiary_id,),
        )
        rows = cur.fetchall()
        return [
            TrackingRequestWithAuthority(
                id=r["id"],
                beneficiary_id=r["beneficiary_id"],
                authority_id=r["authority_id"],
                authority_name=r.get("authority_name"),
                authority_logo=r.get("authority_logo"),
                channel=r["channel"],
                status=TrackingStatus(r["status"]),
                created_at=r.get("created_at") or datetime.utcnow(),
                expires_at=r.get("expires_at"),
                approved_at=r.get("approved_at"),
            )
            for r in rows
        ]
    finally:
        cur.close()
        conn.close()


def _insert_sms_message(payload: SMSCreate) -> SMSOut:
    conn = _get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO sms_messages (to_number, message, status, created_at)
            VALUES (%s, %s, %s, NOW())
            """,
            (payload.to, payload.message, SMS_PENDING_STATUS),
        )
        conn.commit()
        sms_id = cur.lastrowid
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=f"Insert SMS error: {exc}")
    finally:
        cur.close()
        conn.close()
    return _fetch_sms_by_id(sms_id)


def _compose_consent_link(request_id: int, national_id: str) -> str:
    return f"{CONSENT_BASE_URL}?request_id={request_id}&national_id={national_id}"


def _compose_consent_sms_message(request_id: int, national_id: str) -> str:
    today = datetime.utcnow().date().isoformat()
    code = f"SL{request_id}"
    link = _compose_consent_link(request_id, national_id)
    return (
        f"وردنا بلاغكم رقم ({code}) عبر منصة أبشر،\n\n"
        "ونأمل منكم الدخول فورا عبر الرابط التالي\n\n"
        "والسماح بتحديد موقعكم الجغرافي لتسريع\n\n"
        "وصول فرق الطوارئ في أسرع وقت ممكن:\n"
        f"{today}\n"
        f"{link}\n"
        "مع تمنياتنا لكم بالسلامة"
    )


def _queue_sms_for_request(tr: TrackingRequestOut):
    """ينشئ رسالة SMS pending تحتوي رابط القبول للمستفيد."""
    try:
        b = _fetch_beneficiary_by_id(tr.beneficiary_id)
        if not b:
            return
        sms_body = _compose_consent_sms_message(tr.id, b.national_id)
        _insert_sms_message(SMSCreate(to=b.mobile, message=sms_body))
    except Exception:
        # لا نمنع إنشاء الطلب إذا فشل إدراج الـSMS (جدول ناقص مثلاً)
        pass


def _fetch_sms_by_id(sms_id: int) -> SMSOut:
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT id, to_number, message, status, created_at
            FROM sms_messages
            WHERE id=%s
            """,
            (sms_id,),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="SMS not found")
        return SMSOut(
            id=row["id"],
            to=row["to_number"],
            message=row["message"],
            status=row["status"],
            created_at=row.get("created_at") or datetime.utcnow(),
        )
    finally:
        cur.close()
        conn.close()


def _fetch_pending_sms() -> Optional[SMSOut]:
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT id, to_number, message, status, created_at
            FROM sms_messages
            WHERE status=%s
            ORDER BY created_at ASC
            LIMIT 1
            """,
            (SMS_PENDING_STATUS,),
        )
        row = cur.fetchone()
        if not row:
            return None
        return SMSOut(
            id=row["id"],
            to=row["to_number"],
            message=row["message"],
            status=row["status"],
            created_at=row.get("created_at") or datetime.utcnow(),
        )
    finally:
        cur.close()
        conn.close()


def _mark_sms_sent(sms_id: int):
    conn = _get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE sms_messages SET status=%s WHERE id=%s",
            (SMS_SENT_STATUS, sms_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="SMS not found")
        conn.commit()
    except HTTPException:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=f"Update SMS error: {exc}")
    finally:
        cur.close()
        conn.close()


def _list_tracking_requests_with_details() -> List[TrackingRequestWithAuthority]:
    """
    إرجاع الطلبات مع اسم المستفيد، هويته الوطنية، واسم/شعار الجهة لعرضها في الواجهة.
    """
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT
                tr.id,
                tr.beneficiary_id,
                b.name AS beneficiary_name,
                b.national_id AS beneficiary_national_id,
                tr.authority_id,
                a.name AS authority_name,
                a.logo AS authority_logo,
                tr.channel,
                tr.status,
                tr.created_at,
                tr.expires_at,
                tr.approved_at
            FROM tracking_requests tr
            LEFT JOIN beneficiaries b ON b.id = tr.beneficiary_id
            LEFT JOIN authorities a ON a.id = tr.authority_id
            ORDER BY tr.created_at DESC
            """
        )
        rows = cur.fetchall()
        return [
            TrackingRequestWithAuthority(
                id=r["id"],
                beneficiary_id=r["beneficiary_id"],
                beneficiary_name=r.get("beneficiary_name"),
                beneficiary_national_id=r.get("beneficiary_national_id"),
                authority_id=r["authority_id"],
                authority_name=r.get("authority_name"),
                authority_logo=r.get("authority_logo"),
                channel=r["channel"],
                status=TrackingStatus(r["status"]),
                created_at=r.get("created_at") or datetime.utcnow(),
                expires_at=r.get("expires_at"),
                approved_at=r.get("approved_at"),
            )
            for r in rows
        ]
    finally:
        cur.close()
        conn.close()


def _set_tracking_status(request_id: int, status: TrackingStatus):
    conn = _get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE tracking_requests SET status=%s WHERE id=%s",
            (status.value, request_id),
        )
        conn.commit()
    finally:
        cur.close()
        conn.close()


async def _broadcast_request_status(request_id: int, status: TrackingStatus):
    if request_id not in _ws_connections:
        return
    for ws in list(_ws_connections[request_id]):
        try:
            await ws.send_json({"event": "request_updated", "status": status.value})
        except Exception:
            _ws_connections[request_id].remove(ws)


def _require_beneficiary(national_id: str) -> Beneficiary:
    b = _fetch_beneficiary_by_national_id(national_id)
    if not b:
        raise HTTPException(status_code=404, detail="Beneficiary not found")
    return b


def _require_beneficiary_by_id(beneficiary_id: int) -> Beneficiary:
    b = _fetch_beneficiary_by_id(beneficiary_id)
    if not b:
        raise HTTPException(status_code=404, detail="Beneficiary not found")
    return b


async def _broadcast_log(request_id: int, log: Dict):
    if request_id not in _ws_connections:
        return
    for ws in list(_ws_connections[request_id]):
        try:
            # jsonable_encoder يحول Decimal وأنواع غير قابلة للتسلسل
            await ws.send_json({"event": "log_added", "data": jsonable_encoder(log)})
        except Exception:
            # drop broken connections
            _ws_connections[request_id].remove(ws)


def _require_authority_user(mobile: str, password: str) -> AuthorityUser:
    user = authority_users.get(mobile)
    if not user or user.password_hash != password:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return user


def _compute_dashboard_stats() -> DashboardStats:
    # إحصاءات المستفيدين من قاعدة البيانات
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        """
        SELECT
            COUNT(*) AS total,
            SUM(location_verification = 'active') AS active_count,
            SUM(location_verification = 'inactive') AS inactive_count
        FROM beneficiaries
        """
    )
    row = cur.fetchone() or {"total": 0, "active_count": 0, "inactive_count": 0}
    total_users = row["total"] or 0
    active_users = row["active_count"] or 0
    inactive_users = row["inactive_count"] or 0

    # المستفيدون الذين لديهم سجلات تتبع (مع التحقق من العمود قبل الاستعلام)
    benefited_ids = set()
    if _column_exists("tracking_requests", "beneficiary_id"):
        try:
            cur.execute(
                """
                SELECT DISTINCT tr.beneficiary_id
                FROM tracking_logs tl
                INNER JOIN tracking_requests tr ON tr.id = tl.tracking_request_id
                WHERE tr.beneficiary_id IS NOT NULL
                """
            )
            benefited_ids = {r["beneficiary_id"] for r in cur.fetchall()}
        except Exception:
            benefited_ids = set()
    benefited_users = len(benefited_ids)
    not_benefited_users = max(total_users - benefited_users, 0)

    # إحصاءات الطلبات
    status_counts: Dict[TrackingStatus, int] = {status: 0 for status in TrackingStatus}
    cur.execute("SELECT status, COUNT(*) as c FROM tracking_requests GROUP BY status")
    for r in cur.fetchall():
        try:
            status_counts[TrackingStatus(r["status"])] = r["c"]
        except Exception:
            continue

    # احتساب الجهات من قاعدة البيانات فقط (لا fallback)
    authority_count = len(_load_authorities_from_db())

    cur.close()
    conn.close()

    return DashboardStats(
        users=UserStats(
            total_users=total_users,
            active_location_users=active_users,
            inactive_location_users=inactive_users,
            benefited_users=benefited_users,
            not_benefited_users=not_benefited_users,
        ),
        tracking=TrackingStats(
            total_requests=len(tracking_requests),
            requests_by_status=status_counts,
        ),
        authorities=AuthorityStats(total_authorities=authority_count),
    )


@app.post("/api/auth/login", tags=["Auth"], response_model=AuthLoginResponse)
def auth_login(payload: AuthLoginRequest):
    if payload.otp != "0000":
        raise HTTPException(status_code=401, detail="Invalid OTP")
    # لا يوجد تخزين للجلسة في هذا الـMVP؛ نرجع توكن شكلي
    now = datetime.utcnow()
    token = f"dummy-token-for-{payload.national_id}"
    return AuthLoginResponse(access_token=token, expires_at=now + timedelta(hours=1))


@app.post(
    "/api/authority/auth/login",
    tags=["TrackingRequests"],
    response_model=AuthorityAuthResponse,
    description="تسجيل دخول مستخدم حكومي باستخدام رقم الجوال وكلمة المرور (تجريبية).",
)
def authority_login(payload: AuthorityAuthRequest):
    user = _require_authority_user(payload.mobile, payload.password)
    now = datetime.utcnow()
    token = f"authority-token-{user.id}"
    return AuthorityAuthResponse(
        access_token=token,
        expires_at=now + timedelta(hours=2),
        authority_id=user.authority_id,
        user_id=user.id,
        name=user.name,
    )


@app.post(
    "/api/authority/auth/logout",
    tags=["TrackingRequests"],
    description="تسجيل خروج المستخدم الحكومي (شكلية في الـMVP، لا جلسات حقيقية).",
)
def authority_logout():
    return {"message": "logged out"}


@app.get("/api/users/{national_id}", tags=["Beneficiary"], response_model=BeneficiaryOut)
def get_user(national_id: str):
    return _require_beneficiary(national_id)


@app.post(
    "/api/location/verify",
    tags=["Beneficiary"],
    response_model=LocationStatusResponse,
    description="توثيق الهوية المكانية وتسجيل أول إحداثيات (OTP سابقًا تم التحقق منه).",
)
def verify_location(payload: LocationVerifyRequest):
    b = _require_beneficiary(payload.national_id)
    conn = _get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE beneficiaries
            SET latitude=%s, longitude=%s, accuracy_m=%s, altitude_m=%s,
                location_verification=%s, updated_at=NOW()
            WHERE national_id=%s
            """,
            (
                payload.latitude,
                payload.longitude,
                payload.accuracy_m,
                payload.altitude_m,
                LocationStatus.active.value,
                payload.national_id,
            ),
        )
        conn.commit()
    finally:
        cur.close()
        conn.close()
    b = _require_beneficiary(payload.national_id)
    return LocationStatusResponse(
        national_id=b.national_id,
        location_verification=b.location_verification,
        latitude=b.latitude,
        longitude=b.longitude,
        accuracy_m=b.accuracy_m,
        altitude_m=b.altitude_m,
        updated_at=b.updated_at,
    )


@app.get(
    "/api/location/verify-status",
    tags=["Beneficiary"],
    response_model=LocationStatusResponse,
)
def verify_status(national_id: str):
    b = _require_beneficiary(national_id)
    return LocationStatusResponse(
        national_id=b.national_id,
        location_verification=b.location_verification,
        latitude=b.latitude,
        longitude=b.longitude,
        accuracy_m=b.accuracy_m,
        altitude_m=b.altitude_m,
        updated_at=b.updated_at,
    )


@app.put(
    "/api/location/update",
    tags=["Beneficiary"],
    response_model=LocationStatusResponse,
    description="تعديل الإحداثيات أو حالة التفعيل المكانية.",
)
def update_location(payload: LocationUpdateRequest):
    b = _require_beneficiary(payload.national_id)
    new_status = payload.location_verification or b.location_verification
    conn = _get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE beneficiaries
            SET latitude=%s, longitude=%s, accuracy_m=%s, altitude_m=%s,
                location_verification=%s, updated_at=NOW()
            WHERE national_id=%s
            """,
            (
                payload.latitude,
                payload.longitude,
                payload.accuracy_m,
                payload.altitude_m,
                new_status.value,
                payload.national_id,
            ),
        )
        conn.commit()
    finally:
        cur.close()
        conn.close()
    b = _require_beneficiary(payload.national_id)
    return LocationStatusResponse(
        national_id=b.national_id,
        location_verification=b.location_verification,
        latitude=b.latitude,
        longitude=b.longitude,
        accuracy_m=b.accuracy_m,
        altitude_m=b.altitude_m,
        updated_at=b.updated_at,
    )


@app.post(
    "/api/location/consent/{national_id}",
    tags=["Beneficiary"],
    response_model=LocationStatusResponse,
    description="رابط مبسط يمنح فيه المستفيد موافقة التتبع ويرسل إحداثياته مرة واحدة.",
)
def location_consent(national_id: str, payload: LocationConsentRequest):
    b = _require_beneficiary(national_id)
    conn = _get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE beneficiaries
            SET latitude=%s, longitude=%s, accuracy_m=%s, altitude_m=%s,
                location_verification=%s, updated_at=NOW()
            WHERE national_id=%s
            """,
            (
                payload.latitude,
                payload.longitude,
                payload.accuracy_m,
                payload.altitude_m,
                LocationStatus.active.value,
                national_id,
            ),
        )
        conn.commit()
    finally:
        cur.close()
        conn.close()
    b = _require_beneficiary(national_id)
    return LocationStatusResponse(
        national_id=b.national_id,
        location_verification=b.location_verification,
        latitude=b.latitude,
        longitude=b.longitude,
        accuracy_m=b.accuracy_m,
        altitude_m=b.altitude_m,
        updated_at=b.updated_at,
    )


@app.get(
    "/api/tracking/logs",
    tags=["Beneficiary"],
    response_model=List[TrackingLogOut],
    description="عرض سجلات التتبع للمستفيد عبر جميع الطلبات.",
)
def get_tracking_logs(national_id: str):
    b = _require_beneficiary(national_id)
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT tl.id, tl.tracking_request_id, tl.latitude, tl.longitude,
                   tl.accuracy_m, tl.altitude_m, tl.captured_at
            FROM tracking_logs tl
            INNER JOIN tracking_requests tr ON tr.id = tl.tracking_request_id
            WHERE tr.beneficiary_id=%s
            ORDER BY tl.captured_at DESC
            """,
            (b.id,),
        )
        rows = cur.fetchall()
        return [
            {
                "id": r["id"],
                "tracking_request_id": r["tracking_request_id"],
                "latitude": r["latitude"],
                "longitude": r["longitude"],
                "accuracy_m": r.get("accuracy_m"),
                "altitude_m": r.get("altitude_m"),
                "captured_at": r["captured_at"],
                "beneficiary_id": b.id,
            }
            for r in rows
        ]
    finally:
        cur.close()
        conn.close()


@app.get(
    "/api/beneficiaries",
    tags=["TrackingRequests"],
    response_model=List[BeneficiaryOut],
    description="عرض جميع المستفيدين (واجهة الجهات).",
)
def list_beneficiaries():
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT id, name, mobile, national_id, latitude, longitude,
                   accuracy_m, altitude_m, location_verification, updated_at
            FROM beneficiaries
            """
        )
        rows = cur.fetchall()
        return [
            BeneficiaryOut(
                id=row["id"],
                name=row["name"],
                mobile=row["mobile"],
                national_id=row["national_id"],
                latitude=row.get("latitude"),
                longitude=row.get("longitude"),
                accuracy_m=row.get("accuracy_m"),
                altitude_m=row.get("altitude_m"),
                location_verification=LocationStatus(row["location_verification"]),
                updated_at=row.get("updated_at") or datetime.utcnow(),
            )
            for row in rows
        ]
    finally:
        cur.close()
        conn.close()


def _load_authorities_from_db() -> List[Authority]:
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id, name, logo, created_at FROM authorities")
        rows = cur.fetchall()
        return [
            Authority(
                id=row["id"],
                name=row["name"],
                logo=row.get("logo"),
                created_at=row.get("created_at") or datetime.utcnow(),
            )
            for row in rows
        ]
    finally:
        cur.close()
        conn.close()


@app.get(
    "/api/beneficiaries/options",
    tags=["TrackingRequests"],
    response_model=List[BeneficiaryOption],
    description="قائمة مختصرة بالمستفيدين (id + name + national_id) للاستخدام في القوائم المنسدلة.",
)
def list_beneficiary_options():
    conn = _get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id, name, national_id FROM beneficiaries")
        rows = cur.fetchall()
        return [
            BeneficiaryOption(id=row["id"], name=row["name"], national_id=row["national_id"])
            for row in rows
        ]
    finally:
        cur.close()
        conn.close()


@app.get(
    "/api/authorities",
    tags=["TrackingRequests"],
    response_model=List[AuthorityOption],
    description="عرض الجهات (id + name) للاستخدام في النماذج والقوائم.",
)
def list_authorities():
    auths = _load_authorities_from_db()
    return [AuthorityOption(id=a.id, name=a.name) for a in auths]


@app.post(
    "/api/beneficiaries",
    tags=["TrackingRequests"],
    response_model=BeneficiaryOut,
    description="إضافة مستفيد جديد (CRUD للمستفيدين).",
)
def create_beneficiary(payload: BeneficiaryCreate):
    conn = _get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO beneficiaries
            (name, mobile, national_id, password_hash, latitude, longitude, accuracy_m, altitude_m, location_verification, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())
            """,
            (
                payload.name,
                payload.mobile,
                payload.national_id,
                _hash_password(payload.password),
                payload.latitude,
                payload.longitude,
                payload.accuracy_m,
                payload.altitude_m,
                payload.location_verification,
            ),
        )
        conn.commit()
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=f"Insert error: {exc}")
    finally:
        cur.close()
        conn.close()
    return _require_beneficiary(payload.national_id)


@app.put(
    "/api/beneficiaries/{national_id}",
    tags=["TrackingRequests"],
    response_model=BeneficiaryOut,
    description="تعديل بيانات مستفيد (CRUD للمستفيدين).",
)
def update_beneficiary(national_id: str, payload: BeneficiaryUpdate):
    _require_beneficiary(national_id)
    fields = []
    values: List[Optional[object]] = []
    if payload.name is not None:
        fields.append("name=%s"); values.append(payload.name)
    if payload.mobile is not None:
        fields.append("mobile=%s"); values.append(payload.mobile)
    if payload.password is not None:
        fields.append("password_hash=%s"); values.append(_hash_password(payload.password))
    if payload.latitude is not None:
        fields.append("latitude=%s"); values.append(payload.latitude)
    if payload.longitude is not None:
        fields.append("longitude=%s"); values.append(payload.longitude)
    if payload.accuracy_m is not None:
        fields.append("accuracy_m=%s"); values.append(payload.accuracy_m)
    if payload.altitude_m is not None:
        fields.append("altitude_m=%s"); values.append(payload.altitude_m)
    if payload.location_verification is not None:
        fields.append("location_verification=%s"); values.append(payload.location_verification)
    if not fields:
        return _require_beneficiary(national_id)
    fields.append("updated_at=NOW()")
    query = f"UPDATE beneficiaries SET {', '.join(fields)} WHERE national_id=%s"
    values.append(national_id)
    conn = _get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute(query, tuple(values))
        conn.commit()
    except Exception as exc:
        conn.rollback()
        raise HTTPException(status_code=400, detail=f"Update error: {exc}")
    finally:
        cur.close()
        conn.close()
    return _require_beneficiary(national_id)


@app.get(
    "/api/beneficiaries/{beneficiary_id}/tracking-requests",
    tags=["TrackingRequests"],
    response_model=List[TrackingRequestWithAuthority],
    description="عرض طلبات التتبع الخاصة بمستفيد محدد (مع اسم وشعار الجهة).",
)
def beneficiary_tracking_requests(beneficiary_id: int):
    _require_beneficiary_by_id(beneficiary_id)
    return _list_tracking_requests_for_beneficiary(beneficiary_id)


@app.post(
    "/api/tracking-requests",
    tags=["TrackingRequests"],
    response_model=TrackingRequestOut,
    description="إنشاء طلب تتبع مكاني جديد (قناة API).",
)
def create_tracking_request(payload: TrackingRequestCreate):
    if payload.channel not in ("API", "SMS"):
        raise HTTPException(status_code=400, detail="Channel must be API or SMS")
    tr = _create_tracking_request_db(payload)
    if tr.channel == "SMS":
        _queue_sms_for_request(tr)
    return tr


@app.post(
    "/api/tracking-requests/sms",
    tags=["TrackingRequests"],
    response_model=TrackingRequestOut,
    description="إنشاء طلب تتبع مكاني عبر قناة SMS (محاكاة).",
)
def create_tracking_request_sms(payload: TrackingRequestCreate):
    payload.channel = "SMS"
    return create_tracking_request(payload)


@app.get(
    "/api/tracking-requests",
    tags=["TrackingRequests"],
    response_model=List[TrackingRequestWithAuthority],
    description="عرض جميع طلبات التتبع المكاني مع اسم المستفيد والجهة وشعارها.",
)
def list_tracking_requests():
    return _list_tracking_requests_with_details()


@app.get(
    "/api/tracking-requests/{request_id}",
    tags=["TrackingRequests"],
    response_model=TrackingRequestOut,
    description="عرض تفاصيل طلب تتبع مكاني مفرد.",
)
def get_tracking_request(request_id: int):
    tr = _fetch_tracking_request(request_id)
    if not tr:
        raise HTTPException(status_code=404, detail="Tracking request not found")
    return tr


@app.patch(
    "/api/tracking-requests/{request_id}/status",
    tags=["TrackingRequests"],
    response_model=TrackingRequestOut,
    description="تحديث حالة طلب تتبع (لوحة التحكم).",
)
async def update_tracking_request_status(request_id: int, payload: TrackingStatusUpdate):
    tr = _fetch_tracking_request(request_id)
    if not tr:
        raise HTTPException(status_code=404, detail="Tracking request not found")
    _set_tracking_status(request_id, payload.status)
    updated = _fetch_tracking_request(request_id)
    if not updated:
        raise HTTPException(status_code=500, detail="Failed to update status")
    await _broadcast_request_status(request_id, payload.status)
    return updated


@app.get(
    "/api/tracking-requests/{request_id}/logs",
    tags=["TrackingRequests"],
    response_model=List[TrackingLogOut],
    description="عرض جميع سجلات التتبع لطلب معيّن.",
)
def get_tracking_request_logs(request_id: int):
    tr = _fetch_tracking_request(request_id)
    if not tr:
        raise HTTPException(status_code=404, detail="Tracking request not found")
    return _list_logs_by_request(request_id)


@app.post(
    "/api/tracking-requests/{request_id}/logs",
    tags=["TrackingRequests"],
    response_model=TrackingLogOut,
    description="إضافة سجل تتبع جديد لطلب معيّن.",
)
def add_tracking_log(request_id: int, payload: TrackingLogCreate):
    tr = _fetch_tracking_request(request_id)
    if not tr:
        raise HTTPException(status_code=404, detail="Tracking request not found")
    log = _insert_tracking_log_db(request_id, payload, tr.beneficiary_id)
    asyncio.create_task(_broadcast_log(request_id, log))
    # بث تحديث الحالة إذا تغيّرت
    if tr.status == TrackingStatus.new:
        _set_tracking_status(request_id, TrackingStatus.in_progress)
        asyncio.create_task(_broadcast_request_status(request_id, TrackingStatus.in_progress))
    return log


@app.get(
    "/api/tracking-requests/{request_id}/full",
    tags=["TrackingRequests"],
    response_model=TrackingRequestFullDetails,
    description="عرض تفاصيل الطلب مع سجلاته في استجابة واحدة (يتضمن اسم الجهة والمستفيد).",
)
def get_tracking_request_full(request_id: int):
    tr = _fetch_tracking_request(request_id)
    if not tr:
        raise HTTPException(status_code=404, detail="Tracking request not found")
    logs = _list_logs_by_request(request_id)
    beneficiary = _fetch_beneficiary_by_id(tr.beneficiary_id)
    authority = None
    try:
        authority = next((a for a in _load_authorities_from_db() if a.id == tr.authority_id), None)
    except Exception:
        authority = None
    return TrackingRequestFullDetails(
        request=tr,
        beneficiary_name=beneficiary.name if beneficiary else None,
        beneficiary_national_id=beneficiary.national_id if beneficiary else None,
        authority_name=authority.name if authority else None,
        authority_logo=authority.logo if authority else None,
        logs=logs,
    )


@app.get(
    "/api/stats/dashboard",
    tags=["TrackingRequests"],
    response_model=DashboardStats,
    description="إحصاءات لوحة القيادة للمستفيدين والطلبات والجهات.",
)
def dashboard_stats():
    return _compute_dashboard_stats()


@app.post(
    "/sms",
    tags=["SMS"],
    response_model=SMSOut,
    description="إضافة رسالة SMS جديدة (حالتها pending).",
)
def create_sms(payload: SMSCreate):
    return _insert_sms_message(payload)


@app.get(
    "/sms/pending",
    tags=["SMS"],
    description="إرجاع أقدم رسالة بحالة pending لتطبيق الجوال.",
)
def get_pending_sms():
    sms = _fetch_pending_sms()
    return sms.dict() if sms else {}


@app.post(
    "/sms/{sms_id}/sent",
    tags=["SMS"],
    description="تحديث حالة الرسالة إلى sent بعد الإرسال من تطبيق الجوال.",
)
def mark_sms_sent(sms_id: int):
    _mark_sms_sent(sms_id)
    return {"status": "sent", "id": sms_id}


@app.websocket("/ws/tracking-requests/{request_id}")
async def tracking_request_ws(websocket: WebSocket, request_id: int):
    await websocket.accept()
    tr = _fetch_tracking_request(request_id)
    if not tr:
        await websocket.send_json({"event": "error", "message": "Tracking request not found"})
        await websocket.close()
        return
    if tr.status not in {TrackingStatus.new, TrackingStatus.in_progress}:
        await websocket.send_json({"event": "error", "message": "Tracking request is closed"})
        await websocket.close()
        return
    _ws_connections.setdefault(request_id, []).append(websocket)
    try:
        # إرسال الحالة الحالية
        await websocket.send_json(
            {
                "event": "init",
                "data": {
                    "request": jsonable_encoder(tr),
                    "logs": jsonable_encoder(_list_logs_by_request(request_id)),
                },
            }
        )
        while True:
            try:
                message = await asyncio.wait_for(websocket.receive_json(), timeout=WS_KEEPALIVE_SECONDS)
            except asyncio.TimeoutError:
                try:
                    await websocket.send_json({"event": "ping"})
                except Exception:
                    break
                continue
            except Exception:
                continue

            event_type = message.get("event")
            if event_type == "location_update":
                data = message.get("data", {})
                try:
                    payload = TrackingLogCreate(
                        latitude=float(data.get("latitude")),
                        longitude=float(data.get("longitude")),
                        accuracy_m=data.get("accuracy_m"),
                        altitude_m=data.get("altitude_m"),
                        captured_at=data.get("captured_at") or datetime.utcnow(),
                    )
                except Exception:
                    await websocket.send_json({"event": "error", "message": "Invalid location payload"})
                    continue
                try:
                    log = _insert_tracking_log_db(request_id, payload, tr.beneficiary_id)
                except HTTPException as exc:
                    await websocket.send_json({"event": "error", "message": exc.detail})
                    continue
                asyncio.create_task(_broadcast_log(request_id, log))
                # تحديث حالة الطلب إلى in_progress إذا كان جديداً
                if tr.status == TrackingStatus.new:
                    _set_tracking_status(request_id, TrackingStatus.in_progress)
                    tr = _fetch_tracking_request(request_id) or tr
                    asyncio.create_task(_broadcast_request_status(request_id, TrackingStatus.in_progress))
                await websocket.send_json({"event": "ack", "data": jsonable_encoder(log)})
            elif event_type == "stop":
                _set_tracking_status(request_id, TrackingStatus.done)
                asyncio.create_task(_broadcast_request_status(request_id, TrackingStatus.done))
                await websocket.send_json({"event": "request_updated", "status": TrackingStatus.done.value})
                await websocket.close()
                break
            else:
                # تجاهل الأحداث غير المعروفة
                await websocket.send_json({"event": "error", "message": "Unknown event"})

    except WebSocketDisconnect:
        pass
    finally:
        if request_id in _ws_connections and websocket in _ws_connections[request_id]:
            _ws_connections[request_id].remove(websocket)


@app.get("/", include_in_schema=False)
def root():
    return {"message": "SLID API MVP. اذهب إلى /docs لعرض التوثيق."}
