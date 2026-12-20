pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
    plugins {
        id("com.android.application") version "9.5.3"
        // AGP 9 compiles Kotlin itself (built-in Kotlin); this only pins a newer Kotlin
        // than AGP's own (P3-05c). The plugin is not applied to the app.
        id("org.jetbrains.kotlin.android") version "2.5.0"
        // Annotation processing for Room. Since KSP 2.3 its version is separate from Kotlin's.
        id("com.google.devtools.ksp") version "2.3.16"
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "SwimTR"
include(":app")
