"use strict";

const view = document.getElementById("view");
const nav = document.getElementById("nav");
const message = document.getElementById("message");
const OFFLINE = "Can't reach the server. If it was idle, wait a minute and try again.";
const COMPANIONS = {
  pip: ["Pip", "Always up for a little bounce.", "#playful #energetic #loyal"],
  bao: ["Bao", "Slow breaths, soft landings.", "#calm #gentle #cosy"],
  luna: ["Luna", "Skips into every new day.", "#bright #hopeful #quick"],
  kiko: ["Kiko", "Stretches first, smiles always.", "#curious #flexible #sunny"],
  rumi: ["Rumi", "Wise, patient and on your side.", "#steady #thoughtful #kind"],
  dodo: ["Dodo", "Small steps count here.", "#brave #cheerful #friendly"],
};
const ACTIONS = {
  gentle_remind: "Your workout is planned for today. Ready when you are.",
  remind: "Missed yesterday? A short session today gets you back on track.",
  shorter_session: "Short on time? We can shorten your session so it fits.",
  adjust_plan: "Want to adjust your plan so it fits your week better?",
};
const LINES = ["Moving a little is a lovely way to care for yourself.", "Rest belongs here too.", "Go at your own pace today.", "You are welcome exactly as you are."];
const ALLERGENS = ["peanut", "tree_nut", "milk", "egg", "soy", "wheat", "fish", "shellfish", "sesame"];
const EQUIPMENT = ["dumbbells", "mat", "resistance band", "barbell"];
const AREAS = ["full_body", "legs", "chest", "back", "shoulders", "arms", "core"];

let token = sessionStorage.getItem("token");
let companion = "pip";
let onboarding = false;
let flash = "";
let turn = 0;

const THEMES = { pip: "Warm sand", bao: "Petal rose", luna: "Soft lilac", kiko: "Honey oat", rumi: "Apricot clay", dodo: "Garden sage" };
const ICONS = {
  log: "M5 4h14v16H5zm4 5h6m-6 4h6m-6 4h3",
  chat: "M4 5h16v11H9l-5 4z",
  home: "m3 10 9-7 9 7v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Zm6 11v-7h6v7",
  plan: "M4 5h16a1 1 0 0 1 1 1v14H3V6a1 1 0 0 1 1-1Zm-1 4h18M8 3v4m8-4v4m-8 7h2m4 0h2",
  recipes: "M3 12h18a8 8 0 0 1-6 8H9a8 8 0 0 1-6-8Zm6 8v1h6v-1M8 8c-2-2 2-3 0-5m4 5c-2-2 2-3 0-5m4 5c-2-2 2-3 0-5",
  reminders: "M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9m-8 12a2 2 0 0 0 4 0",
  profile: "M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21v-2a5 5 0 0 1 5-5h6a5 5 0 0 1 5 5v2",
  heart: "M20.8 4.6a5.5 5.5 0 0 0-7.8 0l-1 1-1-1a5.5 5.5 0 0 0-7.8 7.8l1 1L12 21l7.8-7.6 1-1a5.5 5.5 0 0 0 0-7.8Z",
  spark: "M12 2c0 6-4 10-10 10 6 0 10 4 10 10 0-6 4-10 10-10-6 0-10-4-10-10Z",
  dumbbell: "m6 6 12 12M3 8l5-5M2 5l3-3m11 19 5-5m-2 6 3-3",
};

// ---------- helpers ----------
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node) node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}
function icon(name, className = "") {
  const picture = svg("svg", { viewBox: "0 0 24 24", class: `icon ${className}`, "aria-hidden": "true" });
  picture.append(svg("path", { d: ICONS[name] }));
  return picture;
}
// The companion also picks the light colour theme.
function setTheming(id) {
  document.documentElement.dataset.companion = id;
  localStorage.setItem("companion", id);
}
function heading(name, text, sub) {
  return el("div", { className: "heading" }, el("span", { className: `badge ${name}` }, icon(name)), el("div", {}, el("h2", { textContent: text }), sub && note(sub)));
}
// Companion with halo rings and floating icons around it.
function halo(...children) {
  return el("div", { className: "stage" }, el("span", { className: "ring" }), el("span", { className: "ring dashed" }),
    icon("dumbbell", "deco one"), icon("heart", "deco two"), icon("spark", "deco three"), icon("spark", "deco four"), ...children);
}
const card = (...children) => el("section", { className: "card" }, ...children);
const button = (text, onclick, className = "btn") => el("button", { type: "button", className, textContent: text, onclick });
const link = (text, href, className = "btn") => el("a", { href, className, textContent: text });
const outside = (text, href, className = "btn ghost") => el("a", { href, className, textContent: text, target: "_blank", rel: "noopener noreferrer" });
const title = (text) => el("h1", { textContent: text });
const note = (text) => el("p", { className: "muted", textContent: text });
const nice = (text) => (text.charAt(0).toUpperCase() + text.slice(1)).replaceAll("_", " ");
const say = (text) => { message.textContent = text; };
const localDate = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

