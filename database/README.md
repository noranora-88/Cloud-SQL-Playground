# Database (ส่วนของคน 2)

ฐานข้อมูลของระบบคือ Amazon RDS for PostgreSQL 16 (`db.t3.micro`, Single-AZ) ตัวเดียว ใช้ร่วมกันทุกผู้ใช้
ในเครื่องใช้ PostgreSQL 16 ผ่าน Docker แทน โค้ดที่ต่อฐานข้อมูลทั้งหมดอยู่ใน `lambdas/shared/db.py`

## โครง: database ต่อผู้ใช้

ผู้ใช้แต่ละคนได้ database ของตัวเอง 1 ตัว และ login role 1 ตัว ทั้งสองใช้ชื่อเดียวกัน

| ของ | ชื่อ | เจ้าของ | ใครเข้าได้ |
|---|---|---|---|
| login role ของผู้ใช้ | `stu_<uid>` | (role) | ผู้ใช้คนนั้นผ่าน Lambda |
| database ของผู้ใช้ | `stu_<uid>` | master | role `stu_<uid>` เท่านั้น (`REVOKE ALL ... FROM PUBLIC` แล้ว `GRANT CONNECT, TEMPORARY`) |
| schema ที่ผู้ใช้ทำงาน | `workspace` (ใน database ของผู้ใช้) | master | role ได้ `USAGE, CREATE` |
| ชุดตัวอย่างอ่านอย่างเดียว | `sample_school`, `sample_shop`, `sample_company` (ใน database ของผู้ใช้) | master | อ่านได้อย่างเดียว |
| template | `stu_template` | master | ไม่มีผู้ใช้คนไหนต่อได้ |
| database ของ master | `playground` (`DB_NAME`) | master | ผู้ใช้ต่อไม่ได้ (ปิดด้วย `setup_databases` พร้อม database อื่นที่ master เป็นเจ้าของ) |

- สร้าง: `db.create_playground(uid)` สร้าง role แล้ว `CREATE DATABASE stu_<uid> TEMPLATE stu_template ALLOW_CONNECTIONS false`
  ถอน CONNECT จาก PUBLIC ให้ CONNECT กับ role แล้วจึงเปิดรับ connection (ถ้า Lambda ตายกลางทาง database ที่ค้างจะเข้าไม่ได้ ไม่ใช่เข้าได้ทุกคน)
  แล้วเปิด `workspace` ให้ role ทุกขั้นรันซ้ำได้ ถ้าล้มกลางทาง การรันอีกครั้งจะทำต่อจนครบ
  และ `POST /session` จะเรียก `drop_playground` เก็บส่วนที่สร้างค้างไว้
- รีเซ็ต: `db.reset_playground(uid)` ลบ database แล้วสร้างใหม่จาก template รหัสผ่าน role และ secret คงเดิม
  `POST /api/dataset/reset` เรียกตัวนี้แล้วนำเข้าชุดข้อมูลใหม่
- ลบ: `db.drop_playground(uid)` สั่ง `DROP DATABASE ... WITH (FORCE)` (ตัด session ที่เปิดค้างด้วย) แล้วถอนสิทธิ์ที่คนอื่นให้ role นี้
  ใน database อื่น แล้วจึง `DROP ROLE` รันซ้ำได้ และใช้กับผู้ใช้ที่สร้างไม่ครบได้ และลบของจากโครงเดิม
  (schema `user_<uid>` กับ role `r_<uid>` ใน database ของ master) ให้ด้วยถ้ายังมีอยู่
- ต่อในฐานะผู้ใช้: `db.user_conn(uid)` ต่อ database `stu_<uid>` ด้วย role `stu_<uid>` แล้วตั้ง `statement_timeout = 10s`
  และ `search_path = workspace` ใหม่ทุก connection

