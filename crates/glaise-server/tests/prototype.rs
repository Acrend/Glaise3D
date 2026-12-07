//! The import of a library of the prototype, driven through the public HTTP API.

use std::net::SocketAddr;
use std::path::Path;

use glaise_protocol::api::{CreationList, PrototypeImported};
use glaise_server::app::{App, serve};
use glaise_server::config::ServeConfig;
use reqwest::StatusCode;
use serde_json::json;
use tempfile::TempDir;
use tokio::net::TcpListener;
use tokio::sync::oneshot;

/// Items in the library of the test: enough for an import to take a while.
const ITEMS: u32 = 50;

/// A library of the prototype with [`ITEMS`] items, each a picture of 256 KiB.
fn library() -> TempDir {
    let library = TempDir::new().expect("temporary library");
    for number in 0..ITEMS {
        let item = library.path().join(format!("items/item{number:02}"));
        std::fs::create_dir_all(&item).expect("item folder");
        let description = json!({ "id": format!("id{number}"), "created": 100.0 + f64::from(number),
                                  "prompt": "a teapot", "image": "image.png" });
        std::fs::write(item.join("meta.json"), description.to_string()).expect("description");
        std::fs::write(item.join("image.png"), vec![0_u8; 256 * 1024]).expect("picture");
    }
    library
}

/// A control plane without workers, which offers `library` for import.
async fn start(data_dir: &Path, library: &Path) -> (SocketAddr, oneshot::Sender<()>) {
    let listener = TcpListener::bind("127.0.0.1:0").await.expect("bind the control plane");
    let address = listener.local_addr().expect("control plane address");
    let config = ServeConfig {
        listen: address,
        data_dir: data_dir.to_path_buf(),
        workers: Vec::new(),
        ui_dir: None,
        prototype_library: Some(library.to_path_buf()),
        vram_budget_mb: Some(16_000),
        ram_budget_mb: Some(64_000),
        poll_ms: 20,
        worker_grace_s: 1,
        access_token: None,
        hugging_face_token: None,
        published_address: None,
        allowed_hosts: Vec::new(),
    };
    let app = App::new(config).expect("start");
    let (stop, stopped) = oneshot::channel::<()>();
    tokio::spawn(serve(app, listener, async move {
        let _ = stopped.await;
    }));
    (address, stop)
}

#[tokio::test]
async fn two_imports_at_once_import_each_item_once() {
    let (data_dir, library) = (TempDir::new().expect("data directory"), library());
    let (address, _stop) = start(data_dir.path(), library.path()).await;
    let http = reqwest::Client::new();
    let import = || {
        let url = format!("http://{address}/api/v1/imports/prototype");
        http.post(url).json(&json!({ "limit": ITEMS })).send()
    };

    // A double click, or two tabs.
    let (first, second) = tokio::join!(import(), import());
    let mut imported = 0;
    for response in [first, second] {
        let response = response.expect("request");
        assert_eq!(response.status(), StatusCode::OK);
        imported += response.json::<PrototypeImported>().await.expect("an answer").imported.len();
    }
    assert_eq!(imported, ITEMS as usize, "{ITEMS} items in the library");

    let url = format!("http://{address}/api/v1/creations?limit=500");
    let library: CreationList = http.get(url).send().await.expect("request").json().await.unwrap();
    assert_eq!(library.creations.len(), ITEMS as usize);
}
