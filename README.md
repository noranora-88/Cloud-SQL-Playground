<div align="center">

<img src="assets/hero.svg" width="100%" alt="Cloud SQL Playground: SQL terminal ส่งคำขอผ่าน API Gateway และ Lambda ไปยัง PostgreSQL โดยมีเส้นข้อมูลเคลื่อนไหว">

# Cloud SQL Playground

พื้นที่ทดลอง SQL แบบแยก database และ role รายผู้ใช้ (`stu_<uid>`) บน PostgreSQL และบริการ AWS แบบ serverless

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![AWS](https://img.shields.io/badge/AWS-Lambda%20%7C%20API%20Gateway-FF9900?logo=amazonaws&logoColor=white)
![React](https://img.shields.io/badge/React-19%20%2B%20Vite-61DAFB?logo=react&logoColor=black)
![Status](https://img.shields.io/badge/Status-Code%20on%20main%20%C2%B7%20live%20checks%20pending-DAA520)

</div>

> **อัปเดต 23 ตุลาคม 2026 (607space รายงาน ทีมยังไม่ได้ตรวจกับ AWS เอง):** deploy Router และ Cleanup จาก commit `e30f6d1` แล้ว `setup_databases` ตอบ `still_open = []` ชุดตรวจ isolation 21 รายการบน RDS ผ่าน 19 อีก 2 รายการ (P11, P21) เป็นข้อมูลประกอบ มีชุดข้อมูล `school`, `shop`, `company` บน AWS Cleanup เป็น `ENABLED` `rate(5 minutes)` `DRY_RUN=false` `IDLE_MINUTES=30` และหน้าเว็บ deploy บน S3 ชี้ API Gateway จริง ส่วนหน้าเว็บตรวจด้วยการเรียก API โดยตรงและตรวจ bundle เท่านั้น ยังไม่เคยยืนยัน flow ในเบราว์เซอร์จริง RDS เป็น Single-AZ และถูกหยุดไว้หลังทดสอบ
>
> **สถานะ 14 ตุลาคม 2026 (ข้อความเดิม ก่อนรอบ deploy 23 ต.ค. ดูอัปเดตข้างบน):** โค้ด backend, frontend, ชุดทดสอบ และสไลด์นำเสนออยู่บน `main` แล้ว unit test ฝั่ง backend 238 ข้อผ่านในเครื่อง (รัน 14 ต.ค.) ผลบน AWS เป็นผลที่ Person 1 รายงานเมื่อ 13 ต.ค.: ทดสอบ API ครบวงจรผ่าน 22 ขั้น, security แบบ live ผ่าน 15 ข้อ (อีก 2 ข้อยังไม่ได้รัน) และชุดตรวจ isolation บน RDS ผ่าน 17 ข้อ กับอีก 1 ข้อที่เป็นข้อมูลประกอบ Router ที่ deploy อยู่ยังไม่มีการแก้ของ PR #46 และ [PR #48](https://github.com/dewdew978/Cloud-AWS/pull/48) และยังไม่มีชุดข้อมูลสามชุดกับโจทย์ฝึกของ [PR #52](https://github.com/dewdew978/Cloud-AWS/pull/52) หน้าเว็บยังไม่เคย deploy และยังไม่เคยทดสอบกับ API จริง

## โปรเจกต์นี้ทำอะไร

- ผู้ใช้เข้าสู่ระบบแล้วได้ JWT จากนั้นกดสร้าง Playground ของตัวเอง ระบบสร้าง PostgreSQL database `stu_<user_id>` และ role ชื่อเดียวกันให้ ผู้ใช้ทำงานใน schema `workspace` ของ database นั้นและต่อ database ของคนอื่นไม่ได้ โดย `user_id` เป็นเลขฐานสิบหกตัวพิมพ์เล็ก 12 ตัวที่มาจาก JWT ที่ตรวจแล้ว
- นำเข้าชุดข้อมูลตัวอย่างสามชุด (`school`, `shop`, `company` รวม 14 ตาราง) แล้วรัน SQL ผ่านหน้าเว็บที่ใช้ Monaco editor ดูประวัติ query, ER diagram และสร้างลิงก์แชร์ได้ หน้าเว็บมีโจทย์ฝึก SQL 30 ข้อพร้อมคำใบ้และเฉลย (ระบบไม่ตรวจคำตอบ) ยังอัปโหลด CSV ของตัวเองไม่ได้: API มีแค่ `POST /upload-url` ที่ออก presigned URL ยังไม่มีโค้ดที่นำไฟล์ที่อัปโหลดเข้าฐานข้อมูล และหน้าเว็บไม่มีปุ่มอัปโหลด
- จำกัดผู้ใช้ที่ระดับฐานข้อมูล: role ละ 3 การเชื่อมต่อ, `statement_timeout` 10 วินาที, รับ SQL ครั้งละหนึ่งคำสั่ง และบล็อกคำสั่งอันตราย
- เก็บรหัสผ่านฐานข้อมูลใน AWS Secrets Manager และสถานะ Playground ใน DynamoDB
- Cleanup Lambda ที่ EventBridge เรียกทุก 5 นาที ลบ Playground ที่ไม่มีการใช้งานเกิน 30 นาที (607space รายงานเมื่อ 23 ต.ค. ว่า schedule เปิดอยู่ ทีมยังไม่ได้ตรวจเอง ดูตารางสถานะ)

## ภาพรวมระบบ

```mermaid
flowchart LR
    Client["Browser: React + Monaco"] --> Gateway["API Gateway (HTTP API)"]
    Gateway --> Auth["Lambda Authorizer: JWT HS256"]
    Gateway --> Router["Router Lambda ใน VPC"]
    Router --> DB[(RDS PostgreSQL 16)]
    Router --> State[DynamoDB]
    Router --> Secrets[Secrets Manager]
    Router --> S3[(S3 datasets)]
    Schedule["EventBridge ทุก 5 นาที"] --> Cleanup[Cleanup Lambda]
    Cleanup --> DB
    Cleanup --> State
    Cleanup --> Secrets
```

API Gateway ส่งทุก route ไปที่ Router Lambda ตัวเดียว (`app.py`) ซึ่งเรียก handler ของ login, session, dataset, schema, query และ share ต่อ มีเพียง `GET /health`, `POST /auth/login` และการอ่านลิงก์แชร์ที่ไม่ต้องใช้ JWT รายละเอียดทุก route อยู่ใน [docs/api.md](docs/api.md)

## สถานะที่ยืนยันแล้ว

ตารางนี้แยกสิ่งที่รันเองในเครื่อง สิ่งที่มีผู้รายงานจาก AWS และสิ่งที่ยังไม่ได้รัน

| ส่วน | หลักฐานปัจจุบัน | สิ่งที่ยังไม่ได้ยืนยัน |
|---|---|---|
| Unit test ฝั่ง backend | 238 ข้อผ่าน (รัน 14 ต.ค. 2026 ด้วยคำสั่งใน [รันชุดทดสอบ](#รันชุดทดสอบ)) | ใช้ mock ของ AWS และฐานข้อมูล ไม่ได้แตะบริการจริง |
| ชุดข้อมูลและโจทย์ | 3 ชุด 14 ตาราง 3,685 แถว โจทย์ 30 ข้อ การนำเข้าและเฉลยทุกข้อรันผ่านบน PostgreSQL 16 ในเครื่องด้วย `database/check_datasets.py` (57 รายการผ่าน รัน 14 ต.ค. 2026 ดู [database/README.md](database/README.md)) | 607space รายงานเมื่อ 23 ต.ค. ว่าบน AWS มี `school`, `shop`, `company` แล้ว (ทีมยังไม่ได้ตรวจเอง) ยังไม่ได้วัดเวลานำเข้าบน RDS ผ่าน Router Lambda |
| ฐานข้อมูลและการแยกผู้ใช้ | เปลี่ยนเป็น database ต่อผู้ใช้ (22 ต.ค.) เพื่อปิดการเห็นชื่อตารางและ definition ของคนอื่นผ่าน catalog ชุดตรวจ isolation 21 รายการรันซ้ำได้ ผ่าน 19 รายการ ส่วน P11 และ P21 เป็นข้อมูลประกอบบน PostgreSQL 16 ในเครื่องด้วย master ที่ไม่ใช่ superuser ([database/README.md](database/README.md)) | 607space รายงานเมื่อ 23 ต.ค. ว่ารัน `lambdas.provisioning.setup_databases` (`still_open = []`) และรัน probe ซ้ำบน RDS หลัง deploy `e30f6d1` ผ่าน 19 รายการ อีก 2 เป็น INFO ทีมยังไม่ได้ตรวจเอง |
| Login และ Authorizer | Security cases 8/8 จากการเรียก Lambda โดยตรง ([docs/security-test-results.md](docs/security-test-results.md)) | [`tests/run_live_security.py`](docs/live-security.md) ผ่าน API Gateway: Person 1 รายงานว่าผ่าน 15 ข้อ ไม่ผ่าน 0 ข้อ ([ผล 13 ต.ค.](https://github.com/dewdew978/Cloud-AWS/pull/38#issuecomment-6141428583)) ยังไม่ได้รัน 2 ข้อ: SEC-03 (token หมดอายุ) และ DM-06 กับข้อใหม่ Q-04 |
| API ครบวงจรบน AWS | Person 1 รายงานว่า `tests/run_live_e2e.py` ผ่าน 22 ขั้น รอบล่าสุด 13 ต.ค. หลัง redeploy Router ([docs/e2e-live-test-results.md](docs/e2e-live-test-results.md)) | ทีมยังไม่ได้รันซ้ำเอง และเป็นผลก่อนการแก้ใน PR #45, PR #46 และ [PR #48](https://github.com/dewdew978/Cloud-AWS/pull/48) (607space รายงานว่าเรียก API โดยตรงซ้ำหลัง deploy เมื่อ 23 ต.ค. ดูอัปเดตด้านบน) |
| การจำกัด SQL ของผู้ใช้ | [PR #36](https://github.com/dewdew978/Cloud-AWS/pull/36) จำกัดครั้งละหนึ่งคำสั่งและตั้ง timeout ใหม่ทุก connection Person 1 รายงานว่ากรณี live Q-01 ถึง Q-03 ผ่านบน Router ที่ deploy 13 ต.ค. [PR #48](https://github.com/dewdew978/Cloud-AWS/pull/48) ปิดช่องที่โค้ดของผู้ใช้ปิด timeout ระหว่างวางแผนคำสั่ง และทดสอบกับ PostgreSQL 16 ในเครื่องแล้ว | 607space รายงานเมื่อ 23 ต.ค. ว่า deploy Router รุ่นใหม่แล้ว และทดสอบ timeout ได้ HTTP 408 / SQLSTATE 57014 ทีมยังไม่ได้รันซ้ำเอง |
| Auto-cleanup | โค้ด, เทมเพลต CloudFormation และ unit test อยู่บน `main` ([docs/person5-ops-runbook.md](docs/person5-ops-runbook.md)) | 607space รายงานเมื่อ 23 ต.ค. ว่า rule `sqlpg-cleanup-every-5min` เป็น `ENABLED` `rate(5 minutes)` และ `DRY_RUN=false` `IDLE_MINUTES=30` ทั้ง Router และ Cleanup ทีมยังไม่ได้ตรวจเอง ผลลบตาม schedule เมื่อ 22 ต.ค. อยู่ใน [INFRA_INTEGRATION_REPORT.md](INFRA_INTEGRATION_REPORT.md) หัวข้อ 10 (รายงานก่อนหน้า 13 ต.ค. ว่า `DISABLED` และ `DRY_RUN=true` เป็นค่าเดิมที่ถูกแทนที่แล้ว) ยังไม่ได้ทดสอบการหมดอายุตามเวลาผ่านเบราว์เซอร์ด้วยผู้ใช้จริง |
| Frontend | ทำงานกับ mock ในเครื่อง มี unit test และ browser test ([frontend/README.md](frontend/README.md)) | 607space รายงานเมื่อ 23 ต.ค. ว่า deploy บน S3 (`sqlpg-web-2026`) และชี้ API Gateway จริงแล้ว (ทีมยังไม่ได้ตรวจเอง) ตรวจด้วยการเรียก API โดยตรงและตรวจ bundle ยังไม่ได้ยืนยัน flow ในเบราว์เซอร์จริง |
| ต้นทุน | ประมาณการรายเดือนสำหรับ 50 และ 100 คน ([docs/person5-event-driven-cost.md](docs/person5-event-driven-cost.md)) | เป็นประมาณการ ไม่ใช่ใบแจ้งหนี้ |

การทดสอบบน AWS ทำได้เฉพาะช่วงที่ Learner Lab เปิด หลักฐานการรวมระบบรอบแรกอยู่ใน [INFRA_INTEGRATION_REPORT.md](INFRA_INTEGRATION_REPORT.md)

## เริ่มทดลองในเครื่อง

### ฐานข้อมูล

ต้องมี Docker และ Docker Compose จากนั้นรันที่ root ของ repository:

```powershell
docker compose up -d
docker compose ps
```

Compose เปิด PostgreSQL 16 ที่ `127.0.0.1:5432` พร้อมฐานข้อมูล `playground` วิธีเตรียม template database, สร้างผู้ใช้ทดสอบ และตรวจ isolation อยู่ใน [คู่มือฐานข้อมูล](database/README.md) รหัส `localdev` และ `localpass` ในไฟล์ตัวอย่างใช้เฉพาะเครื่องพัฒนา

### Frontend

ต้องใช้ Node.js 22.12 หรือใหม่กว่า หน้าเว็บใช้ mock โดยปริยาย จึงลองได้โดยไม่ต้องมี AWS:

```powershell
cd frontend
npm ci
npm run dev
```

บัญชี mock และวิธีต่อ API จริงอยู่ใน [frontend/README.md](frontend/README.md)

## รันชุดทดสอบ

```powershell
pip install -r requirements.txt
python -m unittest tests.test_auth_utils tests.test_authorizer tests.test_cleanup tests.test_dataset_catalog tests.test_dataset_exercises tests.test_dataset_files tests.test_dataset_handler tests.test_dataset_importer tests.test_db tests.test_isolation_probe tests.test_login tests.test_person5_cost tests.test_provisioning_lab tests.test_query_handler tests.test_run_live_e2e tests.test_run_live_security tests.test_seed_users tests.test_session tests.test_setup_databases tests.test_setup_new_account lambdas.dataset.test_importer
```

ต้องระบุชื่อ module เพราะ `tests/` ไม่ใช่ package จึงใช้ `unittest discover` ไม่ได้ ส่วน frontend ใช้ `npm test` และ `npm run test:browser` ในโฟลเดอร์ `frontend/`

ชุดทดสอบที่ยิง API จริงรันได้เฉพาะตอน Learner Lab เปิด และต้องใช้บัญชีเดโมที่แยกไว้:

| สคริปต์ | ตรวจอะไร | คู่มือ |
|---|---|---|
| `tests/run_live_e2e.py` | เส้นทางใช้งานหลักผ่าน API Gateway | [docs/live-e2e.md](docs/live-e2e.md) |
| `tests/run_live_security.py` | กรณีความปลอดภัยและการแยกผู้ใช้ผ่าน HTTP | [docs/live-security.md](docs/live-security.md) |
| `lambdas/provisioning/isolation_probe.py` | สิทธิ์ของ role สองผู้ใช้ในฐานข้อมูล | [database/README.md](database/README.md) |

## การเตรียมข้อมูลผู้ใช้จำลอง (Seeding Demo Users)

ระบบใช้บัญชีเดโมที่สร้างไว้ล่วงหน้า ยังไม่มีการสมัครสมาชิกเอง สร้างบัญชีเข้า DynamoDB `sqlpg-users` ได้ผ่าน CLI:

```powershell
# กำหนด Region และรหัสผ่านเดโมผ่าน Environment Variable (ค่าเริ่มต้นคือ Demo#2026)
$env:AWS_REGION="us-east-1"
$env:DEMO_DEFAULT_PASSWORD="Demo#2026"
python seed_users.py
```
*(หมายเหตุ: ต้องมี AWS credentials ของบัญชีหลัก `540712150684` ในการรันคำสั่งนี้)*

การติดตั้งระบบทั้งชุดบนบัญชี AWS ใหม่ใช้ `scripts/setup_new_account.py` ตาม [docs/account-migration-guide.md](docs/account-migration-guide.md)

## โครงสร้าง repository

| path | หน้าที่ |
|---|---|
| [`app.py`](app.py) | Router Lambda: รับทุก route จาก API Gateway แล้วส่งต่อให้ handler |
| [`lambdas/shared/`](lambdas/shared/) | ตัวช่วยเชื่อมฐานข้อมูล, Auth, lease ของ session และรูปแบบ response |
| [`lambdas/login/`](lambdas/login/) | Login handler (`app.py`) และสคริปต์ seed ข้อมูลผู้ใช้ |
| [`lambdas/authorizer/`](lambdas/authorizer/) | JWT Authorizer ตรวจสอบ Token |
| [`lambdas/session/`](lambdas/session/) | สร้าง ดูสถานะ และลบ Playground รวมถึง presigned URL สำหรับอัปโหลด |
| [`lambdas/provisioning/`](lambdas/provisioning/) | `setup_databases.py` เตรียม template database ครั้งแรกต่อ server, `isolation_probe.py` ชุดตรวจ isolation และ `app.py` ทางทดสอบผ่าน Lambda lab (`lab/provisioning_lab.py`) ทางที่แอปใช้จริงคือ `POST /session` → `db.create_playground` |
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
| [`docs/`](docs/) | สัญญา API, ผลทดสอบ Security, คู่มือทดสอบ live, ต้นทุน และบันทึกปัญหา |
| [`presentation/`](presentation/) | สไลด์นำเสนอ 14 หน้า ([HTML](presentation/cloud-sql-playground.html), [PDF](presentation/cloud-sql-playground.pdf)) และ[สคริปต์ผู้พูด](presentation/presentation-script.md) |

ภาพเคลื่อนไหวด้านบนเป็น SVG ใน [`assets/hero.svg`](assets/hero.svg) และหยุดเคลื่อนไหวเมื่อผู้ใช้ตั้งค่า reduced motion
