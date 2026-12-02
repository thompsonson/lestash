use base64::Engine;
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};
use tauri::Manager;

#[derive(Debug, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct PendingShare {
    pub mime_type: String,
    #[serde(default)]
    pub file_path: Option<String>,
    #[serde(default)]
    pub file_name: Option<String>,
    #[serde(default)]
    pub file_paths: Option<Vec<String>>,
    #[serde(default)]
    pub file_names: Option<Vec<String>>,
    #[serde(default)]
    pub text: Option<String>,
    #[serde(default)]
    pub subject: Option<String>,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SharedFileData {
    pub base64: String,
    pub file_name: String,
    pub mime_type: String,
}

/// Return candidate paths where Kotlin's `cacheDir` might have written
/// `pending_share.json`. Tauri's `cache_dir()` may differ from Android's
/// `Context.getCacheDir()`, so we check multiple locations.
fn pending_share_candidates(app: &tauri::AppHandle) -> Vec<PathBuf> {
    let mut candidates = Vec::new();

    // Tauri's cache_dir: on Android it is the app's own cacheDir; on desktop it is
    // the user-wide cache (~/.cache), which other apps share, so it is left out
    // there, since these folders decide which files the page may read (#462).
    #[cfg(target_os = "android")]
    if let Ok(p) = app.path().cache_dir() {
        candidates.push(p.join("pending_share.json"));
    }

    // Tauri's app_cache_dir
    if let Ok(p) = app.path().app_cache_dir() {
        candidates.push(p.join("pending_share.json"));
    }

    // Android's typical Context.getCacheDir() path
    candidates.push(PathBuf::from("/data/data/dev.lestash.app/cache/pending_share.json"));
    candidates.push(PathBuf::from("/data/user/0/dev.lestash.app/cache/pending_share.json"));

    // Never the system temp folder: on desktop it is shared and anyone can write
    // there, and these folders decide which files the page may read (#462).

    candidates
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ShareCheckDebug {
    pub share: Option<PendingShare>,
    pub checked_paths: Vec<String>,
    pub found_at: Option<String>,
}

#[tauri::command]
pub async fn check_pending_share(
    app: tauri::AppHandle,
) -> Result<ShareCheckDebug, String> {
    let candidates = pending_share_candidates(&app);
    let checked: Vec<String> = candidates.iter().map(|p| p.display().to_string()).collect();

    for path in &candidates {
        if path.exists() {
            let found = path.display().to_string();
            let content = std::fs::read_to_string(path).map_err(|e| e.to_string())?;
            let _ = std::fs::remove_file(path);
            let share: PendingShare =
                serde_json::from_str(&content).map_err(|e| e.to_string())?;
            return Ok(ShareCheckDebug {
                share: Some(share),
                checked_paths: checked,
                found_at: Some(found),
            });
        }
    }

    Ok(ShareCheckDebug {
        share: None,
        checked_paths: checked,
        found_at: None,
    })
}

/// The folders the share handler writes to: those holding `pending_share.json`.
fn share_dirs(app: &tauri::AppHandle) -> Vec<PathBuf> {
    pending_share_candidates(app)
        .iter()
        .filter_map(|p| p.parent().map(Path::to_path_buf))
        .collect()
}

/// The page names a shared file by path, and this command reads and then deletes
/// it, so only a file the share handler wrote passes: a `shared_*` file directly in
/// one of the share folders, after symlinks are resolved (#462). Anything else,
/// including a path that does not exist, is refused.
fn shared_file_in(path: &Path, dirs: &[PathBuf]) -> Option<PathBuf> {
    let real = path.canonicalize().ok()?;
    if !real.is_file() {
        return None;
    }
    let name = real.file_name()?.to_str()?;
    if !name.starts_with("shared_") {
        return None;
    }
    let parent = real.parent()?;
    dirs.iter()
        .filter_map(|d| d.canonicalize().ok())
        .any(|d| d == parent)
        .then_some(real)
}

/// Read the file the check passed, through one open handle: if the name was
/// swapped for a link or another file after the check, the handle and the name
/// no longer agree, and nothing is read (#462).
fn read_checked(path: &Path) -> std::io::Result<Vec<u8>> {
    use std::io::Read;
    let mut file = std::fs::File::open(path)?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        let opened = file.metadata()?;
        let named = std::fs::symlink_metadata(path)?;
        if !named.file_type().is_file() || opened.dev() != named.dev() || opened.ino() != named.ino() {
            return Err(std::io::Error::other("the shared file changed while it was read"));
        }
    }
    let mut bytes = Vec::new();
    file.read_to_end(&mut bytes)?;
    Ok(bytes)
}

