import { getExpectedForExercise } from '../lib/judge.js'

export default function ExerciseVerdict({ exerciseId, datasetId, sql, mock, assessment }) {
  if (!exerciseId) return null
  if (!getExpectedForExercise(exerciseId, { mock })) {
    return <p className="small muted">โจทย์นี้ยังไม่รองรับการตรวจคำตอบอัตโนมัติ เปรียบเทียบผลกับเฉลยได้ด้วยตนเอง</p>
  }
  const current = assessment?.exerciseId === exerciseId && assessment?.datasetId === datasetId && assessment?.sql === sql
  const verdict = current ? assessment.verdict : null
  return <div role="status" aria-live="polite" className="small">
    <p className="muted">ตรวจเทียบผลลัพธ์ตัวอย่างในโหมดจำลอง ไม่ใช่คะแนนจากระบบ AWS</p>
    {verdict ? <p className={verdict.status === 'correct' ? 'notice' : 'idle-warning'}>
      {verdict.message}{verdict.details && <><br />{verdict.details}</>}
    </p> : <p>กดรัน SQL เพื่อตรวจคำตอบของโจทย์นี้</p>}
  </div>
}
