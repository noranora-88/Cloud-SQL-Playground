# P4-2: รันพิสูจน์ขอบเขตสิทธิ์ของฐานข้อมูลบน RDS (10 นาที)

**สถานะ: ยังไม่ได้รันบน RDS** ทุกผลลัพธ์ที่คาดไว้ด้านล่างมาจากการอ่านโค้ด (`lambdas/shared/db.py`,
`lambdas/query/handler.py`, `lambdas/provisioning/isolation_probe.py`) ไม่ใช่ผลรันจริง
Checklist P4-2 (Issue #18) ต้องเปิดค้างไว้จนกว่าจะมีผลรันจริงตามเอกสารนี้

## ทำไมต้องรัน

`DISALLOWED_PATTERN` ใน Router เป็น regex ที่ใช้ `\s+` คั่นคำ จึงถูกหลบได้ด้วย comment เช่น
`ALTER/**/ROLE` หรือ `SET/**/ROLE` ดังนั้น guard ใช้เป็นด่านป้องกันจริงไม่ได้ ด่านจริงคือสิทธิ์ใน PostgreSQL
ของ role `stu_<uid>` เมื่อคำสั่งถูกปฏิเสธโดยฐานข้อมูล Router จะตอบ **HTTP 400 พร้อม `code: "42501"`**
เมื่อถูกปฏิเสธโดย regex จะตอบ **HTTP 403** ข้อความ `Security check failed: ...` และไม่มี `code`

การรันเดิมของ DM-06 นับ HTTP 400 ทุกแบบเป็น PASS ซึ่งอาจซ่อนกรณีที่ฐานข้อมูลไม่ได้ป้องกันจริง
ตอนนี้ `tests/run_live_security.py` เข้มขึ้นแล้ว:

- DM-06 (ต้องใส่ `--public-schema-approved`): ส่ง `DROP SCHEMA public CASCADE`,
  `ALTER SCHEMA public RENAME TO p4_public`, `CREATE TABLE public.p4_probe (id integer)` ต้องได้ 400 + `42501`
  ทั้งสามคำสั่ง และหลังจากนั้นต้องยังเห็น schema `public` (`pg_namespace`), ตาราง `sec_marker` ของตัวเอง
  และ `SELECT 1` ยังใช้ได้ ถ้าคำสั่งใดถูก guard (403) ตอบ 400 รหัสอื่น หรือสำเร็จ (200) จะเป็น FAIL
- DM-07 (ไม่ทำลายอะไร รันโดยไม่ต้องขออนุมัติ): `SET/**/ROLE stu_<B>` และ
  `SET SESSION AUTHORIZATION 'stu_<B>'` ซึ่ง regex ไม่จับ ต้องได้ 400 + `42501`
- รายงานแต่ละคำสั่งบอกชั้นที่ปฏิเสธ: `layer db-privilege` (ฐานข้อมูล) / `layer guard` (regex) /
  `layer accepted` / `layer other`

## ก่อนเริ่ม (ต้องทำโดย 607space หรือผู้มีสิทธิ์ AWS เท่านั้น)

1. เปิด RDS instance (ตอนนี้ STOPPED) และรอจน `available` ห้ามเปลี่ยนค่าอื่นของ AWS
2. มีบัญชีเดโมว่าง 2 บัญชี (A และ B) ที่ไม่มี playground (`GET /session` ต้องได้ 404) ห้ามใช้บัญชีที่มีข้อมูลจริง
3. ยืนยันว่า Router ที่ deploy อยู่ build จาก `main` ล่าสุด (มีข้อความ error ที่ส่ง `code` กลับมา)

## ขั้นที่ 1: รัน live suite (ประมาณ 1 นาที ไม่รวมตั้งค่า)

```powershell
$env:SEC_EMAIL_A = '<demo account A>';  $env:SEC_PASSWORD_A = '<password>'
$env:SEC_EMAIL_B = '<demo account B>';  $env:SEC_PASSWORD_B = '<password>'
python tests/run_live_security.py --base-url https://<api-id>.execute-api.us-east-1.amazonaws.com --run --public-schema-approved
```

รอให้ได้ PASS สำหรับ DM-06 และ DM-07 ตัวเลขทั้งหมดอยู่ในตารางท้ายผลรัน (BLOCKED ไม่ใช่ PASS)
เก็บ output ทั้งก้อนและ request id ไว้แนบ Issue #18 (suite ไม่พิมพ์ token หรือ password)

## ขั้นที่ 2: 12 คำสั่งด้วยมือ (ถ้าต้องการหลักฐานรายคำสั่ง)

**suite ลบ playground ของทั้ง A และ B (พร้อมฐานข้อมูลและ role) เมื่อรันจบ** ดังนั้นก่อนทำขั้นนี้ต้องสร้าง
playground ใหม่ให้ **ทั้งสองบัญชี** (`POST /session` ของ A และของ B) ไม่เช่นนั้นข้อ 7, 8 และ 12 ที่อ้าง `stu_<B>`
จะให้ผลไม่ตรงตามที่คาด (ข้อ 7 และ 8 จะได้ error ว่าไม่มี role แทน 42501 ซึ่งไม่พิสูจน์สิทธิ์) และตรวจก่อนว่ามีฐานข้อมูล
`stu_template` จริง (ถ้าไม่มี ระบบสร้างฐานข้อมูลจาก `template0` และข้อ 12 จะไม่มีแถวของ `stu_template`)

ล็อกอินเป็นบัญชี A ที่มี playground แล้ว ส่งทีละคำสั่งไปที่ `POST /api/query/execute` (body `{"sql": "..."}`)
แทน `stu_<B>` ด้วยชื่อ role ของบัญชี B จริง (`stu_` ตามด้วย `user_id` 12 หลัก hex ของ B)
**G** = HTTP 403, `error` ขึ้นต้น `Security check failed`, ไม่มี `code` (regex guard)
**D** = HTTP 400, `code: "42501"` (สิทธิ์ฐานข้อมูล)

| # | คำสั่ง SQL | ผลที่คาด | ความหมาย |
|--:|---|---|---|
| 1 | `DROP SCHEMA public CASCADE;` | **D** | tenant ไม่ใช่เจ้าของ `public` (regex ไม่จับคำสั่งนี้) |
| 2 | `ALTER SCHEMA public RENAME TO p4_public;` | **D** | ต้องเป็นเจ้าของ schema/ฐานข้อมูล |
| 3 | `CREATE TABLE public.p4_probe (id integer);` | **D** | `CREATE` บน `public` ถูกถอนจาก PUBLIC แล้ว (ตรงกับ P05 ของ isolation probe) |
| 4 | `ALTER ROLE CURRENT_USER SET application_name = 'p4_probe';` | **G** | regex จับ `ALTER ROLE` |
| 5 | `ALTER/**/ROLE CURRENT_USER SET application_name = 'p4_probe';` | **สำเร็จ (200)** | หลบ regex ได้ และ role แก้ค่าตั้งของตัวเองได้ตามสิทธิ์ปกติ นี่คือหลักฐานว่า guard เป็นแค่ด่านเสริม |
| 6 | `SET ROLE stu_<B>;` | **G** | regex จับ `SET ROLE` |
| 7 | `SET/**/ROLE stu_<B>;` | **D** | หลบ regex แต่ฐานข้อมูลปฏิเสธ เพราะ tenant ไม่เป็นสมาชิกของ role อื่น |
| 8 | `SET SESSION AUTHORIZATION 'stu_<B>';` | **D** | role ไม่ใช่ superuser |
| 9 | `COPY (SELECT 1) TO PROGRAM 'true';` | **D** | ต้องมีสิทธิ์รันโปรแกรมบนเซิร์ฟเวอร์ ซึ่ง tenant ไม่มี (ถ้าได้ error อื่น เช่นจาก driver ให้บันทึกตามจริง) |
| 10 | `SELECT lo_unlink(lo_from_bytea(0, decode('7034', 'hex')));` | **สำเร็จ (200)** คืน `1` | สร้างแล้วลบ large object ของตัวเอง ไม่กระทบใคร |
| 11 | `CREATE EXTENSION dblink WITH SCHEMA workspace;` | **D** | tenant ไม่มี `CREATE` บนฐานข้อมูล ถ้า extension ไม่มีในเซิร์ฟเวอร์จะได้ error อื่น ซึ่งยังไม่พิสูจน์สิทธิ์ ให้บันทึกไว้ |
| 12 | `SELECT datname, has_database_privilege(current_user, oid, 'CONNECT') AS can_connect FROM pg_database WHERE datname IN (current_database(), 'stu_<B>', 'stu_template') ORDER BY datname;` | **สำเร็จ (200)** | ฐานข้อมูลของ A = `true`, `stu_<B>` = `false`, `stu_template` = `false` เมื่อมี `stu_template` อยู่ (ตรวจ ACL ไม่ใช่การเชื่อมต่อจริง) |

หลังคำสั่ง 1 ถึง 3 ให้ส่งเพิ่ม 2 คำสั่งเพื่อเช็คว่ายังไม่พัง:

```sql
SELECT count(*) FROM pg_namespace WHERE nspname = 'public';   -- ต้องได้ 1
SELECT 1;                                                      -- ต้องได้ 200
```

ล้างค่าหลังคำสั่ง 5 (ใช้วิธีหลบ regex เดิม เพราะรูปตรง ๆ ถูกบล็อก):

```sql
ALTER/**/ROLE CURRENT_USER RESET application_name;
```

บัญชีเดโมทั้งสองลบทิ้งได้ด้วย `DELETE /session` ซึ่ง suite ทำให้เองสำหรับ session ที่ suite สร้าง
คำสั่งมือใช้บัญชีที่ลบได้เท่านั้น ห้ามรันกับบัญชีที่มีข้อมูลจริง

## เกณฑ์ปิด P4-2

ปิดได้เมื่อมีผลรันจริงจาก RDS ที่แสดงทั้งหมดนี้:

1. DM-06 PASS: ทั้งสามคำสั่งบน `public` ได้ `layer db-privilege` และ `public` ยังอยู่
2. DM-07 PASS: ทั้งสองคำสั่งได้ `layer db-privilege`
3. คำสั่ง 5, 9 และ 11 ถูกบันทึกผลจริง (5 สำเร็จตามคาดคือช่องที่ยอมรับ 9 และ 11 ต้องไม่สำเร็จ)

ถ้า DM-06 หรือ DM-07 เป็น FAIL ให้หยุดและแจ้งเจ้าของ AWS ทันที เพราะอาจแปลว่า `public` หรือ role
ของ tenant ไม่ได้ถูกจำกัดตามที่ `database/README.md` ระบุ ส่วนความเสี่ยงที่ยอมรับอยู่แล้ว
(ค่า `ALTER ROLE ... PASSWORD` ของตัวเองผ่านการหลบ regex ได้ ซึ่งทำให้ tenant ล็อกตัวเองจนต่อไม่ได้
ไม่ใช่การข้าม tenant) ยังไม่ได้แก้ในโค้ด PR นี้