class ApiError extends Error {
  constructor(status, text) { super(text); this.status = status; }
}
async function api(path, { method = "GET", body, form } = {}) {
  const options = { method, headers: {} };
  if (token) options.headers.Authorization = `Bearer ${token}`;
  if (body) { options.headers["Content-Type"] = "application/json"; options.body = JSON.stringify(body); }
  if (form) options.body = new URLSearchParams(form);
  let response;
  try { response = await fetch(path, options); } catch { throw new ApiError(0, OFFLINE); }
  const data = await response.json().catch(() => null);
  if (response.ok) return data;
  if (response.status === 401 && path !== "/auth/login") {
    logout("Your session ended. Please log in again.");
  }
  const detail = data && typeof data.detail === "string" ? data.detail : "Something went wrong. Please try again.";
  throw new ApiError(response.status, detail);
}
// Run an action once, showing any error.
async function attempt(control, action) {
  if (control) control.disabled = true;
  say("");
  try { await action(); } catch (error) { if (token || location.hash.startsWith("#/login") || location.hash.startsWith("#/signup")) say(error.message); }
  if (control) control.disabled = false;
}
function logout(text = "") {
  token = null;
  companion = "pip";
  onboarding = false;
  sessionStorage.removeItem("token");
  flash = text;
  if (location.hash === "#/login") render(); else location.hash = "#/login";
}

// Shows <id>-<pose>.webp, falls back to idle, then to the first letter.
function mascot(id, pose = "idle", onPose) {
  const names = [...new Set([`${id}-${pose}.webp`, `${id}-idle.webp`])];
  const image = el("img", { className: "mascot", alt: COMPANIONS[id][0], draggable: false });
  let index = 0;
  image.addEventListener("error", () => {
    index += 1;
    if (index < names.length) image.src = `img/${names[index]}`;
    else image.replaceWith(el("span", { className: "fallback", textContent: COMPANIONS[id][0][0] }));
  });
  if (onPose) image.addEventListener("load", () => onPose(index === 0));
  image.src = `img/${names[0]}`;
  return image;
}

function svg(tag, attributes) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}
function plate(name) {
  const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  const photo = el("img", { className: "dish", alt: name, loading: "lazy" });
  photo.addEventListener("error", () => photo.replaceWith(drawing(name)));
  photo.src = `img/recipes/${slug}.webp`;
  return photo;
}
function drawing(name) {
  const lower = name.toLowerCase();
  const food = [["palak", "#3f7d4a"], ["idli", "#fffaf0"], ["peanut", "#c48a4a"], ["chutney", "#c48a4a"], ["paneer", "#f2b25c"], ["egg", "#e9a23b"], ["fish", "#d4693a"], ["prawn", "#f08a6c"], ["rice", "#f3d37a"], ["biryani", "#e8a93f"], ["pulao", "#e9c66b"], ["mutton", "#8e3b28"], ["chicken", "#b95b32"], ["rajma", "#8c3a35"], ["chana", "#b9602f"]]
    .find(([word]) => lower.includes(word));
  const colour = food ? food[1] : "#eeb351";
  const picture = svg("svg", { viewBox: "0 0 220 130", class: "plate", role: "img", "aria-label": `Illustration for ${name}` });
  picture.append(
    svg("ellipse", { cx: 110, cy: 70, rx: 92, ry: 55, fill: "#cbbcf5" }),
    svg("ellipse", { cx: 110, cy: 65, rx: 90, ry: 52, fill: "#eee7ff" }),
    svg("ellipse", { cx: 110, cy: 65, rx: 66, ry: 36, fill: colour }),
  );
  for (let i = 0; i < 14; i += 1) {
    const x = 68 + ((i * 37) % 85);
    const y = 45 + ((i * 23) % 40);
    picture.append(svg("ellipse", { cx: x, cy: y, rx: 6, ry: 3.5, fill: i % 4 === 0 ? "#4d8b4f" : "#fff1c2", transform: `rotate(${i * 41} ${x} ${y})` }));
  }
  return picture;
}

