const $ = (id) => document.getElementById(id);
const state = { connected: false, socket: null };

const number = (value, digits = 1) => Number(value || 0).toLocaleString("ru-RU", {
  minimumFractionDigits: digits,
  maximumFractionDigits: digits
});

let loadChart = null;
let electricChart = null;

if (typeof Chart !== "undefined") {
  const commonOptions = {
    animation: false,
    responsive: true,
    maintainAspectRatio: false,
    interaction: { intersect: false, mode: "index" },
    plugins: { legend: { labels: { color: "#a9bad0", boxWidth: 10, font: { size: 10 } } } }
  };
  loadChart = new Chart($("load-chart"), {
    type: "line",
    data: { labels: [], datasets: [
      { label: "Тяга, г", data: [], borderColor: "#4b9cff", yAxisID: "y", pointRadius: 0, borderWidth: 2 },
      { label: "RPM", data: [], borderColor: "#35c98a", yAxisID: "y1", pointRadius: 0, borderWidth: 2 }
    ]},
    options: { ...commonOptions, scales: {
      x: { display: false },
      y: { ticks: { color: "#8296ad" }, grid: { color: "#263648" } },
      y1: { position: "right", ticks: { color: "#8296ad" }, grid: { drawOnChartArea: false } }
    }}
  });
  electricChart = new Chart($("electric-chart"), {
    type: "line",
    data: { labels: [], datasets: [
      { label: "Ток, A", data: [], borderColor: "#ffbd5b", yAxisID: "y", pointRadius: 0, borderWidth: 2 },
      { label: "Напряжение, V", data: [], borderColor: "#a78bfa", yAxisID: "y1", pointRadius: 0, borderWidth: 2 },
      { label: "Температура, °C", data: [], borderColor: "#ff6575", yAxisID: "y2", pointRadius: 0, borderWidth: 2 }
    ]},
    options: { ...commonOptions, scales: {
      x: { display: false },
      y: { ticks: { color: "#8296ad" }, grid: { color: "#263648" } },
      y1: { position: "right", ticks: { color: "#8296ad" }, grid: { drawOnChartArea: false } },
      y2: { display: false, min: 20, max: 100 }
    }}
  });
} else {
  $("chart-fallback").classList.remove("hidden");
}

function connectWebSocket() {
  if (state.socket) state.socket.close();
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  state.socket = new WebSocket(scheme + "://" + location.host + "/ws");
  state.socket.onmessage = (event) => updateTelemetry(JSON.parse(event.data));
  state.socket.onclose = () => {
    if (state.connected) $("connection-badge").textContent = "Поток отключён";
  };
}

function setConnection(connected) {
  const wasConnected = state.connected;
  state.connected = connected;
  $("connection-badge").textContent = connected ? "Подключён" : "Не подключён";
  $("connection-badge").className = connected ? "badge success" : "badge muted";
  $("connect-button").textContent = connected ? "Отключить" : "Подключить симулятор";
  ["tare", "throttle", "stop", "estop"].forEach((id) => { $(id).disabled = !connected; });
  $("apply-throttle").disabled = !connected;
  if (connected && !wasConnected) connectWebSocket();
  if (!connected && wasConnected && state.socket) state.socket.close();
}

function updateTelemetry(data) {
  setConnection(Boolean(data.connected));
  $("thrust").textContent = number(data.thrust_g, 1);
  $("rpm").textContent = number(data.rpm, 0);
  $("current").textContent = number(data.current_a, 2);
  $("voltage").textContent = number(data.voltage_v, 2);
  $("power").textContent = number(data.power_w, 1);
  $("temperature").textContent = number(data.temperature_c, 1);
  $("efficiency").textContent = number(data.specific_thrust_g_per_w, 2);
  $("actual-throttle").textContent = number(data.actual_throttle, 1);
  $("command-value").textContent = number($("throttle").value, 0) + "%";
  $("state").textContent = data.state;
  $("connected").textContent = data.connected ? "Да" : "Нет";
  $("commanded").textContent = number(data.commanded_throttle, 1) + "%";
  $("estop-state").textContent = data.emergency_stop ? "АКТИВНА" : "Не активна";
  $("fault").textContent = data.fault || "Нет";
  $("test-state").textContent = data.test_state || "IDLE";
  $("test-state").className = "badge " + (data.test_state === "RUNNING" ? "warning" : data.test_state === "COMPLETED" ? "success" : "muted");
  $("abort-test").disabled = !data.connected || data.test_state !== "RUNNING";
  $("start-test").disabled = !data.connected || data.test_state === "RUNNING" || data.emergency_stop;
  $("reset-estop").disabled = !data.connected || !data.emergency_stop;
  $("throttle").disabled = !data.connected || data.test_state === "RUNNING";
  $("apply-throttle").disabled = !data.connected || data.test_state === "RUNNING" || data.emergency_stop;
  $("updated-at").textContent = new Date(data.timestamp * 1000).toLocaleTimeString("ru-RU");

  const label = new Date(data.timestamp * 1000).toLocaleTimeString("ru-RU");
  const charts = [
    [loadChart, [data.thrust_g, data.rpm]],
    [electricChart, [data.current_a, data.voltage_v, data.temperature_c]]
  ];
  for (const [chart, values] of charts) {
    if (!chart) continue;
    chart.data.labels.push(label);
    chart.data.datasets.forEach((dataset, index) => dataset.data.push(values[index]));
    if (chart.data.labels.length > 240) {
      chart.data.labels.shift();
      chart.data.datasets.forEach((dataset) => dataset.data.shift());
    }
    chart.update("none");
  }
}

