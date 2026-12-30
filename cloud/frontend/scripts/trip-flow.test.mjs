import assert from "node:assert/strict";
import test from "node:test";

import {
  flowHeading,
  flowPathMetrics,
  flowPosition,
  lngLatDistance,
} from "../tripFlow.js";

test("measures path distance by coordinates rather than point count", () => {
  const path = [[0, 0], [0.001, 0], [0.004, 0]];
  const { cumulative, total } = flowPathMetrics(path);

  assert.equal(cumulative.length, path.length);
  assert.ok(Math.abs(cumulative[1] - 111.32) < 0.01);
  assert.ok(Math.abs(total - 445.28) < 0.01);
  assert.ok(Math.abs(flowPosition(path, cumulative, total, 0.25)[0] - 0.001) < 1e-12);
  assert.ok(Math.abs(flowPosition(path, cumulative, total, 0.5)[0] - 0.002) < 1e-9);
  assert.ok(Math.abs(flowPosition(path, cumulative, total, 0.75)[0] - 0.003) < 1e-9);
});

test("interpolates a path position at the requested distance fraction", () => {
  const path = [[120, 30], [120.002, 30]];
  const { cumulative, total } = flowPathMetrics(path);
  const middle = flowPosition(path, cumulative, total, 0.5);
  const end = flowPosition(path, cumulative, total, 1);

  assert.ok(Math.abs(middle[0] - 120.001) < 1e-9);
  assert.equal(middle[1], 30);
  assert.equal(end[0], 120.002);
  assert.deepEqual(flowPosition(path, cumulative, total, 2), end);
  assert.equal(lngLatDistance(path[0], path[1]), total);
});

test("points the car north, east, and northeast while following the path", () => {
  const north = [[120, 30], [120, 30.001]];
  const east = [[120, 30], [120.001, 30]];
  const northeast = [[120, 30], [120 + 0.001 / Math.cos((30 * Math.PI) / 180), 30.001]];

  for (const [path, expected] of [[north, 0], [east, 90], [northeast, 45]]) {
    const { cumulative, total } = flowPathMetrics(path);
    assert.ok(Math.abs(flowHeading(path, cumulative, total, 0.5) - expected) < 0.05);
  }
});

test("keeps a stationary path safely at its final point", () => {
  const path = [[120, 30], [120, 30]];
  const { cumulative, total } = flowPathMetrics(path);

  assert.equal(total, 0);
  assert.deepEqual(flowPosition(path, cumulative, total, 0.5), [120, 30]);
  assert.equal(flowHeading(path, cumulative, total, 0.5), 0);
});
