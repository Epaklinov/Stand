#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs;
use std::path::Path;

#[tauri::command]
fn write_export(path: String, contents: Vec<u8>) -> Result<(), String> {
    let target = Path::new(&path);
    let extension = target
        .extension()
        .and_then(|value| value.to_str())
        .unwrap_or_default()
        .to_ascii_lowercase();

    if extension != "csv" && extension != "xlsx" {
        return Err("Разрешён экспорт только в CSV или XLSX".to_string());
    }

    fs::write(target, contents)
        .map_err(|error| format!("Не удалось записать файл: {error}"))
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![write_export])
        .run(tauri::generate_context!())
        .expect("failed to run Motor Test Bench desktop application");
}
