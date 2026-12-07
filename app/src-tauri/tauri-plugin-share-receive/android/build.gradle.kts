plugins {
    id("com.android.library")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "dev.lestash.plugin.sharereceive"
    compileSdk = 34

    defaultConfig {
        minSdk = 26
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    // Tauri Android plugin runtime — provided by the host app at build time.
    // The Tauri CLI substitutes this dependency when generating tauri.settings.gradle.
    implementation(project(":tauri-android"))
}
