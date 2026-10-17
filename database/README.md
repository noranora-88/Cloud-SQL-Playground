# Local Database

ใช้ PostgreSQL 16 ผ่าน Docker Compose

## SQL scripts

- local-setup.sql: สร้าง schema/role A และ B ใน playground
- setup-test.sql: ชุดทดสอบแยกใน setup_test ใช้ role ชื่อ test_...
- รันด้วย postgres บน database ที่ระบุในแต่ละไฟล์
- สคริปต์ใช้สำหรับเตรียมครั้งแรก ยังไม่รองรับการรันซ้ำ
- localpass เป็นรหัสทดลอง local เท่านั้น ห้ามใช้บน AWS

## ผลทดสอบ

- A และ B สร้างตารางและอ่าน/เขียนข้อมูลของตัวเองได้
- A และ B อ่าน/แก้ไขตารางของกันและกันไม่ได้
- A และ B สร้างตารางใน public ไม่ได้
- A ลบ schema ของตัวเองหรือสร้าง schema เพิ่มไม่ได้
- บัญชี B และข้อมูลยังอยู่หลังลบและสร้าง container ใหม่ โดยเก็บ volume ไว้
- setup-test.sql รันครบถึง COMMIT
- test_a เชื่อมต่อและสร้างตารางได้; test_b อ่านตารางของ test_a ไม่ได้
- ทดสอบ 29 ก.ย.: A และ B ถูกปฏิเสธเมื่อพยายาม CREATE TABLE ใน schema ของอีกฝ่ายทั้งสองทิศทาง (`permission denied for schema`)

## ข้อตกลงชื่อ

- Schema: user_<uid>
- Role: r_<uid>
- uid: hex 12 ตัว
- Schema เป็นของ postgres; ผู้ใช้ได้สิทธิ์ USAGE และ CREATE

## Shared helper tests — 2026-09-28

- user_conn(): A/B/C เชื่อมต่อด้วยบัญชีและ schema ถูกต้อง
- validate_user_id(): ปฏิเสธ invalid-id และ None ด้วย ValueError
- create_playground(): สร้าง schema/role พร้อมสิทธิ์ใน transaction เดียว
- สร้างชื่อเดิมซ้ำ: เกิด error และ playground เดิมยังใช้งานได้
- จำลอง role ชื่อซ้ำหลังสร้าง schema: rollback แล้วไม่มี schema ค้าง
- drop_playground(): ลบ schema และ role C ครบ ตรวจได้ false/false
- ลบ C ซ้ำ: สำเร็จโดยไม่มี error
- สร้าง C ใหม่: เชื่อมต่อได้และไม่มีตาราง provision_check เก่า
- หลัง cleanup/recreate C: ข้อมูล Student A และ Student B ยังอยู่

ขอบเขต: ทดสอบบน PostgreSQL local เท่านั้น ยังไม่ได้ทดสอบบน Aurora

## ใช้ shared helper บนเครื่องตัวเอง

รันจาก root ของ Cloud-AWS ใน PowerShell หลัง PostgreSQL เป็น healthy
และสร้าง schema/role ด้วย local-setup.sql แล้ว
(สคริปต์ setup ใช้ครั้งแรกเท่านั้น ห้ามรันซ้ำกับชื่อที่มีอยู่แล้ว)

ตั้ง environment variables ใน PowerShell หน้าต่างที่จะรัน Python:

```powershell
$env:DB_HOST = '127.0.0.1'
$env:DB_PORT = '5432'
$env:DB_NAME = 'playground'
$env:LOCAL_MASTER_USER = 'postgres'
$env:LOCAL_MASTER_PASSWORD = 'localdev'
$env:LOCAL_USER_PASSWORD = 'localpass'
```

ค่าจะอยู่เฉพาะ session นี้ เมื่อเปิด PowerShell ใหม่ต้องตั้งอีกครั้ง
ไฟล์ .env.example เป็นตัวอย่าง; db.py ยังไม่โหลดไฟล์ .env อัตโนมัติ

