// UI fixtures only: this is not a SQL engine or proof of backend isolation.
const now = () => Math.floor(Date.now() / 1000)
const STATE_KEY = 'sqlpg_mock_workspaces_v2'
const SHARES_KEY = 'sqlpg_mock_shares_v2'
const USERS = {
  'admin@test.com': { id: 'fedcba987654', password: 'Demo#2026', role: 'admin' },
  'student1@test.com': { id: '0123456789ab', password: 'Demo#2026' },
  'student2@test.com': { id: 'abcdef012345', password: 'Demo#2026' },
}
const read = (storage, key) => {
  try { return JSON.parse(storage.getItem(key) || '{}') } catch { return {} }
}
const save = (state) => sessionStorage.setItem(STATE_KEY, JSON.stringify(state))
const identify = (token) => {
  const match = /^mock\.([a-f0-9]{12})\.(\d+)(?:\.(\d+))?$/.exec(token || '')
  return match && Number(match[2]) > now() && Object.values(USERS).some((u) => u.id === match[1]) ? match[1] : null
}
const col = (name, type, pk = false) => ({ name, type, nullable: !pk, is_primary_key: pk })
const FIXTURES = {
  school: {
    tables: [
      { name: 'students', columns: [col('id', 'integer', true), col('name', 'text')] },
      { name: 'enrollments', columns: [col('id', 'integer', true), col('student_id', 'integer'), col('course', 'text')] },
    ],
    relationships: [{ from_table: 'enrollments', from_column: 'student_id', to_table: 'students', to_column: 'id' }],
    rows: { students: [[1, 'Anan'], [2, 'Benja'], [3, 'ชัย นักเรียน']], enrollments: [[1, 1, 'SQL Basics'], [2, 2, 'Database Design']] },
  },
  shop: {
    tables: [
      { name: 'customers', columns: [col('id', 'integer', true), col('name', 'text')] },
      { name: 'products', columns: [col('id', 'integer', true), col('title', 'text')] },
      { name: 'orders', columns: [col('id', 'integer', true), col('customer_id', 'integer')] },
    ],
    relationships: [{ from_table: 'orders', from_column: 'customer_id', to_table: 'customers', to_column: 'id' }],
    rows: { customers: [[1, 'Anan'], [2, 'Benja']], products: [[1, 'Notebook'], [2, 'Pen']], orders: [[1, 1], [2, 2]] },
  },
  company: {
    tables: [
      { name: 'departments', columns: [col('id', 'integer', true), col('name', 'text')] },
      { name: 'employees', columns: [col('id', 'integer', true), col('name', 'text'), col('department_id', 'integer'), col('manager_id', 'integer'),
        col('job_title', 'text'), col('hire_date', 'date'), col('resigned_date', 'date'), col('base_salary', 'numeric')] },
    ],
    relationships: [
      { from_table: 'employees', from_column: 'department_id', to_table: 'departments', to_column: 'id' },
      { from_table: 'employees', from_column: 'manager_id', to_table: 'employees', to_column: 'id' },
    ],
    rows: { departments: [[1, 'Engineering'], [2, 'Sales']], employees: [
      [1, 'Anan', 1, null, 'Engineering Manager', '2019-03-01', null, 85000],
      [2, 'Benja', 1, 1, 'Software Engineer', '2021-06-15', null, 52000],
      [3, 'Chai', 2, 1, 'Sales Executive', '2022-01-10', null, 38000],
    ] },
  },
}

