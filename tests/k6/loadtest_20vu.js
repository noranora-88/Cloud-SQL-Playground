import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE_URL = 'https://68wnttcz0k.execute-api.us-east-1.amazonaws.com';

export const options = {
  stages: [
    { duration: '10s', target: 10 },  // Phase 1: Ramp-up to 10 VUs
    { duration: '25s', target: 20 },  // Phase 2: Peak at 20 VUs
    { duration: '10s', target: 0 },   // Phase 3: Ramp-down to 0 VUs
  ],
  thresholds: {
    'http_req_failed': ['rate<0.02'],            // < 2% error rate
    'http_req_duration': ['p(95)<3500'],         // 95% under 3.5s
  },
};

export function setup() {
  const loginRes = http.post(
    `${BASE_URL}/auth/login`,
    JSON.stringify({ email: 'student1@test.com', password: 'Demo#2026' }),
    { headers: { 'Content-Type': 'application/json' } }
  );

  check(loginRes, {
    'login status is 200': (r) => r.status === 200,
    'has token': (r) => r.json('token') !== undefined,
  });

  return { token: loginRes.json('token') };
}

export default function (data) {
  const queries = [
    'SELECT count(*) FROM students;',
    'SELECT instructor_id, name, department FROM instructors LIMIT 10;',
    'SELECT course_code, title, credits FROM courses WHERE credits > 2;',
    'SELECT student_id, name, gpa FROM students ORDER BY gpa DESC LIMIT 5;',
  ];
  const selectedSql = queries[Math.floor(Math.random() * queries.length)];

  const payload = JSON.stringify({ sql: selectedSql });
  const params = {
    headers: {
      'Authorization': `Bearer ${data.token}`,
      'Content-Type': 'application/json',
    },
  };

  const res = http.post(`${BASE_URL}/api/query/execute`, payload, params);

  check(res, {
    'query status 200': (r) => r.status === 200,
    'query success': (r) => {
      try {
        const body = r.json();
        return body && body.status === 'success';
      } catch (e) {
        return false;
      }
    },
  });

  // Pacing: 300ms - 500ms think time between queries
  sleep(Math.random() * 0.2 + 0.3);
}
