# Cloud SQL Playground — Event-driven และต้นทุนของระบบที่ใช้จริง

วันที่จัดทำ: 1 ตุลาคม 2026 | ผู้รับผิดชอบ: Person 5 — Data & Operations

## ระบบอ้างอิงและสถานะหลักฐาน

รายงานนี้อ้างโค้ดและรายงาน Infra ใน PR #17: API Gateway **HTTP API**, Router Lambda `test-infra-lambda`, RDS PostgreSQL `db.t3.micro`, S3, DynamoDB และ Secrets Manager ใน `us-east-1` ไม่ใช้สมมติฐาน Aurora Serverless v2, Cognito หรือ Lambda 5 ตัวจากแผน Notion เดิม ส่วน Auto-Cleanup และ dashboard เป็นงานใหม่ที่เตรียมไว้ใน branch `person-5` ข้อความนี้เป็นสถานะ ณ วันที่จัดทำ (1 ต.ค.) ต่อมา 607space รายงานเมื่อ 23 ต.ค. ว่า Auto-Cleanup deploy และเปิดแล้ว (`ENABLED`, `rate(5 minutes)`, `DRY_RUN=false`, `IDLE_MINUTES=30`) ทีมยังไม่ได้ตรวจกับ AWS เอง และยังไม่ได้ยืนยันเองว่ามี scheduled invocation จริง

Notion ของทีมมีทั้งแผนเดิมและรายละเอียดที่ขีดฆ่า จึงใช้ยืนยันความต้องการ idle 30 นาทีและรูปแบบงานเท่านั้น ไม่ใช้เป็นหลักฐานว่าบริการทุกตัว deploy แล้ว รายงานแสดงทั้ง 50 คนตาม Notion และ 100 คนตามโจทย์ Person 5 โดยไม่เพิ่ม Bedrock/Grading เข้า estimate ของระบบปัจจุบัน

ภาพทดสอบที่แนบมาแสดง Authorizer `isAuthorized=true`, student context และ user_id 12 ตัว; Duration 26.85 ms, Memory 128 MB, Request ID `2fdc4466-b13b-42fb-9b3f-11bf1a38641c`. หลักฐานนี้เป็น direct Lambda test ไม่ใช่การทดสอบ API Gateway ทั้งเส้นทาง และไม่ยืนยัน Auto-Cleanup หรือบัญชีที่ใช้ทดสอบ

## Event-driven ทำงานอย่างไร

![ภาพรวมระบบ event-driven: EventBridge เรียก sqlpg-cleanup ทุก 5 นาที เพื่อลบ playground ที่ว่างโดยใช้ DynamoDB, RDS และ Secrets Manager ส่วนคำขอผู้ใช้ผ่าน API Gateway ไป Router Lambda](images/architecture.png)

<details>
<summary>ซอร์ส Mermaid (แก้ไขได้)</summary>

```mermaid
flowchart LR
    Browser[Browser] --> API[API Gateway HTTP API]
    API --> Router[Router Lambda]
    Router --> DB[(RDS PostgreSQL db.t3.micro)]
    Router --> State[(DynamoDB sessions)]
    Timer[EventBridge rule ทุก 5 นาที] --> Cleanup[Auto-Cleanup Lambda]
    Cleanup --> State
    Cleanup --> DB
    Cleanup --> Secret[Secrets Manager user secret]
    Router --> Logs[CloudWatch]
    Cleanup --> Logs
```

</details>

EventBridge ส่ง scheduled event เรียก Cleanup โดยไม่ต้องมี EC2 รัน cron รออยู่ตลอด Cleanup สแกน session ที่ไม่มี activity เกิน 30 นาที แล้วจองสิทธิ์ลบด้วย conditional update ก่อนคืนทรัพยากร หากมีคำขอจากผู้ใช้ถือ lease อยู่ ระบบจะข้ามรายการนั้น เมื่อเกิดข้อผิดพลาด รายการ DELETING ยังคงอยู่เพื่อ retry และมี error ใน CloudWatch

Activity คือคำขอ POST ที่ใช้ playground รวม query/import/reset และการเข้าใช้ session เดิม ส่วนการ polling GET /session ไม่ต่ออายุโดยอัตโนมัติ จึงไม่ทำให้ session อยู่ตลอดเพียงเพราะเปิดหน้าเว็บทิ้งไว้ Runtime ของ Lambda ถูกคิดตาม invocation/duration แต่ RDS ยังคงเป็น instance ที่จัดสรรไว้