// 14 shared tables matching AWS RDS shared schemas (sample_school, sample_shop, sample_company)
const SHARED_SAMPLES = [
  // sample_school (4 tables)
  { schema: 'sample_school', name: 'sample_school.instructors', table_name: 'instructors', read_only: true, columns: [col('instructor_id', 'INTEGER', true), col('name', 'TEXT'), col('department', 'TEXT'), col('hire_date', 'DATE')] },
  { schema: 'sample_school', name: 'sample_school.courses', table_name: 'courses', read_only: true, columns: [col('course_code', 'TEXT', true), col('title', 'TEXT'), col('credits', 'INTEGER'), col('department', 'TEXT'), col('instructor_id', 'INTEGER')] },
  { schema: 'sample_school', name: 'sample_school.students', table_name: 'students', read_only: true, columns: [col('student_id', 'INTEGER', true), col('name', 'TEXT'), col('major', 'TEXT'), col('year', 'INTEGER'), col('gpa', 'NUMERIC(3,2)'), col('advisor_id', 'INTEGER')] },
  { schema: 'sample_school', name: 'sample_school.enrollments', table_name: 'enrollments', read_only: true, columns: [col('enrollment_id', 'INTEGER', true), col('student_id', 'INTEGER'), col('course_code', 'TEXT'), col('semester', 'TEXT'), col('grade', 'TEXT')] },
  // sample_shop (5 tables)
  { schema: 'sample_shop', name: 'sample_shop.customers', table_name: 'customers', read_only: true, columns: [col('customer_id', 'INTEGER', true), col('name', 'TEXT'), col('city', 'TEXT'), col('signup_date', 'DATE')] },
  { schema: 'sample_shop', name: 'sample_shop.products', table_name: 'products', read_only: true, columns: [col('product_id', 'INTEGER', true), col('product_name', 'TEXT'), col('category', 'TEXT'), col('price', 'NUMERIC(10,2)'), col('in_stock', 'BOOLEAN')] },
  { schema: 'sample_shop', name: 'sample_shop.orders', table_name: 'orders', read_only: true, columns: [col('order_id', 'INTEGER', true), col('customer_id', 'INTEGER'), col('order_date', 'DATE'), col('status', 'TEXT')] },
  { schema: 'sample_shop', name: 'sample_shop.order_items', table_name: 'order_items', read_only: true, columns: [col('order_item_id', 'INTEGER', true), col('order_id', 'INTEGER'), col('product_id', 'INTEGER'), col('qty', 'INTEGER'), col('unit_price', 'NUMERIC(10,2)')] },
  { schema: 'sample_shop', name: 'sample_shop.payments', table_name: 'payments', read_only: true, columns: [col('payment_id', 'INTEGER', true), col('order_id', 'INTEGER'), col('method', 'TEXT'), col('amount', 'NUMERIC(10,2)'), col('paid_at', 'TIMESTAMP')] },
  // sample_company (5 tables)
  { schema: 'sample_company', name: 'sample_company.departments', table_name: 'departments', read_only: true, columns: [col('department_id', 'INTEGER', true), col('name', 'TEXT'), col('location', 'TEXT')] },
  { schema: 'sample_company', name: 'sample_company.employees', table_name: 'employees', read_only: true, columns: [col('employee_id', 'INTEGER', true), col('name', 'TEXT'), col('department_id', 'INTEGER'), col('manager_id', 'INTEGER'), col('job_title', 'TEXT'), col('hire_date', 'DATE'), col('resigned_date', 'DATE'), col('base_salary', 'NUMERIC(10,2)')] },
  { schema: 'sample_company', name: 'sample_company.payroll', table_name: 'payroll', read_only: true, columns: [col('payroll_id', 'INTEGER', true), col('employee_id', 'INTEGER'), col('pay_month', 'DATE'), col('gross_pay', 'NUMERIC(10,2)'), col('bonus', 'NUMERIC(10,2)')] },
  { schema: 'sample_company', name: 'sample_company.projects', table_name: 'projects', read_only: true, columns: [col('project_id', 'INTEGER', true), col('name', 'TEXT'), col('department_id', 'INTEGER'), col('start_date', 'DATE'), col('end_date', 'DATE'), col('budget', 'NUMERIC(12,2)')] },
  { schema: 'sample_company', name: 'sample_company.project_assignments', table_name: 'project_assignments', read_only: true, columns: [col('employee_id', 'INTEGER', true), col('project_id', 'INTEGER', true), col('assigned_role', 'TEXT'), col('hours_per_week', 'INTEGER')] },
]