// ---------- login and signup ----------
function field(text, name, type, extra = {}) {
  return el("label", {}, text, el("input", { name, type, required: true, ...extra }));
}
function select(text, name, values) {
  return el("label", {}, text, el("select", { name }, ...values.map(([value, shown]) => el("option", { value, textContent: shown }))));
}
async function authScreen(signup) {
  const stage = el("div", { className: "hero two" });
  const lead = el("div", { className: "lead" });
  const show = (pose) => {
    lead.classList.remove("has-cover");
    const jacks = pose === "exercise" && !matchMedia("(prefers-reduced-motion: reduce)").matches;
    lead.classList.toggle("jacks", jacks);
    if (jacks) lead.replaceChildren(mascot("pip", "jj1"), mascot("pip", "jj2"));
    else lead.replaceChildren(mascot("pip", pose, (found) => { if (found && pose === "cover") lead.classList.add("has-cover"); }));
  };
  const rest = signup ? "idle" : "exercise";
  show(rest);
  const squad = el("div", { className: "squad" }, ...["bao", "luna", "kiko", "rumi", "dodo"].map((id) => el("div", {}, mascot(id))));
  const password = el("input", { name: "password", type: "password", required: true, minLength: 10, maxLength: 128, autocomplete: signup ? "new-password" : "current-password" });
  password.addEventListener("focus", () => { stage.classList.add("covering"); show("cover"); });
  password.addEventListener("blur", () => { stage.classList.remove("covering"); show(rest); });
  const reveal = button("Show password", () => {
    const hidden = password.type === "password";
    password.type = hidden ? "text" : "password";
    reveal.textContent = hidden ? "Hide password" : "Show password";
  }, "btn ghost");
  const submit = el("button", { type: "submit", className: "btn", textContent: signup ? "Create account" : "Log in" });
  const form = el("form", {},
    field("Email", "email", "email", { autocomplete: "email", maxLength: 254 }),
    el("label", {}, "Password (10 to 128 characters)", password), reveal,
    signup && field("Date of birth", "date_of_birth", "date", { max: localDate() }),
    signup && select("Fitness level", "fitness_level", [["beginner", "Beginner"], ["intermediate", "Intermediate"], ["advanced", "Advanced"]]),
    signup && select("Goal", "goal", [["general_exercise", "General exercise"], ["lose_weight", "Lose weight"], ["gain_weight", "Gain weight"]]),
    signup && select("Diet", "diet_type", [["veg", "Veg"], ["non_veg", "Non-veg"]]),
    submit,
  );
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    attempt(submit, async () => {
      const values = Object.fromEntries(new FormData(form));
      if (signup) await api("/auth/signup", { method: "POST", body: values });
      const result = await api("/auth/login", { method: "POST", form: { username: values.email, password: values.password } });
      token = result.access_token;
      sessionStorage.setItem("token", token);
      password.blur();
      stage.classList.add("cheering");
      show("cheer");
      const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
      await new Promise((done) => setTimeout(done, reduced ? 0 : 1200));
      const allergies = await api("/me/allergies");
      onboarding = signup || !allergies.confirmed;
      location.hash = onboarding ? "#/avatar" : "#/home";
    });
  });
  stage.append(
    halo(el("div", { className: "cast" }, lead, squad)),
    card(title(signup ? "Let's meet your companion" : "Welcome back!"), form,
      el("p", {}, link(signup ? "Have an account? Log in" : "New here? Sign up", signup ? "#/login" : "#/signup", ""))),
  );
  return [stage];
}

