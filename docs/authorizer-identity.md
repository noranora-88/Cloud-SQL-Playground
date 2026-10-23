# ข้อตกลงตัวตนผู้ใช้ที่ Authorizer ส่งให้ Provisioning Lambda

เอกสารนี้ตอบ Issue #9 ประกอบจากโค้ดใน `lambdas/authorizer/app.py` และ `lambdas/shared/auth_utils.py` บน `main`
รูปแบบของ event **ยืนยันแล้วจาก CloudWatch Logs** ของ `test-infra-lambda` (เรียก `GET /session` ผ่าน API Gateway
เมื่อ 30 ก.ย. 2026 เวลา 17:48 น. ตามที่ผู้ดูแล Infra แนบใน PR #18) ตัวอย่างด้านล่างเป็นแบบย่อ ใช้ค่าทดสอบ
ส่วนตัวอย่าง `POST /session` ประกอบจากรูปแบบเดียวกัน ยังไม่ได้จับจากการเรียกจริง

## 1. รูปแบบ `user_id`

- hex ตัวพิมพ์เล็ก 12 ตัว เช่น `0123456789ab` (สร้างด้วย `uuid4().hex[:12]` ตอน seed ผู้ใช้)
- `db.validate_user_id` ปฏิเสธค่าที่ไม่ตรง `[0-9a-f]{12}` ด้วย `ValueError`
- ค่านี้คือ claim `sub` ใน JWT และตรงกับ `user_id` ที่ `POST /auth/login` ตอบกลับ

## 2. Event ที่ Provisioning Lambda ได้รับหลังผ่าน Authorizer

API Gateway HTTP API (Lambda authorizer แบบ simple response) ส่งต่อเข้า Lambda โดยตรง ไม่ผ่าน ALB
ตัวตนอยู่ที่ `requestContext.authorizer.lambda`:

```json
{
  "version": "2.0",
  "routeKey": "POST /session",
  "rawPath": "/session",
  "headers": {
    "authorization": "Bearer <JWT>",
    "content-type": "application/json"
  },
  "requestContext": {
    "http": { "method": "POST", "path": "/session" },
    "authorizer": {
      "lambda": {
        "user_id": "0123456789ab",
        "email": "student1@test.com",
        "role": "student"
      }
    }
  },
  "body": "{}"
}
```

สิ่งที่ยืนยันจาก event จริง:
- `requestContext.authorizer.lambda` มี key `user_id`, `email`, `role` และไม่มี `requestContext.authorizer.jwt`
- event จริงมี field เพิ่มจากตัวอย่างนี้ เช่น `rawQueryString`, `queryStringParameters`, `isBase64Encoded`,
  `requestContext.accountId`, `apiId`, `domainName`, `requestId`, `stage` (`$default`), `time`
  และ header จาก proxy (`x-forwarded-for` ฯลฯ) ตัวอย่างข้างบนตัดออกให้สั้น
- คำขอ `GET` ไม่มี key `body`

## 3. ตำแหน่งที่ handler อ่าน `user_id` และการกันปลอม

- อ่านจาก `requestContext.authorizer.lambda.user_id` เท่านั้น
- ห้ามอ่านจาก query string, header `x-user-id`, body หรือ field อื่นของ event
- Authorizer อ่านเฉพาะ header `Authorization` และไม่ใช้ `x-user-id`
  (`docs/security-test-results.md` มีเทสต์ปลอม `x-user-id` ด้วย token ที่ถูกต้อง ได้ `user_id` ของเจ้าของ token กลับมา)
- Provisioning เรียก `db.validate_user_id(user_id)` ก่อนสร้าง database/role ทุกครั้ง (ผ่าน `db.tenant_name`)

> **สถานะตามโค้ดปัจจุบัน:** router `app.py` เรียก `get_authenticated_user_id(event)` จาก
> `lambdas/shared/auth.py` ก่อนส่ง request ต่อ แล้วส่ง `/session` ให้ `lambdas/session/lambda_function.py`
> ซึ่งมีฟังก์ชัน `extract_user_id()` ของตัวเอง อ่านจาก `requestContext.authorizer.lambda.user_id` ก่อน
> และถอด `Authorization: Bearer` เองเป็นทางสำรอง (ใช้กับ `POST /upload-url` ที่ไม่มี Authorizer บน Gateway
> ดู `docs/api.md`) ไฟล์ `lambdas/session/handler.py` เดิมไม่มีใครเรียกใช้ จึงลบออกแล้ว
> `lambdas/provisioning/app.py` ใช้เฉพาะ Lambda ทดสอบ `lab/provisioning_lab.py` และรับ `user_id`
> เป็นพารามิเตอร์ของ `handle_playground_action(user_id, method)` ไม่ได้ดึงจาก event เอง

## 4. กรณีไม่มี token หรือ token ไม่ถูกต้อง

Authorizer ตอบ `{"isAuthorized": false}` แล้ว API Gateway ตอบกลับเอง Lambda ปลายทางไม่ถูกเรียก

| กรณี | ผลที่คาด | หลักฐาน |
|---|---|---|
| ไม่มี header `Authorization` | 401 | ยิงจริงผ่าน API Gateway แล้ว (`GET /session` ได้ 401) |
| token เสีย / หมดอายุ / คนละ key / `alg=none` | 403 | ทดสอบเรียก Authorizer ตรง ยังไม่ได้ยืนยันผ่าน API Gateway |

## หมายเหตุ

- ตัวอย่างนี้ใช้ค่าทดสอบ (`0123456789ab`, `student1@test.com`) ไม่มี token หรือ secret จริง
- `docs/login-sequence.md` แก้ให้ตรงกับที่ deploy จริง (API Gateway ไปที่ `test-infra-lambda` โดยตรง ไม่มี ALB) แล้วใน PR #19