async function api(path, body) {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.detail || "HTTP " + response.status);
  return result;
}

async function refreshFiles() {
  const result = await api("/files");
  const root = $("files-list");
  root.replaceChildren();
  if (!result.files.length) {
    const empty = document.createElement("p");
    empty.className = "muted small";
    empty.textContent = "Файлов пока нет.";
    root.append(empty);
    return;
  }
  for (const file of result.files) {
    const item = document.createElement("div");
    item.className = "file-item";
    const name = document.createElement("div");
    name.className = "file-name";
    name.textContent = file.name;
    const meta = document.createElement("div");
    meta.className = "file-meta small";
    meta.textContent = (file.size / 1024).toFixed(1) + " KB · " + new Date(file.modified * 1000).toLocaleString("ru-RU");
    const links = document.createElement("div");
    links.className = "file-links";
    const csv = document.createElement("a");
    csv.href = "/files/" + encodeURIComponent(file.name) + "/download";
    csv.textContent = "CSV";
    const xlsx = document.createElement("a");
    xlsx.href = "/files/" + encodeURIComponent(file.name) + "/xlsx";
    xlsx.textContent = "Excel";
    links.append(csv, xlsx);
    item.append(name, meta, links);
    root.append(item);
  }
}

$("connect-button").addEventListener("click", async () => {
  try {
    if (state.connected) {
      await api("/disconnect", {});
      setConnection(false);
    } else {
      await api("/connect", { mode: "simulator" });
      setConnection(true);
      await refreshFiles();
      $("test-message").textContent = "Симулятор подключён. Можно запускать тестовый сценарий.";
    }
  } catch (error) { alert(error.message); }
});

$("throttle").addEventListener("input", () => {
  $("command-value").textContent = $("throttle").value + "%";
});
$("apply-throttle").addEventListener("click", async () => {
  try { await api("/throttle", { percent: Number($("throttle").value) }); }
  catch (error) { alert(error.message); }
});
$("stop").addEventListener("click", async () => {
  try { await api("/stop", {}); $("throttle").value = 0; }
  catch (error) { alert(error.message); }
});
$("estop").addEventListener("click", async () => {
  if (!confirm("Включить программную аварийную защёлку симулятора?")) return;
  try { await api("/emergency-stop", {}); $("throttle").value = 0; }
  catch (error) { alert(error.message); }
});
$("reset-estop").addEventListener("click", async () => {
  try { await api("/reset-emergency-stop", {}); }
  catch (error) { alert(error.message); }
});
$("tare").addEventListener("click", async () => {
  try {
    await api("/tare", {});
    $("test-message").textContent = "Тарирование симулятора выполнено.";
  } catch (error) { alert(error.message); }
});
$("start-test").addEventListener("click", async () => {
  try {
    const mode = $("test-mode").value;
    const steps = $("steps").value.split(",").map((value) => Number(value.trim())).filter(Number.isFinite);
    const result = await api("/test/start", {
      mode,
      target_percent: Number($("target-percent").value),
      duration_s: Number($("duration").value),
      steps,
      hold_s: Number($("hold").value)
    });
    $("test-message").textContent = "Тест запущен · " + result.session.filename;
    await refreshFiles();
  } catch (error) { alert(error.message); }
});
$("abort-test").addEventListener("click", async () => {
  try {
    await api("/test/abort", {});
    $("test-message").textContent = "Тест прерван.";
    await refreshFiles();
  } catch (error) { alert(error.message); }
});
$("refresh-files").addEventListener("click", () => refreshFiles().catch((error) => alert(error.message)));

api("/status").then(updateTelemetry).catch(() => {});
refreshFiles().catch(() => {});
