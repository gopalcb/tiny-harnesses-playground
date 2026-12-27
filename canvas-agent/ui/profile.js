// Right-facing side view. All points are in the same 620 × 640 space as the
// front-view artwork. Segments run down their local Y axis between the joints.
const ink = "#192432";
const dark = "#364354";
const blue = "#3268ef";
const shell = "url(#shell)";
const ice = "#e5ebf2";
const metal = "url(#metal)";
const defs = `<defs>
  <linearGradient id="shell"><stop stop-color="#ced6e0"/><stop offset=".12" stop-color="#f8fbff"/><stop offset=".33" stop-color="white"/><stop offset=".76" stop-color="#f9fbfe"/><stop offset="1" stop-color="#c9d2de"/></linearGradient>
  <linearGradient id="metal"><stop stop-color="#455468"/><stop offset=".22" stop-color="#adb9c8"/><stop offset=".36" stop-color="#f3f8ff"/><stop offset=".68" stop-color="#9fabbc"/><stop offset="1" stop-color="#344355"/></linearGradient>
  <linearGradient id="far"><stop stop-color="#657488"/><stop offset=".4" stop-color="#acb9cd"/><stop offset=".75" stop-color="#97a9c0"/><stop offset="1" stop-color="#64788e"/></linearGradient>
</defs>`;
const group = ([x, y], drawing, angle = 0, length = 1) =>
  `<g transform="translate(${+x} ${+y}) rotate(${+angle}) scale(1 ${length})">${drawing}</g>`;
const path = (d, fill = "none", width = 1.5, stroke = ink) =>
  `<path d="${d}" fill="${fill}" stroke="${stroke}" stroke-width="${width}"/>`;
const dot = (x, y, r, fill, width = 1.5) =>
  `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" stroke-width="${width}"/>`;
const rect = (x, y, w, h, r, fill, width = 1.5) =>
  `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${fill}" stroke-width="${width}"/>`;
const bolt = (x, y, r = 2) => dot(x, y, r, ice, 1) + dot(x, y, r * .43, ink, 0);
const ring = (r, fill) => dot(0, 0, r, metal, 2) + dot(0, 0, r * .77, fill) +
  dot(0, 0, r * .49, dark) + bolt(0, 0, r * .36);

function angle(a, b) {
  return Math.atan2(a[0] - b[0], b[1] - a[1]) * 180 / Math.PI;
}

function segment(a, b, size, drawing) {
  const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
  return group(a, drawing, angle(a, b), length / size);
}

const head =
  path("M-38 -14Q-36 -36 -16 -40Q11 -45 29 -33Q39 -26 40 -10L41 13Q41 22 35 27L32 35Q29 41 20 39L9 33L1 25L-17 22L-33 10L-38 3Z", shell, 2.1) +
  path("M17 -38Q12 -35 11 -27L28 -22L34 -28Q29 -35 17 -38Z", ice) +
  path("M18 -30L27 -27", "none", 3, blue) +
  path("M-21 -38L-15 -31L-12 -15L3 -7L9 -23M-37 -13L-18 -8M-36 0L-28 3L-25 13", "none", 1.35) +
  path("M-34 -9L-23 -6L-21 2L-34 -2Z", dark) +
  path("M-3 10L9 12L14 22L27 29L33 24L38 25M-3 11L2 24M13 22L9 32", "none", 1.4) +
  group([-8, 0], ring(16, shell)) +
  dot(-8, 0, 4.7, blue, 1.25) + dot(-9, -1, 1.7, "white", 0) +
  bolt(13, 7) + bolt(-24, -16) +
  dot(31, 1, 7.2, metal) + dot(31, 1, 5.8, ink, 0) +
  dot(30, -1, 2, "white", 0) + dot(33, 3, 1, "#86b9ff", 0) +
  rect(30, 17, 10, 3.6, 1.6, dark, 1);

const trunk =
  rect(-15, -68, 30, 48, 9, metal) +
  [-48, -42, -36, -30].map(y => rect(-16, y, 32, 5, 2, metal, 1)).join("") +
  path("M-10 -46L-24 -22H-17L-5 -41Z", metal) +
  rect(-23, 46, 46, 75, 11, dark) +
  [93, 80, 67, 54].map(y =>
    rect(-22, y, 45, 22, 6, shell) + path(`M-18 ${y + 16}Q0 ${y + 21} 18 ${y + 16}`, "none", 1.2)
  ).join("") +
  path("M-34 53L-24 114H-17L-27 51Z", metal) +
  path("M-28 59L-22 103M15 65L19 109", "none", 2) +
  path("M-39 2Q-38 -25 -23 -29L6 -28Q29 -27 39 -8Q49 9 48 34Q46 51 31 60L13 66L-19 60Q-42 54 -39 2Z", shell, 2.2) +
  path("M-38 27Q-35 47 -12 46L12 50Q35 45 47 34Q43 52 29 56L13 62L-20 56Q-34 52 -38 27Z", ice) +
  path("M-30 -24Q-20 -15 -24 2L-26 36M12 -26L19 -14Q24 -8 38 -9M43 36Q36 15 38 3M-37 20H-26", "none", 1.2) +
  group([41, 9], rect(-4, -5, 9, 28, 3, dark) + rect(0, -1, 5, 19, 2, blue, 1), -12) +
  bolt(27, 0) + bolt(32, 37) + bolt(-32, 11) +
  rect(-28, 103, 58, 22, 7, metal) +
  path("M-32 112Q-18 110 2 115L31 112Q40 112 39 122L31 144Q24 154 7 154L-23 149Q-37 143 -36 124Z", shell, 2) +
  path("M-35 120L-17 124L16 128L37 121M23 150L24 137L34 130", ice) +
  rect(14, 117, 15, 4, 2, dark, 0) + bolt(-28, 133);

