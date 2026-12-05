"use strict";
const $ = (s, root = document) => root.querySelector(s);
const app = $("#app"),
  dialog = $("#overlay");
const projects = { ENG: "Engineering", OPS: "Operations" };
const statuses = ["Backlog", "Todo", "In progress", "Done"],
  priorities = ["None", "Low", "Medium", "High", "Urgent"];
const icons = {
  grid: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  flag: "M5 21V4m0 1c5-5 9 4 15-1v10c-6 5-10-4-15 1",
  layer: "m3 8 9-5 9 5-9 5z M3 12l9 5 9-5 M3 16l9 5 9-5",
  list: "M8 6h13 M8 12h13 M8 18h13 M3 6h.1 M3 12h.1 M3 18h.1",
  board: "M3 4h5v16H3z M10 4h5v11h-5z M17 4h4v14h-4z",
  plus: "M12 5v14 M5 12h14",
  search: "M16.5 16.5 21 21 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",
  arrow: "M6 18 18 6 M7 6h11v11",
  close: "m6 6 12 12 M18 6 6 18",
  menu: "M3 6h18 M3 12h18 M3 18h18",
  exit: "M10 4H4v16h6 M9 12h12 m-5-5 5 5-5 5",
  edit: "m4 16 11-11 4 4L8 20H4z M13 7l4 4",
  tag: "M3 3h8l10 10-8 8L3 11z M7 7h.2",
  chev: "m9 5 7 7-7 7",
  notes: "M3 4h18v13H9l-6 4z",
  inbox: "m3 14 4-9h10l4 9v6H3z M3 14h5l2 3h4l2-3h5",
  branch:
    "M7 5v14m0-7c7 0 10 0 10-6 M5 5a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M15 5a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
  user: "M8 8a4 4 0 1 0 8 0 4 4 0 1 0-8 0 M4 21a8 8 0 0 1 16 0",
  filter: "M3 7h18 M7 12h10 M10 17h4",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 6v6l4 2",
};
const icon = (name) =>
  '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="' +
  icons[name] +
  '"/></svg>';
const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const brand = '<div class="brand"><img src="/mark.svg" alt="">Agent Issue Tracker</div>';
const prMark = (p) =>
  '<span class="project-mark ' +
  p +
  '" aria-hidden="true">' +
  (p === "OPS" ? "◇" : "≋") +
  "</span>";
const dot = (s) =>
  '<i class="status s' + statuses.indexOf(s) + '" aria-hidden="true"></i>';
const projectUrl = (p, suffix = "") => "/ui/projects/" + p + "/issues" + suffix;
let identity = null;
const canEdit = () => identity?.role === "owner";
let rows = [],
  current = null,
  view = "all",
  layout = "list",
  query = "",
  label = "",
  searchOpen = false,
  refreshId = 0,
  signed = false,
  menu = false;
const viewTitle = () =>
  projects[view] || (view === "needs" ? "Needs You" : "All issues");
const opts = (values, selected) =>
  values
    .map(
      (v) =>
        "<option " +
        (v === selected ? "selected" : "") +
        ">" +
        esc(v) +
        "</option>",
    )
    .join("");
const shortDate = (date) =>
  new Date(date).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
