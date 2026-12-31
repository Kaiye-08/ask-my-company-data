const $ = (id) => document.getElementById(id);
const emptyState = $("chat").innerHTML;
let token = sessionStorage.getItem("token");

// Text is only ever inserted with textContent, so model or PDF text cannot run as HTML.
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

async function api(path, options = {}) {
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  if (options.json) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.json);
  }
  let response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch {
    throw new Error("Cannot reach the server. Is it running?");
  }
  if (response.status === 401 && token) {
    logout();
    throw new Error("Please log in again");
  }
  const data = response.status === 204 ? null : await response.json().catch(() => ({}));
  if (!response.ok) {
    if (Array.isArray(data.detail)) throw new Error("Username: 3-30 letters, numbers or _. Password: 8+ characters.");
    throw new Error(data.detail || "Something went wrong");
  }
  return data;
}

function show() {
  $("auth").hidden = !!token;
  $("app").hidden = !token;
  if (token) loadDocs().catch((e) => ($("fileMsg").textContent = e.message));
}

function logout() {
  token = null;
  sessionStorage.removeItem("token");
  $("chat").innerHTML = emptyState;
  $("docs").replaceChildren();
  $("fileMsg").textContent = "";
  show();
}

$("authForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const signup = event.submitter?.value === "signup";
  const { username, password } = Object.fromEntries(new FormData(form));
  const message = $("authMsg");
  message.textContent = "";
  try {
    if (signup) await api("/signup", { method: "POST", json: { username, password } });
    const result = await api("/login", { method: "POST", body: new URLSearchParams({ username, password }) });
    token = result.access_token;
    sessionStorage.setItem("token", token);
    form.reset();
    show();
  } catch (e) {
    message.textContent = e.message;
  }
});

async function loadDocs() {
  const docs = await api("/documents");
  $("docs").replaceChildren(...docs.map((doc) => {
    const item = el("li");
    const remove = el("button", "✕");
    remove.setAttribute("aria-label", `Delete ${doc.name}`);
    remove.onclick = async () => {
      if (!confirm(`Delete ${doc.name}?`)) return;
      try {
        await api(`/documents/${doc.id}`, { method: "DELETE" });
        await loadDocs();
      } catch (e) {
        $("fileMsg").textContent = e.message;
      }
    };
    item.append(el("span", doc.name), remove);
    return item;
  }));
}

$("file").addEventListener("change", async (event) => {
  const files = [...event.target.files];
  const message = $("fileMsg");
  const errors = [];
  event.target.disabled = true;
  for (const file of files) {
    message.className = "msg ok";
    message.textContent = `Indexing ${file.name}...`;
    const body = new FormData();
    body.append("file", file);
    try {
      await api("/documents", { method: "POST", body });
      await loadDocs();
    } catch (e) {
      errors.push(`${file.name}: ${e.message}`);
    }
  }
  message.className = "msg";
  message.textContent = errors.join(" ");
  event.target.value = "";
  event.target.disabled = false;
});

// Bold text and clickable [n] citations inside one line.
function inline(parent, text, sources) {
  for (const part of text.split(/(\*\*[^*]+\*\*|\[\d+(?:\s*,\s*\d+)*\])/)) {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      const bold = el("strong");
      inline(bold, part.slice(2, -2), sources);
      parent.append(bold);
    } else if (/^\[[\d,\s]+\]$/.test(part)) {
      for (const n of part.match(/\d+/g).map(Number)) {
        if (!sources[n - 1]) { parent.append(`[${n}]`); continue; }
        const button = el("button", String(n), "cite");
        button.type = "button";
        button.title = `${sources[n - 1].source.name}, page ${sources[n - 1].source.page}`;
        button.onclick = () => {
          const box = sources[n - 1].box;
          box.open = true;
          box.classList.add("flash");
          box.scrollIntoView({ behavior: "smooth", block: "nearest" });
          setTimeout(() => box.classList.remove("flash"), 1500);
        };
        parent.append(button);
      }
    } else {
      parent.append(part);
    }
  }
}

// A small Markdown subset: paragraphs, headings and lists.
function render(parent, text, sources) {
  let list = null;
  for (const line of text.split("\n")) {
    const item = line.match(/^\s*(?:([-*])|(\d+)\.)\s+(.*)/);
    if (item) {
      const tag = item[2] ? "ol" : "ul";
      if (!list || list.tagName.toLowerCase() !== tag) {
        list = el(tag);
        if (item[2]) list.start = Number(item[2]);
        parent.append(list);
      }
      const li = el("li");
      inline(li, item[3], sources);
      list.append(li);
    } else if (line.trim()) {
      list = null;
      const heading = line.match(/^#+\s+(.*)/);
      const p = el("p");
      inline(p, heading ? `**${heading[1]}**` : line, sources);
      parent.append(p);
    }
  }
}

function renderTable(parent, result) {
  const table = el("table");
  const head = el("tr");
  head.append(...result.columns.map((name) => el("th", name)));
  table.append(head, ...result.rows.map((row) => {
    const tr = el("tr");
    tr.append(...row.map((value) => el("td", value === null ? "–" : String(value))));
    return tr;
  }));
  const wrap = el("div", "", "table");
  wrap.append(table);
  const query = el("details");
  query.append(el("summary", "SQL used"), el("pre", result.sql));
  parent.append(result.rows.length ? wrap : el("p", "No matching rows."), query);
}

$("mode").onchange = (event) => {
  $("question").placeholder = event.target.value === "data"
    ? "e.g. Which department had the highest sales last month?"
    : "Ask a question about your documents";
};

$("askForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = $("question");
  const button = event.target.querySelector("button");
  const question = input.value.trim();
  if (!question || button.disabled) return;
  document.querySelector(".empty")?.remove();
  const useData = $("mode").value === "data";
  const answer = el("div", useData ? "Querying the data..." : "Searching your documents...", "a muted");
  $("chat").append(el("div", question, "q"), answer);
  answer.scrollIntoView({ block: "nearest" });
  input.value = "";
  button.disabled = true;
  try {
    const result = await api(useData ? "/ask-data" : "/ask", { method: "POST", json: { question } });
    if (useData) {
      answer.className = "a";
      answer.textContent = "";
      renderTable(answer, result);
      button.disabled = false;
      return;
    }
    const sources = result.sources.map((source, i) => {
      const box = el("details");
      box.append(el("summary", `[${i + 1}] ${source.source}, page ${source.page}`), el("p", source.text));
      return { box, source: { name: source.source, page: source.page } };
    });
    answer.className = "a";
    answer.textContent = "";
    render(answer, result.answer, sources);
    answer.append(...sources.map((s) => s.box));
    answer.scrollIntoView({ block: "start" });
  } catch (e) {
    answer.className = "a error";
    answer.textContent = e.message;
  }
  button.disabled = false;
});

$("logout").onclick = logout;
show();