`master` บน RDS ไม่ใช่ superuser (มีแค่ `rds_superuser`: CREATEROLE, CREATEDB และสิทธิ์อื่นที่ AWS ให้) โค้ดทั้งหมดจึงเขียนให้ใช้ได้กับ master แบบนั้น
และทดสอบในเครื่องด้วย master ที่ไม่ใช่ superuser

### ทำไมแยก database ไม่ใช่ schema ต่อผู้ใช้ (ตัดสิน 22 ต.ค.)

เดิมผู้ใช้ทุกคนอยู่ใน database เดียวกัน แยกกันด้วย schema `user_<uid>` ผู้ใช้อ่านข้อมูลของคนอื่นไม่ได้
แต่ catalog ของ PostgreSQL (`pg_class`, `pg_proc`, `pg_namespace` และ view ที่สร้างจากมัน) เปิดให้ทุก role อ่าน ผลวัดใน PostgreSQL 16 ด้วย master ที่ไม่ใช่ superuser:

- ผู้ใช้ A อ่านชื่อ schema ตาราง column และ role ของ B ได้ และอ่าน body ของ function, ข้อความ view, ค่า default, CHECK, comment,
  นิพจน์ index, WHEN ของ trigger และจำนวนแถวโดยประมาณของ B ได้ (ถ้าดึง oid จาก `pg_class` ก่อน)
- แถวข้อมูล, ผลของ function/view, `pg_stats`, ค่า sequence และข้อความ query ของ session อื่น อ่านไม่ได้
- ปิดด้วย `REVOKE SELECT ON pg_class ... FROM PUBLIC` ไม่ได้: master ไม่ใช่เจ้าของ catalog (บน RDS เจ้าของคือ `rdsadmin`)
  คำสั่งได้แค่ `WARNING: no privileges could be revoked`

catalog ส่วนใหญ่แยกกันต่อ database การให้ผู้ใช้แต่ละคนมี database ของตัวเองและต่อได้แค่ database นั้น จึงปิดการเห็นชื่อตารางและ definition ของคนอื่นได้
โดยไม่ต้องพึ่งการกรอง SQL ซึ่งหลบได้ (เช่น `'x'::regclass`, `to_regnamespace()`, DO block)

ทางที่ไม่เลือก: เขียนเป็นข้อจำกัดแล้วคงโครงเดิม (ทำเร็วกว่า แต่ definition ยังรั่ว), กรอง SQL ที่อ้าง catalog (หลบได้ในไม่กี่วินาที),
RDS แยกต่อผู้ใช้ (สร้าง resource เพิ่มไม่ได้ใน Learner Lab)

### ทำไมตั้งชื่อแบบนี้

- `<บทบาท>_<uid>` ให้ role และ database ใช้ชื่อเดียว: ชื่อต่อคนเหลือชื่อเดียว และ prefix บอกบทบาท (`stu_` นักศึกษา, `ins_` สงวนไว้ให้อาจารย์ในอนาคต)
- uid เป็น hex สุ่ม 12 ตัว (48 bit จาก `uuid4().hex[:12]`): ชื่อ role และ database ยังเห็นข้ามผู้ใช้ได้ (ดูข้อจำกัด) จึงต้องไม่บอกว่าเป็นใคร
  ไม่ใช้รหัสนักศึกษาหรือชื่อจริง การจับคู่ uid กับ email อยู่ใน DynamoDB ที่ผู้ใช้เข้าไม่ถึง
  สุ่มได้โดยไม่ต้องมีตัวนับกลาง เดาชื่อคนอื่นไม่ได้ และย้ายบัญชี AWS ก็ไม่ชน (ต่างจากเลขเรียง `stu_0001`)
- ชื่อต้องต่อเป็นสตริงลงใน DDL (identifier ส่งเป็น parameter ไม่ได้) จึงตรวจ uid ด้วย `^[0-9a-f]{12}$` (`db.validate_user_id`) ก่อนสร้างชื่อทุกครั้ง
  ชื่อขึ้นต้นด้วยตัวอักษร จึงไม่ต้องใส่ quote และยาวไม่เกินเพดาน 63 byte ของ PostgreSQL
