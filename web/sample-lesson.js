// Excerpts from the bundled, narrated microclimate lesson. All times are seconds.
const excerpts = [
  [44, "00:44", "路面相差 8°C", "无遮阴处的路面为 42°C，树荫下为 34°C。"],
  [65, "01:05", "空气只相差 1°C", "相近高度的两次空气读数分别是 31°C 和 30°C。"],
  [108, "01:48", "能推断一整天吗？", "每个测点只测了一次。要比较全天的情况，还需要在其他时刻测量。"],
];
const title = "树荫下，气温降低了几度？";
const introduction = "同一天下午两点，两个相邻测点，一组读数记录路面，另一组记录空气。";
const markdown = [
  "# " + title, "LearnNote 示例课程 · 虚构街区的测温记录", introduction,
  ...excerpts.map(([, time, heading, text]) => "## " + heading + "\n\n" + text + "（" + time + "）"),
].join("\n\n");

// Link exact, unchanged example paragraphs. Never reinterpret timestamps in unrelated files.
export function bindSampleSources(article, text) {
  if (text?.trim().replaceAll("\r\n", "\n") !== markdown) return;
  for (const node of article.querySelectorAll("p[data-note-start]")) {
    const row = excerpts.find(([, time, , sentence]) => node.textContent === sentence + "（" + time + "）");
    if (!row || node.querySelector("button")) continue;
    const [start, time, , sentence] = row;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "source-time";
    button.textContent = time;
    button.setAttribute("aria-label", "回看示例课 " + time);
    button.onclick = () => openSampleLesson(null, start);
    node.replaceChildren(sentence + "（", button, "）");
  }
}

export function openSampleLesson(save, start = 44) {
  const dialog = document.createElement("dialog");
  dialog.className = "sample-lesson";
  dialog.setAttribute("aria-labelledby", "sampleTitle");
  dialog.innerHTML = `
    <header><h2 id="sampleTitle">${title}</h2><button type="button" aria-label="关闭示例">×</button></header>
    <div class="sample-body">
      <div>
        <video controls playsinline preload="metadata" aria-label="街区测温示例课，中文配音与字幕"
          src="/web/samples/microclimate.mp4#t=${start}">
          <track kind="metadata" default srclang="zh" src="/web/samples/microclimate.vtt">
        </video>
        <p class="sample-caption"></p>
        <a href="/web/samples/microclimate.vtt" download>下载原始字幕</a>
      </div>
      <div>
        <p>${introduction}</p>
        ${excerpts.map(([start, time, heading, text]) => `
          <section>
            <button type="button" data-lesson-time="${start}" aria-label="回看 ${time} ${heading}">
              <time>${time}</time> ${heading}
            </button>
            <p>${text}</p>
          </section>`).join("")}
        <details><summary>自测 · 为什么两组温差不能混用？</summary>
          <p>温度计测的对象不同。8°C 是路面温差，只有 1°C 是这次测得的气温差。回看 02:14，比较两种测法。</p>
          <button type="button" data-lesson-time="134">回看 02:14</button>
        </details>
      </div>
    </div>
    <footer><span role="status"></span><button class="primary" type="button">保存并阅读笔记</button></footer>`;
  document.body.append(dialog);
  const video = dialog.querySelector("video");
  const caption = dialog.querySelector(".sample-caption");
  const track = video.textTracks[0];
  track.mode = "hidden";
  function sync() {
    // At an exact chapter boundary Chromium can list both adjacent cues.
    const cue = Array.from(track.cues || []).find(c => c.startTime <= video.currentTime && video.currentTime < c.endTime);
    caption.textContent = cue?.text || "";
    for (const button of dialog.querySelectorAll("[data-lesson-time]")) {
      if (cue?.startTime === Number(button.dataset.lessonTime)) button.setAttribute("aria-current", "time");
      else button.removeAttribute("aria-current");
    }
  }
  track.oncuechange = sync;
  video.onloadedmetadata = sync;
  video.onseeked = sync;
  video.onerror = () => { caption.textContent = "示例视频暂时无法播放，可以下载字幕阅读。"; };
  dialog.querySelector("header button").onclick = () => dialog.close();
  for (const button of dialog.querySelectorAll("[data-lesson-time]")) {
    button.onclick = () => {
      video.currentTime = Number(button.dataset.lessonTime);
      video.scrollIntoView({ block: "nearest" });
      video.play().catch(error => {
        if (error.name !== "AbortError") caption.textContent = "请在视频里点播放，或下载字幕。";
      });
    };
  }
  const button = dialog.querySelector("footer button");
  if (!save) button.textContent = "回到笔记";
  button.onclick = async () => {
    if (!save) { dialog.close(); return; }
    const status = dialog.querySelector('[role="status"]');
    button.disabled = true;
    video.pause();
    status.textContent = "正在保存到本机…";
    try {
      await save(new File([markdown], title + ".md", { type: "text/markdown" }), dialog);
    } catch (error) {
      status.textContent = error.message || "暂时无法保存，请重试。";
      button.disabled = false;
    }
  };
  dialog.onclose = () => {
    track.oncuechange = null;
    video.pause();
    dialog.remove();
  };
  dialog.showModal();
}
