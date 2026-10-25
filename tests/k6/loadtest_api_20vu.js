import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE_URL = 'https://68wnttcz0k.execute-api.us-east-1.amazonaws.com';

export const options = {
  stages: [
    { duration: '5s', target: 10 },   // Ramp-up to 10 VUs
    { duration: '20s', target: 20 },  // Peak at 20 VUs
    { duration: '5s', target: 0 },    // Ramp-down
  ],
  thresholds: {
    'http_req_failed': ['rate<0.01'],        // Error rate < 1%
    'http_req_duration': ['p(95)<1500'],     // p95 < 1.5s
  },
};

export function setup() {
  const loginRes = http.post(
    `${BASE_URL}/auth/login`,
    JSON.stringify({ email: 'student1@test.com', password: 'Demo#2026' }),
    { headers: { 'Content-Type': 'application/json' } }
  );

  check(loginRes, {
    'login status 200': (r) => r.status === 200,
    'has token': (r) => r.json('token') !== undefined,
  });

  return { token: loginRes.json('token') };
}

export default function (data) {
  const params = {
    headers: {
      'Authorization': `Bearer ${data.token}`,
      'Content-Type': 'application/json',
    },
  };

  const res = http.get(`${BASE_URL}/datasets`, params);

  check(res, {
    'status is 200': (r) => r.status === 200,
    'has datasets': (r) => {
      try {
        const body = r.json();
        return Array.isArray(body) || body.datasets !== undefined;
      } catch (e) {
        return false;
      }
    },
  });

  sleep(Math.random() * 0.3 + 0.3); // Pacing: 300ms - 600ms
}