- schema ชื่อคงที่ `workspace`: ผู้ใช้เขียน `workspace.orders` หรือแค่ `orders` แทน `user_7f3a....orders`

### ทำไมรหัสผ่านสุ่มต่อผู้ใช้ใน Secrets Manager

แต่ละผู้ใช้ได้รหัส `secrets.token_urlsafe(24)` เก็บที่ `sqlpg/pg/<uid>` (`username`, `database`, `password`) และถูกลบตอนลบ playground

- ไม่ใช้ IAM database authentication: ผู้ใช้เป็นบัญชีในแอป ไม่ใช่ IAM และ Lambda ทุกตัวใช้ `LabRole` ตัวเดียว
  (Learner Lab บล็อก `iam:CreateRole`) การแยกผู้ใช้จึงยังพึ่งโค้ดเหมือนเดิม ไม่ได้อะไรเพิ่ม (ยังไม่ได้ตรวจว่า `LabRole` มี `rds-db:connect` หรือไม่)
- ไม่ให้ master ต่อแล้ว `SET ROLE` เป็นผู้ใช้: SQL ของผู้ใช้สั่ง `RESET ROLE` กลับเป็น master ได้ (ลองแล้วในเครื่อง)
  การ login ด้วย role ของผู้ใช้เองทำให้ `RESET ROLE` ยังเป็นผู้ใช้ (probe ข้อ P07)
- ไม่ใช้รหัสร่วม: หลุดครั้งเดียวเข้าได้ทุกคน และถอนรายคนไม่ได้

## ย้ายจากโครงเดิมบน RDS (ทำตอน deploy ครั้งแรก)

RDS ที่ใช้อยู่ยังมี playground แบบเดิม (schema `user_<uid>` และ role `r_<uid>`) ของบัญชีเดโมที่เคยสร้างไว้ ขั้นตอนที่แนะนำ:

1. ก่อน deploy: ใช้ `DELETE /session` ของทุกบัญชีที่มี playground อยู่ (ด้วย Router ตัวเดิม) ให้ระบบเก่าลบของตัวเองก่อน
2. deploy Router และ Cleanup จากโค้ดเดียวกันพร้อมกัน (Cleanup ตัวเก่าไม่รู้จักชื่อใหม่)
3. รัน `setup_databases` หนึ่งครั้ง (หัวข้อถัดไป) Lambda ที่ใช้รันต้องตั้ง timeout อย่างน้อย 60 วินาที
4. รัน isolation probe (Lambda timeout อย่างน้อย 300 วินาที เพราะสร้างและลบ database หลายรอบ) แล้วจึงรันชุด live

ถ้าข้อ 1 ไม่ได้ทำ ระบบยังไม่พัง: ระเบียนที่ไม่มี `database_name` ถือว่าเป็นของโครงเดิม `GET /session` ตอบ `404`
และ `POST /session` จะลบของเดิม (schema, role, secret, ระเบียน) แล้วสร้างใหม่ (`lambdas/session/lambda_function.py`, `from_old_design`)
ส่วน request อื่นของผู้ใช้นั้นจะได้ `500` จนกว่าหน้าเว็บจะเรียก `POST /session` (หน้าเว็บเรียกเองตอนผู้ใช้กดสร้าง Playground)
Cleanup และ `DELETE /session` ก็ลบของโครงเดิมด้วย

## ติดตั้งครั้งแรกต่อ database server

ต้องสร้าง template ก่อนมีผู้ใช้ ครั้งเดียวต่อ server (รันซ้ำได้ ถ้ามีอยู่แล้วจะไม่ทำอะไร):

```powershell
python -m lambdas.provisioning.setup_databases --run
```

บน RDS ต้องรันจากใน VPC เช่น Lambda direct invoke ด้วย handler `lambdas.provisioning.setup_databases.lambda_handler`
และ payload `{"confirm": "SETUP_DATABASES"}` (environment variables ชุดเดียวกับ Router) คำสั่งนี้:

