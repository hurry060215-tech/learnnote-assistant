"use strict";

// A stand-alone teaching example. No task, storage or network calls.
(() => {
  const plate = document.querySelector(".lesson-plate");
  const canvas = plate.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  const options = [...plate.querySelectorAll("[data-rate]")];
  const output = plate.querySelector("output");
  let rate = Number(options.find(button => button.getAttribute("aria-pressed") === "true").dataset.rate);
  const loss = (u, v) => 2 * u * u + v * v / 2;
  function draw() {
    const { width: w, height: h } = canvas.getBoundingClientRect();
    if (w <= 0 || h <= 0) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 3);
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const style = getComputedStyle(plate);
    const col = token => style.getPropertyValue(token).trim();
    const scale = Math.min(w / 4.8, h / 3.8);
    // Rotate the view only. All updates use the original quadratic coordinates.
    const angle = -.40;
    const point = (u, v) => [
      w * .52 + scale * (v * Math.cos(angle) - u * Math.sin(angle)),
      h * .56 + scale * (v * Math.sin(angle) + u * Math.cos(angle)),
    ];
    const center = point(0, 0);
    for (let n = 23; n > 0; n--) {
      const radius = n * scale * .26;
      ctx.beginPath();
      ctx.ellipse(...center, radius * 2, radius, angle, 0, Math.PI * 2);
      if (n === 9 || n === 4) {
        ctx.fillStyle = col(n === 9 ? "--contour-wash" : "--contour-inner");
        ctx.fill();
      }
      ctx.strokeStyle = col(n % 4 === 0 ? "--contour-major" : "--contour-minor");
      ctx.lineWidth = n % 4 === 0 ? 1.15 : .7;
      ctx.stroke();
    }

    let u = -.8, v = 1.65;
    const startLoss = loss(u, v);
    const nodes = [point(u, v)];
    for (let i = 0; i < 4; i++) {
      u -= rate * 4 * u;
      v -= rate * v;
      nodes.push(point(u, v));
    }
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.beginPath();
    nodes.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
    ctx.strokeStyle = col("--accent");
    ctx.lineWidth = 2.8;
    ctx.stroke();
    for (const [i, [x, y]] of nodes.entries()) {
      ctx.beginPath();
      ctx.arc(x, y, i === 0 ? 5 : 3.5, 0, Math.PI * 2);
      ctx.fillStyle = i === 0 ? col("--paper") : col("--accent");
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.arc(...center, 3.5, 0, Math.PI * 2);
    ctx.fillStyle = col("--ink");
    ctx.fill();
    ctx.font = '16px "Microsoft YaHei", sans-serif';
    const labelX = (text, x) => Math.max(3, Math.min(w - ctx.measureText(text).width - 3, x));
    ctx.fillText("低点", labelX("低点", center[0] - 40), center[1] + 5);
    ctx.fillText("起点", labelX("起点", nodes[0][0] + 10), nodes[0][1] - 6);
    const endLoss = loss(u, v);
    const result = `损失 ${startLoss.toFixed(2)} → ${endLoss.toFixed(2)}`;
    if (output.textContent !== result) output.textContent = result;
    canvas.setAttribute("aria-label", `同一起点，学习率 ${rate}，四次更新后${result}。`);
  }

  for (const button of options) {
    button.addEventListener("click", () => {
      rate = Number(button.dataset.rate);
      for (const option of options) option.setAttribute("aria-pressed", String(option === button));
      draw();
    });
  }
  plate.querySelector(".plot-fallback").hidden = true;
  plate.querySelector(".experiment").hidden = false;
  draw();
  new ResizeObserver(draw).observe(canvas);
  for (const query of ["(prefers-color-scheme: dark)", "(forced-colors: active)"]) {
    matchMedia(query).addEventListener("change", draw);
  }
})();
