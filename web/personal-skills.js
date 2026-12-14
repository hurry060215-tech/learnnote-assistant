// A personal skill is an editable question for one existing LN handler.
// The browser never treats Markdown as code or as a privileged model message.
const PREFIX = "learnnote.personal-skill.v1.";
const HANDLERS = new Set(["note.qa", "note.summary", "study.quiz", "general.chat", "library.search"]);
const validSlug = name => /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(name) && name.length <= 64;

function validate(card) {
  if (!validSlug(card.slug) || !HANDLERS.has(card.id) || !card.name.trim() ||
      card.name.length > 60 || /[\r\n]/.test(card.name) ||
      !card.example.trim() || card.example.length > 1000) {
    throw new Error("请填写 60 字以内的名称和 1,000 字以内的提问。");
  }
  return card;
}

export function skillMarkdown(card) {
  validate(card);
  return [
    "---", "name: " + card.slug, "description: " + JSON.stringify(card.name),
    "metadata:", "  learnnote-route: " + card.id, "---", "", card.example.trim(), "",
  ].join("\n");
}

export function parseSkillMarkdown(markdown) {
  const text = markdown.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
  const end = text.indexOf("\n---\n", 4);
  if (!text.startsWith("---\n") || end < 0) throw new Error("请使用包含 name 和 description 的 SKILL.md 文件。");
  const fields = new Map();
  for (const line of text.slice(4, end).split("\n")) {
    if (!line.trim() || line === "metadata:") continue;
    const match = /^(name|description|  learnnote-route):[ \t]+(.+)$/.exec(line);
    if (!match || fields.has(match[1])) throw new Error("只支持单行名称、描述和可选的 LearnNote 处理方式。");
    const value = match[2].trim();
    fields.set(match[1], value.startsWith('"') ? JSON.parse(value) : value);
  }
  const slug = fields.get("name"), name = fields.get("description");
  if (typeof slug !== "string" || !validSlug(slug) || typeof name !== "string") {
    throw new Error("技能文件需要有效的英文标识和简短描述。");
  }
  return validate({ slug, name, example: text.slice(end + 5).trim(), id: fields.get("  learnnote-route") || "note.qa" });
}

export function savedSkills(storage) {
  const items = [];
  for (let i = 0; i < storage.length; ++i) {
    const key = storage.key(i);
    if (!key?.startsWith(PREFIX)) continue;
    try {
      const saved = storage.getItem(key);
      const card = parseSkillMarkdown(saved);
      if (key === PREFIX + card.slug) items.push({ ...card, saved });
    } catch { /* An unreadable entry must not hide other skills. */ }
  }
  return items.sort((a, b) => a.name.localeCompare(b.name, "zh-CN"));
}

export function savePersonalSkill(storage, card, previous = null) {
  const text = skillMarkdown(card);
  const key = PREFIX + card.slug;
  if (storage.getItem(key) !== previous) throw new Error("这个技能已在其他窗口变更，请重新打开技能库。");
  storage.setItem(key, text);
}

export function personalEditor({ card, skills, refresh }) {
  const dialog = document.createElement("dialog");
  dialog.className = "personal-skill-editor";
  dialog.setAttribute("aria-labelledby", "editSkillTitle");
  dialog.innerHTML = `
    <form>
      <header><h2 id="editSkillTitle">${card ? "编辑技能" : "新建技能"}</h2><button type="button" aria-label="关闭">×</button></header>
      <label>名称<input required name="title" maxlength="60" placeholder="例如，复盘一堂课"></label>
      <label>处理方式<select name="route"></select></label>
      <label>提问<textarea name="example" required rows="6" maxlength="1000" placeholder="用三个问题，帮我回想这节课的重点。"></textarea></label>
      <p>模板保存在当前浏览器。使用时可以修改提问，点击发送后才会处理。</p>
      <p role="status"></p>
      <footer><button type="button" data-import>导入 SKILL.md</button><button class="primary">保存技能</button></footer>
      <input type="file" hidden accept=".md,text/markdown">
    </form>`;
  const form = dialog.querySelector("form");
  const { title, route, example } = form.elements;
  const status = dialog.querySelector('[role="status"]');
  const file = dialog.querySelector('[type="file"]');
  const slug = card?.slug || "study-" + crypto.randomUUID();
  for (const skill of skills) {
    if (HANDLERS.has(skill.id)) route.add(new Option(skill.name, skill.id));
  }
  function fill(values) {
    title.value = values.name;
    route.value = values.id;
    example.value = values.example;
  }
  if (card) fill(card);
  else route.value = "note.qa";
  const snapshot = () => JSON.stringify([title.value, route.value, example.value]);
  const original = snapshot();
  function discard() {
    return snapshot() === original || confirm("放弃还没保存的技能修改？");
  }
  dialog.oncancel = event => { if (!discard()) event.preventDefault(); };
  dialog.querySelector("header button").onclick = () => { if (discard()) dialog.close(); };
  dialog.querySelector("[data-import]").onclick = () => file.click();
  file.onchange = async () => {
    const chosen = file.files[0];
    if (!chosen) return;
    file.value = "";
    try {
      if (chosen.size > 8192) throw new Error("请使用不超过 8 KiB 的纯文字技能文件。");
      const previous = snapshot();
      const values = parseSkillMarkdown(await chosen.text());
      if (!dialog.open || snapshot() !== previous || !discard()) return;
      fill(values);
      status.textContent = "已载入提问，请核对处理方式和内容后保存。";
    } catch (error) {
      status.textContent = error instanceof SyntaxError ? "请检查文件中的引号和换行。" : error.message;
    }
  };
  form.onsubmit = event => {
    event.preventDefault();
    try {
      savePersonalSkill(localStorage, {
        slug, id: route.value, name: title.value.trim(), example: example.value.trim(),
      }, card?.saved ?? null);
      dialog.close();
      refresh(slug);
    } catch (error) {
      status.textContent = error instanceof DOMException ? "浏览器存储不可用，请保留输入并稍后再试。" : error.message;
    }
  };
  if (card) {
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "删除技能";
    remove.onclick = () => {
      if (!confirm("删除这个个人技能？已保存的问答会保留。")) return;
      try {
        const key = PREFIX + slug;
        if (localStorage.getItem(key) !== card.saved) throw new Error();
        localStorage.removeItem(key);
        dialog.close();
        refresh();
      } catch { status.textContent = "删除失败，请重新打开技能库再试。"; }
    };
    form.querySelector("footer").prepend(remove);
  }
  document.body.append(dialog);
  dialog.onclose = () => dialog.remove();
  dialog.showModal();
  title.focus();
}

export function exportSkill(card) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([skillMarkdown(card)], { type: "text/markdown;charset=utf-8" }));
  link.download = "SKILL.md";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}
