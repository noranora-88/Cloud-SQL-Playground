# รายงานสถานะโปรเจกต์ ณ 25 ตุลาคม 2026

กลับไปที่ [README](../README.md)

ค่าที่ตั้งและตัวเลขบน AWS ส่วนใหญ่เป็นรายงานของ 607space ที่ทีมยังไม่ได้ตรวจเอง จึงแยกเป็นสองกลุ่มด้านล่าง

### ระบบที่ทำ

- หน้าเว็บอยู่บน S3 แบบ website (HTTP) ไม่มี CloudFront เพราะ Learner Lab ปฏิเสธ
- API Gateway HTTP API ส่งทุก route ไป Router Lambda ตัวเดียว (Authorizer, provisioning, dataset และ query อยู่ในโมดูลเดียวกัน) Cleanup เป็น Lambda แยกที่ EventBridge เรียกทุก 5 นาที ลบ playground ที่ว่างเกิน 30 นาที
- PostgreSQL 16.9 บน RDS `db.t3.micro` ตัวเดียว ผู้ใช้แต่ละคนมี database `stu_<uid>` กับ role ชื่อเดียวกัน (CONNECTION LIMIT 3, schema `workspace`)
- DynamoDB `sqlpg-users` และ `sqlpg-playgrounds` (lease, ประวัติ 30 รายการ, record แชร์) Secrets Manager มีความลับถาวร 2 ตัว (`jwt-secret`, `sqlpg/master-credentials`) กับความลับรายผู้ใช้ `sqlpg/pg/<uid>` ที่สร้างตอนเปิด playground และ Cleanup ลบ
- VPC 10.0.0.0/16 มี private subnet 2 AZ ไม่มี IGW และ NAT มี gateway endpoint ของ S3 กับ DynamoDB และ interface endpoint ของ Secrets Manager (`infra/vpc-core.yaml` กำหนด 2 subnet แต่ที่ deploy จริง 607space รายงานว่าอยู่ AZ เดียว)

### ที่ทีมตรวจเอง (จากโค้ดและไฟล์ใน repository)

- สคริปต์ `scripts/setup_new_account.py` สร้าง RDS แบบ Single-AZ (ไม่ส่ง `MultiAZ`) ตั้ง timeout ของ Router 15 วินาที (128 MB) ของ Cleanup 120 วินาที (256 MB) และสร้าง EventBridge rule เป็น `DISABLED` กับ `DRY_RUN=true` ค่าที่ deploy จริงตามรายงานด้านล่างต่างจากสคริปต์ ยังไม่มีไฟล์ใน repository ที่สร้างระบบ Multi-AZ ซ้ำได้
- สคริปต์ไม่ตั้ง `DB_SSL_CA_FILE` จึงยังไม่ได้ตรวจใบรับรองเซิร์ฟเวอร์ฝั่ง DB: ข้อมูลถูกเข้ารหัสถ้าเซิร์ฟเวอร์เสนอ TLS แต่ไม่ยืนยันตัวเซิร์ฟเวอร์ (`lambdas/shared/db.py`) ไฟล์ CA สำหรับ us-east-1 มีอยู่แล้วที่ `lambdas/shared/rds-us-east-1-bundle.pem`
- SQL guard เป็น denylist ด่านจริงคือสิทธิ์ของ role
- ข้อจำกัดที่ทีมรับ: ไม่มี quota ดิสก์ต่อผู้ใช้, ลิงก์แชร์ใช้ id สั้นและไม่หมดอายุ, หน้าเว็บเป็น HTTP, รหัสผ่านเดโมตั้งต้นเป็นค่าเดียวกัน, ทุกคนใช้ RDS ตัวเดียว

### ที่ 607space รายงานบน AWS (ทีมยังไม่ได้ตรวจเอง)