- สร้าง template ใหม่ในชื่อ `stu_template_next` จาก `template0` ใส่ schema `workspace` ว่างและชุดตัวอย่างอ่านอย่างเดียวทั้งสามชุด
  (ข้อมูลจาก `datasets/`) ใน transaction เดียว แล้วจึงเปลี่ยนชื่อเป็น `stu_template` ถ้าล้มกลางทาง template เดิมยังอยู่
  และไม่มีผู้ใช้คนไหนถูกสร้างจาก template ที่ใส่ไม่ครบ
- ถ้ามี `stu_template` อยู่แล้ว จะตรวจป้ายเวอร์ชัน (`COMMENT ON SCHEMA`) ของชุดตัวอย่างอย่างเดียว ถ้าไม่ครบหรือเป็นเวอร์ชันอื่นจะหยุดและบอกให้ rebuild ไม่ลบอะไร
- ปิด template และ database อื่นที่ master เป็นเจ้าของ (เช่น `playground` และ `postgres` ถ้า master เป็นเจ้าของ) ไม่ให้ผู้ใช้ต่อ
  database ที่ master ไม่ได้เป็นเจ้าของ (เช่น `template1` บน RDS) ปิดไม่ได้ จะแสดงใน `still_open` และ probe ข้อ P21
- รันตอนไม่มีใครกำลังสร้าง playground: ระหว่าง rebuild การสร้างที่ copy template อยู่จะล้มและต้องลองใหม่

ถ้าแก้ชุดข้อมูล ให้ส่ง `"rebuild": true` (หรือ `--rebuild`) เพื่อสร้าง template ใหม่ database ของผู้ใช้เดิมไม่ถูกแตะ
และยังมีชุดตัวอย่างเวอร์ชันเก่าจนกว่าจะ reset (หน้าเว็บซ่อนชุดที่เวอร์ชันไม่ตรง) ถ้ายังไม่มี template
`create_playground` ยังทำงาน แต่ database ใหม่จะไม่มีชุดตัวอย่าง (log เป็น WARNING)

ถ้าอยากใช้ psql แทน: `python -m database.build_shared_samples --output shared-samples.sql` แล้วรันไฟล์นั้นใน `stu_template`

## ใช้บนเครื่องตัวเอง

master ของ Docker Compose เป็น superuser ซึ่งข้ามการตรวจสิทธิ์หลายจุด ให้สร้าง master แบบไม่ใช่ superuser ใกล้กับ RDS (รันด้วย superuser ครั้งเดียว):

```sql
CREATE ROLE local_owner LOGIN PASSWORD 'local_owner_only' CREATEDB CREATEROLE;
GRANT pg_signal_backend TO local_owner;
CREATE DATABASE playground_owner OWNER local_owner;
```

แล้วตั้ง environment variables (รหัสข้างล่างใช้ในเครื่องเท่านั้น ห้ามใช้บน AWS):

```powershell
$env:LOCAL_MASTER_USER = 'local_owner'
$env:LOCAL_MASTER_PASSWORD = 'local_owner_only'
$env:LOCAL_MASTER_HOST = '127.0.0.1'
$env:LOCAL_MASTER_PORT = '55432'
$env:LOCAL_MASTER_DATABASE = 'playground_owner'
$env:LOCAL_USER_HOST = '127.0.0.1'
$env:LOCAL_USER_PORT = '55432'
$env:LOCAL_USER_PASSWORD = 'local_tenant_only'
```

ไม่ต้องตั้ง `DB_SECRET_NAME` ในเครื่อง (ถ้าตั้งไว้ โค้ดจะไปอ่าน Secrets Manager) จากนั้นรัน `setup_databases` ข้างบนหนึ่งครั้ง

```powershell
python -c "from lambdas.shared import db; db.create_playground('a11111111111'); c = db.user_conn('a11111111111'); print(c.run('SELECT current_database(), current_user, current_schema()')); c.close()"
```