ทดสอบบัญชี A:

```powershell
.\.venv\Scripts\python.exe -c "from lambdas.shared.db import user_conn; conn = user_conn('a11111111111'); print(conn.run('SELECT current_user, current_schema()')); conn.close()"
```

ควรได้บัญชี r_a11111111111 และ schema user_a11111111111
ผู้เรียก helper ต้องปิด connection หลังใช้งาน
ใช้ master() จัดการ playground เท่านั้น ห้ามใช้รัน SQL ที่ผู้ใช้ส่งมา

## ตรวจ isolation แบบรันซ้ำได้

ต้องมี schema/role A และ B พร้อมตาราง students ของแต่ละคน
และตั้ง environment variables ตามขั้นตอนด้านบนแล้ว

รันจาก root ของ repo:

```powershell
.\.venv\Scripts\python.exe -m database.check_isolation
```

สคริปต์ตรวจว่าทั้งสองบัญชีอ่านตารางตัวเองได้
แต่เมื่ออ่านตารางของอีกคนต้องได้ PostgreSQL error 42501
(permission denied) จึงถือว่าผ่าน

ทดสอบผ่านทั้งสองทิศทางบน local แล้ว
สคริปต์นี้ตรวจการอ่านเท่านั้น ไม่ครอบคลุมการเขียนหรือ cleanup

## ตรวจชุดข้อมูลและโจทย์กับ PostgreSQL จริง

รันจาก root ของ repo:

```powershell
python -m database.check_datasets
```

สคริปต์ตรวจการนำเข้าทั้งสามชุด (`school`, `shop`, `company`) ผ่าน handler จริง,
เฉลยของโจทย์ทั้ง 30 ข้อ, การ rollback เมื่อนำเข้าล้มเหลว, ผู้ใช้สองคนนำเข้าพร้อมกัน
และกรณีที่มี lock ค้างอยู่
ต้องใช้ PostgreSQL 16 (จาก docker-compose.yml) และตั้ง environment variables
ตามที่ระบุใน docstring ต้นไฟล์ `database/check_datasets.py`
ถ้าผ่านทั้งหมดจะพิมพ์ `57 PASS, 0 FAIL`

## Provisioning บน AWS — ผลทดสอบที่ทีม Infra รายงาน

คนที่ 1 รายงานผล Direct Invoke ของ `sqlpg-provisioning-lab-test` ในบัญชี
`540712150684`: create 201, verify 200 และ cleanup 200 สำหรับ test ID
`f00d00000001` ผลนี้ยังไม่ได้ตรวจ AWS ซ้ำจากเครื่องนี้ และยังต้องยืนยันว่า
Lambda ที่ deploy ใช้ commit ล่าสุดของ PR #12 ซึ่งเพิ่มการตอบ 409 เมื่อ
role/schema ไม่ตรงกัน ส่วน API handler รวมเข้า `main` แล้วผ่าน PR #17

Environment variables ที่ Lambda ต้องได้รับ:

- `DB_HOST`: WriterEndpoint ของ Aurora
- `DB_PORT`: `5432`
- `DB_NAME`: `playground`
- `DB_SECRET_NAME`: ARN หรือชื่อ master secret ที่มี key `password`
- `PLAYGROUNDS_TABLE`: ชื่อตาราง DynamoDB สำหรับสถานะ Playground
- `IDLE_MINUTES`: ค่าเวลาหมดอายุที่แสดงใน API (ค่าเริ่มต้น `30`)

รหัสของผู้ใช้แต่ละคนจะเก็บใน Secrets Manager ชื่อ
`sqlpg/pg/<user_id>` โดยมี `username` และ `password`

ตรวจแล้วบน PostgreSQL local: สร้าง schema/role, เชื่อมต่อด้วยรหัสที่สร้าง,
ตั้ง `search_path` และ `statement_timeout = 10s`, และ rollback เมื่อจำลอง
ให้ DynamoDB ล้มเหลว ส่วน Secrets Manager และ DynamoDB ใช้ mock
ผลในหัวข้อนี้เป็นการทดสอบ local/mocks; ผล AWS Direct Invoke ที่ได้รับ
จากทีม Infra ระบุไว้ด้านบน

