export type DeviceMode = "simulator" | "serial";

export type BenchState =
  | "disconnected"
  | "connected"
  | "ready"
  | "running"
  | "stopping"
  | "completed"
  | "aborted"
  | "error";

export interface Telemetry {
  timestamp: string;
  connected: boolean;
  state: BenchState;
  commanded_throttle: number;
  actual_throttle: number;
  thrust_g: number;
  rpm: number;
  voltage_v: number;
  current_a: number;
  power_w: number;
  temperature_c: number;
  efficiency_g_w: number;
  hx711_raw: number;
  emergency_stop: boolean;
  armed: boolean;
  esc_output_active: boolean;
  safety_message: string | null;
  device_mode: DeviceMode;
  control_enabled: boolean;
  stop_enabled: boolean;
  measurements_valid: boolean;
}

export interface BenchStatus {
  device: DeviceMode;
  connected: boolean;
  state: BenchState;
  telemetry: Telemetry;
  active_test_id: string | null;
  active_test_mode: "manual" | "linear" | "step" | null;
  last_error: string | null;
  control_enabled: boolean;
  stop_enabled: boolean;
  port: string | null;
  simulator_only: boolean;
}

export interface SerialPortInfo {
  device: string;
  description: string;
  hwid: string;
}

export interface SerialPortList {
  available: boolean;
  ports: SerialPortInfo[];
  install_hint: string | null;
}

export interface SessionFile {
  name: string;
  size_bytes: number;
  modified: string;
}

export interface SessionFilesResponse {
  files: SessionFile[];
}

export interface ConnectRequest {
  mode: DeviceMode;
  port?: string | null;
}

export interface StepPoint {
  throttle_percent: number;
  hold_seconds: number;
}

export interface TestStartRequest {
  mode: "manual" | "linear" | "step";
  duration_seconds: number;
  target_throttle_percent: number;
  steps: StepPoint[];
}

export interface SystemEvent {
  id: number;
  time: string;
  message: string;
  kind: "info" | "warn" | "error" | "success";
}

export interface ChartPoint {
  time: string;
  thrust: number | null;
  rpm: number | null;
  current: number | null;
  voltage: number | null;
  power: number | null;
}
