import { useNavigate } from 'react-router-dom'
import Icon from '../components/Icon.jsx'

export default function HowItWorks() {
  const navigate = useNavigate()

  return (
    <main id="main-content" className="how-it-works-page">
      <div className="how-it-works-container">
        {/* Header Hero */}
        <section className="how-hero">
          <span className="how-pill">
            <Icon name="code" size={14} />
            <span>Workflow & Architecture Guide</span>
          </span>
          <h1>วิธีการใช้งาน Cloud SQL Playground</h1>
          <p className="muted">
            เรียนรู้ขั้นตอนการทดลอง SQL บน Cloud Infrastructure แบบแยกสิทธิ์ (Isolated RDS PostgreSQL Database)
            ใน 4 ขั้นตอนง่ายๆ ตั้งแต่การสร้าง Database ส่วนตัวไปจนถึงการวิเคราะห์และแชร์ผลลัพธ์
          </p>
          <div className="how-hero-actions">
            <button className="primary" onClick={() => navigate('/')}>
              <Icon name="play" size={16} />
              <span>เริ่มใช้งาน SQL Editor</span>
            </button>
            <button className="secondary" onClick={() => navigate('/history')}>
              <Icon name="history" size={16} />
              <span>ดูประวัติการรัน</span>
            </button>
          </div>
        </section>

        {/* 4 Bento Step Cards */}
        <section className="how-bento-grid" aria-label="4 ขั้นตอนการทำงาน">
          {/* Step 1 */}
          <div className="bento-card">
            <div className="bento-card-header">
              <span className="step-num">01</span>
              <span className="step-icon-bubble"><Icon name="database" size={20} /></span>
            </div>
            <h3>สร้าง Playground ส่วนตัว</h3>
            <p className="bento-card-desc">
              กดสร้าง Playground เพื่อรับ database และ role ส่วนตัวชื่อ {'stu_<uid>'} บน AWS RDS PostgreSQL ทันที โดยทำงานใน schema workspace ไม่ปะปนกับผู้อื่น พร้อมระบบนับเวลาถอยหลัง (Idle Timeout 30 นาทีเมื่อไม่มีคำสั่งใหม่ และ Token เข้าสู่ระบบอายุ 2 ชั่วโมง)
            </p>
            <div className="mini-preview">
              <div className="mini-preview-row">
                <span className="mini-tag">user_playground</span>
                <span className="ok small" style={{ fontWeight: 600 }}>● พร้อมใช้งาน</span>
              </div>
              <div className="mini-preview-time">
                <span className="small muted">ไม่ใช้งานจะหมดอายุใน:</span>
                <span className="mini-countdown">00:29:59</span>
              </div>
            </div>
          </div>

          {/* Step 2 */}
          <div className="bento-card">
            <div className="bento-card-header">
              <span className="step-num">02</span>
              <span className="step-icon-bubble"><Icon name="table" size={20} /></span>
            </div>
            <h3>เลือกชุดข้อมูลตัวอย่าง</h3>
            <p className="bento-card-desc">
              เลือกชุดข้อมูลที่พร้อมใช้งาน ได้แก่ โรงเรียน (School), ร้านค้า (Shop) หรือบริษัท (Company) ระบบจะสร้างตารางและเชื่อมโยง Foreign Key ให้อัตโนมัติ
            </p>
            <div className="mini-preview">
              <div className="dataset-chip active">
                <Icon name="table" size={14} />
                <span>School</span>
                <span className="badge" style={{ marginLeft: 'auto' }}>4 ตาราง</span>
              </div>
              <div className="dataset-chip">
                <Icon name="table" size={14} />
                <span>Shop</span>
                <span className="badge" style={{ marginLeft: 'auto' }}>5 ตาราง</span>
              </div>
              <div className="dataset-chip">
                <Icon name="table" size={14} />
                <span>Company</span>
                <span className="badge" style={{ marginLeft: 'auto' }}>5 ตาราง</span>
              </div>
            </div>
          </div>

          {/* Step 3 */}
          <div className="bento-card">
            <div className="bento-card-header">
              <span className="step-num">03</span>
              <span className="step-icon-bubble"><Icon name="code" size={20} /></span>
            </div>
            <h3>เขียน SQL & ตรวจสอบแผนงาน</h3>
            <p className="bento-card-desc">
              เขียนคำสั่งใน Monaco Editor พร้อมระบบตรวจไวยากรณ์ กดดูแผนภาพความสัมพันธ์ ER Diagram และเปิด Explain เพื่อดู Cost การประมวลผลของ PostgreSQL
            </p>
            <div className="query-preview" style={{ marginTop: 'auto' }}>
              <div>
                <Icon name="code" size={14} />
                <span>Query.sql</span>
                <span style={{ marginLeft: 'auto', font: '10px ui-monospace, monospace', opacity: 0.8 }}>Ctrl + Enter</span>
              </div>
              <pre style={{ padding: '12px 16px', fontSize: '12px', lineHeight: 1.6 }}>
                <span>SELECT</span> name, gpa<br /><span>FROM</span> students<br /><span>WHERE</span> gpa &gt;= 3.50;
              </pre>
            </div>
          </div>

          {/* Step 4 */}
          <div className="bento-card">
            <div className="bento-card-header">
              <span className="step-num">04</span>
              <span className="step-icon-bubble"><Icon name="network" size={20} /></span>
            </div>
            <h3>Export CSV & แชร์ผลลัพธ์</h3>
            <p className="bento-card-desc">
              ดาวน์โหลดข้อมูลผลลัพธ์เป็นไฟล์ CSV สำหรับใช้งานต่อ หรือสร้างลิงก์แชร์ SQL สาธารณะเพื่อให้เพื่อนและอาจารย์ร่วมตรวจสอบได้ทันที
            </p>
            <div className="mini-preview">
              <div className="mini-preview-row">
                <span>ผลลัพธ์: <strong>12 แถว (3 คอลัมน์)</strong></span>
                <span className="badge ok">24 ms</span>
              </div>
              <div className="row" style={{ marginTop: 4 }}>
                <button type="button" style={{ padding: '6px 12px', fontSize: '11.5px' }}>
                  <Icon name="table" size={13} /> Export CSV
                </button>
                <button type="button" className="secondary" style={{ padding: '6px 12px', fontSize: '11.5px' }}>
                  แชร์ SQL สาธารณะ
                </button>
              </div>
            </div>
          </div>
        </section>

        {/* Bottom Banner */}
        <section className="how-bottom-banner">
          <div>
            <h2>พร้อมทดลองเขียน SQL บน Cloud หรือยัง?</h2>
            <p className="muted">สร้าง Playground ฟรี มีโจทย์ฝึกหัดพร้อมเฉลยในตัว ไม่ต้องติดตั้งโปรแกรม</p>
          </div>
          <button className="primary" onClick={() => navigate('/')}>
            <Icon name="play" size={16} />
            <span>เข้าสู่ระบบ SQL Editor</span>
          </button>
        </section>
      </div>
    </main>
  )
}