const SHARED_RELATIONSHIPS = [
  { from_table: 'sample_school.courses', from_schema: 'sample_school', from_table_name: 'courses', from_column: 'instructor_id', to_table: 'sample_school.instructors', to_schema: 'sample_school', to_table_name: 'instructors', to_column: 'instructor_id' },
  { from_table: 'sample_school.students', from_schema: 'sample_school', from_table_name: 'students', from_column: 'advisor_id', to_table: 'sample_school.instructors', to_schema: 'sample_school', to_table_name: 'instructors', to_column: 'instructor_id' },
  { from_table: 'sample_school.enrollments', from_schema: 'sample_school', from_table_name: 'enrollments', from_column: 'student_id', to_table: 'sample_school.students', to_schema: 'sample_school', to_table_name: 'students', to_column: 'student_id' },
  { from_table: 'sample_school.enrollments', from_schema: 'sample_school', from_table_name: 'enrollments', from_column: 'course_code', to_table: 'sample_school.courses', to_schema: 'sample_school', to_table_name: 'courses', to_column: 'course_code' },
  { from_table: 'sample_shop.orders', from_schema: 'sample_shop', from_table_name: 'orders', from_column: 'customer_id', to_table: 'sample_shop.customers', to_schema: 'sample_shop', to_table_name: 'customers', to_column: 'customer_id' },
  { from_table: 'sample_shop.order_items', from_schema: 'sample_shop', from_table_name: 'order_items', from_column: 'order_id', to_table: 'sample_shop.orders', to_schema: 'sample_shop', to_table_name: 'orders', to_column: 'order_id' },
  { from_table: 'sample_shop.order_items', from_schema: 'sample_shop', from_table_name: 'order_items', from_column: 'product_id', to_table: 'sample_shop.products', to_schema: 'sample_shop', to_table_name: 'products', to_column: 'product_id' },
  { from_table: 'sample_shop.payments', from_schema: 'sample_shop', from_table_name: 'payments', from_column: 'order_id', to_table: 'sample_shop.orders', to_schema: 'sample_shop', to_table_name: 'orders', to_column: 'order_id' },
  { from_table: 'sample_company.employees', from_schema: 'sample_company', from_table_name: 'employees', from_column: 'department_id', to_table: 'sample_company.departments', to_schema: 'sample_company', to_table_name: 'departments', to_column: 'department_id' },
  { from_table: 'sample_company.employees', from_schema: 'sample_company', from_table_name: 'employees', from_column: 'manager_id', to_table: 'sample_company.employees', to_schema: 'sample_company', to_table_name: 'employees', to_column: 'employee_id' },
  { from_table: 'sample_company.payroll', from_schema: 'sample_company', from_table_name: 'payroll', from_column: 'employee_id', to_table: 'sample_company.employees', to_schema: 'sample_company', to_table_name: 'employees', to_column: 'employee_id' },
  { from_table: 'sample_company.projects', from_schema: 'sample_company', from_table_name: 'projects', from_column: 'department_id', to_table: 'sample_company.departments', to_schema: 'sample_company', to_table_name: 'departments', to_column: 'department_id' },
  { from_table: 'sample_company.project_assignments', from_schema: 'sample_company', from_table_name: 'project_assignments', from_column: 'employee_id', to_table: 'sample_company.employees', to_schema: 'sample_company', to_table_name: 'employees', to_column: 'employee_id' },
  { from_table: 'sample_company.project_assignments', from_schema: 'sample_company', from_table_name: 'project_assignments', from_column: 'project_id', to_table: 'sample_company.projects', to_schema: 'sample_company', to_table_name: 'projects', to_column: 'project_id' },
]

