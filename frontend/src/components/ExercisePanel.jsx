import { exercisesOf, groupByLevel, isImported } from '../lib/exercises.js'

// The practice exercises of the selected dataset. Answers are not checked: the user runs their own
// SQL, compares it with the solution, and ticks "done" themselves. The page owns the done marks and
// the exercise being worked on, because it shows that exercise above the editor as well.
export default function ExercisePanel({ dataset, metadata, done, activeId, mock, onToggleDone, onStart, onUse }) {
  const exercises = exercisesOf(dataset)
  if (!exercises.length) return <p className="muted">ชุดข้อมูลนี้ยังไม่มีโจทย์ฝึก</p>
  return (
    <div className="exercises">
      <p className="small muted">“ทำแล้ว” เป็นเครื่องหมายที่คุณเลือกเอง ระบบไม่ได้ตรวจหรือให้คะแนน SQL (โหมดจำลองมีระบบตรวจเทียบผลลัพธ์อัตโนมัติสำหรับโจทย์ที่รองรับ)</p>
      {mock && <p className="small idle-warning">โหมด mock รองรับ SELECT 1, SELECT * FROM &lt;table&gt; และตัวอย่าง JOIN ของ school-03 เท่านั้น ไม่ได้ประมวลผล SQL ทั่วไป</p>}
      {!isImported(dataset, metadata) && <p className="small idle-warning" role="status">ยังไม่ได้นำเข้าชุด {dataset.name} กด “นำเข้า” ก่อนรันเฉลย</p>}
      {groupByLevel(exercises).map((group) => <section key={group.level}>
        <h3>{group.label} <span className="muted small">({group.items.length} ข้อ)</span></h3>
        <ol>{group.items.map((exercise) => <li key={exercise.id} className={['exercise', done.has(exercise.id) && 'done', exercise.id === activeId && 'active'].filter(Boolean).join(' ')}>
          <div className="exercise-head" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px' }}>
            <h4 style={{ margin: 0 }}>{exercise.title}</h4>
            <label className="inline small"><input type="checkbox" checked={done.has(exercise.id)} aria-label={`ทำแล้ว: ${exercise.title}`}
              onChange={() => onToggleDone(exercise.id)} /> ทำแล้ว</label>
          </div>
          <p style={{ margin: '6px 0' }}>{exercise.prompt}</p>
          {exercise.skills.length > 0 && <p className="skills">{exercise.skills.map((skill) => <span key={skill} className="skill">{skill}</span>)}</p>}
          {exercise.hint && <details style={{ marginTop: '8px' }}><summary style={{ cursor: 'pointer', color: 'var(--accent)', fontWeight: 500 }}>ดูคำใบ้</summary><p className="small" style={{ margin: '6px 0 0 12px', padding: '6px 10px', background: 'var(--surface-subtle)', borderRadius: '6px', borderLeft: '3px solid var(--accent)', color: 'var(--text)' }}>{exercise.hint}</p></details>}
          <details style={{ marginTop: '6px' }}><summary style={{ cursor: 'pointer', color: 'var(--accent)', fontWeight: 500 }}>ดูเฉลย</summary><pre className="solution" style={{ marginTop: '6px' }}>{exercise.solution}</pre></details>
          <div className="exercise-actions" style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: '12px' }}>
            <button aria-label={`เริ่มทำข้อนี้: ${exercise.title}`} onClick={() => onStart(exercise)}>เริ่มทำข้อนี้</button>
            <button className="secondary" aria-label={`ใส่เฉลยลง editor: ${exercise.title}`} onClick={() => onUse(exercise)}>ใส่เฉลยลง editor</button>
          </div>
        </li>)}</ol>
      </section>)}
    </div>
  )
}