let timer;
function toast(message) {
  $("#toast").textContent = message;
  clearTimeout(timer);
  timer = setTimeout(() => ($("#toast").textContent = ""), 3500);
}
async function api(url, method = "GET", data) {
  const r = await fetch(url, {
    method,
    headers: data ? { "Content-Type": "application/json" } : {},
    body: data ? JSON.stringify(data) : undefined,
  });
  const result = await r.json().catch(() => null);
  if (!r.ok) {
    if (r.status === 401 && signed) {
      signed = false;
      refreshId++;
      if (dialog.open) dialog.close();
      login();
    }
    throw Error(
      result?.error || "The service could not complete this request.",
    );
  }
  if (result === null) throw Error("Invalid response from the service.");
  return result;
}
function login() {
  app.innerHTML =
    '<main class="signin"><section>' +
    brand +
    '<div class="login-art" aria-hidden="true"></div><h1>Sign in to your workspace</h1><p>Enter the one-time code from your workspace operator.</p><form id="login"><label>Sign-in code<input name="code" type="password" required autocomplete="one-time-code" autofocus></label><p role="alert" class="error"></p><button class="primary">Sign in ' +
    icon("chev") +
    "</button></form></section></main>";
  $("#login").onsubmit = (e) =>
    submit(e, async (f) => {
      await api("/ui/login", "POST", { code: f.code.value.trim() });
      identity = await api("/ui/session");
      signed = true;
      await refresh();
    });
}
async function submit(e, fn) {
  e.preventDefault();
  const f = e.target,
    b = e.submitter;
  b && (b.disabled = true);
  const error = $(".error", f);
  if (error) error.textContent = "";
  try {
    await fn(f);
  } catch (ex) {
    if (error) error.textContent = ex.message;
    else toast(ex.message);
  } finally {
    if (b) b.disabled = false;
  }
}
function route() {
  const parts = location.hash.slice(1).split("/");
  const next = [...Object.keys(projects), "needs"].includes(parts[0])
    ? parts[0]
    : "all";
  if (view !== next) {
    query = "";
    label = "";
    searchOpen = false;
  }
  view = next;
  menu = false;
  return /^[A-Z]+-[1-9]\d*$/.test(parts[1] || "") ? parts[1] : null;
}
async function refresh() {
  const id = ++refreshId,
    key = route();
  const groups = await Promise.all(
    Object.keys(projects).map((p) => api(projectUrl(p))),
  );
  let item = null;
  if (key && projects[key.split("-")[0]]) {
    try {
      item = await api(projectUrl(key.split("-")[0], "/" + key));
    } catch (e) {
      if (id === refreshId) toast(e.message);
    }
  }
  if (id !== refreshId || !signed) return;
  rows = groups.flat().sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  current = item;
  render();
  if (item) detail();
  else if (dialog.open) dialog.close();
}
const navLink = (key, name, symbol, count) =>
  '<a class="navlink ' +
  (key === view ? "active" : "") +
  '" href="#' +
  key +
  '" ' +
  (key === view ? 'aria-current="page"' : "") +
  ">" +
  symbol +
  "<span>" +
  name +
  "</span><small>" +
  count +
  "</small></a>";
