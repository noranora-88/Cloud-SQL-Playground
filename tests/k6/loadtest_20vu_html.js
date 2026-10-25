import http from 'k6/http';
import { check, sleep } from 'k6';
import { htmlReport } from "https://raw.githubusercontent.com/benc-uk/k6-reporter/main/dist/bundle.js";
import { textSummary } from "https://jslib.k6.io/k6-summary/0.0.1/index.js";

const BASE_URL = 'https://68wnttcz0k.execute-api.us-east-1.amazonaws.com';

export const options = {
  stages: [
    { duration: '5s', target: 10 },   // Warm-up to 10 VUs
    { duration: '15s', target: 20 },  // Peak at 20 VUs
    { duration: '5s', target: 0 },    // Cool-down
  ],
  thresholds: {
    'http_req_failed': ['rate<0.01'],        // < 1% errors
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
    'login status is 200': (r) => r.status === 200,
    'has auth token': (r) => r.json('token') !== undefined,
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
    'dataset list returned': (r) => {
      try {
        const body = r.json();
        return Array.isArray(body) || body.datasets !== undefined;
      } catch (e) {
        return false;
      }
    },
  });

  sleep(Math.random() * 0.2 + 0.3); // 300ms - 500ms think time
}

export function handleSummary(data) {
  return {
    "C:/Users/thewh/Downloads/k6/k6-report.html": htmlReport(data, { title: "Cloud SQL Playground - 20 VUs Benchmark" }),
    stdout: textSummary(data, { indent: " ", enableColors: true }),
  };
}
