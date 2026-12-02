const COMMANDS: &[&str] = &["get_share", "read_share"];

fn main() {
    tauri_plugin::Builder::new(COMMANDS)
        .android_path("android")
        .build();
}