ใช้ EventBridge scheduled **rule** ตามข้อจำกัด Lab และ Lambda resource-based permission ที่จำกัด rule ARN/บัญชี ไม่สร้าง execution role ของ Scheduler ใหม่ เทียบแนวทางสิทธิ์ได้จาก [AWS EventBridge documentation](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-use-resource-based.html)

## ผลด้านต้นทุนที่อ้างได้

- ลบ database `stu_<uid>` และ role ชื่อเดียวกันของผู้ใช้ (โครงตั้งแต่ PR #15) ช่วยคืนพื้นที่ใช้งานภายใน RDS และลดข้อมูลค้าง แต่ **ไม่ลดค่ารายชั่วโมง RDS และไม่ลด allocated storage ที่คิดเงินโดยอัตโนมัติ**
- การลบ user secrets ที่ไม่ได้ใช้งานอาจลดค่าจัดเก็บ secret ตามอายุจริง แต่ต้องวัดจำนวนและระยะเวลาคงอยู่ก่อนสรุปยอดประหยัด
- ใช้ Lambda แทน application server ที่เปิดตลอด ทำให้ค่า compute ฝั่งแอปสัมพันธ์กับจำนวนคำขอและเวลารันจริง
- Log retention 7 วันจำกัดปริมาณเก็บย้อนหลัง ไม่ได้ลดค่า ingestion ของ log ที่ส่งเข้ามาแล้ว
- ห้ามใช้กราฟ ACU หรือกล่าวว่า RDS ปัจจุบัน scale-to-zero; การหยุด instance เป็นคนละนโยบายกับการลบ playground และยังไม่ได้ทำในงานนี้

## สมมติฐานสำหรับประมาณการ

| รายการ | สมมติฐาน |
|---|---|
| Region / currency | us-east-1 / USD ก่อนภาษีและ credits |
| จำนวนนักศึกษา | 50 และ 100 คน |
| เวลาผู้ใช้ | คนละ 2 ชั่วโมง/สัปดาห์, 52/12 สัปดาห์/เดือน |
| ปริมาณ API | เฉลี่ย 1 request/นาทีที่ใช้งาน: 26,000 และ 52,000 requests/เดือน |
| Router + Authorizer | x86, 128 MB, เฉลี่ย 200 ms + 10 ms, 2 invocations/request; **สมมติฐาน ไม่ใช่ค่าเฉลี่ยที่วัดจริง** |
| Cleanup | 256 MB, เฉลี่ย 2 วินาที, ทุก 5 นาที = 8,760 invocations/730 ชั่วโมง |
| RDS | db.t3.micro, Single-AZ, 730 ชั่วโมง/เดือน |
| RDS storage | 20 GB คิดด้วยราคา gp3 แต่ `scripts/setup_new_account.py` สร้างเป็น **gp2** 20 GB (ไม่ระบุ `MultiAZ` จึงเป็น Single-AZ) ราคา gp2 ยังไม่ได้ตรวจซ้ำ Person 1 รายงาน 13 ต.ค. ว่า instance จริงเป็น `db.t3.micro`, 20 GB, `gp2`, `MultiAZ: false` ([ผลคำสั่ง](https://github.com/dewdew978/Cloud-AWS/pull/38#issuecomment-6141428583)) |
| Secrets | master + JWT คงอยู่ 2 รายการ; user secret สัปดาห์ละ session 2 ชั่วโมง + idle 30 นาที + เผื่อรอ schedule 5 นาที |
| Free tier | ไม่หัก เพื่อลดความสับสนจากสิทธิ์บัญชี Lab/credits |

ราคาที่ใช้ตรวจจาก AWS วันที่ 1 ต.ค. 2026: RDS `$0.018/hour`, gp3 `$0.115/GB-month` จาก AWS Price List ที่ publicationDate `2026-09-29T23:30:06Z`; SKU `TGN7QDJF2AGFU9XA` และ `KYVYY29G957PKY3B`. Lambda `$0.20/million requests` และ `$0.0000166667/GB-second`; HTTP API `$1/million`; Secrets Manager `$0.40/secret-month` แบบ prorated

## ผลคำนวณที่ทำซ้ำได้ (ปรับปรุง 13 ต.ค. 2026)

รัน `python infra/estimate_person5_cost.py` เพื่อสร้าง [ตารางต้นทุน CSV](person5-cost-estimate.csv) ที่มีคอลัมน์ `group` (core / additional / sensitivity), `basis` (ที่มาของราคา) และ `note` ชุดเทสต์ `tests/test_person5_cost.py` ตรวจว่าทุกแถว = ปริมาณ × ราคา และส่วนเดิมยังเท่าเดิม

| รายการ USD/เดือน | 50 คน | 100 คน |
|---|---:|---:|
| RDS db.t3.micro (730 ชม.) | 13.1400 | 13.1400 |
| RDS storage 20 GB (ราคา gp3; โค้ดสร้าง gp2) | 2.3000 | 2.3000 |
| Router + Authorizer + Cleanup + HTTP API | 0.1225 | 0.1703 |
| Secrets Manager: เก็บ secret | 1.1067 | 1.4134 |
| **รวมส่วนเดิม (core)** | **16.6692** | **17.0237** |
| Secrets Manager interface VPC endpoint 2 AZ (ตาม `infra/vpc-core.yaml`) | 14.6000 | 14.6000 |
| DynamoDB on-demand (writes + reads) | 0.3965 | 0.7930 |
| Secrets Manager API calls | 0.1300 | 0.2600 |
| CloudWatch (1 alarm + log ingestion) | 0.1608 | 0.2128 |
| **รวมส่วนเพิ่ม** | **15.2873** | **15.8658** |
| **รวมทั้งหมดที่ประมาณได้** | **31.9565** | **32.8895** |
| ความไวต่อการ poll ทุก 15 วินาที (บวกเพิ่ม) | 1.2008 | 2.4015 |

**รอบแรก (1 ต.ค.) เป็น subtotal ที่ตกหล่นหลายรายการ** ส่วนเพิ่มด้านบนมาจากการตรวจ 11 ต.ค. ข้อสรุปที่ต่างจากเดิมที่สุดคือ:

1. **Secrets Manager interface VPC endpoint ใกล้เคียงค่า RDS ทั้งหมด** ($0.01 ต่อ AZ ต่อชั่วโมง × 2 AZ × 730 ชั่วโมง = $14.60) รวมแล้วราว $32 ต่อเดือน ไม่ใช่ $17 และ endpoint เป็นเกือบครึ่งของยอด สถานะของข้อมูลนี้มีสองระดับ: (ก) **ในโค้ด** เทมเพลต `infra/vpc-core.yaml` บน `main` มี endpoint นี้แล้วตั้งแต่ PR #29 ต่อกับ private subnet 2 AZ และไม่มีเงื่อนไขเปิดปิด (ข) **บนบัญชีจริง** Person 1 แจ้งใน PR #38 เมื่อ 12 ต.ค. ว่ามี endpoint จริง ออกแบบไว้ 2 AZ แต่ตอนนี้ลดเหลือ 1 AZ ชั่วคราวเพื่อประหยัดเครดิต Lab และจะเปิดกลับเป็น 2 AZ ตอนทดสอบเต็มรูปแบบ/ส่งงาน ข้อ (ข) เป็นคำแจ้งของเจ้าของบัญชี ยังไม่มีผล `describe-vpc-endpoints` แนบ ตารางนี้จึงใช้ 2 AZ ตามแบบ ถ้าคิดตามสถานะปัจจุบัน 1 AZ ($7.30) ยอดรวมจะเป็นราว $24.66/$25.59 แลกกับความทนทานต่อ AZ ล่ม
2. **DynamoDB ไม่ใช่ศูนย์**: ทุกคำขอที่ผ่าน lease เขียน 2 ครั้ง (ขอ/คืน lease) และคำสั่ง SQL เขียนประวัติอีก 1 ครั้ง ขนาด item (ราว 8 KB เมื่อมีประวัติ 30 รายการ) เป็นสมมติฐาน ต้องวัดจริง
3. **Frontend ที่ส่งมอบ poll `GET /session` ทุก 15 วินาที** ขณะเปิดหน้า Editor (PR #24) ปริมาณคำขอจึงมากกว่าสมมติฐาน 1 คำขอ/นาทีราว 5 เท่า แถว "sensitivity" แสดงต้นทุนที่เพิ่มจากการ poll (ส่วนใหญ่คือการเขียน lease ใน DynamoDB) ยังเล็กในหน่วยดอลลาร์ แต่เป็นตัวแปรที่ควรลดหรือวัด
4. RDS instance + storage ยังเป็นก้อนใหญ่ที่สุดและไม่ขึ้นกับจำนวนผู้ใช้

**ราคาที่ใช้เพิ่ม ตรวจเมื่อ 11 ต.ค. 2026 จากหน้า AWS:** interface endpoint $0.01/AZ-ชม. และข้อมูล $0.01/GB; DynamoDB on-demand เขียน $0.625/ล้าน WRU, อ่าน $0.125/ล้าน RCU, เก็บ $0.25/GB-เดือน (25 GB แรกฟรี); Secrets Manager $0.05/10,000 API calls; CloudWatch alarm $0.10 และ log ingestion $0.50/GB ค่าเหล่านี้อ่านจากตัวอย่างการคิดเงินในหน้า pricing (ตารางราคาหลักแสดงไม่ครบตอนดึง) จึงควรเทียบกับ AWS Pricing Calculator อีกครั้งก่อนส่ง ส่วน EventBridge scheduled rule ยืนยันไม่ได้จากหน้า pricing ว่าคิดเงินหรือไม่ ถ้าคิดเป็น custom event ที่ $1/ล้าน จะเป็น 8,760 ครั้ง ≈ $0.009/เดือน จึงไม่ใส่ในตาราง

### เทียบกับงบ Learner Lab (ปรับปรุง 23 ต.ค. 2026)

- RDS เป็น **Single-AZ** ทั้งในเอกสารและงานจริง ตามที่ทีมตัดสินใน Issue #14 ตารางนี้ใช้ Single-AZ อยู่แล้วจึงไม่ต้องเปลี่ยนตัวเลข
- งบ Learner Lab **$50 เป็นงบต่อเทอมรวมทั้งหมด** ไม่ใช่ต่อเดือน (คำตอบใน #14) ประมาณการต้นทุนของทีมอยู่ราว **$47 ถึง $51 จึงใกล้เส้นงบ** (สรุปใน #14) ไม่สรุปว่าเกินหรือไม่เกินแน่นอน
- ตารางข้างบนเป็นค่า **ต่อเดือน** ที่เปิดทรัพยากรครบ 730 ชั่วโมง ใช้ดูสัดส่วนว่าก้อนไหนใหญ่ (RDS และ VPC endpoint) ไม่ใช่ยอดที่จะหักจากงบเทอม เพราะ Lab ไม่ได้เปิดตลอดเดือน ยอดจริงขึ้นกับจำนวนชั่วโมงที่ RDS และ endpoint เปิดอยู่

**ยังไม่รวม:** S3 (ไฟล์ CSV ขนาด KB), data transfer, backup เกินสิทธิ์, CPU credits, ภาษี และค่า storage ของ CloudWatch Logs ที่ retention 7 วัน (เล็กมาก) ตัวเลขทั้งหมดเป็นประมาณการจากสมมติฐาน ไม่ใช่ใบแจ้งหนี้

### ข้อควรระวังเรื่องต้นทุน

- **ยอด $47 ถึง $51:** เป็นประมาณการที่ทีมสรุปใน Issue #14 เอกสารนี้ไม่มีตารางคำนวณทั้งเทอมแนบ และสร้างยอดนี้ซ้ำจากตารางรายเดือนไม่ได้ เพราะตารางใช้ 730 ชั่วโมง/เดือน ยังไม่มีตารางเชื่อมจากค่ารายเดือนไปเป็นยอดทั้งเทอม (ต้องรวมยอดที่ใช้ไปแล้วกับอายุของทรัพยากรแต่ละรายการ) จึงไม่ควรอ้างว่าใกล้เส้นงบหรือไม่ใกล้โดยอิงตารางนี้
- **หยุด RDS:** ลดเฉพาะค่า instance ระหว่างที่หยุด ตามพฤติกรรมของ AWS instance ที่หยุดไว้จะถูกเปิดกลับอัตโนมัติหลังครบ 7 วัน ส่วน allocated storage, secrets และ interface endpoint ยังคิดเงินต่อ ในโค้ด Cleanup ลบ database ก่อนลบ secret (`lambdas/shared/lifecycle.py` `purge_resources`) ขณะ RDS หยุดการลบ database ทำไม่ได้ user secret จึงอาจค้างเกินอายุที่ตารางสมมติไว้
- **Storage:** ยอด $2.30 ใช้ราคา gp3 แต่โค้ดสร้าง gp2 (ไม่มีราคา gp2 ในเอกสาร) และ backup เกินสิทธิ์ยังไม่มีราคาหรือปริมาณจริง ยอดนี้จึงยังยืนยันไม่ได้
- **CloudWatch dashboard:** ตารางนับ alarm กับ log ingestion แต่ไม่มีแถว dashboard สคริปต์สมมติว่าอยู่ในสิทธิ์ฟรี ซึ่งขัดกับข้อสมมติ "ไม่หัก Free tier" และยังไม่ได้ยืนยัน ไม่มีราคา Logs Insights หรือ log storage
- **ยังไม่ได้คิดเป็นตัวเลข:** S3 (เว็บ ข้อมูล และแพ็กเกจ release), data processing ของ interface endpoint ($0.01/GB แต่ไม่มีปริมาณ), การ scan ตาราง session ของ Cleanup ทุก 5 นาที, การสร้างและลบ secret และค่า EventBridge ที่ยืนยันไม่ได้ ยังไม่มีราคาหรือปริมาณสำหรับรายการเหล่านี้ ยอดรวมจึงเป็น subtotal

ข้อควรระวังเรื่อง DynamoDB: query_history เก็บเป็น list ใน session item ทำให้ค่า read/write โตตามขนาด item อย่าคิดว่าทุกคำขอใช้เพียงหนึ่ง WCU โดยไม่วัด item size

### ถ้า Cleanup ไม่ทำงาน

ตัวเลขด้านบนคิดว่า Cleanup ลบ Playground ที่ไม่ใช้งาน จึงคิดค่า user secret ตามเวลาที่ session เปิดอยู่เท่านั้น
**อัปเดต 23 ต.ค.:** Person 1 รายงานใน [#14](https://github.com/Synthesizzz/Cloud-SQL-Playground/issues/14#issuecomment-6365538548) ว่าตอนนี้ Cleanup เปิดแล้ว (schedule `ENABLED` `rate(5 minutes)`, `DRY_RUN=false`, `IDLE_MINUTES=30`) ทีมยังไม่ได้ตรวจกับ AWS เอง หัวข้อนี้จึงเหลือไว้เป็นกรณีที่ Cleanup ถูกปิดอีก
Person 1 รายงาน 13 ต.ค. ว่า rule `sqlpg-cleanup-every-5min` เป็น `DISABLED` และ Lambda ตั้ง `DRY_RUN=true`
([รายงาน](https://github.com/dewdew978/Cloud-AWS/pull/38#issuecomment-6141428583)) ในสภาพนั้น Playground และ secret ของผู้ใช้อยู่จนกว่าผู้ใช้จะกดลบเอง
ขอบบนของค่า user secret คือทุกคนมี Playground ค้างทั้งเดือน: 50 คน × $0.40 = **$20.00/เดือน**
และ 100 คน × $0.40 = **$40.00/เดือน** ซึ่งมากกว่าค่า RDS และยังไม่อยู่ในตาราง CSV
ส่วนค่า Cleanup Lambda 8,760 ครั้ง/เดือนในแถวแกนหลักจะไม่เกิดขึ้นขณะ rule ปิดอยู่ (เป็นเงินจำนวนน้อย)
ตัวเลขสองค่านี้เป็นการคูณจากราคา secret ที่ใช้ในเอกสารนี้ ไม่ได้มาจากบิลจริง

## เปรียบเทียบ EC2 + RDS เปิดตลอด

ตัวอย่างฝั่ง application compute: EC2 Linux t3.micro 730 ชั่วโมง ที่ `$0.0104/hour` = **$7.5920/เดือน** เฉพาะ compute เทียบกับ Lambda + HTTP API ในตารางข้างต้น โดยทั้งสองแบบยังต้องจ่าย RDS และบริการข้อมูลร่วมกัน

นี่เป็นการเปรียบเทียบ workload เบื้องต้น ไม่ใช่การยืนยันว่า CPU/RAM/latency เท่ากัน และไม่ใช่ยอดประหยัดทั้งระบบ ฝั่ง EC2 ยังไม่รวม EBS, IPv4/Load Balancer และต้นทุนดูแล ส่วน Lambda มีค่า network/endpoints/logs ที่ต้องเติมด้วย ควรทำ load test ก่อนตัดสิน capacity

## รายการกรอก AWS Pricing Calculator

สร้าง estimate ใน [AWS Pricing Calculator](https://calculator.aws/) เลือก US East (N. Virginia) แล้วกรอก:

1. Amazon RDS PostgreSQL: Single-AZ, db.t3.micro, 730 hours, storage 20 GB (โค้ดสร้าง gp2; เลือกชนิดตาม instance จริงหลังตรวจ)
2. AWS Lambda: Router/Authorizer 52,000 หรือ 104,000 invocations รวมกัน; 128 MB; แยก duration ของสองบทบาทตามสมมติฐานเพื่อไม่ใช้ค่าเฉลี่ยผิด และ Cleanup 8,760 invocations, 256 MB, 2 seconds
3. API Gateway: **HTTP API** 26,000 หรือ 52,000 requests; ไม่เลือก REST API
4. Secrets Manager: 2 persistent secrets และ user secret residence ตาม CSV; เติมจำนวน API calls จากการวัด
5. CloudWatch: 1 dashboard, 1 standard metric alarm, log ingestion และ storage ที่วัดจริง, retention 7 วัน; template ยังไม่มี SNS/email delivery
6. DynamoDB/S3/VPC endpoints/data transfer: เติมค่าจริง ห้ามใส่ 0 เพื่อให้ estimate ดูถูกลง
7. Duplicate estimate เพื่อเปรียบเทียบ EC2 + RDS โดยใช้ฐาน RDS/บริการร่วมเหมือนเดิม เพิ่ม EC2 t3.micro 730 hours พร้อม EBS/network ที่เหมาะสม

**ยังไม่ได้บันทึก estimate หรือ export PDF จากเว็บ Calculator**: CSV นี้เป็นตารางเตรียมกรอกและคำนวณซ้ำได้ ไม่ใช่ไฟล์ export จาก AWS Calculator

## Monitoring และสิ่งที่ต้องเก็บก่อนส่ง

Dashboard ใน `infra/person5-ops.yaml` แสดง Router/Cleanup invocations, errors, duration, RDS CPU/connections/free storage และ Cleanup logs ใช้ `infra/capture_ops.py` เก็บกราฟจริงและข้อมูลประกอบหลัง deploy ตาม [คู่มือปฏิบัติ](person5-ops-runbook.md)

- [ ] ตรวจบัญชี/Region/RDS class/storage/TTL/permission จริง
- [x] ถาม Person 1: VPC มี Secrets Manager interface endpoint หรือไม่ (กี่ AZ) ⟨ตอบแล้ว 12 ต.ค.: มี, แบบ 2 AZ, ตอนนี้ 1 AZ ชั่วคราว⟩
- [x] ตัดสินว่า RDS เป็น Single-AZ ⟨ตัดสินใน Issue #14: Single-AZ ทั้งเอกสารและงานจริง โค้ดบน `main` ตั้ง 20 GB gp2 Single-AZ ตรงกันแล้ว⟩
- [ ] ขอหลักฐานจาก Person 1 หลัง redeploy: ผล `describe-vpc-endpoints` และ `MultiAZ: false`, `AllocatedStorage`, `StorageType` ของ `sqlpg-postgres` เพื่อยืนยันว่า instance จริงตรงกับโค้ด ⟨รอ redeploy ใน #14⟩
- [ ] วัดขนาด item ใน `sqlpg-playgrounds` และปริมาณคำขอจริงจาก CloudWatch เพื่อแทนสมมติฐานของแถว DynamoDB/polling ⟨รอวัดตอน Lab เปิด⟩
- [ ] Deploy Router และ Cleanup รุ่นเดียวกัน แล้วทดสอบ scheduled deletion กับผู้ใช้ทดสอบ
- [ ] ยืนยัน active session ไม่ถูกลบและสร้างใหม่หลัง cleanup ได้
- [ ] เก็บภาพ CloudWatch 3 ภาพพร้อมช่วงเวลาและ Request IDs
- [ ] ให้คน 6 ต่อคำเตือนล่วงหน้าจาก warning_at/expires_at และทดสอบ UI
- [ ] เติมต้นทุนส่วนที่ยังไม่ทราบและบันทึกลิงก์/Export ของ AWS Pricing Calculator

## แหล่งอ้างอิง

- [โค้ด/หลักฐาน Integration PR #17](https://github.com/dewdew978/Cloud-AWS/pull/17)
- [RDS regional public price list](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonRDS/current/us-east-1/index.json)
- [AWS Lambda pricing](https://aws.amazon.com/lambda/pricing/)
- [HTTP API pricing](https://aws.amazon.com/api-gateway/pricing/)
- [Secrets Manager pricing](https://aws.amazon.com/secrets-manager/pricing/)
- [EC2 T3 instance pricing](https://aws.amazon.com/ec2/instance-types/t3/)
- [CloudWatch pricing](https://aws.amazon.com/cloudwatch/pricing/)
- [AWS PrivateLink pricing](https://aws.amazon.com/privatelink/pricing/)
- [AWS Pricing Calculator](https://calculator.aws/)