ควรได้ `stu_a11111111111`, `stu_a11111111111`, `workspace` ผู้เรียก helper ต้องปิด connection เอง
ใช้ `master()` จัดการ playground เท่านั้น ห้ามใช้รัน SQL ที่ผู้ใช้ส่งมา

## Environment variables บน AWS

Router Lambda และ Cleanup Lambda ใช้ค่าเดียวกัน:

- `DB_HOST`: endpoint ของ RDS (ชื่อ ไม่ใช่ IP ถ้าจะเปิดตรวจ TLS)
- `DB_PORT`: `5432`
- `DB_NAME`: `playground` คือ database ของ master ที่ใช้สร้างและลบ role/database
- `DB_SECRET_NAME`: secret ของ master ชื่อ `sqlpg/master-credentials` (มี `username` และ `password`)
- `PLAYGROUNDS_TABLE`: ตาราง DynamoDB `sqlpg-playgrounds`
- `IDLE_MINUTES`: เวลาหมดอายุที่แสดงใน API (ค่าเริ่มต้น `30`)
- `DB_SSL_CA_FILE`: ไม่บังคับ ดูหัวข้อ TLS

ระเบียนของผู้ใช้ใน `sqlpg-playgrounds` มี `database_name`, `schema_name` (`workspace`), `db_role`, `secret_name`, `status`
ตารางเดียวกันนี้เก็บประวัติ query (30 รายการล่าสุดต่อผู้ใช้) และลิงก์แชร์ (คีย์ `share#<id>`) ด้วย
ส่วนตาราง `sqlpg-shares` และ `sqlpg-query-history` ที่ `scripts/setup_new_account.py` สร้างไว้ไม่มีโค้ดไหนใช้ (สองส่วนนี้เป็นงานของคน 4 และคน 5)

ชุดข้อมูลสำหรับ import ส่วนตัวอ่านจาก S3 (`datasets/v<version>/` ใน bucket ข้อมูล) เมื่อมีครบทุกตารางและตรงกับ manifest
ถ้าไม่ครบหรือไม่ตรง จะใช้ไฟล์ที่แพ็กมาใน Lambda ทั้งชุด ไม่ผสมกัน (`lambdas/dataset/handler.py`, `load_dataset`)
ไม่พบบันทึกเหตุผลว่าทำไมออกแบบให้มีสองที่

## ตรวจด้วยเครื่องมือ

| เครื่องมือ | ตรวจอะไร | คำสั่ง |
|---|---|---|
| unit test | SQL ที่ `db.py` ส่ง ลำดับคำสั่ง และการ rollback (ไม่ต่อฐานข้อมูล) | `python -m unittest tests.test_db tests.test_setup_databases tests.test_isolation_probe tests.test_session` |
| isolation probe | 21 ข้อกับ PostgreSQL จริง ดูหัวข้อถัดไป | `python -m lambdas.provisioning.isolation_probe --run` |
| regression ในเครื่อง | อ่าน/เขียนผ่าน handler จริง, reset ตาราง 800 ตาราง, RETURNING 5,000 แถวใช้ memory ไม่เกิน 20 MB, timeout | `RUN_LOCAL_DB_REGRESSIONS=1 python -m unittest tests.test_db_local_regressions` |
| ชุดข้อมูลและโจทย์ | import สามชุด, เฉลย 30 ข้อ, rollback, import พร้อมกัน, lock ค้าง (57 ข้อ) | `python -m database.check_datasets` |
| ชุดตัวอย่างใช้ร่วม | อ่านได้ เขียนไม่ได้ ทั้งสองผู้ใช้ และซ่อนเวอร์ชันที่ไม่ตรง | `RUN_SHARED_SAMPLES_LOCAL=1 python -m unittest tests.test_shared_samples_local` |
| audit ผู้ใช้หนึ่งคน (อ่านอย่างเดียว) | role, สิทธิ์ CONNECT, `workspace`, ตาราง, เวอร์ชันชุดตัวอย่าง | `psql -X -v ON_ERROR_STOP=1 -v user_id=<uid> -d stu_<uid> -f database/audit-playground.sql` |