function counts(p) {
  const group = rows.filter((i) => i.project === p);
  return [group.length, group.filter((i) => i.status !== "Done").length];
}
function projectCard(p) {
  const [total, open] = counts(p);
  return (
    '<a class="project-card ' +
    p +
    '" href="#' +
    p +
    '"><div class="card-art" aria-hidden="true"></div><div class="card-top">' +
    prMark(p) +
    "<span>" +
    p +
    "</span>" +
    icon("arrow") +
    "</div><h2>" +
    projects[p] +
    '</h2><span class="card-stat">' +
    open +
    " open <b>·</b> " +
    (total - open) +
    " done</span></a>"
  );
}
function render() {
  const needs = rows.filter((i) => i.decision).length;
  app.innerHTML =
    '<div class="shell"><aside class="' +
    (menu ? "shown" : "") +
    '">' +
    brand +
    '<nav aria-label="Workspace">' +
    navLink("all", "All issues", icon("layer"), rows.length) +
    navLink("needs", "Needs You", icon("flag"), needs) +
    '<div class="nav-label">Projects</div>' +
    Object.keys(projects)
      .map((p) => navLink(p, projects[p], prMark(p), counts(p)[0]))
      .join("") +
    '</nav><div class="profile"><span class="avatar">' + esc(identity.name[0].toUpperCase()) + '</span><div><strong>' + esc(identity.name) + '</strong><small>' + (canEdit() ? 'Workspace owner' : 'Read-only reviewer') + '</small></div><button class="iconbtn" id="logout" aria-label="Sign out">' +
    icon("exit") +
    "</button></div></aside>" +
    '<main class="workspace"><header><button id="menu" class="iconbtn" aria-label="Toggle navigation" aria-expanded="' +
    menu +
    '">' +
    icon("menu") +
    '</button><span class="crumb">' +
    icon("grid") +
    " Workspace</span>" +
    icon("chev") +
    "<strong>" +
    esc(viewTitle()) +
    '</strong></header><section class="content"><div class="title-row"><h1>' +
    esc(viewTitle()) +
    '</h1><button class="primary" data-create>' +
    icon("plus") +
    " New issue</button></div>" +
    (view === "all"
      ? '<div class="projects">' +
        Object.keys(projects).map(projectCard).join("") +
        "</div>"
      : "") +
    '<div class="toolbar"><div class="segment" aria-label="Layout">' +
    ["list", "board"]
      .map(
        (l) =>
          '<button data-layout="' +
          l +
          '" aria-pressed="' +
          (layout === l) +
          '">' +
          icon(l) +
          l[0].toUpperCase() +
          l.slice(1) +
          "</button>",
      )
      .join("") +
    '</div><div class="tools"><label class="search">' +
    icon("search") +
    '<input type="search" aria-label="Search issues" placeholder="Search" value="' +
    esc(query) +
    '"><kbd>/</kbd></label><button class="filter" aria-expanded="' +
    searchOpen +
    '" id="filter" aria-label="Filter labels">' +
    icon("filter") +
    "<span>Labels</span>" +
    (label ? " •" : "") +
    '</button></div></div><div id="filters"></div><div id="results"></div></section></main></div>';
  if (!canEdit()) $("[data-create]").remove();
  document.querySelectorAll(".navlink").forEach(
    (a) =>
      (a.onclick = () => {
        if (menu && a.hash === "#" + view) {
          menu = false;
          render();
        }
      }),
  );
  $("#menu").onclick = () => {
    menu = !menu;
    render();
  };
  $("#logout").onclick = async () => {
    try {
      await api("/ui/logout", "POST", {});
      signed = false;
      rows = [];
      login();
    } catch (e) {
      toast(e.message);
    }
  };
  $("[type=search]").oninput = (e) => {
    query = e.target.value;
    results();
  };
  $("#filter").onclick = () => {
    searchOpen = !searchOpen;
    render();
  };
  document.querySelectorAll("[data-layout]").forEach(
    (b) =>
      (b.onclick = () => {
        layout = b.dataset.layout;
        render();
      }),
  );
  app
    .querySelectorAll("[data-create]")
    .forEach((b) => (b.onclick = () => editor()));
  renderFilters();
  results();
}
function base() {
  return rows.filter(
    (i) =>
      view === "all" || (view === "needs" ? i.decision : i.project === view),
  );
}
function renderFilters() {
  if (!searchOpen) return;
  const labels = [...new Set(base().flatMap((i) => i.labels))].sort();
  $("#filters").innerHTML =
    '<label class="label-picker">Label <select aria-label="Filter by label"><option value="">All labels</option>' +
    opts(labels, label) +
    "</select></label>";
  $("#filters select").onchange = (e) => {
    label = e.target.value;
    results();
  };
}
const issueHref = (i) => "#" + view + "/" + i.id;
function rowHtml(i, board) {
  return (
    '<a href="' +
    issueHref(i) +
    '" class="' +
    (board ? "ticket" : "issue-row") +
    '"><span class="identifier">' +
    esc(i.id) +
    '</span><div class="issue-text"><strong>' +
    esc(i.title) +
    "</strong>" +
    (i.decision
      ? '<span class="decision-line">' +
        icon("flag") +
        esc(i.decision) +
        " <b>· " +
        esc(i.owner) +
        "</b></span>"
      : "") +
    (i.labels.length
      ? '<div class="tags">' +
        i.labels.map((v) => "<span>" + esc(v) + "</span>").join("") +
        "</div>"
      : "") +
    "</div>" +
    '<span class="priority p' +
    priorities.indexOf(i.priority) +
    '">' +
    (i.priority === "None" ? "No priority" : esc(i.priority)) +
    '</span><span class="person" title="' +
    esc(i.assignee || "Unassigned") +
    '">' +
    icon("user") +
    "<span>" +
    esc(i.assignee || "Unassigned") +
    "</span></span></a>"
  );
}
function results() {
  const term = query.trim().toLowerCase();
  const visible = base().filter(
    (i) =>
      (!label || i.labels.includes(label)) &&
      [
        i.id,
        i.title,
        i.description,
        i.assignee,
        i.owner,
        i.decision,
        ...i.labels,
      ]
        .join(" ")
        .toLowerCase()
        .includes(term),
  );
  const board = layout === "board";
  if (!visible.length && (!board || term || label || view === "needs")) {
    const filtered = term || label,
      msg = filtered
        ? "No matching issues"
        : view === "needs"
          ? "No open decisions"
          : "No issues yet";
    $("#results").innerHTML =
      '<section class="empty"><div class="empty-icon">' +
      icon(view === "needs" ? "flag" : filtered ? "search" : "inbox") +
      "</div><h2>" +
      msg +
      "</h2><p>" +
      (filtered
        ? "Try another search or label."
        : view === "needs"
          ? "Issues with a decision and an owner appear here."
          : "") +
      "</p>" +
      (canEdit() && !filtered && view !== "needs"
        ? '<button class="secondary" data-empty>' +
          icon("plus") +
          " Create issue</button>"
        : "") +
      "</section>";
    if ($("[data-empty]")) $("[data-empty]").onclick = () => editor();
    return;
  }
  $("#results").innerHTML =
    '<div class="' +
    (board ? "kanban" : "issue-list") +
    '">' +
    statuses
      .map((s) => {
        const items = visible.filter((i) => i.status === s);
        if (!items.length && !board) return "";
        return (
          '<section class="group"><div class="group-title">' +
          dot(s) +
          "<h2>" +
          s +
          "</h2><span>" +
          items.length +
          '</span><button class="iconbtn" data-status="' +
          s +
          '" aria-label="Add issue in ' +
          s +
          '">' +
          icon("plus") +
          "</button></div>" +
          items.map((i) => rowHtml(i, board)).join("") +
          "</section>"
        );
      })
      .join("") +
    "</div>";
  if (!canEdit()) {
    document.querySelectorAll("[data-status]").forEach((button) => button.remove());
    return;
  }
  document
    .querySelectorAll("[data-status]")
    .forEach((b) => (b.onclick = () => editor(null, b.dataset.status)));
  if (board) enableBoardMoves();
}