API handler อยู่บน `main` แล้วผ่าน PR #17 ส่วน Lab handler นี้ใช้ Direct Invoke
เท่านั้น ไม่ผูกกับ API Gateway; สัญญา route และ response อยู่ใน PR #20 (`docs/api.md`)

## ภาพรวมงาน Database ที่ทดสอบแล้ว

```mermaid
flowchart LR
    Call["เรียกฟังก์ชันโดยตรงบนเครื่อง"] --> Core["Provisioning core<br/>provisioning/app.py"]
    Core --> Helper["Database helper<br/>shared/db.py"]
    Helper --> PG["PostgreSQL 16 (Docker)<br/>ทดสอบจริง"]
    Helper -.-> Secret["Secrets Manager<br/>ใช้ mock"]
    Core -.-> State["DynamoDB<br/>ใช้ mock"]
```

เส้นทึบคือส่วนที่ทดสอบกับ PostgreSQL local จริง ส่วนเส้นประคือบริการ
AWS ที่จำลองในการทดสอบ local; ผล Direct Invoke บน AWS เป็นรายงานแยกด้านบน

## ตรวจ Playground แบบอ่านอย่างเดียว

`audit-playground.sql` ตรวจชื่อ schema/role, สิทธิ์บน schema, role settings
และจำนวนแถวจริงของ `students` กับ `enrollments` ถ้าตารางมีอยู่ โดยไม่แก้ข้อมูล
ใช้ `psql` กับ connection ที่มีสิทธิ์อ่าน catalog และตารางใน schema นั้น
ตัวอย่างบน Docker local จาก root ของ repo:

```powershell
Get-Content database/audit-playground.sql -Raw | docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -v user_id=a11111111111 -U postgres -d playground
```

บน AWS ให้รันจากเครื่องหรือ Lambda ที่เชื่อมต่อ RDS ได้โดยใช้ connection
และ credential ที่ทีมจัดไว้ ไม่ใส่รหัสผ่านลงคำสั่งหรือผลรายงาน

## Schema `public`

ตอนสร้าง playground `create_playground` ตรวจว่า `PUBLIC` ยังสร้างของใน `public` ได้หรือไม่
ถ้าได้จึงรัน `REVOKE CREATE ON SCHEMA public FROM PUBLIC` ฐานข้อมูลที่สร้างบน PostgreSQL 15 ขึ้นไปไม่ให้ใครสร้างตารางใน
`public` อยู่แล้ว จึงไม่มีการแก้อะไร แต่ฐานข้อมูลที่ restore มาจากรุ่นเก่ายังเก็บสิทธิ์เดิมที่ให้ `PUBLIC` ไว้ คำสั่งนี้ปิดกรณีนั้น

ไม่รัน `REVOKE` ทุกครั้ง เพราะมันเขียนแถวของ schema ใน catalog ใหม่แม้ไม่มีอะไรให้ถอน และสอง transaction ที่ทำแบบนั้นพร้อมกัน
ล้มด้วย `tuple concurrently updated` (ลองแล้ว: สร้าง 8 คนพร้อมกันผ่านครึ่งเดียว) เมื่อต้องถอนจริง โค้ดรอ advisory lock
แล้วตรวจสถานะซ้ำก่อน ข้อจำกัด: role ผู้ใช้เรียก advisory lock เดียวกันได้ จึงถ่วงการสร้าง playground ได้เฉพาะช่วงที่ `public`
ยังเปิดอยู่ ซึ่งไม่เกิดบน RDS ของเรา

