import { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BatteryCharging,
  CheckCircle2,
  CircleGauge,
  Cpu,
  FileSpreadsheet,
  Gauge,
  Link2,
  Play,
  Power,
  RefreshCw,
  ShieldAlert,
  Square,
  Thermometer,
  Zap,
} from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { LucideIcon } from "lucide-react";
import { useBench } from "./hooks/useBench";
import type { BenchState, ChartPoint, TestStartRequest } from "./types";

const stateLabels: Record<BenchState, string> = {
  disconnected: "Не подключён",
  connected: "Подключён",
  ready: "Готов",
  running: "Испытание",
  stopping: "Остановка",
  completed: "Завершено",
  aborted: "Прервано",
  error: "Авария",
};

function displayNumber(value: number | undefined, digits = 1): string {
  if (value === undefined || !Number.isFinite(value)) return "—";
  return value.toLocaleString("ru-RU", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} Б`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} КБ`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} МБ`;
}

function MetricCard({
  label,
  value,
  unit,
  icon: Icon,
  tone = "blue",
}: {
  label: string;
  value: string;
  unit: string;
  icon: LucideIcon;
  tone?: "blue" | "green" | "amber" | "violet";
}) {
  return (
    <article className={`metric-card tone-${tone}`}>
      <div className="metric-top">
        <span>{label}</span>
        <span className="metric-icon"><Icon size={17} strokeWidth={1.8} /></span>
      </div>
      <div className="metric-value">{value}</div>
      <div className="metric-unit">{unit}</div>
    </article>
  );
}

function App() {
  const bench = useBench();
  const [mode, setMode] = useState<"simulator" | "serial">("simulator");
  const [selectedPort, setSelectedPort] = useState("");
  const [throttle, setThrottle] = useState(0);
  const [testMode, setTestMode] = useState<"manual" | "linear" | "step">("linear");
  const [duration, setDuration] = useState("10");
  const [targetThrottle, setTargetThrottle] = useState("60");
  const [stepProfile, setStepProfile] = useState("20, 3\n40, 3\n60, 3");
  const [calibrationGrams, setCalibrationGrams] = useState("500");
  const [busy, setBusy] = useState<string | null>(null);
  const [samples, setSamples] = useState<ChartPoint[]>([]);
  const lastSampleTimestamp = useRef<string | null>(null);

  const status = bench.status;
  const telemetry = bench.telemetry;
  const connected = Boolean(status?.connected);
  const controlEnabled = Boolean(status?.control_enabled);
  const stopEnabled = Boolean(status?.stop_enabled);
  const testActive = Boolean(status?.active_test_id);
  const activeTestMode = status?.active_test_mode ?? null;
  const state = status?.state ?? "disconnected";
  const operational = connected && controlEnabled && state !== "error";
  const measurementsValid = telemetry?.measurements_valid === true;
  const connectedMode = connected ? status?.device ?? mode : mode;
  const safetyMessage = telemetry?.safety_message ?? status?.last_error;

  useEffect(() => {
    if (!status?.connected) return;
    setMode(status.device);
    if (status.port) setSelectedPort(status.port);
  }, [status?.connected, status?.device, status?.port]);

  useEffect(() => {
    if (status?.active_test_mode) {
      setTestMode(status.active_test_mode);
    }
  }, [status?.active_test_mode]);

  useEffect(() => {
    if (!status?.connected) return;
    setThrottle(status.telemetry.commanded_throttle);
  }, [status?.connected, status?.active_test_id]);

  useEffect(() => {
    if (!telemetry || telemetry.timestamp === lastSampleTimestamp.current) return;
    lastSampleTimestamp.current = telemetry.timestamp;
    const point: ChartPoint = {
      time: new Date(telemetry.timestamp).toLocaleTimeString("ru-RU", {
        hour12: false,
      }),
      thrust: telemetry.measurements_valid ? telemetry.thrust_g : null,
      rpm: telemetry.measurements_valid ? telemetry.rpm / 100 : null,
      current: telemetry.measurements_valid ? telemetry.current_a : null,
      voltage: telemetry.measurements_valid ? telemetry.voltage_v : null,
      power: telemetry.measurements_valid ? telemetry.power_w : null,
    };
    setSamples((current) => [...current, point].slice(-180));
  }, [telemetry]);

  const chartData = useMemo(() => samples, [samples]);

  const runAction = async (key: string, action: () => Promise<unknown>) => {
    setBusy(key);
    try {
      await action();
    } catch (error) {
      bench.addEvent(
        error instanceof Error ? error.message : "Операция завершилась ошибкой",
        "error",
      );
    } finally {
      setBusy(null);
    }
  };

  const handleConnect = () => {
    if (connected) {
      void runAction("connection", async () => {
        const next = await bench.disconnect();
        if (next.state !== "error") setThrottle(0);
      });
      return;
    }
    void runAction("connection", () =>
      bench.connect({
        mode,
        port: mode === "serial" ? selectedPort : null,
      }),
    );
  };

  const handleStart = () => {
    const request: TestStartRequest = {
      mode: testMode,
      duration_seconds: Number(duration),
      target_throttle_percent: Number(targetThrottle),
      steps: [] as { throttle_percent: number; hold_seconds: number }[],
    };

    if (testMode === "step") {
      try {
        request.steps = stepProfile
          .split("\n")
          .map((line) => line.trim())
          .filter(Boolean)
          .map((line) => {
            const values = line.split(/[;,]/).map((part) => Number(part.trim()));
            if (
              values.length !== 2 ||
              !Number.isFinite(values[0]) ||
              !Number.isFinite(values[1]) ||
              values[0] < 0 ||
              values[0] > 100 ||
              values[1] <= 0 ||
              values[1] > 300
            ) {
              throw new Error(`Некорректная ступень: ${line}`);
            }
            return { throttle_percent: values[0], hold_seconds: values[1] };
          });
        if (request.steps.length === 0 || request.steps.length > 20) {
          throw new Error("Профиль должен содержать от 1 до 20 ступеней");
        }
      } catch (error) {
        bench.addEvent(
          error instanceof Error ? error.message : "Некорректный профиль",
          "error",
        );
        return;
      }
    }

    if (
      testMode === "linear" &&
      (!Number.isFinite(request.duration_seconds) ||
        request.duration_seconds <= 0 ||
        request.duration_seconds > 300 ||
        !Number.isFinite(request.target_throttle_percent) ||
        request.target_throttle_percent < 0 ||
        request.target_throttle_percent > 100)
    ) {
      bench.addEvent("Проверь время и целевой газ для Linear", "error");
      return;
    }

    void runAction("start", async () => {
      await bench.start(request);
      await bench.refreshFiles();
    });
  };

  const handleTare = () => void runAction("tare", bench.tare);
  const handleCalibrate = () => {
    const knownGrams = Number(calibrationGrams);
    if (!Number.isFinite(knownGrams) || knownGrams <= 0 || knownGrams > 20_000) {
      bench.addEvent("Эталонная нагрузка должна быть в диапазоне 0..20000 г", "error");
      return;
    }
    void runAction("calibrate", () => bench.calibrate(knownGrams));
  };

  const serialReadOnly = connectedMode === "serial" && connected && !controlEnabled;
  const stateTone =
    state === "error"
      ? "danger"
      : state === "running"
        ? "live"
        : state === "ready" || state === "completed"
          ? "good"
          : "muted";
  const rpmLabel = "об/мин";

  if (!bench.backendReady) {
    return (
      <div className="boot-screen">
        <div className="boot-mark"><Gauge size={30} /></div>
        <div className="boot-title">Motor Test Bench</div>
        <div className="boot-state">
          {bench.backendError ? "Сервис не запущен" : "Запуск локального сервиса"}
        </div>
        <div className="boot-detail">
          {bench.backendError ??
            "Подготавливаем симулятор, интерфейс управления и канал телеметрии…"}
        </div>
        {bench.backendError && (
          <div className="boot-help">
            Для режима разработки запусти <code>npm run desktop:dev</code> из папки
            desktop после установки Python-зависимостей.
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-symbol"><Gauge size={22} /></div>
          <div>
            <div className="brand-title">MOTOR TEST BENCH</div>
            <div className="brand-subtitle">DESKTOP OPERATOR CONSOLE</div>
          </div>
        </div>

        <div className="topbar-right">
          <span className={`connection-pill ${connected ? "connected" : "disconnected"}`}>
            <span className="connection-dot" />
            {connected ? "Устройство подключено" : "Нет подключения"}
          </span>
          <span className="topbar-divider" />
          <span className={`connection-pill ${bench.socketConnected ? "connected" : "disconnected"}`}>
            <Link2 size={14} />
            {bench.socketConnected ? "Телеметрия online" : "Телеметрия offline"}
          </span>
          <span className="local-badge"><Cpu size={13} /> LOCAL</span>
        </div>
      </header>

      <main className="workspace">
        <section className="main-column">
          <div className="section-heading">
            <div>
              <div className="eyebrow">OVERVIEW</div>
              <h1>Панель измерений</h1>
              <p>Текущие параметры и ход испытания в реальном времени</p>
            </div>
            <div className={`state-badge state-${stateTone}`}>
              <span className="state-indicator" />
              {stateLabels[state]}
            </div>
          </div>

          <section className="metric-grid">
            <MetricCard
              label="Тяга"
              value={measurementsValid ? displayNumber(telemetry?.thrust_g) : "—"}
              unit="г"
              icon={Activity}
              tone="blue"
            />
            <MetricCard
              label="Обороты"
              value={measurementsValid ? displayNumber(telemetry?.rpm, 0) : "—"}
              unit={rpmLabel}
              icon={CircleGauge}
              tone="violet"
            />
            <MetricCard
              label="Ток"
              value={measurementsValid ? displayNumber(telemetry?.current_a, 2) : "—"}
              unit="А"
              icon={Zap}
              tone="amber"
            />
            <MetricCard
              label="Напряжение"
              value={measurementsValid ? displayNumber(telemetry?.voltage_v, 2) : "—"}
              unit="В"
              icon={BatteryCharging}
              tone="green"
            />
            <MetricCard
              label="Мощность"
              value={measurementsValid ? displayNumber(telemetry?.power_w, 2) : "—"}
              unit="Вт"
              icon={Activity}
              tone="blue"
            />
            <MetricCard
              label="Температура"
              value={measurementsValid ? displayNumber(telemetry?.temperature_c, 1) : "—"}
              unit="°C"
              icon={Thermometer}
              tone="amber"
            />
            <MetricCard
              label="Тяга / мощность"
              value={measurementsValid ? displayNumber(telemetry?.efficiency_g_w, 3) : "—"}
              unit="г/Вт"
              icon={Gauge}
              tone="violet"
            />
            <MetricCard
              label="Фактический газ"
              value={connected ? displayNumber(telemetry?.actual_throttle, 1) : "—"}
              unit="%"
              icon={Power}
              tone="green"
            />
          </section>

          {!measurementsValid && (
            <div className="notice notice-warn">
              <AlertTriangle size={16} />
              <span>
                {connected
                  ? "Измерения помечены контроллером как недостоверные. Значения не отображаются как нули."
                  : "Подключи симулятор или ESP32-S3, чтобы увидеть телеметрию."}
              </span>
            </div>
          )}

          <section className="panel chart-panel">
            <div className="panel-title-row">
              <div>
                <div className="eyebrow">LIVE TELEMETRY</div>
                <h2>Динамика параметров</h2>
              </div>
              <div className="chart-period"><span className="chart-live-dot" /> Последние 180 отсчётов</div>
            </div>
            <div className="chart-area">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData} margin={{ top: 10, right: 12, left: 0, bottom: 0 }}>
                  <CartesianGrid stroke="#253342" strokeDasharray="3 5" vertical={false} />
                  <XAxis
                    dataKey="time"
                    tick={{ fill: "#8292a5", fontSize: 10 }}
                    axisLine={{ stroke: "#2b3a49" }}
                    tickLine={false}
                    minTickGap={32}
                  />
                  <YAxis
                    yAxisId="left"
                    tick={{ fill: "#8292a5", fontSize: 10 }}
                    axisLine={false}
                    tickLine={false}
                    width={44}
                  />
                  <YAxis
                    yAxisId="right"
                    orientation="right"
                    tick={{ fill: "#8292a5", fontSize: 10 }}
                    axisLine={false}
                    tickLine={false}
                    width={40}
                  />
                  <Tooltip
                    contentStyle={{
                      background: "#14202c",
                      border: "1px solid #344658",
                      borderRadius: 8,
                      color: "#e7edf4",
                      fontSize: 12,
                    }}
                    labelStyle={{ color: "#9bacbd" }}
                  />
                  <Legend wrapperStyle={{ color: "#a9b5c3", fontSize: 11, paddingTop: 12 }} />
                  <Line
                    yAxisId="left"
                    type="monotone"
                    dataKey="thrust"
                    name="Тяга, г"
                    stroke="#4da3ff"
                    strokeWidth={2}
                    dot={false}
                    connectNulls={false}
                    isAnimationActive={false}
                  />
                  <Line
                    yAxisId="left"
                    type="monotone"
                    dataKey="rpm"
                    name="RPM / 100"
                    stroke="#9c85ff"
                    strokeWidth={1.8}
                    dot={false}
                    connectNulls={false}
                    isAnimationActive={false}
                  />
                  <Line
                    yAxisId="right"
                    type="monotone"
                    dataKey="current"
                    name="Ток, А"
                    stroke="#f1b85b"
                    strokeWidth={1.8}
                    dot={false}
                    connectNulls={false}
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </section>

          <div className="lower-grid">
            <section className="panel secondary-chart">
              <div className="panel-title-row">
                <div>
                  <div className="eyebrow">ELECTRICAL</div>
                  <h2>Электрические параметры</h2>
                </div>
              </div>
              <div className="small-chart-area">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                    <CartesianGrid stroke="#253342" strokeDasharray="3 5" vertical={false} />
                    <XAxis dataKey="time" hide />
                    <YAxis tick={{ fill: "#8292a5", fontSize: 9 }} axisLine={false} tickLine={false} />
                    <Tooltip
                      contentStyle={{
                        background: "#14202c",
                        border: "1px solid #344658",
                        borderRadius: 8,
                        color: "#e7edf4",
                        fontSize: 11,
                      }}
                    />
                    <Legend wrapperStyle={{ color: "#a9b5c3", fontSize: 10 }} />
                    <Line
                      type="monotone"
                      dataKey="voltage"
                      name="Напряжение, В"
                      stroke="#62c59b"
                      strokeWidth={1.8}
                      dot={false}
                      isAnimationActive={false}
                    />
                    <Line
                      type="monotone"
                      dataKey="power"
                      name="Мощность, Вт"
                      stroke="#f1b85b"
                      strokeWidth={1.8}
                      dot={false}
                      isAnimationActive={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section className="panel files-panel">
              <div className="panel-title-row">
                <div>
                  <div className="eyebrow">SESSION DATA</div>
                  <h2>Файлы испытаний</h2>
                </div>
                <button
                  className="icon-button"
                  onClick={() => void runAction("files", bench.refreshFiles)}
                  disabled={busy !== null}
                  title="Обновить список"
                >
                  <RefreshCw size={15} />
                </button>
              </div>
              <div className="file-list">
                {bench.files.length === 0 ? (
                  <div className="empty-state">Сохранённых испытаний пока нет</div>
                ) : (
                  bench.files.slice(0, 6).map((file) => (
                    <div className="file-row" key={file.name}>
                      <div className="file-icon"><FileSpreadsheet size={16} /></div>
                      <div className="file-info">
                        <div className="file-name">{file.name}</div>
                        <div className="file-meta">
                          {formatSize(file.size_bytes)} ·{" "}
                          {new Date(file.modified).toLocaleString("ru-RU")}
                        </div>
                      </div>
                      <div className="file-actions">
                        <button
                          className="file-action"
                          onClick={() => void runAction("download", () => bench.download(file.name, "csv"))}
                          title="Скачать CSV"
                        >
                          CSV
                        </button>
                        <button
                          className="file-action"
                          onClick={() => void runAction("download", () => bench.download(file.name, "xlsx"))}
                          title="Скачать Excel"
                        >
                          XLSX
                        </button>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </section>
          </div>
        </section>

        <aside className="side-column">
          <section className="panel operator-panel">
            <div className="eyebrow">OPERATOR CONSOLE</div>
            <h2>Управление стендом</h2>

            <div className="field-group">
              <label htmlFor="device-mode">Источник данных</label>
              <select
                id="device-mode"
                value={mode}
                onChange={(event) => setMode(event.target.value as "simulator" | "serial")}
                disabled={connected || busy !== null}
              >
                <option value="simulator">Симулятор</option>
                <option value="serial">ESP32-S3 · USB Serial</option>
              </select>
            </div>

            {mode === "serial" && (
              <div className="field-group">
                <div className="field-label-row">
                  <label htmlFor="serial-port">COM / Serial port</label>
                  <button
                    className="text-button"
                    onClick={() => void runAction("ports", bench.refreshPorts)}
                    disabled={connected || busy !== null}
                  >
                    <RefreshCw size={12} /> Обновить
                  </button>
                </div>
                <select
                  id="serial-port"
                  value={selectedPort}
                  onChange={(event) => setSelectedPort(event.target.value)}
                  disabled={connected || !bench.portsAvailable || busy !== null}
                >
                  <option value="">
                    {bench.portsAvailable ? "Выбери порт" : "pySerial не установлен"}
                  </option>
                  {bench.ports.map((port) => (
                    <option key={port.device} value={port.device}>
                      {port.device} — {port.description}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <button
              className={connected ? "button button-outline" : "button button-primary"}
              onClick={handleConnect}
              disabled={busy !== null || (!connected && mode === "serial" && !selectedPort)}
            >
              {busy === "connection" ? (
                <RefreshCw className="spin" size={16} />
              ) : connected ? (
                <Power size={16} />
              ) : (
                <Link2 size={16} />
              )}
              {connected ? "Отключить устройство" : "Подключить"}
            </button>

            <div className="control-divider" />

            <div className="field-label-row">
              <label htmlFor="throttle">Уставка газа</label>
              <strong className="throttle-value">{throttle.toFixed(0)}%</strong>
            </div>
            <input
              id="throttle"
              className="range-input"
              type="range"
              min="0"
              max="100"
              step="1"
              value={throttle}
              onChange={(event) => setThrottle(Number(event.target.value))}
              disabled={
                !operational ||
                busy !== null ||
                (testActive && activeTestMode !== "manual")
              }
            />
            <button
              className="button button-secondary"
              onClick={() => void runAction("throttle", () => bench.setThrottle(throttle))}
              disabled={
                !operational ||
                busy !== null ||
                (testActive && activeTestMode !== "manual")
              }
            >
              <Zap size={15} /> Применить газ
            </button>

            <button
              className="button button-stop"
              onClick={() => void runAction("stop", async () => {
                const next = await bench.stop();
                if (next.state !== "error") setThrottle(0);
              })}
              disabled={!connected || !stopEnabled || busy !== null}
            >
              <Square size={15} fill="currentColor" /> STOP
            </button>
            {testActive && (
              <button
                className="button button-outline button-abort"
                onClick={() => void runAction("abort", async () => {
                  await bench.abort();
                })}
                disabled={busy !== null}
              >
                <AlertTriangle size={15} /> Прервать сценарий
              </button>
            )}

            <div className="control-divider" />

            <div className="eyebrow">TEST ENGINE</div>
            <div className="field-group">
              <label htmlFor="test-mode">Сценарий испытания</label>
              <select
                id="test-mode"
                value={testMode}
                onChange={(event) => setTestMode(event.target.value as "manual" | "linear" | "step")}
                disabled={!operational || busy !== null || testActive}
              >
                <option value="manual">Manual — ручной</option>
                <option value="linear">Linear — плавный набор</option>
                <option value="step">Step — ступенчатый профиль</option>
              </select>
            </div>

            {testMode === "linear" && (
              <div className="form-grid">
                <div className="field-group">
                  <label htmlFor="duration">Время набора, с</label>
                  <input
                    id="duration"
                    type="number"
                    min="1"
                    max="300"
                    value={duration}
                    onChange={(event) => setDuration(event.target.value)}
                    disabled={testActive}
                  />
                </div>
                <div className="field-group">
                  <label htmlFor="target-throttle">Целевой газ, %</label>
                  <input
                    id="target-throttle"
                    type="number"
                    min="0"
                    max="100"
                    value={targetThrottle}
                    onChange={(event) => setTargetThrottle(event.target.value)}
                    disabled={testActive}
                  />
                </div>
              </div>
            )}

            {testMode === "step" && (
              <div className="field-group">
                <label htmlFor="step-profile">Ступени (газ %, выдержка с)</label>
                <textarea
                  id="step-profile"
                  rows={4}
                  value={stepProfile}
                  onChange={(event) => setStepProfile(event.target.value)}
                  disabled={testActive}
                />
                <div className="field-hint">Одна ступень на строку. Например: 40, 5</div>
              </div>
            )}

            <button
              className="button button-primary"
              onClick={handleStart}
              disabled={!operational || busy !== null || testActive}
            >
              <Play size={15} fill="currentColor" /> Запустить испытание
            </button>

            <div className="control-divider" />

            <div className="eyebrow">SENSOR SETUP</div>
            <div className="field-group">
              <label htmlFor="calibration-grams">Эталонная нагрузка, г</label>
              <input
                id="calibration-grams"
                type="number"
                min="1"
                max="20000"
                value={calibrationGrams}
                onChange={(event) => setCalibrationGrams(event.target.value)}
                disabled={!operational || testActive || busy !== null}
              />
            </div>
            <div className="two-buttons">
              <button
                className="button button-secondary"
                onClick={handleTare}
                disabled={!operational || testActive || busy !== null}
              >
                Тарировать
              </button>
              <button
                className="button button-secondary"
                onClick={handleCalibrate}
                disabled={!operational || testActive || busy !== null}
              >
                Калибровка
              </button>
            </div>

            <div className={state === "error" || serialReadOnly ? "safety-note" : "info-note"}>
              {state === "error" ? (
                <>
                  <ShieldAlert size={16} />
                  <span>
                    Аварийное состояние. Газ, калибровка и сценарии заблокированы.
                    Последние подтверждённые значения ESC сохранены; нулевой выход
                    не предполагается без подтверждения контроллера.
                  </span>
                </>
              ) : serialReadOnly ? (
                <>
                  <ShieldAlert size={16} />
                  <span>
                    Serial работает только на чтение. Управление приводом, тарирование и
                    сценарии заблокированы программно.
                  </span>
                </>
              ) : (
                <>
                  <CheckCircle2 size={16} />
                  <span>
                    {connectedMode === "simulator"
                      ? "Симулятор. Синтетические данные не характеризуют реальный двигатель."
                      : "Управление доступно только в разрешённом режиме контроллера."}
                  </span>
                </>
              )}
            </div>
          </section>

          <section className="panel safety-panel">
            <div className="panel-title-row">
              <div>
                <div className="eyebrow">DEVICE STATE</div>
                <h2>Контроль состояния</h2>
              </div>
              <ShieldAlert size={17} className="muted-icon" />
            </div>
            <div className="state-line">
              <span>Режим контроллера</span>
              <strong>{telemetry?.device_mode === "serial" ? "SERIAL" : "SIMULATOR"}</strong>
            </div>
            <div className="state-line">
              <span>ARM</span>
              <strong className={telemetry?.armed ? "text-danger" : "text-good"}>
                {telemetry?.device_mode === "serial"
                  ? telemetry.armed ? "ARMED" : "DISARMED"
                  : "SIMULATED"}
              </strong>
            </div>
            <div className="state-line">
              <span>ESC output</span>
              <strong className={telemetry?.esc_output_active ? "text-danger" : "text-good"}>
                {telemetry?.device_mode === "serial"
                  ? telemetry.esc_output_active ? "ACTIVE" : "OFF"
                  : "SIMULATED"}
              </strong>
            </div>
            <div className="state-line">
              <span>Последний подтверждённый газ</span>
              <strong>{telemetry ? `${displayNumber(telemetry.actual_throttle, 1)}%` : "—"}</strong>
            </div>
            <div className="state-line">
              <span>Измерения</span>
              <strong className={measurementsValid ? "text-good" : "text-muted"}>
                {measurementsValid ? "VALID" : "INVALID"}
              </strong>
            </div>
            {(safetyMessage || state === "error") && (
              <div className="safety-message">
                {safetyMessage ?? "Аварийное состояние без дополнительного описания"}
              </div>
            )}
          </section>

          <section className="panel events-panel">
            <div className="panel-title-row">
              <div>
                <div className="eyebrow">SYSTEM EVENTS</div>
                <h2>Журнал событий</h2>
              </div>
              <span className="event-count">{bench.events.length}</span>
            </div>
            <div className="event-list">
              {bench.events.length === 0 ? (
                <div className="empty-state">Событий пока нет</div>
              ) : (
                bench.events.slice(0, 12).map((event) => (
                  <div key={event.id} className={`event-row event-${event.kind}`}>
                    <span className="event-time">{event.time}</span>
                    <span className="event-message">{event.message}</span>
                  </div>
                ))
              )}
            </div>
          </section>
        </aside>
      </main>

      <footer className="statusbar">
        <span><span className="status-led" /> Локальное desktop-приложение</span>
        <span>API: 127.0.0.1:8765</span>
        <span>{status?.port ? `Порт: ${status.port}` : "Устройство не выбрано"}</span>
        <span>20 Гц · WebSocket</span>
      </footer>
    </div>
  );
}

export default App;
