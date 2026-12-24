// Use a server preview tied to one completed task. No client-selected paths.
export function storageSize(bytes) {
  if (!Number.isSafeInteger(bytes) || bytes < 0) return "";
  if (bytes < 1024) return bytes + " B";
  const i = Math.min(3, Math.floor(Math.log(bytes) / Math.log(1024)));
  return (bytes / 1024 ** i).toFixed(1) + " " + ["B", "KB", "MB", "GB"][i];
}

const names = { audio: "临时转写音频", transcript_cache: "与原文完全相同的字幕缓存" };

export function validPreview(plan) {
  return plan?.can_apply === true && /^[0-9a-f]{64}$/.test(plan.preview_token) &&
    Array.isArray(plan.items) && plan.items.length > 0 && plan.items.length <= 2 &&
    new Set(plan.items.map(item => item?.kind)).size === plan.items.length &&
    plan.items.every(item => item && Object.hasOwn(names, item.kind) && storageSize(item.bytes) && item.bytes > 0) &&
    storageSize(plan.reclaimable_bytes) !== "" &&
    plan.items.reduce((sum, item) => sum + item.bytes, 0) === plan.reclaimable_bytes;
}

export function mountTaskSpace(root, taskId, api, isCurrent) {
  const section = document.createElement("section");
  section.className = "task-space";
  section.innerHTML = `<button type="button" id="checkTemporary">检查临时文件</button>
    <div role="status" class="space-status"></div><ul hidden></ul><div class="tool-actions" hidden>
    <button type="button" id="cancelReclaim">取消</button>
    <button type="button" class="danger" id="confirmReclaim"></button></div>`;
  root.append(section);
  const first = section.querySelector("#checkTemporary"), message = section.querySelector("[role=status]");
  const list = section.querySelector("ul"), buttons = section.querySelector(".tool-actions");
  const confirm = section.querySelector("#confirmReclaim"), cancel = section.querySelector("#cancelReclaim");
  const path = "/api/tasks/" + encodeURIComponent(taskId) + "/storage/";
  const active = () => section.isConnected && isCurrent();
  let token = "", busy = false;

  function clear() {
    token = "";
    list.replaceChildren();
    list.hidden = buttons.hidden = true;
    first.hidden = first.disabled = false;
  }
  cancel.onclick = () => {
    if (busy) return;
    clear();
    message.textContent = "已取消，文件没有变动。";
    first.focus();
  };
  async function perform(apply) {
    if (!active() || busy || (apply && !token)) return;
    const expected = token;
    token = "";
    busy = first.disabled = cancel.disabled = confirm.disabled = true;
    message.textContent = apply ? "正在核对并释放空间…" : "正在检查这份笔记的临时文件…";
    try {
      const plan = await api(path + (apply ? "reclaim" : "preview"), {
        method: "POST", ...(apply ? { body: JSON.stringify({preview_token: expected, confirm: true}) } : {}),
      });
      if (!active()) return;
      clear();
      if (apply) {
        const size = storageSize(plan.reclaimed_bytes);
        message.textContent = (size ? "本次释放 " + size + "。" : "") + plan.message;
      } else if (validPreview(plan)) {
        token = plan.preview_token;
        message.textContent = plan.message;
        for (const item of plan.items) {
          const row = document.createElement("li");
          row.textContent = names[item.kind] + " · " + storageSize(item.bytes);
          list.append(row);
        }
        confirm.textContent = "确认释放 " + storageSize(plan.reclaimable_bytes);
        list.hidden = buttons.hidden = false;
        first.hidden = true;
      } else {
        message.textContent = plan.can_apply === false ? plan.message : "未取得完整的文件清单，请重新检查。";
      }
    } catch (error) {
      if (!active()) return;
      clear();
      message.textContent = error instanceof TypeError
        ? "连接已中断，请重新检查当前可释放的空间。" : error.message;
    } finally {
      busy = first.disabled = cancel.disabled = confirm.disabled = false;
      if (active() && !buttons.hidden) cancel.focus();
      else if (active() && apply) first.focus();
    }
  }
  first.onclick = () => perform(false);
  confirm.onclick = () => perform(true);
}
