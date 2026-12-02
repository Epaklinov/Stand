const $ = (id) => document.getElementById(id);
const metricIds = {
  thrust: "thrust_g", rpm: "rpm", current: "current_a", voltage: "voltage_v",
  power: "power_w", temperature: "temperature_c", efficiency: "efficiency_g_w",
  actualThrottle: "actual_throttle"
};
let connected = false;
let controlEnabled = false;
let stopEnabled = false;
let connectedMode = "simulator";
let lastSafetyMessage = null;
let socket = null;
const history = { labels: [], thrust: [], rpm: [], current: [] };

const chart = new Chart($("telemetryChart"), {
  type: "line",
  data: { labels: history.labels, datasets: [
    { label: "Тяга, г", data: history.thrust, borderColor: "#1767c7", backgroundColor: "#1767c718", yAxisID: "y", pointRadius: 0, borderWidth: 2, tension: .22 },
    { label: "RPM / 100", data: history.rpm, borderColor: "#18a477", yAxisID: "y", pointRadius: 0, borderWidth: 1.6, tension: .22 },
    { label: "Ток, А", data: history.current, borderColor: "#db8a2c", yAxisID: "y1", pointRadius: 0, borderWidth: 1.5, tension: .22 }
  ]},
  options: { responsive: true, maintainAspectRatio: false, animation: false, interaction: { intersect: false, mode: "index" }, plugins: { legend: { labels: { boxWidth: 10, usePointStyle: true, font: { size: 10 } } } }, scales: { x: { ticks: { maxTicksLimit: 8, font: { size: 9 } }, grid: { display: false } }, y: { beginAtZero: true, title: { display: true, text: "Тяга, г / RPM ÷ 100", font: { size: 10 } }, ticks: { font: { size: 9 } } }, y1: { position: "right", beginAtZero: true, title: { display: true, text: "Ток, А", font: { size: 10 } }, grid: { drawOnChartArea: false }, ticks: { font: { size: 9 } } } } }
});

function logEvent(message, kind = "") {
  const node = document.createElement("div");
  node.className = "event " + kind;
  node.textContent = new Date().toLocaleTimeString() + " · " + message;
  $("eventLog").prepend(node);
  while ($("eventLog").children.length > 12) $("eventLog").lastElementChild.remove();
}

function setConnected(value, canControl = false, mode = "simulator", canStop = false) {
  connected = Boolean(value);
  controlEnabled = Boolean(canControl);
  stopEnabled = Boolean(canStop);
  connectedMode = mode || "simulator";
  $("connectionDot").classList.toggle("online", connected);
  $("connectionText").textContent = !connected
    ? "Не подключён"
    : connectedMode === "serial" ? "ESP32-S3 подключён · чтение" : "Симулятор подключён";
  $("modeTag").textContent = connectedMode === "serial" ? "SERIAL · READ ONLY" : "SIMULATOR";
  $("connectBtn").textContent = connected ? "Отключить устройство" : "Подключить устройство";
  ["throttleSlider", "applyThrottle", "testMode", "startTest", "tareBtn", "calibrateBtn"]
    .forEach(id => $(id).disabled = !connected || !controlEnabled);
  $("stopBtn").disabled = !connected || !canStop;
  $("deviceMode").disabled = connected;
  $("serialPort").disabled = connected;
  $("refreshPorts").disabled = connected;
  $("modeSafetyNote").innerHTML = connectedMode === "serial" && connected
    ? "<strong>Serial · только чтение.</strong> Управление ESC, тарирование и запуск тестов заблокированы до согласования протокола и аппаратных проверок."
    : "<strong>Режим симуляции.</strong> Данные синтетические и не характеризуют реальный двигатель.";
}

