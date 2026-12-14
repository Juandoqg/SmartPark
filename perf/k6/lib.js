// Shared helpers for the SmartPark k6 scenarios. Config comes from env (set by perf/run.sh).
export const BASE = __ENV.BASE_URL;
export const VUS = parseInt(__ENV.VUS || '10', 10);
export const DURATION = __ENV.DURATION || '20s';
export const RESULT_NAME = __ENV.RESULT_NAME || 'result';
// The seed file is mounted at an absolute path; open() only works in the init context.
export const SEED = JSON.parse(open(__ENV.SEED_FILE));

export function scenarioOptions() {
  return {
    scenarios: {
      main: { executor: 'constant-vus', vus: VUS, duration: DURATION },
    },
    summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'max'],
  };
}

export function bearer(token) {
  return { headers: { Authorization: `Bearer ${token}` } };
}

// Round-robin token choice per VU and iteration, so requests spread over the seeded users.
export function pickToken(tokens) {
  return tokens[(__VU - 1 + __ITER) % tokens.length];
}

// Writes the full k6 summary to /out/<name>.json (mounted by run.sh) and a one-line stdout digest.
export function summaryWriter(name) {
  return (data) => {
    const m = data.metrics;
    const dur = m.http_req_duration.values;
    const line = `${name}: reqs=${m.http_reqs.values.count} rate=${m.http_reqs.values.rate.toFixed(1)}/s `
      + `avg=${dur.avg.toFixed(2)}ms p95=${dur['p(95)'].toFixed(2)}ms `
      + `fail=${(m.http_req_failed.values.rate * 100).toFixed(2)}%\n`;
    return { [`/out/${name}.json`]: JSON.stringify(data, null, 2), stdout: line };
  };
}