- Multi-AZ เป็นฐานตั้งแต่ 24 ต.ค. (ช่วงพัฒนาเป็น Single-AZ) failover 24.6 วินาที (23 ต.ค.) และ 39.8 วินาที (24 ต.ค.)
- RDS ถูก stop ชั่วคราวเมื่อ 25 ต.ค. เพื่อประหยัดงบ และจะเปิดกลับก่อนนำเสนอ 26 ต.ค. ระหว่างหยุด ทุก endpoint ที่แตะฐานข้อมูลใช้ไม่ได้
- ชุดตรวจ isolation 21 ข้อ ผ่าน 19 อีก 2 ข้อเป็น INFO security แบบ live 20 ข้อ ผ่าน 19 ยังไม่ได้ทดสอบ 1 ข้อ (SEC-03)
- k6 20 VU จาก 1 บัญชี 1 token มี 3 รอบ: ทดลอง 482 คำขอ (p95 ประมาณ 333 ms), query ซ้อน 423 คำขอ (HTTP 409 จำนวน 384 ตามกลไก lease), รอบหลัก 414 คำขอ p95 427.57 ms ค่ากลาง 291 ms ผิดพลาด 0% ทั้งหมดทดสอบ API และกลไก lease ไม่ใช่เพดานของ RDS (ยังไม่ได้วัดเพดาน)
- สร้าง playground พร้อมกัน 3 บัญชี เฉลี่ย 5.96 วินาทีฝั่งผู้เรียก (`POST /session` ฝั่ง Lambda เฉลี่ย 3.38 วินาที) เห็น ACTIVE พร้อมกัน 8 บัญชีในภาพ Admin Dashboard (607space รายงานว่าทดสอบ 10)
- Router Lambda ที่ deploy จริงตั้ง timeout 60 วินาที (128 MB) Cleanup 120 วินาที 256 MB แต่ API Gateway HTTP API จำกัด integration ไม่เกิน 30 วินาที
- Cleanup เป็น `ENABLED` `rate(5 minutes)` `DRY_RUN=false` `IDLE_MINUTES=30` มีชุดข้อมูล `school`, `shop`, `company` และหน้าเว็บ deploy บน S3 ชี้ API Gateway จริง
- ต้นทุนประมาณ Multi-AZ 40 ถึง 46 ดอลลาร์ต่อเดือน (ขอบล่าง 40.27 จาก AWS Pricing Calculator ที่ deploy จริง ขอบบนเป็นประมาณการเดิม) Single-AZ ประมาณ 25 ดอลลาร์ งบ Learner Lab 50 ดอลลาร์

ตารางด้านล่างเขียนช่วง 14 ถึง 23 ต.ค. ถ้าขัดกับหัวข้อข้างบน ให้ถือหัวข้อข้างบนเป็นสถานะล่าสุด

## ตารางสถานะช่วง 14 ถึง 23 ต.ค. 2026 (ข้อความเดิม)

ตารางนี้แยกสิ่งที่รันเองในเครื่อง สิ่งที่มีผู้รายงานจาก AWS และสิ่งที่ยังไม่ได้รัน