function renderTelemetry(data) {
  const measurementsValid = data.measurements_valid !== false;
  for (const [id, key] of Object.entries(metricIds)) {
    const value = Number(data[key] ?? 0);
    $(id).textContent = !measurementsValid
      ? "—"
      : Number.isFinite(value)
        ? (id === "rpm" ? Math.round(value).toLocaleString("ru-RU") : value.toFixed(id === "actualThrottle" ? 1 : 2))
        : "—";
  }
  $("throttleValue").textContent = Math.round(data.commanded_throttle || 0) + "%";
  $("statePill").textContent = String(data.state || "unknown").toUpperCase();
  $("statePill").className = "state-pill " + (data.state === "running" ? "running" : ["error", "aborted"].includes(data.state) ? data.state : "");
  const serialMode = data.device_mode === "serial";
  const armed = serialMode && data.armed === true;
  $("armStateTag").textContent = !serialMode ? "SIMULATED" : armed ? "ARMED" : "DISARMED";
  $("armStateTag").classList.toggle("armed", armed);
  $("armStateTag").classList.toggle("disarmed", serialMode && !armed);
  $("armStateTag").classList.toggle("simulated", !serialMode);
  const escOutputActive = serialMode && data.esc_output_active === true;
  $("escOutputTag").textContent = !serialMode
    ? "ESC OUTPUT SIMULATED"
    : escOutputActive ? "ESC OUTPUT ACTIVE" : "ESC OUTPUT OFF";
  $("escOutputTag").classList.toggle("active", escOutputActive);
  $("escOutputTag").classList.toggle("inactive", serialMode && !escOutputActive);
  $("escOutputTag").classList.toggle("simulated", !serialMode);
  if (data.safety_message && data.safety_message !== lastSafetyMessage) {
    logEvent(data.safety_message, "error");
  }
  lastSafetyMessage = data.safety_message || null;
  history.labels.push(new Date(data.timestamp || Date.now()).toLocaleTimeString());
  history.thrust.push(measurementsValid ? (data.thrust_g ?? 0) : null);
  history.rpm.push(measurementsValid ? (data.rpm ?? 0) / 100 : null);
  history.current.push(measurementsValid ? (data.current_a ?? 0) : null);
  if (history.labels.length > 120) Object.values(history).forEach(arr => arr.shift());
  chart.update("none");
}

async function api(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || "HTTP " + response.status);
  return payload;
}

function openSocket() {
  if (socket) socket.close();
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  socket = new WebSocket(scheme + "://" + location.host + "/ws");
  socket.onmessage = event => {
    const message = JSON.parse(event.data);
    if (message.event === "connected") {
      const status = message.data;
      setConnected(Boolean(status.connected), Boolean(status.control_enabled), status.device || "simulator", Boolean(status.stop_enabled));
      if (status.telemetry) renderTelemetry(status.telemetry);
    } else if (message.event === "telemetry") {
      const data = message.data;
      const deviceConnected = Boolean(data.connected);
      const deviceCanStop = deviceConnected && Boolean(data.stop_enabled);
      const deviceMode = data.device_mode || connectedMode;
      if (
        deviceConnected !== connected
        || Boolean(data.control_enabled) !== controlEnabled
        || deviceCanStop !== stopEnabled
        || deviceMode !== connectedMode
      ) {
        setConnected(
          deviceConnected,
          Boolean(data.control_enabled),
          deviceMode,
          deviceCanStop
        );
      }
      renderTelemetry(data);
    }
  };
  socket.onclose = () => { if (connected) logEvent("WebSocket отключён", "warn"); };
  socket.onerror = () => logEvent("Ошибка WebSocket", "warn");
}

async function refreshFiles() {
  const response = await fetch("/files");
  const payload = await response.json();
  const list = $("filesList");
  list.replaceChildren();
  if (!payload.files?.length) {
    const empty = document.createElement("div"); empty.className = "empty"; empty.textContent = "Пока нет сохранённых испытаний"; list.append(empty); return;
  }
  for (const file of payload.files) {
    const row = document.createElement("div"); row.className = "file-row";
    const details = document.createElement("div");
    const name = document.createElement("div"); name.className = "file-name"; name.textContent = file.name;
    const meta = document.createElement("div"); meta.className = "file-meta"; meta.textContent = (file.size_bytes / 1024).toFixed(1) + " КБ · " + new Date(file.modified).toLocaleString();
    details.append(name, meta);
    const actions = document.createElement("div"); actions.className = "file-actions";
    const csv = document.createElement("a"); csv.className = "button button-quiet"; csv.href = "/files/" + encodeURIComponent(file.name); csv.textContent = "CSV";
    const xlsx = document.createElement("a"); xlsx.className = "button button-quiet"; xlsx.href = "/files/" + encodeURIComponent(file.name) + "/xlsx"; xlsx.textContent = "XLSX";
    actions.append(csv, xlsx); row.append(details, actions); list.append(row);
  }
}

