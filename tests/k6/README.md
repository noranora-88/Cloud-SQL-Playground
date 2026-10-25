# k6 Load Testing Suite (20 VUs Benchmark)

ชุดสคริปต์และผลการทดสอบโหลดของระบบ **Cloud SQL Playground** ด้วยเครื่องมือ **Grafana k6** (v0.54.0)

---

## 📁 สารบัญไฟล์ (File Overview)

| ชื่อไฟล์ | คำอธิบาย |
| :--- | :--- |
| `loadtest_20vu_html.js` | สคริปต์หลักจำลองโหลด 20 VUs ยิงทดสอบ `GET /datasets` พร้อมสร้างรายงาน HTML Dashboard ผ่าน `benc-uk/k6-reporter` |
| `loadtest_api_20vu.js` | สคริปต์ทดสอบ Tenant Concurrency Guardrail ยิงรัน SQL Query ด้วยบัญชีเดียวกันพร้อมกันเพื่อวัดพฤติกรรม HTTP 409 Conflict |
| `loadtest_20vu.js` | สคริปต์ k6 พื้นฐานสำหรับรันผ่าน CLI ทั่วไป |
| `generate_report.js` | สคริปต์ตัวช่วยแปลงผลสรุป summary JSON เป็น HTML Dashboard |
| `test_reporter.js` | สคริปต์ทดสอบการเชื่อมต่อและฟังก์ชันรายงานผล |
| `k6-report.html` | รายงานผลลัพธ์ Dashboard ฉบับสมบูรณ์จากรอบ **Final Benchmark (414 คำขอ)** |
| `summary_api_20vu.json` | ข้อมูล Telemetry ดิบแบบ JSON จากรอบ **Platform API Scalability Trial (482 คำขอ)** |
| `summary_query_execute_409.json` | ข้อมูล Telemetry ดิบแบบ JSON จากรอบ **Concurrency Lock Guardrail (423 คำขอ)** |

*(หมายเหตุ: ฟิลด์ `setup_data.token` ในไฟล์ JSON ทั้งหมดได้รับการเซ็นเซอร์เป็น `REDACTED` เรียบร้อยแล้ว เพื่อความปลอดภัยและไม่ให้มี Secret ค้างในประวัติ Git)*

---

## 📊 รายละเอียดรอบการทดสอบในรายงาน (Test Runs Breakdown)

ผลการทดสอบที่เก็บรวบรวมในโฟลเดอร์นี้แบ่งออกเป็น 3 รอบตามวัตถุประสงค์การทดลอง:

1. **รอบ Final Benchmark (414 คำขอ, p95 = 427.57 ms, เฉลี่ย 307.81 ms):**
   * **วัตถุประสงค์:** วัดสมรรถนะสูงสุดของระบบ Serverless (API Gateway HTTP API v2 + Lambda 128 MB) ภายใต้โหลด 20 VUs
   * **ผลลัพธ์:** สำเร็จ 100% (414/414), Checks ผ่าน 100% (828/828), 0 errors
   * **ไฟล์บันทึกผล:** รายงานฉบับสมบูรณ์บันทึกอยู่ใน **`k6-report.html`** *(ใช้เป็นตัวเลขอ้างอิงหลักในเล่มรายงานและสไลด์นำเสนอหน้า 11)*
2. **รอบ Platform API Scalability Trial (482 คำขอ, p95 = 333.10 ms, เฉลี่ย 314.04 ms):**
   * **วัตถุประสงค์:** รอบทดสอบย่อย 30 วินาทีเพื่อหาค่า Throughput สูงสุด (14.54 req/s) ของ Endpoint `GET /datasets`
   * **ไฟล์บันทึกผล:** ข้อมูล telemetry ดิบแบบละเอียดอยู่ใน **`summary_api_20vu.json`**
3. **รอบ Single-Tenant Concurrency Lock (423 คำขอ):**
   * **วัตถุประสงค์:** จำลองการส่งคำสั่ง SQL ซ้ำซ้อนเข้ามายัง Sandbox เดียวกันเพื่อยืนยันพฤติกรรม Concurrency Guardrail
   * **ผลลัพธ์:** ระบบตอบกลับด้วย `HTTP 409 Conflict: SESSION_UNAVAILABLE` เพื่อปกป้องฐานข้อมูลไม่ให้เกิด Race Condition
   * **ไฟล์บันทึกผล:** ข้อมูล telemetry ดิบแบบละเอียดอยู่ใน **`summary_query_execute_409.json`**

---

## 🚀 วิธีการติดตั้งและรันการทดสอบ (How to Run)

1. ติดตั้ง Grafana k6:
   * Windows (winget): `winget install k6 --source winget`
   * หรือดาวน์โหลดจาก [k6.io](https://k6.io/docs/get-started/installation/)
2. สั่งรันการทดสอบ:
   ```bash
   k6 run tests/k6/loadtest_20vu_html.js
   ```
3. เปิดดูรายงานผลลัพธ์ในเบราว์เซอร์:
   * เปิดไฟล์ `tests/k6/k6-report.html`
