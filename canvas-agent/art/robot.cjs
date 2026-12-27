// Front-view articulated model. Local +y runs down each limb, away from the joint.
const ink = "#192432",
  dark = "#364354",
  blue = "#3268ef";
const shell = "url(#shell)",
  metal = "url(#metal)",
  ice = "#e5ebf2";
const group = (x, y, body, angle = 0, sx = 1, sy = 1) =>
  `<g transform="translate(${x} ${y}) rotate(${angle}) scale(${sx} ${sy})">${body}</g>`;
const path = (d, fill = "none", width = 1.5, stroke = ink) =>
  `<path d="${d}" fill="${fill}" stroke="${stroke}" stroke-width="${width}"/>`;
const dot = (cx, cy, r, fill = ink, width = 0) =>
  `<circle cx="${cx}" cy="${cy}" r="${r}" fill="${fill}" stroke-width="${width}"/>`;
const rect = (x, y, w, h, r, fill, width = 1.5) =>
  `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${fill}" stroke-width="${width}"/>`;
const pair = (fn) => [-1, 1].map((s) => group(0, 0, fn(s), 0, s)).join("");
const bolt = (x, y, r = 2) => dot(x, y, r, ice, 1.2) + dot(x, y, r * 0.4);
const lines = (...ys) => ys.map((y) => path(`M-11 ${y}h22`, "none", 1)).join("");
const defs = `<defs>
  <linearGradient id="shell"><stop stop-color="#ced6e0"/><stop offset=".12" stop-color="#f8fbff"/><stop offset=".33" stop-color="white"/><stop offset=".76" stop-color="#f9fbfe"/><stop offset="1" stop-color="#c9d2de"/></linearGradient>
  <linearGradient id="metal"><stop stop-color="#455468"/><stop offset=".22" stop-color="#adb9c8"/><stop offset=".36" stop-color="#f3f8ff"/><stop offset=".68" stop-color="#9fabbc"/><stop offset="1" stop-color="#344355"/></linearGradient>
</defs>`;

function face(p) {
  const eyes = pair((s) => {
    const shut = p.face === "sleep" || (p.face === "wink" && s === -1);
    const eye = shut
      ? path("M-7 0Q0 4 7 0", "none", 3.2)
      : dot(0, 0, 8.2, metal, 1.5) +
        dot(0, 0, 6.6, ink) +
        dot(-1.6, -2.2, 2.2, "white") +
        dot(2, 2, 1, "#86b9ff");
    const brow =
      p.face === "angry"
        ? "M-8 -9L7 -15"
        : p.face === "sad"
          ? "M-8 -15L6 -10"
          : p.face === "surprised" || (p.face === "think" && s === 1)
            ? "M-6 -16Q0 -22 7 -17"
            : "";
    return group(18, 1, eye + (brow ? path(brow, "none", 2.2) : ""));
  });
  const mouth = ["sad", "angry"].includes(p.face)
    ? path("M-9 21Q0 12 9 21", "none", 3)
    : p.face === "surprised"
      ? dot(0, 19, 6, ink)
      : p.face === "think"
        ? path("M-6 19l12 -2", "none", 2.8)
        : p.face === "laugh"
          ? path("M-10 16H10Q8 25 0 25Q-8 25 -10 16Z", ink)
          : p.face === "smile"
            ? path("M-10 17Q0 24 10 17", "none", 2.7)
            : rect(-11, 17 - p.open / 2, 22, 4 + p.open, 1.5, dark, 1);
  return group(
    0,
    44,
    pair(() => rect(36, -14, 10, 31, 4, metal) + rect(42, -10, 5, 23, 2, blue)) +
      path(
        "M0 -42Q23 -42 34 -32Q40 -27 40 -14V12Q40 23 33 28L23 36Q20 39 12 39H-12Q-20 39 -23 36L-33 28Q-40 23 -40 12V-14Q-40 -27 -34 -32Q-23 -42 0 -42Z",
        shell,
        2.1,
      ) +
      path("M-15 -41L-12 -29Q-11 -23 -5 -23H5Q11 -23 12 -29L15 -41Q0 -44 -15 -41Z", ice) +
      rect(-5, -31, 10, 3, 1.5, blue, 0) +
      pair(
        () => path("M32 -32L32 -18L36 -12V11L32 17V28M13 39L17 32H27", "none", 1.1) + bolt(32, -14, 1.5),
      ) +
      group(p.gaze, p.nod, eyes + mouth),
    p.tilt,
  );
}

