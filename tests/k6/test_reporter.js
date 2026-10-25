import http from 'k6/http';
import { check, sleep } from 'k6';
import { htmlReport } from "https://raw.githubusercontent.com/benc-uk/k6-reporter/main/dist/bundle.js";
import { textSummary } from "https://jslib.k6.io/k6-summary/0.0.1/index.js";

const BASE_URL = 'https://68wnttcz0k.execute-api.us-east-1.amazonaws.com';

export const options = {
  vus: 2,
  duration: '5s',
};

export function setup() {
  const loginRes = http.post(
    `${BASE_URL}/auth/login`,
    JSON.stringify({ email: 'student1@test.com', password: 'Demo#2026' }),
    { headers: { 'Content-Type': 'application/json' } }
  );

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
  });

  sleep(0.3);
}

export function handleSummary(data) {
  return {
    "C:/Users/thewh/Downloads/k6/k6-report.html": htmlReport(data, { title: "Cloud SQL Playground - 20 VUs Load Test" }),
    stdout: textSummary(data, { indent: " ", enableColors: true }),
  };
}