async function refreshPorts() {
  const select = $("serialPort");
  const previous = select.value;
  try {
    const response = await fetch("/ports");
    const result = await response.json();
    select.replaceChildren();
    if (!result.available) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "pySerial не установлен";
      select.append(option);
      logEvent(result.install_hint || "Serial support unavailable", "warn");
      return;
    }
    if (!result.ports.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "COM-порты не найдены";
      select.append(option);
      return;
    }
    for (const port of result.ports) {
      const option = document.createElement("option");
      option.value = port.device;
      option.textContent = `${port.device} — ${port.description}`;
      select.append(option);
    }
    if ([...select.options].some(option => option.value === previous)) select.value = previous;
  } catch (error) {
    logEvent(`Не удалось получить список портов: ${error.message}`, "error");
  }
}

$("deviceMode").addEventListener("change", () => {
  const serialMode = $("deviceMode").value === "serial";
  $("serialPortRow").classList.toggle("hidden", !serialMode);
  $("connectBtn").textContent = serialMode ? "Подключить ESP32-S3" : "Подключить симулятор";
  if (serialMode) refreshPorts();
});
$("refreshPorts").addEventListener("click", refreshPorts);
$("connectBtn").addEventListener("click", async () => {
  try {
    if (connected) {
      const status = await api("/disconnect");
      setConnected(false, false, status.device || connectedMode);
      if (status.state === "error") {
        logEvent(
          status.last_error || "Устройство отключено, но остановка не подтверждена",
          "error"
        );
      } else {
        logEvent("Устройство отключено после подтверждения STOP");
      }
      return;
    }
    const mode = $("deviceMode").value;
    const body = { mode, port: mode === "serial" ? $("serialPort").value : null };
    const status = await api("/connect", body);
    setConnected(true, Boolean(status.control_enabled), status.device, Boolean(status.stop_enabled));
    openSocket();
    logEvent(mode === "serial"
      ? `ESP32-S3 подключён: ${body.port} (read-only)`
      : "Симулятор подключён");
  } catch (error) { logEvent(error.message, "error"); }
});
$("throttleSlider").addEventListener("input", event => {
  $("throttleValue").textContent = event.target.value + "%";
});
$("applyThrottle").addEventListener("click", async () => {
  try { await api("/throttle", { value: Number($("throttleSlider").value) }); }
  catch (error) { logEvent(error.message, "error"); }
});
$("stopBtn").addEventListener("click", async () => {
  try {
    const status = await api("/stop");
    $("throttleSlider").value = 0;
    if (status.state === "error") {
      logEvent(status.last_error || "Контроллер не подтвердил STOP", "error");
    } else {
      logEvent("STOP подтверждён контроллером; выход установлен в ноль", "warn");
    }
    await refreshFiles();
  } catch (error) {
    logEvent(error.message, "error");
  }
});
$("testMode").addEventListener("change", () => {
  $("linearFields").classList.toggle("hidden", $("testMode").value !== "linear");
  $("stepFields").classList.toggle("hidden", $("testMode").value !== "step");
});
$("startTest").addEventListener("click", async () => {
  try {
    const mode = $("testMode").value;
    const request = { mode, duration_seconds: Number($("duration").value), target_throttle_percent: Number($("targetThrottle").value) };
    if (mode === "step") {
      request.steps = $("stepProfile").value.split("\n").map(line => line.trim()).filter(Boolean).map(line => {
        const [throttle, hold] = line.split(/[;,]/).map(Number);
        if (!Number.isFinite(throttle) || !Number.isFinite(hold)) throw new Error("Некорректная ступень: " + line);
        return { throttle_percent: throttle, hold_seconds: hold };
      });
    }
    await api("/test/start", request); logEvent("Старт сценария " + mode.toUpperCase());
  } catch (error) { logEvent(error.message, "error"); }
});
$("tareBtn").addEventListener("click", async () => { try { await api("/tare"); logEvent("Выполнено тарирование"); } catch (error) { logEvent(error.message, "error"); } });
$("calibrateBtn").addEventListener("click", async () => {
  const value = Number(prompt("Введите известную эталонную нагрузку, г:", "500"));
  if (!Number.isFinite(value) || value <= 0) return;
  try { await api("/calibrate", { known_grams: value }); logEvent("Калибровка симулятора принята"); }
  catch (error) { logEvent(error.message, "error"); }
});
$("refreshFiles").addEventListener("click", refreshFiles);

setConnected(false);
openSocket();
refreshFiles().catch(error => logEvent(error.message, "warn"));
