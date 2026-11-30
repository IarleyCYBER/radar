//! Aplicativo desktop do ZEUS RADAR INTELIGENTE.
//!
//! - Carrega a interface empacotada (sem segredos: o app só conhece a URL pública da API).
//! - Links externos (Biblioteca de Anúncios, OAuth da Meta, checkout Stripe) abrem no navegador padrão.
//! - Atualizações controladas: verifica nova versão assinada ao iniciar e pergunta antes de instalar.

use tauri::{Manager, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons};
use tauri_plugin_updater::UpdaterExt;

fn is_internal(url: &tauri::Url) -> bool {
    matches!(url.scheme(), "tauri" | "asset")
        || matches!(url.host_str(), Some("tauri.localhost") | Some("localhost") | Some("127.0.0.1"))
}

async fn install_update(app: tauri::AppHandle) {
    let Ok(updater) = app.updater() else { return };
    if let Ok(Some(update)) = updater.check().await {
        if update.download_and_install(|_chunk, _total| {}, || {}).await.is_ok() {
            app.restart();
        } else {
            app.dialog()
                .message("Não foi possível instalar a atualização agora. Tente novamente mais tarde.")
                .title("ZEUS RADAR")
                .show(|_| {});
        }
    }
}

async fn check_for_update(app: tauri::AppHandle) {
    let Ok(updater) = app.updater() else { return };
    match updater.check().await {
        Ok(Some(update)) => {
            let handle = app.clone();
            app.dialog()
                .message(format!(
                    "A versão {} do ZEUS RADAR está disponível (você usa a {}).\n\nDeseja instalar agora? O aplicativo será reiniciado.",
                    update.version, update.current_version
                ))
                .title("Atualização disponível")
                .buttons(MessageDialogButtons::OkCancelCustom("Instalar agora".into(), "Depois".into()))
                .show(move |accepted| {
                    if accepted {
                        tauri::async_runtime::spawn(install_update(handle));
                    }
                });
        }
        Ok(None) => {}
        Err(_) => {} // sem internet ou servidor de atualização indisponível: segue normalmente
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.set_focus();
            }
        }))
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .setup(|app| {
            WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("ZEUS RADAR INTELIGENTE")
                .inner_size(1360.0, 860.0)
                .min_inner_size(1024.0, 680.0)
                .center()
                .on_navigation(|url| {
                    if is_internal(url) {
                        true
                    } else {
                        let _ = tauri_plugin_opener::open_url(url.as_str(), None::<&str>);
                        false
                    }
                })
                .build()?;
            let handle = app.handle().clone();
            tauri::async_runtime::spawn(check_for_update(handle));
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("erro ao iniciar o ZEUS RADAR");
}
