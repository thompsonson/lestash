use tauri::{ipc::Response, AppHandle, Manager, Runtime};

use crate::error::Result;
use crate::{Share, ShareState};

/// The share waiting for the page, if any. Taking it clears it.
#[tauri::command]
pub(crate) async fn get_share<R: Runtime>(app: AppHandle<R>) -> Result<Option<Share>> {
    app.state::<ShareState<R>>().take()
}

/// One shared file's bytes, by the id `get_share` gave. The file is deleted after.
#[tauri::command]
pub(crate) async fn read_share<R: Runtime>(app: AppHandle<R>, id: String) -> Result<Response> {
    Ok(Response::new(app.state::<ShareState<R>>().read(&id)?))
}