// Prebuild two sets of armor, with cooler tones on the occluded side.
function armor(fill, trim) {
  return {
    thigh: rect(-13, 0, 26, 105, 10, metal) +
      path("M-19 5Q-14 -9 6 -6Q21 -3 22 20L18 75Q17 84 10 88L-13 86Q-18 83 -19 69Z", fill, 2) +
      path("M-11 14L-8 66L-5 71H5L8 65L11 21M12 78L17 71", "none", 1.5) +
      path("M-6 20L-3 57L4 60L6 19Z", trim, 1.15) + bolt(14, 17),
    shin: rect(-9, 0, 18, 100, 6, metal) + rect(-12, 82, 24, 7, 2, metal) +
      path("M-12 10Q-26 21 -24 40Q-23 58 -9 79L11 82Q20 70 19 35L14 8Z", fill, 2) +
      path("M-15 13L-2 24L17 32M7 80L5 49L-1 45L-6 50L-3 79", "none", 1.4) +
      dot(-12, 34, 7.5, metal) + bolt(-12, 34, 4.5) +
      path("M9 14L12 24L17 26L15 15Z", blue, 1),
    foot: path("M-18 17L-13 0Q-7 -9 8 -5L16 4L34 9Q42 11 42 19L36 22L-18 21Z", fill, 2) +
      path("M-19 17L8 17L14 14H41L42 21L39 24H13L8 21L3 24H-19Z", dark, 1.7) +
      path("M18 15L24 7M8 5L16 9", "none", 1.3) +
      path("M-13 20H-3M21 19H36", "none", 2, trim) + ring(11, fill),
    upper: rect(-10, 0, 20, 81, 6, metal) +
      path("M-12 6Q-20 39 -11 63Q0 70 11 63Q19 44 12 6Z", fill, 1.9) +
      path("M-9 15L-6 45Q-5 52 10 50M10 27L10 37", "none", 1.2) + bolt(-5, 56),
    lower: rect(-8, 0, 16, 70, 5, metal) +
      path("M-12 8Q-19 16 -13 37L-9 59H9L13 37Q19 15 12 8Z", fill, 1.9) +
      path("M-11 9L-5 22L-6 36L-4 54M7 41L6 51", "none", 1.2) +
      rect(-10, 57, 20, 7, 2, metal) + bolt(8, 16),
    fist: rect(-8, -4, 16, 15, 4, metal) +
      path("M-9 6Q-4 2 7 4Q14 8 11 21L5 30Q-8 32 -12 21Z", fill, 1.8) +
      path("M-11 15L-2 17L4 27M-10 20L-4 22L-2 29M-1 7L7 12L4 17L-4 12Z", trim, 1.2),
    palm: path("M-9 10L-9 2Q-7 -10 5 -6L22 0L37 3Q42 4 42 10Z", fill, 1.8) +
      path("M20 1L19 10M30 3L29 10M2 2L12 2L18 8L9 8Z", trim, 1.35) + bolt(-3, 2, 3),
    shoulder: ring(21, fill) + path("M-16 -13A21 21 0 0 1 14 -16", "none", 3, blue),
    elbow: ring(11, fill), hip: ring(17, fill), knee: ring(14, fill),
  };
}

const light = armor(shell, ice);
const shade = armor("url(#far)", "#91a1b8");

function leg(hip, { knee, ankle, foot }, parts) {
  return segment(hip, knee, 105, parts.thigh) + segment(knee, ankle, 100, parts.shin) +
    group(hip, parts.hip) + group(knee, parts.knee) + group(ankle, parts.foot, foot);
}

function arm(shoulder, { elbow, wrist, palm }, parts) {
  return segment(shoulder, elbow, 80, parts.upper) + segment(elbow, wrist, 70, parts.lower) +
    group(wrist, palm ? parts.palm : parts.fist, palm ? 0 : angle(elbow, wrist)) +
    group(elbow, parts.elbow) + group(shoulder, parts.shoulder, angle(shoulder, elbow));
}

export function profile({ hip, shoulder, head: pitch, near, far }) {
  const lean = angle(shoulder, hip);
  const body = segment(shoulder, hip, 134, trunk) +
    group(shoulder, group([3, -83], head, pitch - lean), lean);
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="-310 -125 620 640" width="930" height="960"
    fill="none" stroke="${ink}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round">
    ${defs}${leg(hip, far, shade)}${arm(shoulder, far, shade)}${body}${leg(hip, near, light)}${arm(shoulder, near, light)}</svg>`;
}
