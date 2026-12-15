// Write flow: entry + exit of a parking session, one dedicated space and vehicle per VU.
// Requires VUS <= write_pool size (30 in perf/seed.py); the seed uses admin credentials.
import http from 'k6/http';
import { check } from 'k6';
import { BASE, SEED, VUS, RESULT_NAME, scenarioOptions, bearer, summaryWriter } from './lib.js';

if (VUS > SEED.write_pool.length) {
  throw new Error(`VUS=${VUS} supera el pool de escritura (${SEED.write_pool.length})`);
}

const JSON_HEADERS = { headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${SEED.admin_token}` } };

export const options = scenarioOptions();

export default function () {
  const slot = SEED.write_pool[__VU - 1];
  // Unique per request: the API rejects reuse of an idempotency key with different data.
  const key = `k6-${__VU}-${__ITER}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;

  const entry = http.post(`${BASE}/api/v1/sessions/entry`, JSON.stringify({
    parking_id: slot.parking_id,
    space_id: slot.space_id,
    vehicle_id: slot.vehicle_id,
    tariff_id: slot.tariff_id,
    idempotency_key: key,
  }), JSON_HEADERS);
  const entryOk = check(entry, { 'entry 201': (r) => r.status === 201 });
  if (!entryOk) return;

  const sessionId = entry.json('id');
  const exit = http.post(`${BASE}/api/v1/sessions/${sessionId}/exit`, null, bearer(SEED.admin_token));
  check(exit, { 'exit 200': (r) => r.status === 200 });
}

export function handleSummary(data) {
  return summaryWriter(RESULT_NAME)(data);
}