// ---------- onboarding ----------
async function avatarScreen() {
  const [options, current] = await Promise.all([api("/avatars/options"), api("/me/avatar")]);
  companion = current.companion;
  const cards = options.companion.map((id) => {
    const [name, vibe, tags] = COMPANIONS[id];
    return el("label", { className: "card choice", "data-theme-of": id }, mascot(id), el("h2", { textContent: name }), el("span", { textContent: vibe }), el("span", { className: "muted", textContent: tags }), el("strong", { className: "palette", textContent: THEMES[id] }), el("input", { type: "radio", name: "companion", value: id, checked: id === companion }));
  });
  const save = el("button", { type: "submit", className: "btn", textContent: "Save companion" });
  const form = el("form", {}, el("div", { className: "grid companions" }, ...cards), save);
  setTheming(companion);
  form.addEventListener("change", (event) => setTheming(event.target.value));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    attempt(save, async () => {
      const result = await api("/me/avatar", { method: "PUT", body: { companion: new FormData(form).get("companion") } });
      companion = result.companion;
      location.hash = onboarding ? "#/allergies" : "#/profile";
    });
  });
  return [title("Choose your companion"), form];
}
async function choiceScreen(kind) {
  const isAllergy = kind === "allergies";
  const saved = await api(`/me/${kind}`);
  const chosen = isAllergy ? saved.allergens : saved.equipment;
  const box = (value, text, checked) => el("label", { className: "check" }, el("input", { type: "checkbox", value, checked }), text);
  const items = (isAllergy ? ALLERGENS : EQUIPMENT).map((value) => box(value, nice(value), chosen.includes(value)));
  const none = box("", isAllergy ? "I have no allergies" : "I have no equipment", isAllergy ? saved.confirmed && !chosen.length : false);
  const save = el("button", { type: "submit", className: "btn", textContent: "Continue" });
  const form = el("form", {}, el("div", { className: "grid" }, ...items, none), save);
  const inputs = () => [...form.querySelectorAll("input")];
  const update = () => { save.disabled = !inputs().some((input) => input.checked); };
  form.addEventListener("change", (event) => {
    if (event.target.checked) {
      for (const input of inputs()) {
        if (event.target.value === "" ? input.value !== "" : input.value === "") input.checked = false;
      }
    }
    update();
  });
  update();
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    attempt(save, async () => {
      const values = inputs().filter((input) => input.checked && input.value).map((input) => input.value);
      await api(`/me/${kind}`, { method: "PUT", body: isAllergy ? { allergens: values } : { equipment: values } });
      if (!onboarding) location.hash = "#/profile";
      else if (isAllergy) location.hash = "#/equipment";
      else { onboarding = false; location.hash = "#/home"; }
    });
  });
  return [title(isAllergy ? "Your allergies" : "Your equipment"), card(isAllergy && note("We use this to keep your recipes safe."), form)];
}

