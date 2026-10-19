# ผลทดสอบ WCAG/JWT

Source ที่ทดสอบ: `5e03e21318adfd476924a2aaf32bd37f7bd1abdb`

ชุดนี้เก็บเฉพาะผลที่สรุปจากหลักฐานเดิมและไฟล์ทดสอบ ไม่มี credentials, token state, ข้อมูลผู้ใช้/บัญชี cloud, URL deployment, request IDs, path เครื่อง, raw logs, ZIP หรือ screenshot ที่อาจระบุตัวผู้ใช้ได้

## ผลและขอบเขต

- `results.json`: แยกผล local/mock, live verification และการทดสอบเวลาจริงอย่างชัดเจน ตัวเลขเป็นผลที่บันทึกไว้ ไม่ใช่การรันทดสอบliveใหม่เมื่อจัดชุดนี้
- `asset-checks.json`: ผลตรวจasset/gzip/SPAที่ผ่าน46รายการ โดยไม่เก็บปลายทางdeployment
- `browser-checks.json`: ผลdesktop/mobile พร้อมmethod/path/status ตัดrequest IDsและข้อมูลบัญชีออก
- `frontend-assets.json`: manifestชื่อไฟล์/content types/แฮชของfrontendที่ทดสอบ ไม่มีไฟล์buildหรือdeployment ZIP
- การรันเวลาจริง24ชั่วโมง **FAILED/INCOMPLETE** หลัง3ชั่วโมง54นาที14วินาที เพราะGET/sessionตอบ500ก่อนต่ออายุรอบสอง ไม่สรุปว่าJWTมีบั๊กจากHTTP500นี้เพียงอย่างเดียว ผ่านการต่ออายุจริง1ครั้งและตรวจtokenแรกหมดอายุจริง2ชั่วโมง ผู้ใช้ยกเลิกการทดสอบนี้แล้ว ไม่มีผลผ่าน24ชั่วโมง
- WCAGเป็นproject self-assessmentจากหลักฐานที่ระบุ ไม่ใช่ใบรับรองภายนอก ข้อความเตือนใหม่ไม่มีspoken screen-reader runเพิ่ม

## ไฟล์ทดสอบ

เทสbackend, signed JWT และfrontend/browserเดิมอยู่ใน `tests/test_auth_renewal.py`, `frontend/src/lib/api-auth.test.js`, `frontend/src/lib/sql-review.test.js` และ `frontend/tests/browser/` ซึ่งbranchนี้สืบทอดจากsourceข้างต้น

`tests/wcag_evidence/timing_guards.py` เป็นpure functionsที่แยกจากlocal runner พร้อม8unit tests ไม่เรียกnetwork/อ่านcredentials/ตั้งเวลา/Shutdown และไม่เริ่มการรอ24ชั่วโมง

```powershell
python -m unittest discover -s tests/wcag_evidence -p 'test_*.py' -v
```

`tests/wcag_evidence/verify_assets.py` เป็นportable adapterของHTTP checksเดิม ต้องระบุHTTPS originและmanifestเอง ไม่มีproduction default ไม่ใช้AWS credentialsหรือเปลี่ยนทรัพยากรใดๆ การจัดชุดนี้ตรวจเฉพาะsyntax/CLIของadapter ไม่ได้ยิงliveซ้ำ

```powershell
python tests/wcag_evidence/verify_assets.py --help
```