const exercise = (id, level, title, prompt, skills, hint, solution) => ({ id, level, title, prompt, skills, hint, solution })
// Only the solutions that are SELECT * FROM <table> [LIMIT n] run in the mock.
const EXERCISES = {
  school: [
    exercise('school-01', 1, 'นักศึกษา 2 คนแรก', 'แสดงนักศึกษา 2 แถวแรก', ['LIMIT'], 'ตารางชื่อ students ใช้ LIMIT ตัดจำนวนแถว', 'SELECT * FROM students LIMIT 2;'),
    exercise('school-02', 1, 'การลงทะเบียนทั้งหมด', 'แสดงทุกแถวของการลงทะเบียน', ['LIMIT'], 'ตารางชื่อ enrollments', 'SELECT * FROM enrollments LIMIT 5;'),
    exercise('school-03', 2, 'นักศึกษาคู่กับวิชา', 'แสดงชื่อนักศึกษาคู่กับวิชาที่ลงทะเบียน', ['JOIN'], 'JOIN ด้วย student_id', 'SELECT s.name, e.course FROM enrollments e JOIN students s ON s.id = e.student_id;'),
  ],
  shop: [
    exercise('shop-01', 1, 'สินค้าทั้งหมด', 'แสดงสินค้าทุกรายการ', ['LIMIT'], 'ตารางชื่อ products', 'SELECT * FROM products LIMIT 5;'),
    exercise('shop-02', 2, 'คำสั่งซื้อของลูกค้าแต่ละคน', 'นับจำนวนคำสั่งซื้อต่อลูกค้า', ['JOIN', 'GROUP BY'], 'JOIN orders กับ customers แล้ว GROUP BY', 'SELECT c.name, COUNT(*) AS order_count FROM orders o JOIN customers c ON c.id = o.customer_id GROUP BY c.name;'),
  ],
  company: [
    exercise('company-01', 1, 'พนักงานทั้งหมด', 'แสดงพนักงานทุกคน', ['LIMIT'], 'ตารางชื่อ employees', 'SELECT * FROM employees LIMIT 5;'),
    exercise('company-02', 3, 'พนักงานกับหัวหน้า', 'แสดงชื่อพนักงานคู่กับชื่อหัวหน้า', ['self join', 'LEFT JOIN'], 'JOIN ตาราง employees กับตัวเอง', 'SELECT e.name AS employee, m.name AS manager FROM employees e LEFT JOIN employees m ON m.id = e.manager_id;'),
  ],
}
const LEVELS = { school: 'easy', shop: 'medium', company: 'hard' }
const NAMES = { school: ['School', 'นักเรียนและการลงทะเบียน'], shop: ['Shop', 'ลูกค้า สินค้า คำสั่งซื้อ'], company: ['Company', 'แผนก พนักงาน และสายบังคับบัญชา'] }
const DATASETS = Object.keys(FIXTURES).map((id) => ({
  dataset_id: id, name: NAMES[id][0], description: NAMES[id][1], level: LEVELS[id],
  tables: FIXTURES[id].tables.map((table) => table.name),
  row_counts: Object.fromEntries(Object.entries(FIXTURES[id].rows).map(([name, rows]) => [name, rows.length])),
  exercises: EXERCISES[id],
}))
const BLOCKED = /\b(alter\s+system|alter\s+user|drop\s+database|create\s+database|(create|alter|drop)\s+role|grant|revoke|set\s+role|reset\s+role)\b/i
const sessionBody = (userId, session) => ({
  user_id: userId, database_name: `stu_${userId}`, schema_name: 'workspace', status: 'ACTIVE',
  created_at: session.created_at, last_active_at: session.last_active_at,
  idle_minutes: 30, expires_at: session.last_active_at + 1800,
  warning_at: session.last_active_at + 1500, server_time: now(),
})

// Used only by the mock-only rehearsal button; no HTTP request is made.
export function expireMockSession(token) {
  const userId = identify(token)
  if (!userId) return
  const state = read(sessionStorage, STATE_KEY)
  if (state[userId]?.session) state[userId].session.last_active_at = now() - 1801
  save(state)
}

