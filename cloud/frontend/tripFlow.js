const METERS_PER_DEGREE = 111320;

export function lngLatDistance(a, b) {
  const lat = ((a[1] + b[1]) * Math.PI) / 360;
  const x = (b[0] - a[0]) * Math.cos(lat) * METERS_PER_DEGREE;
  const y = (b[1] - a[1]) * METERS_PER_DEGREE;
  return Math.hypot(x, y);
}

export function flowPathMetrics(path) {
  const cumulative = [0];
  let total = 0;
  for (let index = 1; index < path.length; index += 1) {
    total += lngLatDistance(path[index - 1], path[index]);
    cumulative.push(total);
  }
  return { cumulative, total };
}

export function flowPosition(path, cumulative, total, progress) {
  if (!(total > 0)) return path[path.length - 1];
  const target = Math.max(0, Math.min(1, progress)) * total;
  let low = 0;
  let high = cumulative.length - 1;
  while (low + 1 < high) {
    const middle = Math.floor((low + high) / 2);
    if (cumulative[middle] <= target) low = middle;
    else high = middle;
  }
  const span = cumulative[high] - cumulative[low];
  const ratio = span > 0 ? (target - cumulative[low]) / span : 0;
  return [
    path[low][0] + (path[high][0] - path[low][0]) * ratio,
    path[low][1] + (path[high][1] - path[low][1]) * ratio,
  ];
}

export function flowHeading(path, cumulative, total, progress) {
  if (!(total > 0)) return 0;
  const span = Math.min(0.05, 28 / total);
  const before = flowPosition(path, cumulative, total, progress - span);
  const after = flowPosition(path, cumulative, total, progress + span);
  const lat = ((before[1] + after[1]) * Math.PI) / 360;
  const x = (after[0] - before[0]) * Math.cos(lat) * METERS_PER_DEGREE;
  const y = (after[1] - before[1]) * METERS_PER_DEGREE;
  if (Math.hypot(x, y) < 0.05) return 0;
  return ((Math.atan2(x, y) * 180) / Math.PI + 360) % 360;
}