function enableBoardMoves() {
  let moving;
  document.querySelectorAll(".ticket").forEach((card) => {
    card.draggable = true;
    card.ondragstart = (event) => {
      moving = rows.find((issue) => issueHref(issue) === card.hash);
      if (!moving) {
        event.preventDefault();
        return;
      }
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", moving.id);
    };
    card.ondragend = () => {
      moving = null;
      document
        .querySelectorAll(".drop-target")
        .forEach((el) => el.classList.remove("drop-target"));
    };
  });
  document.querySelectorAll(".kanban .group").forEach((lane) => {
    const status = lane.querySelector("[data-status]").dataset.status;
    lane.ondragover = (event) => {
      if (!moving || moving.status === status) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      lane.classList.add("drop-target");
    };
    lane.ondragleave = (event) => {
      if (!lane.contains(event.relatedTarget))
        lane.classList.remove("drop-target");
    };
    lane.ondrop = async (event) => {
      if (!moving) return;
      event.preventDefault();
      const item = moving;
      moving = null;
      lane.classList.remove("drop-target");
      if (item.status === status) return;
      try {
        await api(projectUrl(item.project, "/" + item.id), "PATCH", {
          revision: item.revision,
          status,
        });
        await refresh();
        toast(item.id + " moved to " + status);
      } catch (error) {
        toast(error.message);
      }
    };
  });
}
function modal(html, type) {
  dialog.className = type;
  dialog.innerHTML = html;
  dialog.setAttribute("aria-labelledby", "modal-title");
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
  $("[data-close]", dialog).onclick = closeModal;
}
function closeModal() {
  if (location.hash.includes("/")) location.hash = view;
  else dialog.close();
}
dialog.oncancel = (e) => {
  e.preventDefault();
  closeModal();
};
dialog.onclick = (e) => {
  if (e.target === dialog) {
    const r = dialog.getBoundingClientRect();
    if (
      e.clientX < r.left ||
      e.clientX > r.right ||
      e.clientY < r.top ||
      e.clientY > r.bottom
    )
      closeModal();
  }
};
const closeBtn =
  '<button type="button" data-close class="iconbtn" aria-label="Close">' +
  icon("close") +
  "</button>";
