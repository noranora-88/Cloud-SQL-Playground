import { htmlReport } from "https://raw.githubusercontent.com/benc-uk/k6-reporter/main/dist/bundle.js";

const data = JSON.parse(open("./summary_api_20vu.json"));

export const options = {
  vus: 1,
  iterations: 1,
};

export default function () {
  // no-op, just generating report
}

export function handleSummary() {
  return {
    "C:/Users/thewh/Downloads/k6/k6-test-report.html": htmlReport(data, { title: "Cloud SQL Playground - 20 VUs Load Test" }),
  };
}
