# Person 5 — Auto-Cleanup, EventBridge และ CloudWatch

สถานะ 1 ต.ค. 2026: โค้ดและ CloudFormation พร้อมตรวจในเครื่อง **ยังไม่ deploy AWS** เพราะ credentials ของ AWS หมดอายุ/ใช้ไม่ได้ ไม่มีภาพ CloudWatch จริงที่สร้างในรอบนี้

ฐานโค้ด: `main` ณ `01cf25e` (รวม PR #17 และ #18 แล้ว); branch งาน `person-5`. ต้อง deploy Router ที่แก้ใน branch นี้ก่อนเปิด Cleanup การ deploy เฉพาะ Cleanup คู่กับ Router เก่าจะไม่มีตัวป้องกันการลบชนกับคำขอผู้ใช้

## พฤติกรรม

- EventBridge **scheduled rule** ทุก 5 นาที → Lambda `sqlpg-cleanup` แยกจาก HTTP Router
- idle เกิน `IDLE_MINUTES` (ปกติ 30, demo 2) จึงเป็นผู้สมัครลบ; ค่ามาจาก environment เท่านั้น ไม่รับ cutoff/user_id จาก event
- สแกน DynamoDB ครบทุกหน้า ยืนยันเงื่อนไขอีกครั้งด้วย conditional update แล้วเปลี่ยน ACTIVE → DELETING ก่อนลบ database และ role `stu_<uid>` → user secret → metadata
- เก็บรายการ DELETING ถ้าล้มเหลว รอบถัดไป retry หลัง lease หมดอายุ; ความล้มเหลวทำให้ Lambda Errors เพิ่ม ไม่มีการตอบว่าสำเร็จทั้งที่ลบไม่ครบ
- Router ใช้ lease ระดับผู้ใช้ตลอดคำขอและยาวกว่าเวลาที่เหลือของ invocation 30 วินาที Cleanup จึงไม่ลบระหว่าง query/import/reset; คำขอซ้อนกันใน session เดียวได้ `409 SESSION_UNAVAILABLE` ให้หน้าเว็บลองใหม่
- POST ที่ใช้ playground ต่อเวลา activity; GET ดูสถานะ/metadata ไม่ต่อเวลา Query history ไม่สามารถสร้างรายการ session ที่ถูกลบกลับขึ้นมา
- ลบ metadata เป็นขั้นตอนสุดท้าย จึงสร้าง session ใหม่ได้หลังลบสำเร็จ การลบ secret ของ AWS อาจใช้เวลาสั้น ๆ ก่อนชื่อเดิมกลับมาใช้ได้ ถ้าสร้างทันทีไม่สำเร็จให้ retry
- `GET /session` เพิ่ม `expires_at`, `warning_at`, `server_time`; คน 6 ใช้เตือนก่อนลบ 5 นาทีจากข้อมูลนี้ได้ หน้าเว็บยังต้องต่อ UI เอง และ schedule อาจลบหลัง expiry สูงสุดประมาณอีก 5 นาทีบวกความล่าช้าบริการ
- ไม่ลบ `datasets/` ใน S3 เพราะเป็นข้อมูลตัวอย่างร่วมของทุกคน ส่วนไฟล์ uploads/exports ไม่ได้อยู่ในงานลบ database นี้ ต้องตกลงอายุไฟล์และแยก policy ก่อนเพิ่มการลบ object

## ก่อน deploy (Person 1 / บัญชีหลัก)

1. เข้า AWS Academy → Learner Lab ของ **บัญชี 540712150684** → Start Lab → AWS Console → CloudShell, region `us-east-1`. Lab ส่วนตัวคนละบัญชีเข้าทรัพยากรหลักไม่ได้โดยอัตโนมัติ ไม่ส่ง credentials ลงแชตหรือ Git
2. ยืนยัน Router, DB host/name, private subnets, Lambda security groups และ ARN ของ execution role เดิมที่มีสิทธิ์ครบ ไม่สร้าง IAM role ใหม่
3. ปิด TTL ของ `sqlpg-playgrounds` และรอ `TimeToLiveStatus=DISABLED` ก่อนเปิด Cleanup เพราะ TTL อาจลบ metadata ก่อน database ทำให้ตาม cleanup ไม่ได้ แม้ปิด TTL แล้วควรตรวจ session ที่อาจถูกลบไปก่อนหน้าและอย่ากู้/ลบ database หรือ role ที่ไม่มีเจ้าของโดยเดา
4. ตั้ง `USERS_TABLE`, `PLAYGROUNDS_TABLE`, `DB_SECRET_NAME`, `DB_HOST`, `DB_NAME` ของ Router ให้ถูกต้อง เก็บตัวแปรเดิมอื่นทั้งหมดไว้; ตั้ง `IDLE_MINUTES` ของ Router และ Cleanup ให้ตรงกัน
5. Role ต้องมี DynamoDB `Scan/GetItem/UpdateItem/DeleteItem/DescribeTimeToLive`, Secrets Manager `GetSecretValue/DeleteSecret` เฉพาะ secret ที่เกี่ยวข้อง รวมสิทธิ์ KMS เมื่อใช้ customer key, VPC ENI และ CloudWatch Logs ตาม execution role เดิม. Router ต้องยังมีสิทธิ์เดิมของระบบ
6. Cleanup ใช้ private subnets และ SG เดียวกับ Router; PostgreSQL รับ 5432 จาก Lambda SG เท่านั้น ต้องเข้าถึง DynamoDB และ Secrets Manager ผ่าน endpoints ที่มีอยู่ การเชื่อมต่อฐานข้อมูลและการเข้ารหัสใช้การตั้งค่าเดิมที่ต้องตรวจร่วมกับคน 2

## แพ็กและติดตั้ง

รันจาก root ของ repository หลัง checkout branch `person-5`:

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -p "test_*.py"
python infra/package_person5.py
```

ไฟล์ ZIP อยู่ใน `build/` ซึ่งไม่อัปขึ้น Git ให้สร้างใหม่จากโค้ด branch นี้

ไฟล์ส่งมอบ `build/person5-lambda.zip` รวม `app.py`, `lambdas/`, `datasets/` และ dependencies ไม่มี `lab/`, tests, credentials หรือไฟล์ .env. Package นี้ใช้ได้ทั้ง Router และ Cleanup โดยตั้ง Handler ต่างกัน

- Router: `app.lambda_handler`
- Cleanup: `lambdas.cleanup.app.handler`

อัปโหลด ZIP ไปยัง bucket ของทีมด้วย key ที่ไม่ทับรุ่นเดิม เช่น `releases/person5/<sha256>/person5-lambda.zip`. บันทึก Git commit, SHA256 ของ ZIP และ Lambda CodeSha256 หลัง deploy ให้ตรวจย้อนกลับได้

ใน CloudFormation สร้าง stack ด้วย `infra/person5-ops.yaml` และกรอก Parameters:

| Parameter | ค่า |
|---|---|
| CodeBucket / CodeKey | bucket และ immutable key ของ ZIP |
| ExecutionRoleArn | role เดิมของทีมที่ตรวจสิทธิ์แล้ว |
| SubnetIds / SecurityGroupIds | private subnet IDs และ Lambda SG ของระบบหลัก |
| DBHost / DBName / DBSecretName | ตรงกับ Router |
| PlaygroundsTable | sqlpg-playgrounds |
| RouterFunction | test-infra-lambda |
| DBInstanceIdentifier | sqlpg-postgres |
| IdleMinutes | 30 (demo 2 ต้องเปลี่ยน Router ด้วย) |
| DryRun | true สำหรับตรวจรายชื่อก่อน |
| ScheduleState | DISABLED จนผ่านการทดสอบ |

Template ใช้ Lambda resource-based permission จำกัด SourceArn ของ rule และ SourceAccount; ไม่ใช้ Scheduler execution role ใหม่ แยก alarm ใหม่ใน stack จึงไม่ทับ alarm ของทีม

ถ้า Lab ไม่อนุญาต CloudFormation/PassRole/ตั้ง reserved concurrency ให้ Person 1 ติดตั้งทรัพยากรตาม template ด้วยสิทธิ์ที่มี และตรวจเงื่อนไขก่อนเปิดใช้งาน ห้ามถือว่าการติดสิทธิ์หมายถึง deploy สำเร็จ

## ตรวจรับและเปิด schedule

1. Deploy Router รุ่นที่มี lease; smoke test login, create session, import, query, metadata และ reset ตรวจว่า API เดิมใช้ได้ และกรณีไม่มี session แจ้ง 404 ให้สร้างใหม่ ส่วนกรณีกำลังลบหรือกำลังถูกใช้งานแจ้ง 409 ให้ retry
2. Invoke Cleanup ด้วย `{}` ขณะ `DRY_RUN=true`: ดู candidates และต้องไม่มีรายการ deleted
3. เตรียมผู้ใช้ทดสอบของทีมหนึ่งรายและข้อมูลที่ยอมลบได้ ใช้ idle 2 นาที; ยืนยันผู้ใช้ A ที่ยังรัน query ไม่ถูกลบ ส่วน B ที่หมดอายุเป็น candidate
4. เปลี่ยน `DryRun=false` สำหรับการทดสอบจริง จากนั้น invoke ตรวจว่า database และ role `stu_<uid>`, secret และ metadata ถูกลบ และสร้าง session ใหม่ได้ เก็บ Request ID กับ log ทุกครั้ง
5. ทดสอบ DB/secret ล้มเหลวด้วย mocks ในเครื่อง; ใน AWS อย่าถอดสิทธิ์หรือทำลายทรัพยากรจริงเพื่อจำลอง failure
6. เมื่อผ่านแล้วปรับ stack `ScheduleState=ENABLED` และคืน idle เป็น 30 นาทีทั้งสอง Lambda ตรวจว่ามี scheduled invocation จริงหลังครบ 5 นาที
7. หากเกิดปัญหา disable rule ก่อน; อย่าเปลี่ยน DELETING กลับ ACTIVE โดยไม่ตรวจว่า DB/secret ถูกลบไปถึงไหนแล้ว

## CloudWatch และภาพส่งสไลด์

Template สร้าง dashboard `sqlpg-person5-ops`, cleanup log retention 7 วัน และ alarm เมื่อ Cleanup Errors >= 1 ใน 5 นาที Alarm แสดงสถานะใน Console; ยังไม่มี SNS/email subscription จึงไม่อ้างว่าส่ง notification ให้ทีมแล้ว

จาก CloudShell ที่ checkout โค้ดนี้และติดตั้ง requirements แล้ว:

```bash
python infra/capture_ops.py --expected-account 540712150684 --retention
```

สคริปต์ตั้ง retention 7 วันเฉพาะ log groups ที่มีอยู่ของ `sqlpg-*` และ Router แล้วเก็บ:

- `evidence/person5/01-lambda.png`: Invocations, Errors, Duration ของ Router/Cleanup
- `evidence/person5/02-rds.png`: CPU และ connections ของ RDS จริง ไม่ใช้ ACU
- `evidence/person5/03-cleanup.svg`: ภาพจากข้อความ CloudWatch Logs จริง พร้อมเวลาและบัญชี
- `evidence/person5/evidence.json`: metadata, Lambda hash, RDS class/storage และ logs สำหรับตรวจสอบ

สองภาพแรกเป็นกราฟที่ export จาก CloudWatch ส่วนภาพ log เป็นภาพจัดรูปจาก log จริง ไม่ใช่ screenshot ของ Console ถ้าอาจารย์ต้องการ screenshot ให้แคป dashboard และ Logs Console เพิ่ม ไม่มีข้อมูล = ยังไม่ผ่านเกณฑ์หลักฐาน แม้สร้างรูปได้

ยังต้องยืนยันจาก AWS: permission, TTL migration, deploy version, scheduled invocation, active/idle isolation, retention และหลักฐานทั้ง 3 ภาพ

อ้างอิง: [EventBridge resource policies](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-use-resource-based.html), [DynamoDB TTL](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html), [CloudWatch](https://aws.amazon.com/cloudwatch/)
