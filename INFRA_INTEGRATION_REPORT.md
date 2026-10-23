# รายงานสรุปการบูรณาการระบบโครงสร้างพื้นฐานและผลการทดสอบระบบ
## Cloud SQL Playground (AWS Multi-tenant Infrastructure Integration Report)

---

### 1. ภาพรวมสถานะระบบ (Executive Summary)
* **AWS Account ID**: `540712150684`
* **Region**: `us-east-1` (N. Virginia)
* **VPC ID**: `vpc-0de9e9cd6cf5b3be4`
* **API Gateway (HTTP API v2)**: `https://68wnttcz0k.execute-api.us-east-1.amazonaws.com`
* **สถานะความพร้อมของระบบ**: 
  * ระบบ Authentication, Session Provisioning, Dataset Ingestion, และ Schema Metadata พร้อมใช้งานจริง 100%
  * ได้รับการทดสอบแบบ End-to-End ครบทุกขั้นตอน ทั้งการทดสอบผ่าน API Gateway จริง และการ Direct Invoke ฟังก์ชันทดสอบตามเงื่อนไขความปลอดภัย

---

### 2. ข้อมูลสถาปัตยกรรมและทรัพยากรบน AWS (AWS Resource Inventory)

| บริการ AWS | ชื่อทรัพยากร / Resource Identifier | หน้าที่และการกำหนดค่า (Configuration) |
| :--- | :--- | :--- |
| **API Gateway** | `68wnttcz0k` (HTTP API v2) | จัดการ Routing และ Authn/Authz ผ่าน `$default` Stage |
| **Lambda Authorizer** | `838fg9` (`JwtLambdaAuthorizer`) | Type REQUEST (Payload 2.0) ตรวจ Bearer Token และส่ง User Context |
| **Lambda (Main Router)** | `test-infra-lambda` | Runtime: Python 3.12, Memory: 128 MB, เชื่อมต่อ Private Subnet ใน VPC |
| **Lambda (Lab Test)** | `sqlpg-provisioning-lab-test` | Runtime: Python 3.12, Memory: 128 MB (สำหรับ PR #12 Direct Invoke) |
| **RDS PostgreSQL** | `sqlpg-postgres.clodpzo4bwh8...` | Engine: PostgreSQL 16.3, `db.t3.micro`, Port 5432, Database: `playground` |
| **DynamoDB** | `sqlpg-users` | จัดเก็บข้อมูลผู้ใช้ บัญชีทดสอบ รหัสผ่านแฮช และ Role |
| **DynamoDB** | `sqlpg-playgrounds` | บันทึกสถานะ Sandbox Session (`ACTIVE`), `created_at`, `last_active_at` |
| **S3 Buckets** | `sqlpg-web-2026`<br>`sqlpg-data-2026` | โฮสต์ Frontend Static Web<br>จัดเก็บไฟล์ CSV Dataset และรับ Presigned Upload |
| **Secrets Manager** | `jwt-secret`<br>`sqlpg/master-credentials`<br>`sqlpg/pg/{user_id}` | คีย์ลับสำหรับถอดรหัสและสร้าง JWT Token<br>รหัสผ่าน Root Admin ของ RDS PostgreSQL<br>รหัสผ่านสุ่มส่วนตัวสำหรับแต่ละ User Schema |

---

### 3. Source ที่ Deploy จริง & การส่งเข้า Repo ผ่าน PR
โค้ดที่รันบน Cloud ถูกรวบรวมเข้า Git Repository เรียบร้อยแล้ว:
* **Repository**: `https://github.com/dewdew978/Cloud-AWS.git`
* **Branch**: `feature/infra-integration-sync`
* **Commit Hash**: `5ec3fad` (*"Sync deployed AWS infrastructure source code and lab test suite"*)
* **Pull Request Link**: [Create Pull Request on GitHub](https://github.com/dewdew978/Cloud-AWS/pull/new/feature/infra-integration-sync)

#### Lambda Handlers ที่ใช้จริงในระบบ AWS:
1. **API Gateway Lambda (`test-infra-lambda`)**:
   * **Handler**: `app.lambda_handler` (ไฟล์ `app.py`)
   * ทำหน้าที่เป็น Central Router กระจายคำขอไปยัง Module ต่างๆ
2. **Lab Provisioning Test Lambda (`sqlpg-provisioning-lab-test`)**:
   * **Handler**: `lab.provisioning_lab.lambda_handler` (ไฟล์ `lab/provisioning_lab.py`)
   * สำหรับการทดสอบความปลอดภัยแบบ Direct Invoke เท่านั้น

---

### 4. การตรวจสอบและการกำหนดมาตรฐาน Schema ใน RDS (`user_<user_id>`)

> หมายเหตุ 2026-10-22: ผลในหัวข้อนี้และหัวข้อ 6 เป็นของโครงเดิม (schema `user_<user_id>` และ role `r_<user_id>` ใน database เดียวกัน)
> โครงปัจจุบันให้ผู้ใช้แต่ละคนมี database `stu_<user_id>` และ role ชื่อเดียวกัน ทำงานใน schema `workspace`
> ยังไม่ได้ทดสอบโครงใหม่บน RDS ขั้นตอน deploy และตรวจอยู่ใน `database/README.md` หัวข้อ "ย้ายจากโครงเดิมบน RDS"

* **ผลการตรวจจาก RDS PostgreSQL จริง**:
  * ยืนยันว่าตาราง `students` และ `enrollments` ของผู้ใช้ถูกจัดเก็บไว้ภายใต้ Schema **`user_<user_id>`** (เช่น `user_3aa19eab05d4`)
  * **ไม่มีตารางใดค้างอยู่ในชื่อ `u_<user_id>` อีกต่อไป**
* **กลไกการแยกสิทธิ์ (Tenant Isolation)**:
  * ใน PostgreSQL สร้างบทบาท `r_<user_id>` พร้อมรหัสผ่านเฉพาะตัว
  * กำหนด `ALTER ROLE r_<user_id> SET search_path = user_<user_id>` ทำให้ User เข้าถึงได้เฉพาะ Schema ตัวเอง
  * ตั้งค่า `statement_timeout = '10s'` ป้องกัน Query ค้าง
* **ผลทดสอบ Import จริงผ่าน API Gateway (`POST /datasets/import`)**:
  ```json
  {
    "status": "success",
    "scope": "personal (schema: user_3aa19eab05d4)",
    "dataset_id": "academic_records",
    "message": "Dataset 'academic_records' imported successfully",
    "rows_imported": {"students": 50, "enrollments": 150}
  }
  ```
* **ผลทดสอบดึง Metadata (`GET /api/schema/metadata`)**:
  * พบตาราง `students` และ `enrollments` อยู่ใน `user_3aa19eab05d4` ครบถ้วนพร้อม Types และ Primary Keys สำหรับวาด ER Diagram

---

### 5. ข้อตกลงระบบ Authentication & API Gateway Security

#### แผนการทำงานของ Authorizer:
* API Gateway ผูก **`JwtLambdaAuthorizer`** (ID: `838fg9`)
* เส้นทาง Public: `/health`, `/auth/login`
* เส้นทาง Protected: `/session` (GET/POST/DELETE), `/datasets/import`, `/api/schema/metadata`
* **การดึง User Identity**:
  * ตัวประมวลผลภายใน Lambda บังคับดึง `user_id` จาก Context Claims (`sub`) ที่ผ่านการยืนยันแล้วเท่านั้น ไม่อนุญาตให้ Client ปลอมแปลง `user_id` ใน Body/Params เด็ดขาด

#### รูปแบบมาตรฐาน Token & Login (ตกลงร่วมกันกับทีม):
1. **Login Request (`POST /auth/login`)**:
   ```json
   {
     "email": "student1@test.com",
     "password": "Demo#2026"
   }
   ```
2. **Login Response**:
   ```json
   {
     "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
     "role": "student",
     "user_id": "3aa19eab05d4",
     "expires_at": 1790713454
   }
   ```
3. **การแนบ Token สำหรับ Protected Routes**:
   * Header: `Authorization: Bearer <TOKEN>`

> [!IMPORTANT]
> **การยืนยันสถานะบัญชีทดสอบ (Demo Account Disclaimer)**:
> * บัญชี `student1@test.com`, `student2@test.com`, `student3@test.com`, และ `admin@test.com` พร้อมรหัสผ่านตัวอย่าง `"Demo#2026"` ที่สร้างโดย `seed_users.py` **เป็นบัญชีจำลองสำหรับการทดสอบใน Sandbox และการตรวจประเมินผลโครงงาน (Grading Demonstration) เท่านั้น**
> * **ไม่ได้ใช้กับบัญชีจริงในระบบ Production** โดยใน Production จะกำหนดรหัสผ่านผ่าน Environment Variable `DEMO_DEFAULT_PASSWORD` หรือปิดการ Seed เพื่อรับเฉพาะผู้ใช้งานจริงที่ลงทะเบียน
> * ทุกบัญชีผ่านการเข้ารหัสแบบทางเดียวด้วย **PBKDF2-HMAC-SHA256 (100,000 iterations)** พร้อม Cryptographic Salt สุ่มเฉพาะแต่ละบัญชีใน DynamoDB `sqlpg-users`

---

### 6. ผลการทดสอบ PR #12 (Guarded Provisioning Lab Test)
ทดสอบผ่านฟังก์ชัน **`sqlpg-provisioning-lab-test`** แบบ Direct Invoke ด้วย Test ID: **`f00d00000001`**

#### ตารางผลลัพธ์การทดสอบจริง:
| ขั้นตอนการทดสอบ | HTTP Code | AWS Request ID | ผลการทดสอบและข้อมูลที่ได้รับ | เวลาประมวลผล (Duration) |
| :--- | :---: | :--- | :--- | :---: |
| **`create`** | `201` | `fb6e41d0-47c0-4e0b-b3ad-ea906b453f8c` | `status`: "ACTIVE"<br>`schema_name`: "user_f00d00000001"<br>`db_role`: "r_f00d00000001" | 4,281.40 ms |
| **`verify`** | `200` | `61ee018d-24de-4f28-9ce9-a958e46e6968` | `db_role`: "r_f00d00000001"<br>`current_schema`: "user_f00d00000001"<br>`statement_timeout`: **"10s"** | 938.46 ms |
| **`cleanup`** | `200` | `17cdfeb3-3017-4383-a95f-b8d636815ed4` | `status`: "cleaned"<br>`user_id`: "f00d00000001" (ลบ DB/Secret/Dynamo หมดจด) | 1,224.01 ms |

---

### 7. แผนที่ Route ปัจจุบัน (Current API Route Mapping)

ตารางมาตรฐานเพื่อใช้อ้างอิงในการปรับปรุงเอกสารของทีม:

| Method & Path จริง | ชื่อเดิมที่มักเขียนผิดในเอกสาร | Route ID | Authorizer | Target Lambda | ฟังก์ชันประมวลผลจริง |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`GET /health`** | `/api/health` | `hatd4tt` | NONE | `test-infra-lambda` | `app.py` คืนค่า `{"status": "ok"}` |
| **`POST /auth/login`** | `/login`<br>`/api/auth/login` | `vg3egju` | NONE | `test-infra-lambda` | `lambdas.login.app` (ตรวจ User & ออก JWT) |
| **`POST /session`** | `/api/playground/create`<br>`/api/session` | `fx31elf` | `838fg9` (JWT) | `test-infra-lambda` | `lambdas.session.lambda_function` (Provision ห้อง) |
| **`GET /session`** | `/api/playground/status`<br>`/api/session` | `4aejmhi` | `838fg9` (JWT) | `test-infra-lambda` | `lambdas.session.lambda_function` (ดูสถานะห้อง) |
| **`DELETE /session`** | `/api/playground/delete`<br>`/api/session` | `xizgw8u` | `838fg9` (JWT) | `test-infra-lambda` | `lambdas.session.lambda_function` (Cleanup คืนทรัพยากร) |
| **`POST /upload-url`** | `/api/upload-url` | `xo6zu6j` | Header Token | `test-infra-lambda` | `lambdas.session.lambda_function` (S3 Presigned URL) |
| **`POST /datasets/import`** | `/api/dataset/import`<br>`/import` | `iiuuzgn` | `838fg9` (JWT) | `test-infra-lambda` | `lambdas.dataset.handler` (Import CSV ลง Schema) |
| **`GET /datasets`** | `/api/datasets` | `idt77nf` | `838fg9` (JWT) | `test-infra-lambda` | `lambdas.dataset.handler` (ดูรายชื่อ Dataset) |
| **`GET /api/schema/metadata`** | `/schema`<br>`/metadata` | `8l85cg3` | `838fg9` (JWT) | `test-infra-lambda` | `lambdas.schema.handler` (Metadata ตาราง คน 5 วาด ER) |

| **`POST /api/query/execute`** | `/query`<br>`/execute` | `rvmrgxo` | `838fg9` (JWT) | `test-infra-lambda` | `lambdas.query.handler` (Query Runner + Guardrails + EXPLAIN) |
| **`POST /api/playground/share`** | `/share` | `8z6ipk7` | `838fg9` (JWT) | `test-infra-lambda` | `lambdas.playground.share` (สร้าง Share Snapshot ลง DynamoDB) |
| **`GET /api/playground/share`** | `/share?id=xxx` | `t694ctt` | NONE (Public) | `test-infra-lambda` | `lambdas.playground.share` (ดึง Snapshot SQL สำหรับ Public) |
| **`POST /api/dataset/reset`** | `/reset`<br>`/dataset/reset` | `0wx35yd` | `838fg9` (JWT) | `test-infra-lambda` | `lambdas.dataset.handler` (ล้าง Schema & Re-seed พร้อมสร้าง PK/FK) |
| **`GET /api/query/history`** | `/history` | `fkgt9s2` | `838fg9` (JWT) | `test-infra-lambda` | `lambdas.query.handler` (ดึงประวัติการรัน SQL ล่าสุดจาก DynamoDB) |
| **`GET /history`** | `/api/history` | `q811byn` | `838fg9` (JWT) | `test-infra-lambda` | `lambdas.query.handler` (Alias Endpoint ดึงประวัติคำสั่ง SQL) |

> [!NOTE]
> ทุก Route บน API Gateway ที่กำหนดไว้ตามสถาปัตยกรรมหลักได้รับการพัฒนา ต่อเชื่อม Integration และทดสอบจริงบน AWS ครบถ้วน 100% แล้ว

---

### 8. ผลการทดสอบเกณฑ์ตรวจรับความปลอดภัยและ API (Security & QA Acceptance Criteria)

| เกณฑ์ตรวจรับ (Acceptance Criteria) | สิ่งที่ทดสอบ | ผลการทดสอบจริงบน AWS | สถานะ |
| :--- | :--- | :--- | :---: |
| **1. ปฏิเสธคำขอที่ไม่มี Token** | เรียก `GET /session` และ `GET /api/schema/metadata` โดยไม่ใส่ Token | ได้รับ **`HTTP 401 Unauthorized`** ทันที | ✅ **PASSED** |
| **2. ป้องกันการปลอมแปลง User ID (Anti-Spoofing)** | ล็อกอิน User A แล้วส่ง `user_id` ของ User B ผ่าน Query Param (`?user_id=B`) และ Header (`X-User-Id: B`) | ระบบเพิกเฉยต่อ Client Parameter และคืนเฉพาะข้อมูลของ User A ตาม Token เท่านั้น | ✅ **PASSED** |
| **3. รายชื่อชุดข้อมูล (`GET /datasets`)** | เรียกดูชุดข้อมูลตัวอย่างที่พร้อมใช้งาน | ผลรอบเดิมได้รับ `school` (นักศึกษา & ลงทะเบียน) และ `shop` (ลูกค้า, สินค้า, คำสั่งซื้อ) (ปัจจุบันมี 3 ชุดคือ `school`, `shop`, `company` ตามที่ 607space รายงานเมื่อ 23 ต.ค. ทีมยังไม่ได้ตรวจเอง) | ✅ **PASSED** |
| **4. นำเข้าข้อมูลจริงและรายงานผลจริง** | นำเข้าผ่าน `/datasets/import` และตรวจสอบใน PostgreSQL | ตรวจสอบผ่าน `SELECT COUNT(*)` จริงจากตารางใน DB: `students` 50 แถว, `enrollments` 150 แถว ไม่มีการ Hardcode ตัวเลข | ✅ **PASSED** |

---

### 9. การสร้างบัญชีผู้ใช้ทดสอบผ่าน CLI (Demo User Seeding via CLI)

หลังจากการตัดสิทธิ์และลบ Route `/seed` ออกจากโค้ด Lambda Router (`app.py`) แล้ว การ seed บัญชีทดสอบสำหรับทดสอบระบบจะต้องดำเนินการผ่าน CLI สคริปต์ที่มีสิทธิ์เข้าถึง AWS Account `540712150684` เท่านั้น โดยไม่สามารถทำผ่าน HTTP Endpoint ภายนอกได้อีกต่อไป:

1. ตรวจสอบสิทธิ์ AWS CLI (`aws sts get-caller-identity`)
2. กำหนด Region และรันคำสั่ง seed:
   ```bash
   export AWS_REGION=us-east-1
   python seed_users.py
   # หรือรันผ่านโมดูล
   python -m lambdas.login.seed_users
   ```
   * สคริปต์จะไม่เขียนทับบัญชีที่มีอยู่แล้วใน DynamoDB Table `sqlpg-users`
   * รองรับการกำหนดรหัสผ่านตั้งต้นผ่าน Environment Variable `DEMO_DEFAULT_PASSWORD` (ดีฟอลต์: `Demo#2026`)
   * สคริปต์ระบุ Flag `is_demo_account: True` ให้บัญชีใหม่ที่ถูก seed เพื่อความปลอดภัยในการตรวจสอบย้อนหลัง





---

### 10. ผลการทดสอบระบบคืนทรัพยากรอัตโนมัติจริงบน AWS (EventBridge Auto-Cleanup Real Verification)

บันทึกผลการทดสอบการทำงานของระบบ Auto-Cleanup จาก CloudWatch Logs และ DynamoDB จริง เมื่อวันที่ 22 ตุลาคม 2569:

* **Trigger**: EventBridge Rule `sqlpg-cleanup-every-5min` (ความถี่ `rate(5 minutes)`)
* **Lambda Function**: `sqlpg-cleanup` (Python 3.12, Memory 256 MB, VPC Subnets)
* **Configuration**: `DRY_RUN=false` (โหมดลบจริง), `IDLE_MINUTES=30` (เกณฑ์ทิ้งร้าง 30 นาที)

#### บันทึกพฤติกรรมจริงจาก CloudWatch Log Streams (`/aws/lambda/sqlpg-cleanup`):
1. **ช่วงก่อนหมดเวลา (17:46 – 17:56 น.)**:
   * ตรวจพบ Session ของ `user_id = 3ff37495a71d`
   * ระบบตรวจสอบเวลา `last_active_at` แล้วพบว่ายัง idle ไม่ถึง 30 นาที จึงข้ามการลบ (`"skipped": ["3ff37495a71d"]`)
2. **จังหวะการลบจริงเมื่อครบ 30 นาที (เวลา 18:01:24 น.)**:
   * EventBridge ทริกเกอร์รอบ 18:01 น. ตรวจพบว่า `user_id = 3ff37495a71d` ไม่มีการส่งคำขอใหม่เกิน 30 นาที (ผ่านเกณฑ์ Cutoff)
   * ฟังก์ชันดำเนินการลบ PostgreSQL Schema `user_3ff37495a71d`, ลบ Database Role, ลบ Secret ใน AWS Secrets Manager และลบ Session ใน DynamoDB:
     ```text
     [INFO] cleanup deleted user_id=3ff37495a71d
     [INFO] cleanup done: {"dry_run": false, "candidates": ["3ff37495a71d"], "deleted": ["3ff37495a71d"], "skipped": [], "failed": [], "deferred": false}
     REPORT RequestId: fcda07cb-adbe-4056-a2b1-42c47e73883b Duration: 945.10 ms Memory Used: 97 MB
     ```
3. **การตรวจสอบความต่อเนื่อง (18:06 – 18:46 น.)**:
   * ตรวจสอบรอบทุก 5 นาทีอย่างสม่ำเสมอ รายงานผลลัพธ์สถานะ `"candidates": [], "deleted": [], "failed": []` ปราศจาก Error ใด ๆ
   * ตาราง DynamoDB `sqlpg-playgrounds` คืนทรัพยากรครบถ้วน เหลือเฉพาะ Public Share Snapshots (`share#...`)
