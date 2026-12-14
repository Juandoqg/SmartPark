// Mongo-only report aggregations. Select with ENDPOINT=occupancy|revenue|peak-hours.
// Run against the Mongo setups with and without REDIS_ENABLED to compare the report cache.
import http from 'k6/http';
import { check } from 'k6';
import { BASE, SEED, RESULT_NAME, scenarioOptions, bearer, summaryWriter } from './lib.js';

const ENDPOINT = __ENV.ENDPOINT || 'occupancy';
const RANGE = SEED.report_range;
const range = (a, b) => `start=${encodeURIComponent(a)}&end=${encodeURIComponent(b)}`;

const ROUTES = {
  occupancy: () => `${BASE}/api/v1/reports/occupancy`,
  revenue: () => `${BASE}/api/v1/reports/revenue?date_from=${encodeURIComponent(RANGE.start)}&date_to=${encodeURIComponent(RANGE.end)}`,
  'peak-hours': () => `${BASE}/api/v1/reports/peak-hours?${range(RANGE.start, RANGE.end)}`,
};

if (!ROUTES[ENDPOINT]) {
  throw new Error(`ENDPOINT debe ser uno de: ${Object.keys(ROUTES).join(', ')}`);
}

const URL = ROUTES[ENDPOINT]();

export const options = scenarioOptions();

export default function () {
  const res = http.get(URL, bearer(SEED.manager_token));
  check(res, { 'status 200': (r) => r.status === 200 });
}

export function handleSummary(data) {
  return summaryWriter(RESULT_NAME)(data);
}
