// Keep the Angular development proxy and standalone FastAPI paths local.
export function api(name) {
  const prefix = location.origin === "https://gopalcb.github.io"
    ? "https://api.gopalcbala.me"
    : document.getElementById("tiny-harness")?.dataset.apiPrefix ?? "";
  return prefix + "/api/" + name;
}
