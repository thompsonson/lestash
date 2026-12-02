//! Files and text shared to the app from other Android apps (#462).
//!
//! The Kotlin side receives each share, copies its files into the app's own
//! `shares` folder under names it makes up (never the sender's name), and keeps
//! the share until the page takes it. The page then reads each file by its id.
//! A path never crosses from the page: Rust builds every path from an id it has
//! checked, inside the folder only this app writes.

use std::marker::PhantomData;
use std::path::{Path, PathBuf};
use std::sync::Mutex;

use serde::{Deserialize, Serialize};
use tauri::{
    plugin::{Builder, TauriPlugin},
    Manager, Runtime,
};

mod commands;
mod error;

pub use error::{Error, Result};

#[cfg(target_os = "android")]
const PLUGIN_IDENTIFIER: &str = "dev.lestash.plugin.sharereceive";

/// One file of a share: `id` names it in the shares folder; `name` is the
/// sending app's label for it, for display and upload only.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct SharedFile {
    pub id: String,
    pub name: String,
    pub mime_type: String,
}

/// A share: its files, or the text shared with no file.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct Share {
    pub mime_type: String,
    #[serde(default)]
    pub files: Vec<SharedFile>,
    #[serde(default)]
    pub text: Option<String>,
    #[serde(default)]
    pub subject: Option<String>,
}

/// The path of a shared file, if `id` is one the Kotlin side could have made:
/// 32 lowercase hex digits, as a UUID without its dashes. Anything else is
/// refused, so no id can name a file outside `dir`.
pub(crate) fn share_path(dir: &Path, id: &str) -> Option<PathBuf> {
    let ok = id.len() == 32 && id.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'));
    ok.then(|| dir.join(id))
}

pub(crate) struct ShareState<R: Runtime> {
    #[cfg(target_os = "android")]
    handle: tauri::plugin::PluginHandle<R>,
    /// The shares folder, as the Kotlin side reported it with the last share.
    dir: Mutex<Option<PathBuf>>,
    _runtime: PhantomData<fn() -> R>,
}

#[cfg(target_os = "android")]
#[derive(Deserialize)]
struct Taken {
    dir: String,
    share: Option<Share>,
}

impl<R: Runtime> ShareState<R> {
    /// The pending share, taken so the page handles it once.
    fn take(&self) -> Result<Option<Share>> {
        #[cfg(target_os = "android")]
        {
            let taken: Taken = self
                .handle
                .run_mobile_plugin("takeShare", ())
                .map_err(|e| Error::Other(e.to_string()))?;
            *self.dir.lock().unwrap() = Some(PathBuf::from(taken.dir));
            Ok(taken.share)
        }
        #[cfg(not(target_os = "android"))]
        Ok(None)
    }

    /// Read a shared file by id, then delete it: each file is read once.
    fn read(&self, id: &str) -> Result<Vec<u8>> {
        let dir = self.dir.lock().unwrap().clone().ok_or(Error::NoShare)?;
        let path = share_path(&dir, id).ok_or(Error::NotAShareId)?;
        let bytes = std::fs::read(&path).map_err(|e| Error::Other(e.to_string()))?;
        // By name: Rust built it from a checked id, in a folder only this app writes.
        let _ = std::fs::remove_file(&path);
        Ok(bytes)
    }
}

pub fn init<R: Runtime>() -> TauriPlugin<R> {
    Builder::new("share-receive")
        .invoke_handler(tauri::generate_handler![
            commands::get_share,
            commands::read_share
        ])
        .setup(|app, _api| {
            #[cfg(target_os = "android")]
            let handle = _api.register_android_plugin(PLUGIN_IDENTIFIER, "ShareReceivePlugin")?;
            app.manage(ShareState::<R> {
                #[cfg(target_os = "android")]
                handle,
                dir: Mutex::new(None),
                _runtime: PhantomData,
            });
            Ok(())
        })
        .build()
}

#[cfg(test)]
mod tests {
    use super::share_path;
    use std::path::Path;

    const DIR: &str = "/data/user/0/dev.lestash.app/cache/shares";

    #[test]
    fn an_id_names_a_file_in_the_shares_folder() {
        let id = "0123456789abcdef0123456789abcdef";
        assert_eq!(
            share_path(Path::new(DIR), id),
            Some(Path::new(DIR).join(id))
        );
    }

    #[test]
    fn anything_but_an_id_is_refused() {
        for bad in [
            "",
            "../../files/target",
            "/etc/passwd",
            "0123456789abcdef0123456789abcde",   // 31 digits
            "0123456789abcdef0123456789abcdef0", // 33
            "0123456789ABCDEF0123456789ABCDEF",  // upper case
            "0123456789abcdef/123456789abcdef",
            "0123456789abcdef.123456789abcdef",
            "0123456789abcdef0123456789abcdeg",
        ] {
            assert_eq!(share_path(Path::new(DIR), bad), None, "{bad:?}");
        }
    }
}