| ส่วน | หลักฐานปัจจุบัน | สิ่งที่ยังไม่ได้ยืนยัน |
|---|---|---|
| Unit test ฝั่ง backend | 238 ข้อผ่าน (รัน 14 ต.ค. 2026 ด้วยคำสั่งใน [รันชุดทดสอบ](../README.md#2-รัน-test)) | ใช้ mock ของ AWS และฐานข้อมูล ไม่ได้แตะบริการจริง |
| ชุดข้อมูลและโจทย์ | 3 ชุด 14 ตาราง 3,685 แถว โจทย์ 30 ข้อ การนำเข้าและเฉลยทุกข้อรันผ่านบน PostgreSQL 16 ในเครื่องด้วย `database/check_datasets.py` (57 รายการผ่าน รัน 14 ต.ค. 2026 ดู [database/README.md](../database/README.md)) | 607space รายงานเมื่อ 23 ต.ค. ว่าบน AWS มี `school`, `shop`, `company` แล้ว (ทีมยังไม่ได้ตรวจเอง) ยังไม่ได้วัดเวลานำเข้าบน RDS ผ่าน Router Lambda |
| ฐานข้อมูลและการแยกผู้ใช้ | เปลี่ยนเป็น database ต่อผู้ใช้ (22 ต.ค.) เพื่อปิดการเห็นชื่อตารางและ definition ของคนอื่นผ่าน catalog ชุดตรวจ isolation 21 รายการรันซ้ำได้ ผ่าน 19 รายการ ส่วน P11 และ P21 เป็นข้อมูลประกอบบน PostgreSQL 16 ในเครื่องด้วย master ที่ไม่ใช่ superuser ([database/README.md](../database/README.md)) | 607space รายงานเมื่อ 23 ต.ค. ว่ารัน `lambdas.provisioning.setup_databases` (`still_open = []`) และรัน probe ซ้ำบน RDS หลัง deploy `e30f6d1` ผ่าน 19 รายการ อีก 2 เป็น INFO ทีมยังไม่ได้ตรวจเอง |
| Login และ Authorizer | Security cases 8/8 จากการเรียก Lambda โดยตรง ([docs/security-test-results.md](security-test-results.md)) | [`tests/run_live_security.py`](live-security.md) ผ่าน API Gateway: Person 1 รายงานว่าผ่าน 15 ข้อ ไม่ผ่าน 0 ข้อ (ผล 13 ต.ค.) ยังไม่ได้รัน 2 ข้อ: SEC-03 (token หมดอายุ) และ DM-06 กับข้อใหม่ Q-04 |
| API ครบวงจรบน AWS | Person 1 รายงานว่า `tests/run_live_e2e.py` ผ่าน 22 ขั้น รอบล่าสุด 13 ต.ค. หลัง redeploy Router ([docs/e2e-live-test-results.md](e2e-live-test-results.md)) | ทีมยังไม่ได้รันซ้ำเอง และเป็นผลก่อนการแก้ใน PR #45, PR #46 และ PR #48 (607space รายงานว่าเรียก API โดยตรงซ้ำหลัง deploy เมื่อ 23 ต.ค. ดูอัปเดตด้านบน) |
| การจำกัด SQL ของผู้ใช้ | PR #36 จำกัดครั้งละหนึ่งคำสั่งและตั้ง timeout ใหม่ทุก connection Person 1 รายงานว่ากรณี live Q-01 ถึง Q-03 ผ่านบน Router ที่ deploy 13 ต.ค. PR #48 ปิดช่องที่โค้ดของผู้ใช้ปิด timeout ระหว่างวางแผนคำสั่ง และทดสอบกับ PostgreSQL 16 ในเครื่องแล้ว | 607space รายงานเมื่อ 23 ต.ค. ว่า deploy Router รุ่นใหม่แล้ว และทดสอบ timeout ได้ HTTP 408 / SQLSTATE 57014 ทีมยังไม่ได้รันซ้ำเอง |
| Auto-cleanup | โค้ด, เทมเพลต CloudFormation และ unit test อยู่บน `main` ([docs/person5-ops-runbook.md](person5-ops-runbook.md)) | 607space รายงานเมื่อ 23 ต.ค. ว่า rule `sqlpg-cleanup-every-5min` เป็น `ENABLED` `rate(5 minutes)` และ `DRY_RUN=false` `IDLE_MINUTES=30` ทั้ง Router และ Cleanup ทีมยังไม่ได้ตรวจเอง ผลลบตาม schedule เมื่อ 22 ต.ค. อยู่ใน [INFRA_INTEGRATION_REPORT.md](../INFRA_INTEGRATION_REPORT.md) หัวข้อ 10 (รายงานก่อนหน้า 13 ต.ค. ว่า `DISABLED` และ `DRY_RUN=true` เป็นค่าเดิมที่ถูกแทนที่แล้ว) ยังไม่ได้ทดสอบการหมดอายุตามเวลาผ่านเบราว์เซอร์ด้วยผู้ใช้จริง |
| Frontend | ทำงานกับ mock ในเครื่อง มี unit test และ browser test ([frontend/README.md](frontend/README.md)) | 607space รายงานเมื่อ 23 ต.ค. ว่า deploy บน S3 (`sqlpg-web-2026`) และชี้ API Gateway จริงแล้ว (ทีมยังไม่ได้ตรวจเอง) ตรวจด้วยการเรียก API โดยตรงและตรวจ bundle ยังไม่ได้ยืนยัน flow ในเบราว์เซอร์จริง |
| ต้นทุน | ประมาณการรายเดือนสำหรับ 50 และ 100 คน ([docs/person5-event-driven-cost.md](person5-event-driven-cost.md)) | เป็นประมาณการ ไม่ใช่ใบแจ้งหนี้ |

การทดสอบบน AWS ทำได้เฉพาะช่วงที่ Learner Lab เปิด หลักฐานการรวมระบบรอบแรกอยู่ใน [INFRA_INTEGRATION_REPORT.md](../INFRA_INTEGRATION_REPORT.md)

หมายเหตุ: ตารางนี้อ้างเลข PR ของ repository ต้นทางที่ทีมใช้ช่วงพัฒนา ไม่ใช่เลข PR ของ repository นี้ ตัวเลขใน "ผลทดสอบ" ที่อ้างว่า Person 1 หรือ 607space รายงาน ทีมยังไม่ได้ตรวจเอง