ต้องถอนจาก `PUBLIC` ไม่ใช่จาก role ของผู้ใช้: ลองแล้วบน PostgreSQL 16 ว่า
`REVOKE ALL ON SCHEMA public FROM r_<uid>` ไม่มีผลอะไร เพราะ role ได้สิทธิ์นี้ผ่าน `PUBLIC` ไม่ได้ถูก grant ตรง
คำสั่งต้องรันโดยเจ้าของฐานข้อมูล (master ของ RDS เป็นเจ้าของ `playground`) ถ้า master ไม่ใช่เจ้าของ PostgreSQL
จะแจ้ง notice และไม่ถอนสิทธิ์ การสร้าง playground ยังผ่าน ข้อ P05 ของ probe เป็นตัวบอกว่า `public` ปิดจริงหรือไม่

ผู้ใช้ยังมี `USAGE` บน `public` ผ่าน `PUBLIC` (ค่าเริ่มต้นของ PostgreSQL) จึงเห็นของที่อยู่ใน `public` ได้ถ้ามีคนให้สิทธิ์
ตอนนี้ไม่มีตารางใดใน `public`

## ตรวจ certificate ของฐานข้อมูล (TLS)

ค่าเริ่มต้น: ไม่ตั้ง `DB_SSL_CA_FILE` ตัว `pg8000` จะขอ TLS จาก server เองและยอมรับ certificate ใดก็ได้
การเชื่อมต่อกับ RDS จึงเข้ารหัส แต่ไม่ได้ยืนยันว่า server เป็นตัวจริง PostgreSQL ใน Docker ไม่มี TLS และใช้ค่านี้

เปิดการตรวจ: ตั้ง environment variable ของ Router และ Cleanup Lambda

```
DB_SSL_CA_FILE=lambdas/shared/rds-us-east-1-bundle.pem
```

ไฟล์นี้คือ root CA ของ RDS ใน `us-east-1` สามใบ จาก
`https://truststore.pki.rds.amazonaws.com/us-east-1/us-east-1-bundle.pem` (ดาวน์โหลด 14 ต.ค. 2026) และอยู่ในแพ็กเกจ Lambda แล้ว
เมื่อตั้งค่า `db.connect` จะตรวจทั้ง certificate และชื่อ host และปฏิเสธ server ที่ไม่มี TLS หรือใช้ certificate อื่น
`DB_HOST` ต้องเป็นชื่อ endpoint ของ RDS ไม่ใช่ IP เพราะ certificate ออกให้ชื่อนั้น

ตรวจผลด้วย `lambdas/rds_diagnostic.py` (direct invoke): ฟิลด์ `tls` ในคำตอบบอกว่าเชื่อมต่อแบบเข้ารหัสหรือไม่
และ `server_certificate_verified` เป็น `true` เมื่อเปิดการตรวจแล้วต่อได้

ทดสอบแล้วกับ PostgreSQL 16 ในเครื่องที่เปิด TLS ด้วย CA ทดสอบ: CA ถูกต่อได้, CA อื่นและ bundle ของ RDS ถูกปฏิเสธ,
server ที่ไม่มี TLS ถูกปฏิเสธ, ไฟล์ CA หายแล้วไม่ต่อ **ยังไม่ได้ทดสอบกับ RDS จริง** จึงยังไม่ได้ตั้งค่านี้ในสคริปต์ติดตั้ง
ให้ตั้งที่ Lambda ที่ใช้อยู่ก่อน รัน diagnostic แล้วค่อยใส่ในสคริปต์

## ตรวจ isolation สองผู้ใช้ด้วย probe (รันซ้ำได้)

`lambdas/provisioning/isolation_probe.py` สร้างผู้ใช้ทดสอบ 2 คน (ID คงที่ `0badc0de0001`, `0badc0de0002`)
และใช้ ID ที่สาม `0badc0de0003` เฉพาะข้อ P18
ลองอ่าน/เขียน/แก้สิทธิ์ข้ามกันในฐานะ role ของแต่ละคน บันทึกผลเป็นตาราง PASS/FAIL/INFO แล้วลบผู้ใช้ทั้งสองทิ้ง
ไม่สร้างหรือลบอย่างอื่น และไม่พิมพ์รหัสผ่าน ตรวจ 19 ข้อ (P01–P19) รวมสิทธิ์ข้าม schema, `public`,
การยกระดับสิทธิ์, `search_path`, `statement_timeout`, `CONNECTION LIMIT 3` และการลบ tenant ที่มีตาราง รวมถึงการรันหลายคำสั่งใน request เดียว และการที่ผู้ใช้แก้ค่า default ของ role ตัวเอง

