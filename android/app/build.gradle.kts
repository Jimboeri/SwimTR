import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.google.devtools.ksp")
}

android {
    namespace = "nz.co.swimscape.swimtr"
    compileSdk = 34

    defaultConfig {
        applicationId = "nz.co.swimscape.swimtr" // decided 2026-12-19 (P3-05)
        minSdk = 26
        targetSdk = 34
        versionCode = 1
        versionName = "0.1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        viewBinding = true
        buildConfig = true
    }

    testOptions {
        unitTests {
            // Robolectric (Room DAO tests) needs Android resources and more memory.
            isIncludeAndroidResources = true
            all { it.maxHeapSize = "1g" }
        }
    }

    lint {
        // Lint errors fail `make android-check`; warnings are reported only.
        abortOnError = true
        checkDependencies = false
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_17)
    }
}

// Room migration tests read the exported schemas as assets. Robolectric only sees the
// app variant's assets, so they go in debug builds (a few KB; release builds don't have them).
android.sourceSets.getByName("debug").assets.srcDir("$projectDir/schemas")

ksp {
    // Room writes each schema version here; keep them in git for migrations.
    arg("room.schemaLocation", "$projectDir/schemas")
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.constraintlayout:constraintlayout:2.1.4")
    // HTTP client, decided 2026-12-19 (P3-06a). JSON uses org.json, built into Android.
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    // QR scanning, decided 2026-12-19 (P3-06b): Google's scanner screen, no camera permission.
    implementation("com.google.android.gms:play-services-code-scanner:16.1.0")
    // Local database (CLAUDE.md architecture). 2.6.x: Room 2.7 needs compileSdk 35 (P3-05b).
    implementation("androidx.room:room-runtime:2.6.1")
    ksp("androidx.room:room-compiler:2.6.1")
    // Background sync (CLAUDE.md architecture), chained one-time jobs (P3-10b).
    // 2.9.x: WorkManager 2.10 needs compileSdk 35 (P3-05b).
    implementation("androidx.work:work-runtime:2.9.1")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.14.1")
    testImplementation("androidx.test:core:1.6.1")
    testImplementation("androidx.room:room-testing:2.6.1")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
    // The real org.json for JVM tests; Android's copy is only a stub there.
    testImplementation("org.json:json:20240303")
}