function torso() {
  return (
    rect(-15, 68, 30, 42, 8, metal) +
    lines(83, 88, 93, 98) +
    pair(() => path("M10 89L24 101L20 106L8 94Z", metal)) +
    rect(-31, 166, 62, 74, 14, dark) +
    [214, 201, 188]
      .map((y) => rect(-23, y, 46, 21, 7, shell) + path(`M-17 ${y + 15}h34`, "none", 1))
      .join("") +
    pair(
      () =>
        path("M38 184L22 235L27 237L43 185Z", metal) +
        path("M36 201L21 233", "none", 2) +
        rect(50, 108, 23, 37, 8, metal),
    ) +
    path(
      "M-42 98Q-33 96 -29 102Q0 111 29 102Q33 96 42 98Q58 100 59 129L56 157Q55 175 39 188Q33 193 26 191L17 185H-17L-26 191Q-33 193 -39 188Q-55 175 -56 157L-59 129Q-58 100 -42 98Z",
      shell,
      2,
    ) +
    path(
      "M-55 157Q-43 181 -25 174Q0 165 25 174Q43 181 55 157Q48 183 31 185L16 180H-16L-31 185Q-48 183 -55 157",
      ice,
      1.2,
    ) +
    pair(
      () =>
        path("M43 99C28 113 32 153 54 152M38 108Q45 105 51 111", "none", 1.3) +
        bolt(48, 144) +
        path("M22 140H27V152H21", metal) +
        path("M33 98L26 112Q23 116 0 116", "none", 1.5),
    ) +
    rect(-23, 130, 46, 32, 7, ice) +
    rect(-18, 135, 36, 22, 4, dark) +
    rect(-14, 139, 28, 14, 2, blue, 0) +
    path("M-8 146H-4L-1 142L2 150L5 146H9", "none", 2, "white")
  );
}

function pelvis() {
  return (
    rect(-38, 228, 76, 23, 9, metal) +
    path(
      "M-44 236Q-40 224 -32 230L-25 235H25L32 230Q40 224 44 236L39 252L18 274Q15 280 8 280H-8Q-15 280 -18 274L-39 252Z",
      shell,
      2,
    ) +
    path("M-44 237L-24 246H24L44 237M-15 276L-18 261Q-18 255 -12 255H12Q18 255 18 261L15 276", ice) +
    rect(-12, 238, 24, 4, 2, dark, 0) +
    pair(() => bolt(31, 248))
  );
}

function leg(p, s) {
  const { lift, spread, kick, toe } = p.legs[s];
  const x = 45 + spread - p.x * s,
    y = 459 - lift - p.y;
  // Keep the foot anchored while the pelvis moves. Flex the knee outward on compression.
  const kx = (x + 34) / 2 + kick + Math.max(0, 198 - y) * 0.23;
  const ky = y * 0.506;
  const bone = (a, b, u, v, part) =>
    group(a, b, part, (-Math.atan2(u - a, v - b) * 180) / Math.PI, 1, Math.hypot(u - a, v - b) / 100);
  return (
    bone(
      34,
      0,
      kx,
      ky,
      rect(-15, 0, 30, 101, 12, metal) +
        path("M-17 1Q-6 -14 14 -6Q22 -2 21 15L16 71Q15 82 10 85L-13 82Q-19 76 -19 60Z", shell, 2) +
        path("M2 -5L6 9L3 63Q3 71 15 72M-17 9L-9 18L-10 62M8 4L14 9", "none", 1.3) +
        bolt(12, 15),
    ) +
    bone(
      kx,
      ky,
      x,
      y,
      rect(-10, 0, 20, 99, 5, metal) +
        rect(-13, 63, 26, 11, 3, metal) +
        path("M-15 13Q-23 29 -15 52L-10 82H10L15 54Q23 31 15 13Z", shell, 2) +
        path("M-4 81L-5 46Q0 39 5 46L4 81M11 32L18 26M12 36L17 32", "none", 1.3) +
        path("M-16 23L-9 28L-7 40L-17 35Z", blue, 1.2) +
        rect(-12, 79, 24, 9, 2, metal),
    ) +
    group(
      kx,
      ky,
      rect(-18, -12, 36, 24, 7, metal) +
        rect(-13, -15, 26, 31, 7, dark) +
        path("M-10 -11Q0 -17 10 -11L9 7L5 16Q0 19 -5 16L-9 7Z", shell) +
        bolt(0, -7, 1.6),
    ) +
    group(
      x,
      y,
      rect(-16, -9, 32, 18, 5, metal) +
        path("M-20 18L-13 1H12L26 17Q30 21 28 27L-20 27Z", shell, 2) +
        rect(-10, -12, 20, 21, 6, shell) +
        bolt(0, -3, 3) +
        path("M-20 21L-10 19L-5 16H12L17 20H28V28H10L6 25H-4L-7 28H-20Z", dark, 1.7) +
        path("M-15 23H-9M14 23H23", "none", 2, ice),
      toe,
    )
  );
}