// ---------- home, plan, session ----------
async function homeScreen() {
  const [avatar, sessions] = await Promise.all([api("/me/avatar"), api("/sessions")]);
  companion = avatar.companion;
  const hour = new Date().getHours();
  const greeting = hour < 12 ? "Good morning!" : hour < 17 ? "Good afternoon!" : "Good evening!";
  const today = sessions.find((s) => s.planned_date === localDate());
  const open = today || sessions.find((s) => s.status !== "completed" && s.planned_date < localDate());
  let nudge = "";
  if (open) nudge = ACTIONS[(await api(`/sessions/${open.session_id}/next-action`)).action] || "";
  setTheming(companion);
  const monday = new Date();
  monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
  const week = Array.from({ length: 7 }, (_, i) => {
    const day = new Date(monday);
    day.setDate(monday.getDate() + i);
    const key = localDate(day);
    const found = sessions.filter((x) => x.planned_date === key);
    const now = localDate();
    const state = found.some((x) => x.status === "completed") ? "done"
      : key === now ? "today" : key > now ? "future" : found.length ? "missed" : "rest";
    const label = { done: "completed", today: "today", future: found.length ? "planned" : "coming up", missed: "missed", rest: "rest day" }[state];
    return el("div", { className: "day" }, el("span", { textContent: day.toLocaleDateString("en-US", { weekday: "short" }).slice(0, 2) }),
      el("span", { className: `dot ${state}${key === now ? " now" : ""}`, textContent: { done: "✓", missed: "✕", rest: "–" }[state] || "•", role: "img", "aria-label": `${key}: ${label}` }));
  });
  const goPlan = () => link(open ? "Open session" : "Make a plan", open ? `#/session/${open.session_id}` : "#/plan");
  return [
    el("section", { className: "banner" },
      el("div", {}, el("span", { className: "chip", textContent: new Date().toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" }) }),
        title(greeting), el("p", { className: "big", textContent: "Let's move with kindness." }), note(LINES[new Date().getDate() % LINES.length]), goPlan()),
      halo(el("div", { className: "float" }, mascot(companion)), link(`${COMPANIONS[companion][0]}, your companion ›`, "#/avatar", "chip change"))),
    el("div", { className: "two" },
      card(heading("dumbbell", "Today's plan", "A little time just for you"), el("p", { textContent: today ? `${today.duration} minutes · ${nice(today.status)}` : "Nothing planned yet. That is okay." }), nudge && el("p", { textContent: nudge }), goPlan()),
      card(heading("plan", "Your week", "A gentle look at what's ahead"), el("div", { className: "week" }, ...week), note("✓ done · ✕ missed · – rest"))),
    card(heading("recipes", "Find something nourishing", "Indian recipes that fit your choices."), link("Explore recipes", "#/recipes", "btn ghost")),
    sessions.length > 0 && card(heading("spark", "Recent sessions"), el("div", { className: "row" }, ...sessions.slice(0, 7).map((x) => link(`${x.planned_date}${x.status === "completed" ? " ✓" : ""}`, `#/session/${x.session_id}`, "btn ghost")))),
  ];
}
async function planScreen() {
  const area = el("select", {}, ...AREAS.map((value) => el("option", { value, textContent: nice(value) })));
  const minutes = el("input", { type: "number", min: 10, max: 90, step: 5, value: 20, required: true });
  const output = el("div", { "aria-live": "polite" });
  const preview = el("button", { type: "submit", className: "btn", textContent: "Preview plan" });
  const form = el("form", {}, el("label", {}, "Body area", area), el("label", {}, "Minutes (10 to 90)", minutes), preview);
  const clear = () => output.replaceChildren();
  area.addEventListener("change", clear);
  minutes.addEventListener("input", clear);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    attempt(preview, async () => {
      const plan = await api("/plans/preview", { method: "POST", body: { area: area.value, minutes_available: Number(minutes.value) } });
      const date = el("input", { type: "date", value: localDate(), min: localDate() });
      const save = button("Save to my day", () => attempt(save, async () => {
        const exercises = plan.exercises.map((x) => ({ exercise_id: x.exercise_id, planned_minutes: x.planned_minutes }));
        const result = await api("/sessions", { method: "POST", body: { planned_date: date.value, exercises } });
        location.hash = `#/session/${result.session_id}`;
      }));
      output.replaceChildren(card(
        plan.message && el("p", { textContent: plan.message }),
        el("ol", {}, ...plan.exercises.map((x) => el("li", { textContent: `${x.name} · ${x.planned_minutes} min` }))),
        plan.exercises.length > 0 && el("div", { className: "stack" }, el("label", {}, "Date", date), save),
      ));
    });
  });
  return [title("Make a little time to move"), el("div", { className: "two" }, card(form), output)];
}
async function sessionScreen(id) {
  const [session, versions, avatar] = await Promise.all([api(`/sessions/${id}`), api(`/sessions/${id}/versions`), api("/me/avatar")]);
  companion = avatar.companion;
  const done = session.status === "completed";
  let locked = done || session.exercises.some((x) => x.completed);
  const changers = [];
  const coach = makeCoach(mascot(companion));
  const first = session.exercises.find((x) => !x.completed) || session.exercises[0];
  if (first) coach.play(first.name, first.planned_minutes, false);
  const rows = session.exercises.map((x) => {
    const status = el("span", { className: "muted", textContent: x.completed ? "Done ✨" : "" });
    const send = (control, outcome) => attempt(control, async () => {
      await api(`/sessions/${id}/exercises/${x.exercise_id}/feedback`, { method: "POST", body: { outcome } });
      status.textContent = outcome === "completed" ? "Done ✨" : "Skipped";
      locked = true;
      for (const changer of changers) changer.disabled = true;
      say(outcome === "completed" ? "Lovely work!" : "No problem, it happens.");
    });
    const yes = button("Done", () => send(yes, "completed"));
    const no = button("Skip", () => send(no, "skipped"), "btn ghost");
    return card(el("h2", { textContent: x.name }), note(`${x.planned_minutes} min`), el("div", { className: "row" }, button("Do it with me", () => {
      coach.play(x.name, x.planned_minutes, true);
      coach.node.scrollIntoView({ block: "start" });
    }, "btn ghost"), !done && yes, !done && no, status));
  });
  const change = (text, action) => {
    const control = button(text, () => attempt(control, async () => { await action(); await render(); }), "btn ghost");
    control.disabled = locked;
    changers.push(control);
    return control;
  };
  const shorter = change("Make it shorter", () => api(`/sessions/${id}`, { method: "PUT", body: { exercises: session.exercises.map((x) => ({ exercise_id: x.exercise_id, planned_minutes: Math.max(1, Math.round(x.planned_minutes * 0.7)) })) } }));
  const finish = button("Finish session", () => attempt(finish, async () => {
    await api(`/sessions/${id}/complete`, { method: "POST" });
    view.replaceChildren(card(el("div", { className: "cheering" }, mascot(companion, "cheer")), title("You made time for yourself!"), note("That is worth celebrating."), link("Back home", "#/home")));
    view.focus();
  }));
  const history = card(el("h2", { textContent: "Version history" }), ...versions.map((v) => el("div", { className: "row" },
    el("span", { textContent: `Version ${v.version}: ${v.exercises.reduce((sum, x) => sum + x.planned_minutes, 0)} min` }),
    !done && v.version !== versions[versions.length - 1].version && change("Restore", () => api(`/sessions/${id}/revert/${v.version}`, { method: "POST" })))));
  return [title(`Your session · ${session.planned_date}`), done && card(mascot(companion, "cheer"), note("Completed. Lovely work.")), first && coach.node, ...rows, !done && el("div", { className: "row" }, finish, shorter), history];
}

