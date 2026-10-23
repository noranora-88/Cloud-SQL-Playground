# Frontend (React + Vite)

หน้าเว็บของ Cloud SQL Playground ตาม `docs/api.md`: Login, Editor (Monaco, ตารางผล, Explain, Export CSV, แชร์, dataset sidebar, เวลาที่เหลือก่อนโดนลบ), History, หน้าสาธารณะ `/share/:id` หน้าสมัครสมาชิกเปิดได้ภายหลังเมื่อ route พร้อม

## รัน
ต้องใช้ Node.js 22.12 หรือใหม่กว่า (Vitest 5)

```
cd frontend
npm ci
# Windows PowerShell: Copy-Item .env.example .env
# macOS/Linux: cp .env.example .env
npm run dev
npm test
npm run build
```
Mock login: `student1@test.com` หรือ `student2@test.com` / `Demo#2026`

โหมด mock กับ API จริงเลือกด้วย `VITE_USE_MOCK`:

| `VITE_USE_MOCK` | `npm run dev` | `npm run build` |
|---|---|---|
| ไม่ตั้ง | mock | API จริง |
| `true` | mock | mock |
| `false` | API จริง | API จริง |

API จริงต้องตั้ง `VITE_API_BASE` เป็น URL ของ API Gateway ด้วย (CORS ฝั่ง API อนุญาต `*` แล้ว)
`npm run build` จะหยุดพร้อมข้อความบอกสาเหตุ ถ้าไม่ได้ตั้งทั้ง `VITE_API_BASE` และ `VITE_USE_MOCK=true`
เพื่อไม่ให้ได้ไฟล์ที่ deploy แล้วใช้งานไม่ได้ ไฟล์ `.env` ที่คัดลอกจาก `.env.example` ตั้ง `VITE_USE_MOCK=true`
ไว้ **ก่อน build เพื่อ deploy ต้องเปลี่ยนเป็น `false`** แถบด้านบนของหน้าเว็บบอกโหมดที่ใช้อยู่

Export CSV: ข้อความที่ขึ้นต้นด้วย `=`, `+`, `-`, `@`, tab หรือ carriage return จะมี `'` นำหน้าในไฟล์
เพื่อไม่ให้โปรแกรมตารางคำนวณรันเป็นสูตร ค่าที่เป็นตัวเลขไม่ถูกแก้

## งานที่ per3 เตรียมต่อให้ per6

อัปเดต 12 ต.ค.: UI ใหม่ใช้เลย์เอาต์แบบ dashboard,
ฟอนต์ Inter/Noto Sans Thai โหลดจาก build ในเครื่อง มีเมนูหลักและแท็บผลลัพธ์/ER
ที่ใช้งานด้วยคีย์บอร์ดได้ ดู [งาน UI และผลตรวจล่าสุด](../docs/per6-ui-redesign-2026-10-12.md)

ต่อจาก PR #24 ของ @Synthesizzz: UI สำหรับ desktop/mobile, ER diagram แบบ SVG,
Ctrl/Cmd+Enter, ใช้ SQL จาก History ซ้ำ, เก็บ draft แยกบัญชี,
แจ้งเตือน idle และสร้างใหม่หลังพบว่า Playground ถูกลบ,
กลับ Login เมื่อ API ปฏิเสธ token โดยไม่ logout เมื่อ SQL ถูกห้าม (403),
ยืนยันก่อน reset/delete และลิงก์แชร์ที่คัดลอกได้

Monaco และ worker รวมอยู่ใน build ไม่มีการโหลด editor จาก CDN
หน้า Login โหลดแยกจาก Editor; build ยังมีคำเตือนขนาด chunk ของ Monaco

## ทดสอบ offline

```sh
npm test
npx playwright install chromium
npm run test:browser
npm run build
npm audit
```

Browser tests บังคับใช้ mock และ block request นอก localhost รวมถึง API จริง
บน Windows เลือก Edge ที่ติดตั้งแล้วได้ด้วย `$env:PW_BROWSER_CHANNEL='msedge'`
ก่อน `npm run test:browser` (ไม่ต้องตั้งค่านี้สำหรับ Chromium ปกติ)

Mock รองรับ `SELECT 1` และ `SELECT * FROM <table> [LIMIT n]` ของ dataset school/shop/company โจทย์ฝึกใน mock เป็นตัวอย่างชุดละ 2 ถึง 3 ข้อ
รวมตัวอย่าง SQL ที่ถูกห้าม ไม่ได้รัน PostgreSQL จริงและไม่ยืนยัน JWT/isolation บน AWS
workspace/history/draft เก็บใน sessionStorage แยกบัญชี เครื่องหมาย “ทำแล้ว” ของโจทย์ฝึกเก็บใน localStorage แยกบัญชีที่คีย์ `sqlpg_done_<userId>` (อยู่ต่อหลังปิดแท็บและหลังออกจากระบบ บนเบราว์เซอร์เดิม ไม่ได้ส่งขึ้น server); snapshot แชร์ของ mock
เก็บใน localStorage เพื่อเปิดซ้ำหรือเปิดอีกแท็บบน origin เดียวกันได้
ลิงก์ mock ไม่ใช่ลิงก์แชร์สำหรับคนอื่นบนเครื่องอื่น

การหมดอายุของ mock ใช้ 30 นาที และมีปุ่ม “จำลอง Playground หมดอายุ” สำหรับซ้อม
โหมด API จริงไม่มีปุ่มจำลองและไม่สั่งลบเพราะ countdown ถึงศูนย์:
รอ backend ยืนยันผ่าน `GET /session` โดยการอ่านสถานะไม่ต่ออายุ idle

## ที่ยังไม่ได้ทำ / ต้องส่งต่อ

- per6 รีวิว UI, ลองดาวน์โหลด CSV ให้ได้ไฟล์จริง และเก็บผล browser ต่าง ๆ
  (รอบ automated ตรวจ CSV bytes/BOM/ชื่อไฟล์และเริ่ม download แล้ว แต่การเขียนไฟล์
  ใน Windows headless ยังไม่ยืนยัน)
- ต่อ API จริงและทดสอบ login/CORS, JWT, isolation ตามแผน per3 ใน `docs/`
- 607space รายงานเมื่อ 23 ต.ค. ว่า deploy หน้าเว็บบน S3 (`sqlpg-web-2026`) แล้ว (ทีมยังไม่ได้ตรวจเอง) ตรวจด้วยการเรียก API โดยตรงและตรวจ bundle ยังเหลือยืนยันสถานะ CloudFront (ถ้าใช้) และทดสอบ flow ในเบราว์เซอร์จริงร่วมกับ per1
- natural idle expiry ต้องให้ per1 จัดช่วงทดสอบ เพราะต้องรอ idle 30 นาทีจริง
  (607space รายงานเมื่อ 23 ต.ค. ว่า Cleanup เป็น `ENABLED` `rate(5 minutes)` `DRY_RUN=false` `IDLE_MINUTES=30` ทีมยังไม่ได้ตรวจเอง)
- หน้าสมัครสมาชิกซ่อนไว้ตามที่พัก PR #23 หากเปิดงานนี้ภายหลังและ deploy route แล้วจึงตั้ง `VITE_ENABLE_REGISTER=true` (ถ้า route ยังไม่มี หน้า Login จะแจ้งเมื่อได้ 404)
- สไลด์และคลิปสำรองอยู่นอกงานรอบนี้ ทีมต้องจัดผู้รับผิดชอบต่อ

รายละเอียดผู้รับช่วง ผลตรวจ และภาพ mock: [handoff](../docs/per6-frontend-offline-handoff.md)