/// Read a shared file and return its contents as base64 so the frontend
/// can upload it via fetch (which uses Android's native network stack and
/// works through Tailscale VPN, unlike reqwest).
#[tauri::command]
pub async fn read_shared_file(
    app: tauri::AppHandle,
    file_path: String,
    file_name: String,
) -> Result<SharedFileData, String> {
    let Some(real) = shared_file_in(Path::new(&file_path), &share_dirs(&app)) else {
        return Err(format!("Not a shared file: {file_path}"));
    };
    let path = real.as_path();
    let bytes = read_checked(path).map_err(|e| e.to_string())?;

    let mime_type = match path
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("")
        .to_lowercase()
        .as_str()
    {
        "aac" => "audio/aac",
        "m4a" => "audio/mp4",
        "mp3" => "audio/mpeg",
        "wav" => "audio/wav",
        "ogg" => "audio/ogg",
        "flac" => "audio/flac",
        "webm" => "audio/webm",
        "html" | "htm" => "text/html",
        "xhtml" => "application/xhtml+xml",
        "jpg" | "jpeg" => "image/jpeg",
        "png" => "image/png",
        "gif" => "image/gif",
        "webp" => "image/webp",
        "heic" => "image/heic",
        "heif" => "image/heif",
        "avif" => "image/avif",
        "bmp" => "image/bmp",
        "svg" => "image/svg+xml",
        "pdf" => "application/pdf",
        _ => "application/octet-stream",
    };

    let base64 = base64::engine::general_purpose::STANDARD.encode(&bytes);

    // Clean up the temp file
    let _ = std::fs::remove_file(path);

    Ok(SharedFileData {
        base64,
        file_name,
        mime_type: mime_type.to_string(),
    })
}

#[cfg(test)]
mod tests {
    use super::shared_file_in;
    use std::fs;
    use std::path::PathBuf;

    fn scratch(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("lestash-share-test-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        d
    }

    #[test]
    fn a_shared_file_in_a_share_folder_passes() {
        let dir = scratch("pass");
        let f = dir.join("shared_1.m4a");
        fs::write(&f, b"x").unwrap();
        assert_eq!(shared_file_in(&f, std::slice::from_ref(&dir)), Some(f.canonicalize().unwrap()));
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn other_files_are_refused() {
        let dir = scratch("refuse");
        let outside = scratch("outside");
        let sub = dir.join("sub");
        fs::create_dir_all(&sub).unwrap();
        let other_name = dir.join("pending_share.json");
        let nested = sub.join("shared_2.pdf");
        let elsewhere = outside.join("shared_3.pdf");
        for f in [&other_name, &nested, &elsewhere] {
            fs::write(f, b"x").unwrap();
        }
        let dirs = [dir.clone()];
        assert_eq!(shared_file_in(&other_name, &dirs), None, "wrong name");
        assert_eq!(shared_file_in(&nested, &dirs), None, "in a subfolder");
        assert_eq!(shared_file_in(&elsewhere, &dirs), None, "another folder");
        assert_eq!(shared_file_in(&dir.join("sub/../../x/shared_4"), &dirs), None, "missing");
        assert_eq!(shared_file_in(&dir.join("shared_5"), &dirs), None, "does not exist");
        #[cfg(unix)]
        {
            let link = dir.join("shared_link.pdf");
            std::os::unix::fs::symlink(&elsewhere, &link).unwrap();
            assert_eq!(shared_file_in(&link, &dirs), None, "a link out of the folder");
        }
        fs::remove_dir_all(dir).unwrap();
        fs::remove_dir_all(outside).unwrap();
    }

    #[cfg(unix)]
    #[test]
    fn a_name_swapped_for_a_link_is_not_read() {
        let dir = scratch("swap");
        let f = dir.join("shared_6.pdf");
        fs::write(&f, b"ok").unwrap();
        assert_eq!(super::read_checked(&f).unwrap(), b"ok");
        let secret = dir.join("secret");
        fs::write(&secret, b"no").unwrap();
        fs::remove_file(&f).unwrap();
        std::os::unix::fs::symlink(&secret, &f).unwrap();
        assert!(super::read_checked(&f).is_err());
        fs::remove_dir_all(dir).unwrap();
    }
}
