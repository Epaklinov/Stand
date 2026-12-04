#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::path::{Path, PathBuf};
use std::time::Duration;
use tokio::io::AsyncWriteExt;

#[tauri::command]
async fn save_session_export(
    path: String,
    filename: String,
    format: String,
) -> Result<(), String> {
    let source = Path::new(&filename);
    let stem = source
        .file_stem()
        .and_then(|value| value.to_str())
        .ok_or_else(|| "Некорректное имя файла".to_string())?;

    if source.extension().and_then(|value| value.to_str()) != Some("csv")
        || stem.is_empty()
        || !stem
            .chars()
            .all(|character| character.is_ascii_alphanumeric() || character == '_' || character == '-')
    {
        return Err("Недопустимое имя файла сессии".to_string());
    }

    let suffix = match format.as_str() {
        "csv" => "",
        "xlsx" => "/xlsx",
        _ => return Err("Разрешён экспорт только в CSV или XLSX".to_string()),
    };

    let target = Path::new(&path);
    let target_extension = target
        .extension()
        .and_then(|value| value.to_str())
        .unwrap_or_default()
        .to_ascii_lowercase();
    if target_extension != format {
        return Err("Расширение файла не соответствует выбранному формату".to_string());
    }

    let url = format!("http://127.0.0.1:8765/files/{filename}{suffix}");
    let client = reqwest::Client::builder()
        .no_proxy()
        .connect_timeout(Duration::from_secs(3))
        .timeout(Duration::from_secs(300))
        .build()
        .map_err(|error| format!("Не удалось создать HTTP-клиент экспорта: {error}"))?;
    let response = client
        .get(url)
        .send()
        .await
        .map_err(|error| format!("Не удалось получить файл с локального API: {error}"))?;

    if !response.status().is_success() {
        return Err(format!(
            "Локальный API вернул ошибку экспорта: HTTP {}",
            response.status()
        ));
    }

    let mut temporary_path: PathBuf = target.to_path_buf();
    let temporary_extension = format!("{format}.partial");
    temporary_path.set_extension(temporary_extension);

    let write_result: Result<(), String> = async {
        let mut response = response;
        let mut file = tokio::fs::File::create(&temporary_path)
            .await
            .map_err(|error| format!("Не удалось открыть временный файл: {error}"))?;

        while let Some(chunk) = response
            .chunk()
            .await
            .map_err(|error| format!("Ошибка чтения потока экспорта: {error}"))?
        {
            file.write_all(&chunk)
                .await
                .map_err(|error| format!("Не удалось записать файл экспорта: {error}"))?;
        }

        file.flush()
            .await
            .map_err(|error| format!("Не удалось завершить запись файла: {error}"))?;
        drop(file);

        tokio::fs::rename(&temporary_path, target)
            .await
            .map_err(|error| format!("Не удалось завершить сохранение файла: {error}"))?;
        Ok(())
    }
    .await;

    if write_result.is_err() {
        let _ = tokio::fs::remove_file(&temporary_path).await;
    }

    write_result
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![save_session_export])
        .run(tauri::generate_context!())
        .expect("failed to run Motor Test Bench desktop application");
}
