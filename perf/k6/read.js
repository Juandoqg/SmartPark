// Read endpoints that exist on both backends. Select with ENDPOINT=parkings|availability|reservations.
import http from 'k6/http';
import { check } from 'k6';
import { BASE, SEED, RESULT_NAME, scenarioOptions, pickToken, bearer, summaryWriter } from './lib.js';

const ENDPOINT = __ENV.ENDPOINT || 'parkings';
const PARKING_IDS = SEED.parkings.map((p) => p.id);
const USER_TOKENS = SEED.users.map((u) => u.token);

const ROUTES = {
  parkings: () => http.get(`${BASE}/api/v1/parkings`, bearer(pickToken(USER_TOKENS))),
  availability: () => {
    const pid = PARKING_IDS[__ITER % PARKING_IDS.length];
    return http.get(`${BASE}/api/v1/parkings/${pid}/availability`, bearer(pickToken(USER_TOKENS)));
  },
  reservations: () => http.get(`${BASE}/api/v1/reservations`, bearer(pickToken(SEED.reservation_tokens))),
};

if (!ROUTES[ENDPOINT]) {
  throw new Error(`ENDPOINT debe ser uno de: ${Object.keys(ROUTES).join(', ')}`);
}

export const options = scenarioOptions();

export default function () {
  const res = ROUTES[ENDPOINT]();
  check(res, { 'status 200': (r) => r.status === 200 });
}

export function handleSummary(data) {
  return summaryWriter(RESULT_NAME)(data);
}