function hand(open, point) {
  const fingers = [-1.5, -0.5, 0.5, 1.5]
    .map((i, n) => {
      const extended = point ? n === 3 : open;
      const len = extended ? [14, 19, 21, 18][n] : [9, 11, 11, 10][n];
      return group(
        i * 5.3,
        20,
        rect(-2.4, 0, 4.8, len, 2, shell, 1.2) + path(`M-2 ${len * 0.53}h4`, "none", 1.2),
        extended ? -i * 10 : 7,
      );
    })
    .join("");
  return (
    rect(-8, -4, 16, 13, 3, metal) +
    fingers +
    group(-9, 10, rect(-4, 0, 7, 16, 3, shell) + path("M-4 8H2", "none", 1.2), open ? 42 : 24) +
    path("M-8 5Q0 2 8 5L11 16Q12 23 7 23H-8Q-12 22 -11 16Z", shell) +
    (open ? path("M-7 13L0 10L7 13M-7 16H6", "none", 1.1) : bolt(0, 13))
  );
}

function arm({ upper, lower, wrist, open, point, reach = 1 }) {
  const forearm =
    rect(-9, 0, 18, 80, 5, metal) +
    path("M-12 8Q-19 16 -13 39L-9 68H9L13 39Q19 16 12 8Z", shell, 1.9) +
    path("M-12 9L-4 22L-6 43L-4 63M8 51L6 62", "none", 1.2) +
    rect(-10, 67, 20, 7, 2, metal) +
    group(0, 80, hand(open, point), lower - wrist);
  return group(
    0,
    0,
    rect(-10, 0, 20, 82, 7, metal) +
      path("M-12 6Q-20 40 -11 63Q0 69 11 63Q19 43 12 6Z", shell, 1.9) +
      path("M-9 15L-5 44Q-5 52 10 50M10 27L10 37", "none", 1.2) +
      group(0, 80, forearm, upper - lower, 1, reach) +
      group(0, 80, rect(-15, -10, 30, 20, 6, metal) + dot(0, 0, 10, shell, 1.6) + bolt(0, 0, 5)) +
      dot(0, 0, 18, metal, 2) +
      path("M-12 -19Q13 -27 22 -5L24 9Q18 14 11 6Q2 -4 -12 -3Z", shell, 1.9) +
      path("M-10 -13Q10 -17 19 1", "none", 3, blue) +
      bolt(-4, 5, 3),
    -upper,
  );
}

function robot(p) {
  const arms = pair((s) => group(68, 126, arm(p.arms[s])));
  const upper = group(0, 0, torso() + face(p) + arms, 0, 1, p.height);
  return group(
    p.x,
    p.y,
    pair((s) => leg(p, s)) +
      group(0, -260, pelvis()) +
      group(0, -20, group(0, -240 * p.height, upper), p.lean),
  );
}

const heart = path("M0 22C-55 -8 -15 -36 0 -15C15 -36 55 -8 0 22Z", "#ff657b", 2);
function render(p) {
  const shadow = group(
    0,
    488,
    '<ellipse rx="108" ry="9" fill="#243257" opacity=".09" stroke="none"/>',
    0,
    p.shadow,
  );
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="-310 -125 620 640" width="930" height="960"
    fill="none" stroke="${ink}" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round">
    ${defs}${shadow}${robot(p)}${p.heart ? group(0, 145, heart, 0, p.heart, p.heart) : ""}</svg>`;
}
module.exports = { render };