// ---------- recipes, profile ----------
async function recipesScreen() {
  let recipes;
  try { recipes = await api("/recipes/safe"); } catch (error) {
    if (error.status !== 409) throw error;
    return [title("Recipes"), card(note(error.message), link("Confirm your allergies first", "#/allergies"))];
  }
  if (!recipes.length) return [title("Recipes"), card(note("No dishes match your choices yet."))];
  return [title("Recipes"), el("div", { className: "grid" }, ...recipes.map((r) => card(plate(r.dish_name), el("h2", { textContent: r.dish_name }),
    el("p", {}, el("span", { className: r.diet_type === "veg" ? "veg" : "nonveg" }), `${r.diet_type === "veg" ? "Veg" : "Non-veg"}${r.cost === null ? "" : ` · about ₹${r.cost}`}`),
    link("View recipe", `#/recipe/${r.recipe_id}`))))];
}
async function recipeScreen(id) {
  const r = await api(`/recipes/${id}`);
  const detail = RECIPES[r.slug];
  const facts = [r.diet_type === "veg" ? "Veg" : "Non-veg", detail && `${detail[0]} min`, detail && "serves 2", r.cost !== null && `about ₹${r.cost}`].filter(Boolean).join(" · ");
  const list = (tag, text) => el(tag, { className: "recipe-list" }, ...text.split("|").map((line) => el("li", { textContent: line })));
  return [title(r.dish_name),
    card(plate(r.dish_name), note(facts),
      el("p", { textContent: r.allergens.length ? `Contains: ${r.allergens.map(nice).join(", ")}` : "No listed allergens." }),
      note("Check packet labels, including masalas and sauces, for your allergens.")),
    detail ? el("div", { className: "two" }, card(el("h2", { textContent: "Ingredients" }), list("ul", detail[1])), card(el("h2", { textContent: "Method" }), list("ol", detail[2])))
      : card(el("p", { textContent: r.steps })),
    NUTRITION[r.slug] && nutritionCard(r, NUTRITION[r.slug]),
    card(el("h2", { textContent: "Watch or order" }),
      el("div", { className: "row" },
        outside("Watch on YouTube", `https://www.youtube.com/results?search_query=${encodeURIComponent(`${r.dish_name} recipe`)}`),
        outside("Find on Swiggy", `https://www.swiggy.com/search?query=${encodeURIComponent(r.dish_name)}`)),
      note("These open search results. Videos and restaurant dishes are not checked for your allergens, so confirm ingredients before you cook or order.")),
    link("All recipes", "#/recipes", "btn ghost")];
}
function nutritionCard(recipe, [kcal, protein, carbs, fat, fibre]) {
  const rows = [["Calories", `${kcal} kcal`], ["Protein", `${protein} g`], ["Carbs", `${carbs} g`], ["Fat", `${fat} g`], ["Fibre", `${fibre} g`]];
  const add = button("Add 1 serving to today", () => attempt(add, async () => {
    await api("/me/food", { method: "POST", body: { day: localDate(), item: recipe.dish_name, calories: kcal } });
    say("Added to your log.");
  }), "btn ghost");
  return card(el("h2", { textContent: "Nutrition per serving" }),
    el("table", { className: "facts" }, el("tbody", {}, ...rows.map(([name, value]) => el("tr", {}, el("th", { scope: "row", textContent: name }), el("td", { textContent: value }))))),
    note("Rough estimates, not lab tested. Your portions will differ."), add);
}
async function logScreen() {
  const [food, body] = await Promise.all([api(`/me/food?day=${localDate()}`), api("/me/body")]);
  const what = field("What did you eat?", "food", "text", { maxLength: 80 });
  const calories = field("Calories (kcal)", "calories", "number", { min: 1, max: 3000 });
  const addButton = el("button", { type: "submit", className: "btn", textContent: "Add" });
  const foodForm = el("form", {}, what, calories, addButton);
  foodForm.addEventListener("submit", (event) => {
    event.preventDefault();
    attempt(addButton, async () => {
      await api("/me/food", { method: "POST", body: { day: localDate(), item: foodForm.elements.food.value, calories: Number(foodForm.elements.calories.value) } });
      await render();
    });
  });
  const last = body[0];
  const weight = field("Weight (kg)", "weight", "number", { min: 30, max: 250, step: 0.1, value: last ? last.weight_kg : "" });
  const height = field("Height (cm)", "height", "number", { min: 120, max: 230, value: last ? last.height_cm : "" });
  const saveButton = el("button", { type: "submit", className: "btn", textContent: "Save" });
  const bodyForm = el("form", {}, weight, height, saveButton);
  bodyForm.addEventListener("submit", (event) => {
    event.preventDefault();
    attempt(saveButton, async () => {
      await api("/me/body", { method: "PUT", body: { day: localDate(), weight_kg: Number(bodyForm.elements.weight.value), height_cm: Number(bodyForm.elements.height.value) } });
      await render();
    });
  });
  const rows = food.entries.map((entry) => {
    const remove = button("Remove", () => attempt(remove, async () => { await api(`/me/food/${entry.food_log_id}`, { method: "DELETE" }); await render(); }), "btn ghost");
    return el("div", { className: "row entry" }, el("span", { textContent: `${entry.item} · ${entry.calories} kcal` }), remove);
  });
  return [title("Your log"),
    el("div", { className: "two" },
      card(el("h2", { textContent: `Today · ${food.total} kcal` }), ...(rows.length ? rows : [note("Nothing logged yet.")]), foodForm),
      card(el("h2", { textContent: "Last 7 days" }), ...(food.week.length ? food.week.map((d) => el("p", { textContent: `${d.day} · ${d.total} kcal` })) : [note("Your week will show here.")]))),
    card(el("h2", { textContent: "Height and weight" }), bodyForm, ...body.map((b) => el("p", { className: "muted", textContent: `${b.day} · ${b.weight_kg} kg · ${b.height_cm} cm` })))];
}
async function chatScreen() {
  const start = await api(`/chat?day=${localDate()}`);
  const talk = el("div", { className: "talk", role: "log", "aria-live": "polite" });
  const bubble = (text, who) => { const node = el("p", { className: `bubble ${who}`, textContent: text }); talk.append(node); return node; };
  for (const message of start.messages) bubble(message, "bot");
  const input = el("input", { type: "text", maxLength: 500, required: true, placeholder: "Ask about exercises or your log", "aria-label": "Your message" });
  const send = el("button", { type: "submit", className: "btn", textContent: "Send" });
  const form = el("form", {}, input, send);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const message = input.value.trim();
    if (!message) return;
    attempt(send, async () => {
      bubble(message, "me");
      input.value = "";
      const answer = await api("/chat", { method: "POST", body: { day: localDate(), message } });
      bubble(answer.reply, "bot").scrollIntoView({ block: "nearest" });
    });
  });
  return [title(`Ask ${COMPANIONS[companion][0]}`), note("A simple built-in helper, not a doctor or a live AI. Chats are not saved."), card(talk, form)];
}
async function profileScreen() {
  const [me, settings] = await Promise.all([api("/me"), api("/me/settings")]);
  const days = el("input", { type: "number", min: 1, max: 14, value: settings.missed_threshold_days, required: true });
  const enabled = el("input", { type: "checkbox", checked: settings.reminders_enabled });
  const save = el("button", { type: "submit", className: "btn", textContent: "Save settings" });
  const form = el("form", {}, el("label", {}, "Days late before a shorter session is offered", days), el("label", { className: "check" }, enabled, "Email me workout reminders"), save);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    attempt(save, async () => {
      await api("/me/settings", { method: "PUT", body: { missed_threshold_days: Number(days.value), reminders_enabled: enabled.checked } });
      say("Settings saved.");
    });
  });
  return [title("Your profile"),
    card(note(`${nice(me.fitness_level)} · ${nice(me.goal)} · ${nice(me.diet_type)}`), el("div", { className: "row" }, link("Companion", "#/avatar"), link("Allergies", "#/allergies"), link("Equipment", "#/equipment"))),
    card(form), button("Log out", () => logout(), "btn ghost")];
}