P15–P18 ตรวจว่าลบ tenant ได้แม้ role มีของอยู่นอก schema ตัวเอง ซึ่งเดิมทำให้ `DROP ROLE` ล้มด้วย `2BP01`
แล้ว schema กับข้อมูลค้างอยู่:

- P15: role เป็นเจ้าของ large object และตั้ง `ALTER DEFAULT PRIVILEGES`
- P16: tenant อีกคน `GRANT` สิทธิ์บนตาราง ฟังก์ชัน large object และ default privileges ของตัวเองให้ role นี้
- P17: มี session เปิดค้างพร้อม temp table และ session นั้นต้องถูกตัดหลังลบ
- P18: tenant สองคนส่งสิทธิ์บน large object ต่อกันเป็นทอด (เจ้าของให้ `WITH GRANT OPTION` แล้วคนกลาง grant ต่อ)
  ไปถึง tenant คนที่สาม ซึ่งต้องยังลบได้

P19 ตรวจว่าโค้ดของ tenant ปิด limit เวลาไม่ได้: ฟังก์ชัน `IMMUTABLE` ที่เรียก
`set_config('statement_timeout', '0', false)` จะถูกรันตอน PostgreSQL วางแผนคำสั่ง ข้อนี้ส่งคำสั่งอ่านหนึ่งคำสั่ง
และคำสั่งแก้ข้อมูลหนึ่งคำสั่งผ่าน `db.run_read_query` กับ `db.run_statement` (ทางเดียวกับ query handler)
ด้วยงบเวลา 2 วินาที แล้วให้คำสั่ง sleep 6 วินาที ทั้งสองต้องถูกยกเลิกด้วย `57014` ใช้เวลารวมประมาณ 4 วินาที

ถ้าการลบผู้ใช้ทดสอบตอนจบ run ไม่สำเร็จ ตารางผลจะมีแถว `CLEANUP` เป็น FAIL และยังพิมพ์ผลข้ออื่นครบ
ส่วน error อื่นระหว่างทาง (เช่น ต่อฐานข้อมูลไม่ได้) ยังจบด้วย traceback

Local (ตั้ง environment variables ตามหัวข้อด้านบนก่อน):

```powershell
python -m lambdas.provisioning.isolation_probe --run
```

บน RDS ต้องรันจากใน VPC เช่น Lambda direct invoke ด้วย handler
`lambdas.provisioning.isolation_probe.lambda_handler` และ payload `{"confirm": "RUN_ISOLATION_PROBE"}`
(ใช้ environment variables ชุดเดียวกับ Router) ถ้าค้างจากรอบก่อนให้ส่ง `{"confirm": "RUN_ISOLATION_PROBE", "cleanup_only": true}`
ผล P11 เป็น INFO: บอกว่า role ของผู้ใช้เห็นชื่อ schema/ตาราง/role ของ tenant อื่นใน catalog ได้หรือไม่
(ไม่ใช่การอ่านข้อมูลในตาราง) ผลรันบน PostgreSQL 16 local (13 ต.ค.): ผ่านทุกข้อยกเว้น P11 ที่เป็น INFO, P11 เห็นชื่อ schema และตารางของ tenant อื่นใน
`pg_namespace`/`pg_class` แต่ไม่เห็นใน `information_schema.tables` รอบนี้รันสองแบบ: master เป็น superuser
และ master ที่ไม่ใช่ superuser (ใกล้กับ master ของ RDS) ได้ผลเหมือนกัน