export async function mockRequest(method, rawPath, body, token) {
  await new Promise((r) => setTimeout(r, 120))
  const [path, query = ''] = rawPath.split('?')
  const params = new URLSearchParams(query)
  const R = (status, data) => ({ status, data })
  if (path === '/auth/login') {
    if (!body?.email || !body?.password) return R(400, { error: { code: 'BAD_REQUEST', message: 'email and password are required' } })
    const user = USERS[body.email.trim().toLowerCase()]
    if (!user || user.password !== body.password) return R(401, { error: { code: 'UNAUTHORIZED', message: 'Incorrect email or password' } })
    return R(200, { token: `mock.${user.id}.${now() + 7200}.${now()}`, role: user.role || 'student', user_id: user.id, expires_at: now() + 7200, server_time: now(), session_expires_at: now() + 86400 })
  }
  if (path === '/api/playground/share' && method === 'GET') {
    const found = read(localStorage, SHARES_KEY)[params.get('id')]
    return found ? R(200, found) : R(404, { error: 'Shared playground not found' })
  }
  const userId = identify(token)
  if (path === '/auth/renew' && method === 'POST') {
    if (!userId) return R(401, { message: 'Unauthorized' })
    const previous = Number(token.split('.')[2])
    const started = Number(token.split('.')[3]) || previous - 7200
    const cap = started + 86400
    if (previous >= cap || now() >= cap) return R(401, { message: 'Unauthorized' })
    const expires = previous - now() > 300 ? previous : Math.min(now() + 7200, cap)
    const user = Object.values(USERS).find((u) => u.id === userId)
    return R(200, { token: `mock.${userId}.${expires}.${started}`, role: user.role || 'student', user_id: userId, expires_at: expires, server_time: now(), session_expires_at: cap })
  }
  if (!userId) return R(401, { message: 'Unauthorized' })
  const state = read(sessionStorage, STATE_KEY)
  if (path.startsWith('/admin/')) {
    const user = Object.values(USERS).find((u) => u.id === userId)
    if (user?.role !== 'admin') return R(403, { error: { code: 'FORBIDDEN', message: 'หน้านี้สำหรับผู้ดูแลระบบเท่านั้น' } })
    if (path === '/admin/users' && method === 'POST') {
      const email = typeof body?.email === 'string' ? body.email.trim().toLowerCase() : ''
      if (Object.keys(body || {}).some((k) => !['email', 'password'].includes(k)) || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) || email.length > 254 || typeof body?.password !== 'string' || body.password.length < 8 || body.password.length > 128 || !body.password.trim()) return R(400, { error: 'รูปแบบอีเมลหรือรหัสผ่านไม่ถูกต้อง' })
      if (USERS[email]) return R(409, { error: { code: 'USER_EXISTS', message: 'อีเมลนี้มีบัญชีอยู่แล้ว' } })
      const id = crypto.randomUUID().replaceAll('-', '').slice(0, 12)
      USERS[email] = { id, password: body.password, role: 'student' }
      return R(201, { user: { email, user_id: id, role: 'student', status: 'ACTIVE', enabled: true } })
    }
    if (method !== 'GET') return R(405, { error: 'รองรับการดูข้อมูลเท่านั้น' })
    if (path === '/admin/users') return R(200, { items: Object.entries(USERS).map(([email, u]) => ({ email, user_id: u.id, role: u.role || 'student' })), next_cursor: null })
    if (path === '/admin/playgrounds') return R(200, { items: Object.entries(state).filter(([, w]) => w.session).map(([id, w]) => ({ user_id: id, database_name: `stu_${id}`, schema_name: 'workspace', status: 'ACTIVE', ...w.session })), next_cursor: null })
    return R(404, { error: 'ไม่พบข้อมูล' })
  }
  const workspace = state[userId] ?? { session: null, dataset: null, history: [] }
  state[userId] = workspace
  if (workspace.session && workspace.session.last_active_at + 1800 <= now()) {
    workspace.session = null
    workspace.dataset = null
    save(state)
  }
  const remember = () => save(state)
  const missing = () => R(404, { error: 'No active playground found' })
  if (path === '/session') {
    if (method === 'POST') {
      const status = workspace.session ? 200 : 201
      workspace.session ??= { created_at: now(), last_active_at: now() }
      workspace.session.last_active_at = now()
      remember()
      return R(status, sessionBody(userId, workspace.session))
    }
    if (method === 'GET') return workspace.session ? R(200, sessionBody(userId, workspace.session)) : missing()
    if (method === 'DELETE') {
      if (!workspace.session) return missing()
      workspace.session = null
      workspace.dataset = null
      remember()
      return R(200, { status: 'DELETED', actions: ['schema_dropped', 'secret_deleted', 'dynamo_deleted'] })
    }
  }
  if (path === '/datasets' && sessionStorage.getItem('sqlpg_mock_datasets_fail')) return R(503, { error: 'datasets unavailable' })
  if (path === '/datasets') return R(200, { status: 'success', datasets: DATASETS })
  if (path === '/api/query/history' || path === '/history') {
    const history = workspace.history.slice(0, Math.max(0, Math.min(30, Number(params.get('limit')) || 30)))
    return R(200, { status: 'success', user_id: userId, count: history.length, history })
  }
  const workspaceRoutes = ['/datasets/import', '/api/dataset/reset', '/api/schema/metadata', '/api/query/execute', '/api/playground/share']
  if (workspaceRoutes.includes(path) && !workspace.session) return missing()
  if (path === '/datasets/import' || path === '/api/dataset/reset') {
    const id = body?.dataset_id || 'school'
    if (!FIXTURES[id]) return R(400, { error: `Unknown dataset_id; use one of: ${Object.keys(FIXTURES).join(', ')}` })
    workspace.dataset = id
    workspace.session.last_active_at = now()
    remember()
    const rows_imported = Object.fromEntries(Object.entries(FIXTURES[id].rows).map(([name, rows]) => [name, rows.length]))
    return R(200, { status: 'success', dataset_id: id, rows_imported, message: `Dataset '${id}' imported successfully` })
  }
  if (path === '/api/schema/metadata') {
    const fixture = FIXTURES[workspace.dataset]
    const schema = 'workspace'  // the user's own schema inside its database stu_<uid>
    const ownTables = (fixture?.tables ?? []).map((t) => ({
      ...t,
      schema,
      table_name: t.name,
    }))
    const ownRels = (fixture?.relationships ?? []).map((r) => ({
      ...r,
      from_schema: schema,
      from_table_name: r.from_table,
      to_schema: schema,
      to_table_name: r.to_table,
    }))
    const tables = [...ownTables, ...SHARED_SAMPLES]
    const relationships = [...ownRels, ...SHARED_RELATIONSHIPS]
    return R(200, { schema, user_id: userId, tables, relationships, total_tables: tables.length })
  }
  if (path === '/api/query/execute') {
    const sql = (body?.sql || '').trim()
    if (!sql) return R(400, { error: 'SQL statement is required' })
    const entry = { query_id: crypto.randomUUID(), sql, executed_at: now(), execution_time_ms: 3.2 }
    const record = (status, extra) => {
      workspace.history.unshift({ ...entry, status, ...extra })
      workspace.history = workspace.history.slice(0, 30)
      remember()
    }
    if (BLOCKED.test(sql)) {
      record('BLOCKED', { error: 'Operation not permitted in playground sandbox' })
      return R(403, { status: 'error', error: 'Security check failed: Operation not permitted in playground sandbox' })
    }
    const select = /^select\s+\*\s+from\s+(?:"((?:[^"]|"")*)"|(\w+))(?:\s+limit\s+(\d+))?\s*;?$/i.exec(sql)
    const fixture = FIXTURES[workspace.dataset]
    const tableName = select?.[1] !== undefined ? select[1].replaceAll('""', '"') : select?.[2]?.toLowerCase()
    const table = fixture?.tables.find((t) => t.name === tableName)
    const constant = /^select\s+1\s*;?$/i.test(sql)
    // An explicit fixture, not a SQL evaluator: never invent results for arbitrary JOINs.
    const joinSchool03 = workspace.dataset === 'school' && /^select\s+s\.name\s*,\s*e\.course\s+from\s+enrollments\s+e\s+(?:inner\s+)?join\s+students\s+s\s+on\s+s\.id\s*=\s*e\.student_id\s*;?$/i.test(sql)
    if (!table && !constant && !joinSchool03) {
      const error = 'Mock รองรับ SELECT 1 หรือ SELECT * FROM <table> [LIMIT n] เท่านั้น'
      record('ERROR', { error })
      return R(400, { status: 'error', error, code: '42601' })
    }
    const columns = constant ? ['?column?'] : joinSchool03 ? ['name', 'course'] : table.columns.map((c) => c.name)
    const rows = constant ? [[1]] : joinSchool03 ? [['Anan', 'SQL Basics'], ['Benja', 'Database Design']] : fixture.rows[table.name].slice(0, select[3] === undefined ? undefined : Number(select[3]))
    workspace.session.last_active_at = now()
    record('SUCCESS', { row_count: rows.length })
    const result = { status: 'success', command: 'SELECT', columns, rows,
      row_count: rows.length, total_rows: rows.length, truncated: false, rows_affected: null, execution_time_ms: 3.2, schema: 'workspace' }
    if (body.explain) result.explain = [{ Plan: { 'Node Type': 'Mock fixture scan', 'Relation Name': joinSchool03 ? 'enrollments_join_students' : (table?.name ?? 'constant') } }]
    return R(200, result)
  }
  if (path === '/api/playground/share' && method === 'POST') {
    if (!body?.sql?.trim()) return R(400, { error: 'SQL statement is required to share' })
    const id = crypto.randomUUID().slice(0, 8)
    const data = { status: 'success', share_id: id, title: body.title || 'My query', description: body.description || '',
      sql: body.sql, dataset_id: body.dataset_id || 'default', created_by: userId, created_at: now() }
    const shares = read(localStorage, SHARES_KEY)
    shares[id] = data
    localStorage.setItem(SHARES_KEY, JSON.stringify(shares))
    workspace.session.last_active_at = now()
    remember()
    return R(201, { ...data, share_url: `${location.origin}/share/${id}` })
  }
  return R(404, { error: `Mock: no route ${method} ${path}` })
}