ทุกคำสั่งในตารางต้องตั้ง environment variables ของหัวข้อ "ใช้บนเครื่องตัวเอง" ก่อน และชี้ไปที่ container ทิ้งได้เท่านั้น

## Isolation probe (รันซ้ำได้)

`lambdas/provisioning/isolation_probe.py` สร้างผู้ใช้ทดสอบ 2 คน (`0badc0de0001`, `0badc0de0002`) ลองเข้าถึงกันในฐานะ role ของแต่ละคน
บันทึกผลเป็นตาราง PASS/FAIL/INFO แล้วลบทิ้ง ไม่สร้างหรือลบอย่างอื่น และไม่พิมพ์รหัสผ่าน

| ข้อ | ตรวจ |
|---|---|
| P01 | ผู้ใช้สร้าง เขียน อ่านตารางของตัวเองได้ |
| P02 | login เข้า database ของอีกคนไม่ได้ (ทั้งสองทิศทาง) |
| P03 | login เข้า template และ database อื่นที่ master เป็นเจ้าของไม่ได้ (ต้องรัน `setup_databases` ก่อน) |
| P04 | หาตาราง function view default CHECK comment index และ trigger ของอีกคนใน catalog ไม่เจอ ขณะที่เจ้าของรันคำสั่งเดียวกันแล้วเจอ |
| P05 | สร้างตารางใน `public` ไม่ได้ |
| P06 | สร้าง schema/role/database, แก้ role อื่น, ลบ database อื่น และเปิด database ตัวเองให้ PUBLIC ไม่ได้ |
| P07 | `RESET ROLE` ยังเป็นผู้ใช้ และ `SET ROLE` เป็น master หรือผู้ใช้อื่นไม่ได้ |
| P08 | role มี `statement_timeout=10s`, `search_path=workspace` และอยู่ใน database ของตัวเอง |
| P09 | query ยาวถูกตัดที่ 10 วินาที |
| P10 | connection ที่ 4 ของ role เดียวถูกปฏิเสธ |
| P11 | INFO: ชื่อ role และ database ของคนอื่นเห็นได้ (catalog ระดับ server) |
| P12 | ส่งหลายคำสั่งใน request เดียวไม่ได้ |
| P13 | ผู้ใช้แก้ค่า default ของ role ตัวเองแล้ว connection ของแอปยังได้ limit เดิม |
| P14 | ลบผู้ใช้ที่มีตารางได้ ลบซ้ำได้ อีกคนไม่กระทบ |
| P15 | ลบผู้ใช้ที่มี large object และ default privileges ได้ |
| P16 | ลบผู้ใช้ที่อีกคน grant สิทธิ์ให้ใน database ของตัวเองได้ และ master ไม่เหลือสิทธิ์ที่ยืมมา |
| P17 | ลบผู้ใช้ที่มี session เปิดค้างและ temp table ได้ และ session ถูกตัด |
| P18 | อ่าน large object ของอีกคนด้วยเลข OID ไม่ได้ (`42704` ไม่พบ object) |
| P19 | function ที่ปิด `statement_timeout` ตอนวางแผนคำสั่ง ปิด limit ไม่ได้ |
| P20 | reset ล้าง database ของผู้ใช้ แต่ role รหัสผ่าน `workspace` และชุดตัวอย่างยังอยู่ และยังปิดต่อ PUBLIC และผู้ใช้อื่น |
| P21 | INFO: database ที่ master ไม่ได้เป็นเจ้าของซึ่งผู้ใช้ login ได้ถ้ามีรหัส (แอปไม่เคยต่อให้ และผู้ใช้ไม่รู้รหัสของตัวเอง) |