master ของ RDS ไม่ใช่ superuser และ Docker Compose ในเครื่องให้ superuser ซึ่งข้ามการตรวจสิทธิ์หลายจุด
ถ้าแก้ `drop_playground` ให้รัน probe กับ master แบบไม่ใช่ superuser ด้วย สร้างได้ดังนี้ (รันด้วย superuser ครั้งเดียว)
แล้วตั้ง `LOCAL_MASTER_USER`, `LOCAL_MASTER_PASSWORD`, `LOCAL_MASTER_DATABASE` และ `DB_NAME` ให้ชี้ไปที่ role และ database นี้:

```sql
CREATE ROLE rdslike LOGIN PASSWORD 'localpass' CREATEROLE CREATEDB NOSUPERUSER;
CREATE DATABASE playground_rdslike OWNER rdslike;
```

ข้อจำกัดของ `drop_playground` ที่รู้:

- ถ้า role เป็นเจ้าของ object จำนวนมากเกินจำนวน lock ที่ฐานข้อมูลถือได้ในหนึ่ง transaction การลบรอบแรกจะล้มด้วย `53200`
  แล้ว `drop_playground` จะลบ object ของ role ทีละ 100 ตัวต่อ transaction (ตาราง view sequence ฟังก์ชัน type
  และ large object) จากนั้นรัน transaction ลบเดิมอีกครั้ง แต่ละชุด commit เอง ถ้า Lambda หมดเวลากลางทาง
  ครั้งถัดไปจะลบต่อจากที่ค้าง ลองแล้วบน PostgreSQL 16 local ทั้ง master แบบ superuser และไม่ใช่ superuser:
  large object 20,000 ตัวใช้ประมาณ 7 วินาที, ตาราง 3,000 ตารางกับฟังก์ชัน 1,500 ตัวใช้ประมาณ 4 วินาที
  แต่ละชุดลบ object ที่ใหม่ที่สุดก่อน เพื่อให้ของที่พึ่งพาตารางอื่น (view, ตารางลูกของ inheritance) ถูกลบก่อนตารางแม่
  sequence ของคอลัมน์ identity ไม่ถูกลบแยก มันไปพร้อมตาราง และ object ที่ลบไม่ผ่านจะถูกข้ามไปให้ชุดถัดไป
  ลองแล้วเพิ่ม: ตาราง 2,500 ตารางที่มีคอลัมน์ identity, ตารางแม่ที่มีลูก 4,000 ตัว และตาราง partition
  ยังไม่มี quota จำกัดจำนวน object ต่อผู้ใช้ และ object ชนิดอื่น (เช่น operator) จำนวนมากยังทำให้ลบไม่ได้
  `POST /api/dataset/reset` ยังใช้ `DROP SCHEMA ... CASCADE` ของตัวเอง ผู้ใช้ที่มี object มากขนาดนี้จึง reset ไม่ได้ (ได้ `500`)
  ถ้าการลบล้มกลางทางหลังเริ่มลบเป็นชุด master จะยังเป็นสมาชิกของ role นั้นจนกว่าจะลบสำเร็จ
- ถ้า role เป็นเจ้าของ object ใน database อื่น (เช่น `postgres`) จะยังลบไม่ได้
  ผู้ใช้ทำแบบนั้นผ่านแอปไม่ได้ เพราะ Router ต่อให้เฉพาะ database `playground`
- ถ้า tenant สองคนที่ grant สิทธิ์ไขว้กันถูกลบพร้อมกันพอดี ฝั่งหนึ่งอาจได้ deadlock (`40P01`) ลองใหม่แล้วผ่าน
- บน RDS จริง Person 1 รายงานเมื่อ 13 ต.ค. ว่า P15–P18 ผ่านทั้งหมดหลัง redeploy ([ผล](https://github.com/dewdew978/Cloud-AWS/pull/45#issuecomment-6144816327)) การลบเป็นชุดเมื่อเจอ `53200` และข้อ P19 ยังไม่ได้รันบน RDS
