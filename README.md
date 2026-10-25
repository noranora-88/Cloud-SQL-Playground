<div align="center">

<img src="assets/hero.svg" width="100%" alt="Cloud SQL Playground: SQL terminal ส่งคำขอผ่าน API Gateway และ Lambda ไปยัง PostgreSQL โดยมีเส้นข้อมูลเคลื่อนไหว">

# Cloud SQL Playground

พื้นที่ทดลอง SQL แบบแยก database และ role รายผู้ใช้ (`stu_<uid>`) บน PostgreSQL และบริการ AWS แบบ serverless

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![AWS](https://img.shields.io/badge/AWS-Lambda%20%7C%20API%20Gateway-FF9900?logo=amazonaws&logoColor=white)
![React](https://img.shields.io/badge/React-19%20%2B%20Vite-61DAFB?logo=react&logoColor=black)

</div>

Cloud SQL Playground เป็นเว็บให้นักศึกษาฝึกเขียน SQL กับ PostgreSQL จริงโดยไม่ต้องติดตั้งอะไรเอง ผู้ใช้เข้าสู่ระบบ กดสร้างพื้นที่ทดลองของตัวเอง แล้วรัน SQL ในหน้าเว็บได้ทันที พื้นที่ของแต่ละคนเป็น database แยกกัน คนอื่นเข้าไม่ได้ และระบบลบพื้นที่ที่ไม่มีการใช้งานเกิน 30 นาทีให้อัตโนมัติ ทำเป็นงานวิชา Cloud Infrastructure บน AWS Academy Learner Lab โดยทีม 2 คน

## ผู้ใช้ทำอะไรได้

- เข้าสู่ระบบแล้วสร้าง Playground ของตัวเอง ระบบสร้าง database `stu_<user_id>` และ role ชื่อเดียวกัน ผู้ใช้ทำงานใน schema `workspace` โดย `user_id` เป็นเลขฐานสิบหกตัวพิมพ์เล็ก 12 ตัวที่มาจาก JWT ที่ตรวจแล้ว
- นำเข้าชุดข้อมูลตัวอย่างสามชุด (`school`, `shop`, `company` รวม 14 ตาราง) แล้วรัน SQL ผ่าน Monaco editor ดูผลเป็นตาราง ดู ER diagram ดูประวัติ query และสร้างลิงก์แชร์ผลได้
- ฝึกกับโจทย์ SQL 30 ข้อพร้อมคำใบ้และเฉลย (ระบบไม่ตรวจคำตอบให้)
- ยังอัปโหลด CSV ของตัวเองไม่ได้ API มีแค่ `POST /upload-url` ที่ออก presigned URL และไม่มีโค้ดที่นำไฟล์เข้าฐานข้อมูล หน้าเว็บไม่มีปุ่มอัปโหลด
- ถูกจำกัดที่ระดับฐานข้อมูล: role ละ 3 การเชื่อมต่อ, `statement_timeout` 10 วินาที, รับ SQL ครั้งละหนึ่งคำสั่ง และบล็อกคำสั่งอันตราย
- ผู้ดูแล (บัญชี `admin`) ดูรายการผู้ใช้และ playground ได้ผ่านหน้า Admin Dashboard ([docs/admin-dashboard.md](docs/admin-dashboard.md))

## เทคโนโลยีที่ใช้

| ส่วน | ใช้อะไร | หน้าที่ |
|---|---|---|
| หน้าเว็บ | React 19, Vite, Monaco editor บน S3 แบบ static website | แสดง editor ตารางผล ER diagram และประวัติ ให้ผู้ใช้เปิดผ่านเบราว์เซอร์ |
| API | API Gateway (HTTP API) และ Router Lambda (Python 3.12) | รับคำขอจากหน้าเว็บ แล้วส่งทุก route ไป Router ตัวเดียวที่เรียก handler ของ login, session, dataset, schema, query และ share |
| ฐานข้อมูลผู้ใช้ | Amazon RDS for PostgreSQL 16 (`db.t3.micro`) เชื่อมด้วย `pg8000` | เก็บ database ของผู้ใช้แต่ละคน (`stu_<uid>`) ที่ผู้ใช้รัน SQL ใส่ได้ |
| ยืนยันตัวตน | JWT (HS256), Lambda Authorizer, รหัสผ่านแฮชด้วย PBKDF2-HMAC-SHA256 | ตรวจ token ทุกคำขอที่ต้องล็อกอิน และดึง `user_id` จาก token เท่านั้น ไม่รับจาก client |
| สถานะระบบ | DynamoDB `sqlpg-users`, `sqlpg-playgrounds` | เก็บบัญชีผู้ใช้ สถานะและ lease ของ playground ประวัติ query 30 รายการ และลิงก์แชร์ |
| ความลับ | AWS Secrets Manager | เก็บ `jwt-secret`, รหัส master ของ RDS (`sqlpg/master-credentials`) และรหัสรายผู้ใช้ (`sqlpg/pg/<uid>`) |
| ล้างทรัพยากร | EventBridge (ทุก 5 นาที) และ Cleanup Lambda | ลบ database, role, secret และ metadata ของ playground ที่ว่างเกิน 30 นาที |
| เครือข่าย | VPC 10.0.0.0/16, private subnet 2 AZ, ไม่มี IGW และ NAT, VPC endpoint ของ S3, DynamoDB และ Secrets Manager | ให้ Lambda ใน VPC เข้าฐานข้อมูลและบริการ AWS ได้โดยไม่ออกอินเทอร์เน็ต (กำหนดใน `infra/vpc-core.yaml`) |
| การเฝ้าดู | CloudWatch Logs, dashboard `sqlpg-person5-ops` และ alarm ของ Cleanup | ดู log และสถานะ Lambda (เทมเพลตอยู่ใน `infra/person5-ops.yaml`) |

## สถาปัตยกรรมและเส้นทางของคำขอ

![สถาปัตยกรรมบน AWS us-east-1: ผู้ใช้เปิดเว็บจาก S3 และเรียก API Gateway ซึ่งตรวจ JWT แล้วส่งให้ Router Lambda ใน VPC Router ใช้ RDS PostgreSQL (Primary และ Standby) และผ่าน VPC endpoint ไป S3, DynamoDB และ Secrets Manager ส่วน EventBridge เรียก sqlpg-cleanup ทุก 5 นาที](docs/images/architecture.png)

ลำดับของลูกศรในภาพ:

1. ผู้ใช้เปิดหน้าเว็บ (React) จาก S3 แล้วเรียก API Gateway (HTTP API) ผ่าน HTTPS
2. API Gateway ให้ JWT Authorizer ตรวจ token ก่อน Authorizer เป็นโค้ดใน Router Lambda ไม่ใช่ Lambda แยก
3. คำขอที่ผ่านไปที่ Router Lambda (`test-infra-lambda`) ใน VPC ซึ่งรวม handler ของ login, admin, session, dataset, schema, query และ share ไว้ในโมดูลเดียว
4. Router ใช้ RDS PostgreSQL ตรง ส่วน S3 (ชุดข้อมูล CSV), DynamoDB (`users`, `playgrounds`) และ Secrets Manager (JWT key, รหัสผ่าน DB) ใช้ผ่าน VPC endpoint ที่ไม่ผ่านอินเทอร์เน็ต
5. EventBridge เรียก `sqlpg-cleanup` ทุก 5 นาที เพื่อลบ playground ที่ว่างเกิน 30 นาที โดยใช้ RDS, DynamoDB และ Secrets Manager

ภาพวาด subnet ตามโค้ด IaC (10.0.11.0/24 AZ 1a และ 10.0.12.0/24 AZ 1b) จุดที่ของที่ deploy จริงต่างจากสคริปต์และ IaC (ตามรายงานของ 607space ที่ทีมยังไม่ได้ตรวจเอง): `infra/vpc-core.yaml` กำหนด private subnet 2 AZ แต่ที่ deploy จริงอยู่ AZ เดียว (รวมถึง endpoint ของ Secrets Manager), RDS เป็น Multi-AZ (ภาพแสดงเป็นค่าฐาน) ทั้งที่สคริปต์สร้างเป็น Single-AZ, Router timeout 60 วินาทีทั้งที่สคริปต์ตั้ง 15 วินาที (API Gateway ตัดที่ 30 วินาที) และ EventBridge rule เปิดอยู่ทั้งที่สคริปต์สร้างเป็น `DISABLED`

เส้นทางของคำสั่ง SQL หนึ่งคำสั่ง (`POST /api/query/execute`):

![เส้นทางคำสั่ง SQL 5 ขั้น: รับคำขอและอ่าน user_id จาก token, SQL Guard ตรวจคำสั่งต้องห้าม (ติดแล้วตอบ 403 BLOCKED), ต่อฐานข้อมูลด้วย role stu_uid ไม่เกิน 3 connection, รัน SQL ภายในงบ 10 วินาที (เกินเวลาตอบ 408), ตอบกลับไม่เกิน 1,000 แถวหรือราว 2 MiB และบันทึกประวัติ 30 รายการลง DynamoDB](docs/images/request-flow.png)

1. Router รับคำขอและอ่าน `user_id` จาก token ที่ Authorizer ตรวจแล้ว ไม่ใช่จากคำขอ และจอง lease ของ playground ใน DynamoDB ก่อนแตะฐานข้อมูล (ถ้ามีคำขออื่นถืออยู่จะได้ 409 ขั้นนี้ไม่แสดงในภาพ)
2. SQL Guard ตรวจคำสั่งต้องห้ามด้วย regex ถ้าติดตอบ 403 BLOCKED และไม่ถึงฐานข้อมูล
3. Router ต่อ database `stu_<uid>` ด้วย role ของผู้ใช้เอง (ไม่เกิน 3 connection) ตั้ง `search_path = workspace`
4. PostgreSQL รัน SQL (และ EXPLAIN ถ้าขอ) ภายในงบ 10 วินาที เกินเวลาตอบ 408 (SQLSTATE 57014)
5. ผลลัพธ์ถูกตัดที่ 1,000 แถวหรือราว 2 MiB ส่วนประวัติ 30 คำสั่งล่าสุด (SUCCESS, ERROR หรือ BLOCKED) บันทึกลง `sqlpg-playgrounds` และคืน lease

ไม่มีผู้ใช้เชื่อมต่อ RDS โดยตรง ผู้ใช้ส่ง SQL ผ่าน Router เท่านั้น มีเพียง `GET /health`, `POST /auth/login` และการอ่านลิงก์แชร์ที่ไม่ต้องใช้ JWT รายละเอียดทุก route อยู่ใน [docs/api.md](docs/api.md)

## ข้อจำกัดที่รู้และสถานะ

- ไม่มี quota ดิสก์ต่อผู้ใช้ และทุกคนใช้ RDS ตัวเดียว ยังไม่ได้วัดเพดานของ RDS เมื่อมีหลายผู้ใช้พร้อมกัน
- ลิงก์แชร์ใช้ id สั้นและไม่หมดอายุ
- หน้าเว็บให้บริการผ่าน HTTP ไม่มี CloudFront (Learner Lab ปฏิเสธ)
- SQL guard เป็น denylist ด่านจริงคือสิทธิ์ของ role
- ตัวเลขผลทดสอบและค่าที่ deploy บน AWS ส่วนใหญ่เป็นรายงานของสมาชิกทีมที่ทีมยังไม่ได้ตรวจเอง แยกไว้ใน [docs/project-status.md](docs/project-status.md)

## Tutorials

### 1. รันในเครื่อง (ฐานข้อมูล และ frontend แบบ mock)

ส่วนฐานข้อมูลต้องมี Docker และ Docker Compose รันที่ root ของ repository:

```bash
git clone https://github.com/Synthesizzz/Cloud-SQL-Playground.git
cd Cloud-SQL-Playground
docker compose up -d
docker compose ps
```

Compose เปิด PostgreSQL 16 ที่ `127.0.0.1:5432` พร้อมฐานข้อมูล `playground` (รหัส `localdev` ใช้เฉพาะเครื่องพัฒนา) `docker compose ps` ควรแสดง service `postgres` เป็น `healthy` เมื่อพร้อม การเตรียม template database, การสร้างผู้ใช้ทดสอบในเครื่อง และการตรวจ isolation อยู่ในหัวข้อ "ใช้บนเครื่องตัวเอง" ของ [database/README.md](database/README.md) (ต้องสร้าง master ที่ไม่ใช่ superuser ตามนั้น) ไม่ได้ลองรันครบทุกขั้นเพื่อเขียน README นี้

ส่วนหน้าเว็บต้องใช้ Node.js 22.12 ขึ้นไป หน้าเว็บใช้ mock โดยปริยาย จึงลองได้โดยไม่ต้องมี AWS และไม่ต้องมีฐานข้อมูล:

```bash
cd frontend
npm ci
npm run dev
```

เปิด URL ที่ Vite แสดงในเทอร์มินัล ล็อกอินด้วยบัญชี mock `student1@test.com` หรือ `student2@test.com` รหัส `Demo#2026` แถบด้านบนของหน้าเว็บบอกโหมดที่ใช้อยู่ (mock หรือ API จริง) รายละเอียดอยู่ใน [frontend/README.md](frontend/README.md)

### 2. รัน test

Backend (ต้องระบุชื่อ module เพราะ `tests/` ไม่ใช่ package จึงใช้ `unittest discover` ไม่ได้ ชุดนี้ใช้ mock ของ AWS และฐานข้อมูล ไม่แตะบริการจริง):

```bash
pip install -r requirements.txt
python -m unittest tests.test_auth_utils tests.test_authorizer tests.test_cleanup tests.test_dataset_catalog tests.test_dataset_exercises tests.test_dataset_files tests.test_dataset_handler tests.test_dataset_importer tests.test_db tests.test_isolation_probe tests.test_login tests.test_person5_cost tests.test_provisioning_lab tests.test_query_handler tests.test_run_live_e2e tests.test_run_live_security tests.test_seed_users tests.test_session tests.test_setup_databases tests.test_setup_new_account lambdas.dataset.test_importer
```

ผลที่ควรเห็นคือบรรทัดสุดท้ายเป็น `OK` Frontend:

```bash
cd frontend
npm test
npx playwright install chromium
npm run test:browser
```

Browser test บังคับใช้ mock และบล็อก request ที่ออกนอก localhost บน Windows เลือก Edge ได้ด้วย `$env:PW_BROWSER_CHANNEL='msedge'` ก่อน `npm run test:browser` ชุดตรวจชุดข้อมูล 57 รายการ (`database/check_datasets.py`) และ isolation probe ต้องมี PostgreSQL ในเครื่อง ดูคำสั่งใน [database/README.md](database/README.md)

### 3. Seed ผู้ใช้เดโม

ระบบยังไม่มีการสมัครสมาชิก ใช้บัญชีเดโมที่สร้างไว้ล่วงหน้าใน DynamoDB `sqlpg-users` ต้องมี AWS credentials ของบัญชีเป้าหมายและตาราง `sqlpg-users` ต้องมีอยู่แล้ว:

```bash
export AWS_REGION=us-east-1
export DEMO_DEFAULT_PASSWORD='<รหัสเดโมที่ต้องการ>'   # ถ้าไม่ตั้ง ใช้ค่าเริ่มต้นใน lambdas/login/seed_users.py
python seed_users.py
```

สคริปต์สร้างผู้ใช้ 4 คน (`student1@test.com`, `student2@test.com`, `student3@test.com` และ `admin@test.com`) พิมพ์ `seeded <email>` ต่อคนที่สร้างใหม่ และ `kept existing <email>` ถ้ามีอยู่แล้ว (ไม่ทับของเดิม) แต่ละคนได้ `user_id` ใหม่ทุกครั้งที่สร้าง ใน PowerShell ใช้ `$env:AWS_REGION="us-east-1"` แทน `export` สคริปต์ `scripts/setup_new_account.py` ทำขั้นตอนนี้ให้เองในการ deploy

### 4. Deploy ขึ้น AWS Learner Lab

รายละเอียดเพิ่มอยู่ใน [docs/account-migration-guide.md](docs/account-migration-guide.md) สคริปต์ทำเฉพาะขั้นที่ 1 และ 2 ส่วนขั้นที่ 3 ถึง 6 ต้องทำเอง ข้อความ `PROVISIONING COMPLETE` ที่สคริปต์พิมพ์หมายถึงสร้างทรัพยากรครบ ไม่ใช่ใช้งานได้ทันที

ข้อกำหนดล่วงหน้า:

- AWS Academy Learner Lab ที่เปิดอยู่ region `us-east-1` ใช้ role `LabRole` ที่มีอยู่แล้ว (สคริปต์ไม่สร้าง IAM role)
- Python 3.12 (3.11 ขึ้นไป), AWS CLI v2, Git และ Node.js 22.12 ขึ้นไป (สำหรับ build หน้าเว็บ)
- credentials ชั่วคราวของ Lab ใส่ใน `~/.aws/credentials` ตรวจด้วย `aws sts get-caller-identity` ห้ามส่งลงแชตหรือ Git และต้องใส่ใหม่ทุกครั้งที่เปิด Lab

ขั้นตอน:

1. รันสคริปต์ที่ root ของ repository:

   ```bash
   pip install -r requirements.txt
   python scripts/setup_new_account.py --region us-east-1
   ```

   ตัวเลือก: `--skip-rds-wait` สร้าง RDS แบบไม่รอ สคริปต์หยุดก่อน deploy Lambda ที่ต้องใช้ฐานข้อมูล ให้รันซ้ำโดยไม่ใส่ flag เมื่อ RDS พร้อม (รหัสผ่านที่เก็บไว้ถูกใช้ต่อ) ส่วน `--reset-master-password` ใช้เฉพาะ instance `sqlpg-postgres` เดิมที่ secret ไม่มีรหัสผ่าน

2. สิ่งที่สคริปต์สร้าง (ตรวจจาก `scripts/setup_new_account.py` ที่ commit `5b56972`): stack CloudFormation `sql-playground-vpc` จาก `infra/vpc-core.yaml`, secret `jwt-secret`, ตาราง DynamoDB `sqlpg-users`, `sqlpg-playgrounds`, `sqlpg-shares`, `sqlpg-query-history` พร้อม seed บัญชีเดโม (สองตารางหลังไม่มีโค้ดไหนใช้ ดู [database/README.md](database/README.md)), bucket `sqlpg-data-2026-<account_id>` พร้อมอัปโหลด CSV สามชุด, RDS `sqlpg-postgres` (PostgreSQL 16.9, `db.t3.micro`, 20 GB gp2, ไม่เปิดสาธารณะ, Single-AZ), Lambda `test-infra-lambda` (Router, handler `app.lambda_handler`, 15 วินาที, 128 MB) และ `sqlpg-cleanup` (handler `lambdas.cleanup.app.handler`, 120 วินาที, 256 MB), API Gateway `sqlpg-http-api` พร้อม authorizer และ route ตาม `docs/api.md`, EventBridge rule `sqlpg-cleanup-every-5min` สถานะ `DISABLED` สคริปต์พิมพ์ API Gateway base URL ตอนจบ

3. สร้าง template database `stu_template` (สคริปต์ไม่ทำ) ถ้าไม่ทำ playground จะไม่มีชุดตัวอย่าง `sample_*` และ database อื่นของ master ยังเปิดให้ผู้ใช้ต่อได้ ต้อง invoke `lambdas.provisioning.setup_databases.lambda_handler` ในรูปแบบเดียวกับ Router (อยู่ใน VPC เดียวกัน timeout อย่างน้อย 60 วินาที) ด้วย payload `{"confirm": "SETUP_DATABASES"}` (เพิ่ม `"rebuild": true` ถ้าชุดข้อมูลเปลี่ยน) แล้วตรวจว่าผลลัพธ์ `still_open` เป็น `[]` ตรวจไม่ได้จากไฟล์ว่าทีมสร้าง Lambda ตัวนี้อย่างไร เพราะสคริปต์ไม่สร้างให้ ดู `database/README.md` และ docstring ของ `lambdas/provisioning/setup_databases.py`

4. Build และขึ้นหน้าเว็บ (สคริปต์ไม่ทำ):

   ```bash
   cd frontend
   npm ci
   # ใน .env ตั้ง VITE_API_BASE เป็น API Gateway base URL และ VITE_USE_MOCK=false
   npm run build
   ```

   แล้วอัปโหลดผลลัพธ์ขึ้น S3 ที่เปิด static website hosting สคริปต์ไม่สร้าง bucket ของหน้าเว็บ ตรวจไม่ได้จากไฟล์ว่าทีมตั้ง website hosting และ bucket policy อย่างไร

5. เปิด Cleanup (สคริปต์สร้างไว้ปิด): เปิด rule `sqlpg-cleanup-every-5min` ตั้ง `DRY_RUN=false` ทั้ง Router และ Cleanup และตั้ง `IDLE_MINUTES` ให้ตรงกัน ขั้นตอนตรวจก่อนเปิดจริงอยู่ใน [docs/person5-ops-runbook.md](docs/person5-ops-runbook.md)

6. Multi-AZ (สคริปต์ไม่ทำ): สคริปต์สร้าง RDS แบบ Single-AZ ระบบที่นำเสนอเป็น Multi-AZ ตามรายงานของสมาชิกทีม แต่ใน repository ไม่มีคำสั่งหรือขั้นตอนที่ใช้เปลี่ยน จึงตรวจไม่ได้ว่าทำอย่างไร ทำแล้วต้นทุนสูงขึ้น (ดู [docs/project-status.md](docs/project-status.md))

ถ้าต้องการ timeout ของ Router ที่ deploy จริง (60 วินาที) ต้องปรับเอง สคริปต์ตั้ง 15 วินาที และ API Gateway ตัดที่ 30 วินาทีอยู่ดี

### 5. ตรวจหลัง deploy

ตั้ง `<api-url>` เป็น base URL ที่สคริปต์พิมพ์ บัญชีและรหัสผ่านทดสอบตั้งเป็น environment variable ใน shell เท่านั้น ห้ามเขียนลงไฟล์

1. ตรวจว่า API ตอบ:

   ```bash
   curl <api-url>/health
   ```

   ควรได้ HTTP 200 และ body `{"status": "ok"}` (ตรวจจาก `app.py`) route นี้ไม่แตะฐานข้อมูล จึงตอบได้แม้ RDS หยุดอยู่

2. ตรวจเส้นทางหลักครบวงจร (ต้องตั้ง `E2E_EMAIL` และ `E2E_PASSWORD` ของบัญชีเดโมที่แยกไว้และยังไม่มี playground):

   ```bash
   python tests/run_live_e2e.py --base-url <api-url> --run
   ```

3. ตรวจความปลอดภัยผ่าน HTTP (ต้องตั้ง `SEC_EMAIL_A`, `SEC_PASSWORD_A`, `SEC_EMAIL_B`, `SEC_PASSWORD_B` ของบัญชีว่างสองบัญชี):

   ```bash
   python tests/run_live_security.py --base-url <api-url> --run
   ```

   สคริปต์ทั้งสองพิมพ์สถานะ HTTP ของแต่ละขั้น ไม่พิมพ์รหัสผ่านหรือ token เงื่อนไขและข้อควรระวังอยู่ใน [docs/live-e2e.md](docs/live-e2e.md) และ [docs/live-security.md](docs/live-security.md) ในรายงานของ security `BLOCKED` ไม่ใช่การผ่าน

4. ตรวจ isolation 21 ข้อบน RDS: รันจากใน VPC เป็น Lambda direct invoke ด้วย handler `lambdas.provisioning.isolation_probe.lambda_handler` ดูรูปแบบ payload และวิธีอ่านผลใน [database/README.md](database/README.md) ในเครื่องใช้ `python -m lambdas.provisioning.isolation_probe --run`

### 6. ดูแลระบบ

หยุดและเปิด RDS เพื่อประหยัดงบ (งบ Learner Lab มีจำกัด):

```bash
aws rds stop-db-instance --db-instance-identifier sqlpg-postgres
aws rds start-db-instance --db-instance-identifier sqlpg-postgres
```

ตอนหยุด ทุก endpoint ที่แตะฐานข้อมูลใช้ไม่ได้ ต้องเปิดและรอให้สถานะ RDS เป็น `available` ก่อนทดสอบหรือนำเสนอ ส่วน `GET /health` ยังตอบได้ตามปกติ

ค่า environment ที่สคริปต์ตั้งให้ Lambda (ดูรายละเอียดฝั่งฐานข้อมูลใน "Environment variables บน AWS" ของ [database/README.md](database/README.md)):

| ตัวแปร | Router | Cleanup | ความหมาย |
|---|---|---|---|
| `DB_HOST` | มี | มี | endpoint ของ RDS |
| `DB_PORT` | `5432` | ไม่ตั้ง | พอร์ตของ PostgreSQL |
| `DB_NAME` | `playground` | `playground` | database ของ master ที่ใช้สร้างและลบ role/database |
| `DB_SECRET_NAME` | `sqlpg/master-credentials` | เหมือนกัน | secret ของ master |
| `JWT_SECRET_NAME` | `jwt-secret` | ไม่ตั้ง | secret สำหรับเซ็นและตรวจ JWT |
| `USERS_TABLE` | `sqlpg-users` | ไม่ตั้ง | ตารางผู้ใช้ |
| `PLAYGROUNDS_TABLE` | `sqlpg-playgrounds` | เหมือนกัน | ตารางสถานะ playground |
| `DATA_BUCKET` | bucket ข้อมูล | ไม่ตั้ง | S3 ที่เก็บชุดข้อมูลตัวอย่าง |
| `IDLE_MINUTES` | `30` | `30` | เวลาว่างก่อนถูกลบ ต้องตั้งให้ตรงกัน |
| `DRY_RUN` | ไม่ตั้งในสคริปต์ | `true` | `true` คือตรวจรายชื่ออย่างเดียว ไม่ลบจริง |
| `DB_SSL_CA_FILE` | ไม่ตั้ง | ไม่ตั้ง | ถ้าตั้งเป็น `lambdas/shared/rds-us-east-1-bundle.pem` ระบบจะตรวจใบรับรองของ RDS |

เปิดหรือปิด Cleanup: เปลี่ยนสถานะของ EventBridge rule `sqlpg-cleanup-every-5min` ใน Console หรือด้วย AWS CLI (คำสั่ง `aws events enable-rule` และ `disable-rule` ไม่ได้อยู่ใน repository จึงตรวจกับไฟล์ไม่ได้) และดู log ของ Lambda ใน CloudWatch Logs ที่ `/aws/lambda/<ชื่อ function>` ขั้นตอนทดสอบ Cleanup ทีละขั้นและวิธีเก็บหลักฐานอยู่ใน [docs/person5-ops-runbook.md](docs/person5-ops-runbook.md)

ข้อมูลที่ไม่ถูกย้ายไปบัญชีใหม่: database ของผู้ใช้, ประวัติ query, ลิงก์แชร์ และผู้ใช้ที่ admin สร้างเพิ่ม seed ผู้ใช้เดโมใช้รหัสผ่านตั้งต้นร่วมกัน เหมาะกับเดโมเท่านั้น

## โครงสร้าง repository

| path | หน้าที่ |
|---|---|
| [`app.py`](app.py) | Router Lambda: รับทุก route จาก API Gateway แล้วส่งต่อให้ handler |
| [`lambdas/shared/`](lambdas/shared/) | ตัวช่วยเชื่อมฐานข้อมูล, Auth, lease ของ session และรูปแบบ response |
| [`lambdas/login/`](lambdas/login/) | Login handler (`app.py`) และสคริปต์ seed ข้อมูลผู้ใช้ |
| [`lambdas/authorizer/`](lambdas/authorizer/) | JWT Authorizer ตรวจสอบ Token |
| [`lambdas/session/`](lambdas/session/) | สร้าง ดูสถานะ และลบ Playground รวมถึง presigned URL สำหรับอัปโหลด |
| [`lambdas/provisioning/`](lambdas/provisioning/) | `setup_databases.py` เตรียม template database ครั้งแรกต่อ server, `isolation_probe.py` ชุดตรวจ isolation และ `app.py` ทางทดสอบผ่าน Lambda lab ทางที่แอปใช้จริงคือ `POST /session` → `db.create_playground` |
| [`lambdas/dataset/`](lambdas/dataset/) | Dataset Catalog และ CSV Ingestion |
| [`lambdas/schema/`](lambdas/schema/) | ข้อมูลตาราง คอลัมน์ และ key สำหรับ ER diagram |
| [`lambdas/query/`](lambdas/query/) | SQL Query Execution และ DynamoDB Query History |
| [`lambdas/playground/`](lambdas/playground/) | บันทึกและอ่านลิงก์แชร์ |
| [`lambdas/cleanup/`](lambdas/cleanup/) | Auto-Cleanup สำหรับ Playground ที่หมดอายุ |
| [`lab/`](lab/) | Lab Direct Invoke handler สำหรับงานทดสอบและตรวจสอบความปลอดภัย |
| [`frontend/`](frontend/) | หน้าเว็บ React + Vite: Login, Editor, History และหน้าแชร์ |
| [`datasets/`](datasets/) | ชุดข้อมูลตัวอย่าง `school`, `shop`, `company`: manifest (`dataset.json`), CSV และ `generate.py` ที่ใช้สร้าง CSV |
| [`database/`](database/) | SQL และการทดสอบ PostgreSQL local |
| [`infra/`](infra/) | เทมเพลต AWS, สคริปต์แพ็ก Lambda, เก็บ CloudWatch และคำนวณต้นทุน |
| [`scripts/`](scripts/) | สคริปต์ติดตั้งระบบบนบัญชี AWS ใหม่ |
| [`tests/`](tests/) | Unit test และสคริปต์ทดสอบ API จริง |
| [`docs/`](docs/) | สัญญา API, รายงานสถานะ ผลทดสอบ Security, คู่มือทดสอบ live, ต้นทุน และบันทึกปัญหา |
| [`presentation/`](presentation/) | สไลด์นำเสนอฉบับ Canva ([PDF](presentation/cloud-sql-playground.pdf)), [สคริปต์ผู้พูด](presentation/presentation-script.md) และ[สไลด์ HTML รุ่นเก่า](presentation/archive/html-deck-2026-10-13/) |

ภาพเคลื่อนไหวด้านบนเป็น SVG ใน [`assets/hero.svg`](assets/hero.svg) และหยุดเคลื่อนไหวเมื่อผู้ใช้ตั้งค่า reduced motion