บน RDS ต้องรันจากใน VPC เช่น Lambda direct invoke ด้วย handler `lambdas.provisioning.isolation_probe.lambda_handler`
และ payload `{"confirm": "RUN_ISOLATION_PROBE"}` ถ้าค้างจากรอบก่อนให้ส่ง `{"confirm": "RUN_ISOLATION_PROBE", "cleanup_only": true}`
ถ้าลบผู้ใช้ทดสอบตอนจบไม่สำเร็จ ตารางผลจะมีแถว `CLEANUP` เป็น FAIL

ผลล่าสุด (22 ต.ค. 2026, PostgreSQL 16.15 ใน Docker, master ที่ไม่ใช่ superuser): ผ่าน 19 ข้อ, P11 และ P21 เป็น INFO
(P21 ในเครื่อง: `postgres` และ `template1` เปิดอยู่ เพราะเจ้าของคือ superuser ของ container)
ผลบน RDS ของ 13 ต.ค. เป็นของโครง schema เดิม ส่วนหลังเปลี่ยนเป็น database ต่อผู้ใช้ 607space รายงานว่ารันซ้ำบน RDS เมื่อ 23 ต.ค. หลัง deploy `e30f6d1`: ผ่าน 19 รายการ อีก 2 เป็น INFO (P11, P21) ทีมยังไม่ได้ตรวจเอง

## Schema `public` ใน database ของผู้ใช้

ตอนเตรียม database `create_playground` ตรวจว่า `PUBLIC` ยังสร้างของใน `public` ได้หรือไม่ ถ้าได้จึงรัน
`REVOKE CREATE ON SCHEMA public FROM PUBLIC` database ที่สร้างจาก template บน PostgreSQL 15 ขึ้นไปปิดอยู่แล้ว จึงปกติไม่มีการแก้อะไร
ไม่รัน `REVOKE` ทุกครั้ง เพราะสอง transaction ที่เขียนแถวเดียวกันของ catalog พร้อมกันล้มด้วย `tuple concurrently updated`
เมื่อต้องถอนจริงจะรอ advisory lock แล้วตรวจซ้ำ ต้องถอนจาก `PUBLIC` ไม่ใช่จาก role ของผู้ใช้ เพราะ role ได้สิทธิ์นี้ผ่าน `PUBLIC`

## ตรวจ certificate ของฐานข้อมูล (TLS)

ค่าเริ่มต้น: ไม่ตั้ง `DB_SSL_CA_FILE` ตัว `pg8000` จะขอ TLS จาก server และยอมรับ certificate ใดก็ได้
การเชื่อมต่อกับ RDS จึงเข้ารหัส แต่ไม่ได้ยืนยันว่า server เป็นตัวจริง PostgreSQL ใน Docker ไม่มี TLS และใช้ค่านี้

เปิดการตรวจ: ตั้ง `DB_SSL_CA_FILE=lambdas/shared/rds-us-east-1-bundle.pem` ที่ Router และ Cleanup Lambda
ไฟล์นี้คือ root CA ของ RDS ใน `us-east-1` จาก `https://truststore.pki.rds.amazonaws.com/us-east-1/us-east-1-bundle.pem`
(ดาวน์โหลด 14 ต.ค. 2026) และอยู่ในแพ็กเกจ Lambda แล้ว `db.connect` จะตรวจทั้ง certificate และชื่อ host
ตรวจผลด้วย `lambdas/rds_diagnostic.py` (direct invoke) ฟิลด์ `server_certificate_verified` เป็น `true` เมื่อเปิดแล้วต่อได้
ทดสอบกับ PostgreSQL ในเครื่องที่เปิด TLS แล้ว แต่ยังไม่ได้ทดสอบกับ RDS จริง จึงยังไม่ได้ตั้งค่านี้ในสคริปต์ติดตั้ง

## ข้อจำกัดที่รู้ (known limits)