function editor(item = null, status = "Todo") {
  if (!canEdit()) return;
  const i = item || {
    project: projects[view] ? view : "ENG",
    status,
    priority: "None",
    links: [],
    labels: [],
  };
  const field = (name, title, max, multi = false, val = i[name] || "") =>
    "<label>" +
    title +
    (multi ? '<textarea rows="3"' : '<input type="text"') +
    ' name="' +
    name +
    '" maxlength="' +
    max +
    '"' +
    (name === "title" ? " required autofocus" : "") +
    (multi ? ">" + esc(val) + "</textarea>" : ' value="' + esc(val) + '">') +
    "</label>";
  modal(
    '<div class="modalhead"><h2 id="modal-title">' +
      (item ? "Edit " + esc(i.id) : "New issue") +
      "</h2>" +
      closeBtn +
      '</div><form id="editor"><div class="form-body"><label>Project<select aria-label="Project" name="project" ' +
      (item ? "disabled" : "") +
      ">" +
      Object.entries(projects)
        .map(
          ([p, n]) =>
            '<option value="' +
            p +
            '" ' +
            (p === i.project ? "selected" : "") +
            ">" +
            n +
            "</option>",
        )
        .join("") +
      "</select></label>" +
      field("title", "Title", 200) +
      field("description", "Description", 16000, true) +
      '<div class="pair"><label>Status<select aria-label="Status" name="status">' +
      opts(statuses, i.status) +
      '</select></label><label>Priority<select aria-label="Priority" name="priority">' +
      opts(priorities, i.priority) +
      "</select></label></div>" +
      '<div class="pair">' +
      field("assignee", "Assignee", 80) +
      field(
        "labels",
        "Labels (comma-separated)",
        820,
        false,
        i.labels.join(", "),
      ) +
      "</div>" +
      "<details " +
      (i.decision || i.links.length ? "open" : "") +
      "><summary>Decision and PR links</summary>" +
      field("decision", "Decision needed", 2000, true) +
      field("owner", "Decision owner", 80) +
      field(
        "links",
        "GitHub PR URLs (one per line)",
        8100,
        true,
        i.links.join("\n"),
      ) +
      '</details><p class="error" role="alert"></p></div>' +
      '<footer><button type="button" class="secondary" id="cancel-edit">Cancel</button><button class="primary">' +
      (item ? "Save changes" : "Create issue") +
      "</button></footer></form>",
    "editor",
  );
  $("#cancel-edit").onclick = () => (item ? detail() : closeModal());
  $("#editor").onsubmit = (e) =>
    submit(e, async (f) => {
      const v = Object.fromEntries(new FormData(f));
      const project = i.project && item ? i.project : v.project;
      delete v.project;
      v.labels = v.labels
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean);
      v.links = v.links
        .split("\n")
        .map((x) => x.trim())
        .filter(Boolean);
      if (item) v.revision = i.revision;
      const saved = await api(
        projectUrl(project, item ? "/" + i.id : ""),
        item ? "PATCH" : "POST",
        v,
      );
      const next = "#" + view + "/" + saved.id;
      if (location.hash === next) await refresh();
      else location.hash = next;
      toast(item ? "Changes saved" : saved.id + " created");
    });
}
function detail() {
  const i = current;
  if (!i) return;
  modal(
    '<div class="modalhead"><span class="detail-key">' +
      prMark(i.project) +
      esc(projects[i.project]) +
      " / " +
      esc(i.id) +
      "</span>" +
      closeBtn +
      "</div>" +
      '<div class="detail-body"><div class="detail-actions"><span>' +
      dot(i.status) +
      esc(i.status) +
      '</span><button class="secondary" id="edit">' +
      icon("edit") +
      ' Edit issue</button></div><h2 id="modal-title">' +
      esc(i.title) +
      '</h2><div class="description">' +
      esc(i.description) +
      "</div>" +
      "<dl><dt>Priority</dt><dd>" +
      esc(i.priority) +
      "</dd><dt>Assignee</dt><dd>" +
      esc(i.assignee || "Unassigned") +
      "</dd><dt>Labels</dt><dd>" +
      esc(i.labels.join(", ") || "None") +
      "</dd><dt>Created</dt><dd>" +
      esc(shortDate(i.created_at)) +
      "</dd></dl>" +
      (i.decision
        ? '<section class="decision-box"><h3>' +
          icon("flag") +
          " Decision needed</h3><p>" +
          esc(i.decision) +
          "</p><small>Owner · " +
          esc(i.owner) +
          '</small><button class="secondary" id="resolve">Resolve decision</button></section>'
        : "") +
      (i.links.length
        ? "<h3>Pull requests</h3>" +
          i.links
            .map(
              (url) =>
                '<a class="pr" rel="noopener noreferrer" target="_blank" href="' +
                esc(url) +
                '">' +
                icon("branch") +
                esc(url.slice(19)) +
                icon("arrow") +
                "</a>",
            )
            .join("")
        : "") +
      '<h3 class="activity">Activity</h3>' +
      i.notes
        .map(
          (n) =>
            '<article class="note"><div><b>' +
            esc(n.author) +
            "</b><span>" +
            esc(n.kind) +
            " · " +
            esc(shortDate(n.created_at)) +
            "</span></div><p>" +
            esc(n.body) +
            "</p></article>",
        )
        .join("") +
      '<form id="note"><label>New note<textarea required name="body" maxlength="8000" rows="3"></textarea></label><div class="note-tools"><select name="kind" aria-label="Note type">' +
      opts(["Comment", "Handoff"], "Comment") +
      '</select><button class="primary">Add note</button></div><p class="error" role="alert"></p></form></div>',
    "drawer",
  );
  if (!canEdit()) {
    $("#edit").remove();
    $("#resolve")?.remove();
    $("#note").remove();
    return;
  }
  $("#edit").onclick = () => editor(i);
  if ($("#resolve"))
    $("#resolve").onclick = async (e) => {
      e.currentTarget.disabled = true;
      try {
        await api(projectUrl(i.project, "/" + i.id), "PATCH", {
          revision: i.revision,
          decision: "",
          owner: "",
        });
        await refresh();
        toast("Decision resolved");
      } catch (ex) {
        toast(ex.message);
        if ($("#resolve")) $("#resolve").disabled = false;
      }
    };
  $("#note").onsubmit = (e) =>
    submit(e, async (f) => {
      await api(projectUrl(i.project, "/" + i.id + "/notes"), "POST", {
        kind: f.kind.value,
        body: f.body.value,
      });
      await refresh();
      toast("Note added");
    });
}
window.addEventListener("hashchange", () => {
  if (signed) refresh().catch((ex) => toast(ex.message));
});
document.addEventListener("keydown", (e) => {
  if (
    !signed ||
    dialog.open ||
    e.metaKey ||
    e.ctrlKey ||
    e.altKey ||
    /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)
  )
    return;
  if (e.key === "/") {
    e.preventDefault();
    $("[type=search]").focus();
  }
  if (e.key === "c" || e.key === "C") editor();
});
(async () => {
  try {
    const session = await api("/ui/session");
    if (!session.signed_in) return login();
    identity = session;
    signed = true;
    await refresh();
  } catch (e) {
    if (!signed) login();
    else toast(e.message);
  }
})();