// ---------- router ----------
const SCREENS = {
  login: () => authScreen(false), signup: () => authScreen(true), avatar: avatarScreen,
  allergies: () => choiceScreen("allergies"), equipment: () => choiceScreen("equipment"),
  home: homeScreen, plan: planScreen, session: sessionScreen, recipes: recipesScreen,
  recipe: recipeScreen, log: logScreen, chat: chatScreen, profile: profileScreen,
};
function drawNav(name) {
  const links = ["home", "plan", "recipes", "log", "chat", "profile"].map((page) => {
    const item = el("a", { href: `#/${page}` }, icon(page), el("span", { textContent: nice(page) }));
    if (page === name || (page === "plan" && name === "session") || (page === "recipes" && name === "recipe")) item.setAttribute("aria-current", "page");
    return item;
  });
  nav.replaceChildren(
    el("div", { className: "side brand" }, "Fitness", el("span", { textContent: "AI" }), el("small", { textContent: "Move with kindness" })),
    ...links,
    el("div", { className: "side pal" }, mascot(companion), el("strong", { textContent: `${COMPANIONS[companion][0]}, your pal` }), link("Change companion", "#/avatar", "")),
  );
}
async function render() {
  const current = ++turn;
  let [name, id] = location.hash.slice(2).split("/");
  if (!SCREENS[name]) name = token ? "home" : "login";
  const open = name === "login" || name === "signup";
  if (!open && !token) { location.hash = "#/login"; return; }
  nav.hidden = open || onboarding;
  document.body.classList.toggle("has-nav", !nav.hidden);
  if (open) setTheming(COMPANIONS[localStorage.getItem("companion")] ? localStorage.getItem("companion") : "pip");
  else {
    // Restore the saved companion colours, loading them once after a refresh.
    try { companion = (await api("/me/avatar")).companion; } catch { /* the screen reports errors */ }
    if (current !== turn) return;
    setTheming(companion);
  }
  drawNav(name);
  say(flash);
  flash = "";
  view.replaceChildren(note("Loading…"));
  try {
    const content = await SCREENS[name](id);
    if (current !== turn) return;
    view.replaceChildren(...content.filter(Boolean));
  } catch (error) {
    if (current !== turn) return;
    say(error.message);
    view.replaceChildren(card(button("Try again", () => render())));
  }
}

const themeButton = document.getElementById("theme");
function setTheme(dark) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  themeButton.textContent = dark ? "Light mode" : "Dark mode";
}
setTheme(matchMedia("(prefers-color-scheme: dark)").matches);
themeButton.addEventListener("click", () => setTheme(document.documentElement.dataset.theme !== "dark"));
window.addEventListener("hashchange", () => { render(); view.focus({ preventScroll: true }); window.scrollTo(0, 0); });
render();