- ชื่อ role และชื่อ database ของผู้ใช้คนอื่นยังเห็นได้ใน `pg_roles` และ `pg_database` (P11) เพราะสอง catalog นี้ใช้ร่วมกันทั้ง server
  และปิดไม่ได้ถ้าไม่มี superuser ชื่อเป็น uid สุ่ม จึงไม่บอกว่าเป็นใคร catalog ระดับ server อีกสองตัวก็อ่านได้เช่นกัน:
  `pg_shdepend` บอกจำนวน object ที่ผู้ใช้อื่นเป็นเจ้าของ และ `pg_stat_database` บอกตัวนับการใช้งานของ database อื่น (เช่นจำนวนแถวที่ insert)
  แต่ไม่มีชื่อตาราง definition หรือข้อมูล (วัดในเครื่อง 22 ต.ค.) ส่วน `pg_database_size` ของ database อื่นถูกปฏิเสธ
- ไม่มี quota พื้นที่หรือจำนวน object ต่อผู้ใช้ RDS ไม่มี quota ต่อ database ต้องเขียนตัวตรวจเอง
- ทุกคนใช้ `db.t3.micro` ตัวเดียว query หนักของคนหนึ่งทำให้คนอื่นช้าได้ภายใน 10 วินาทีที่เป็นเพดาน (noisy neighbor)
- database ต่อผู้ใช้มีต้นทุนต่อคน: วัดในเครื่อง database ใหม่หนึ่งตัวใช้ดิสก์ 8.4 MB (รวมชุดตัวอย่าง) `create_playground` ใช้ 0.3 ถึง 0.9 วินาที
  และสร้างผู้ใช้สองคนพร้อมกันใช้ราว 3.3 วินาที บน `db.t3.micro` ยังไม่ได้วัด (Router Lambda มี 15 วินาที)
- `DROP DATABASE` อยู่ในทาง reset, ลบ และ Cleanup แล้ว และ PostgreSQL ทำ checkpoint ของทั้ง server ตอนลบ database
  (ตามที่รู้จาก source ของ PostgreSQL ยังไม่ได้วัด) บน `db.t3.micro` ที่มีคนอื่นเขียนอยู่อาจช้ากว่าในเครื่องมาก
  reset ต้องทำ drop, สร้างใหม่, เตรียม workspace และ import ภายใน 15 วินาทีของ Router Lambda ถ้า Lambda หมดเวลาระหว่าง drop กับสร้าง
  ผู้ใช้จะไม่มี database จน reset อีกครั้ง (request อื่นได้ `500`) ต้องให้ Person 1 วัดเวลา reset และลบบน RDS ขณะมีอีกคนเขียนอยู่
- รหัสผ่าน master อยู่ใน Lambda ตัวเดียวกับ Router แยกจากการรัน SQL ของผู้ใช้ด้วยโค้ด ไม่ได้แยกด้วยสิทธิ์ IAM (Learner Lab สร้าง IAM role ไม่ได้)
- Single-AZ ไม่มี failover
- `INSERT/UPDATE/DELETE ... RETURNING` ถูกจำกัดที่ 1,000 แถวหรือ 2 MB ระหว่างอ่าน (`db.run_bounded_statement`) แต่หนึ่งแถวที่ใหญ่มากยังต้องพอดี memory

## งานต่อในอนาคต

- บทบาทอาจารย์: prefix `ins_` สงวนไว้แล้วใน `db.tenant_name` ยังไม่มีสิทธิ์และหน้าจอของบทบาทนี้
- quota ต่อผู้ใช้ เช่นตรวจขนาด database ด้วย `pg_database_size` ตามรอบเดียวกับ Cleanup
- ถ้าต้องปิดชื่อ role/database ด้วย: แยก instance หรือ cluster ต่อกลุ่มผู้ใช้
- หลังย้าย RDS เสร็จและไม่เหลือระเบียนแบบเดิมแล้ว: ลบ `_drop_legacy` และ `from_old_design` ออก
  (ตอนนี้ทุกการลบเปิด master connection เพิ่มหนึ่งตัวเพื่อเก็บของโครงเดิม และ schema เดิมที่ใหญ่มากจะลบไม่ผ่านใน transaction เดียว)
