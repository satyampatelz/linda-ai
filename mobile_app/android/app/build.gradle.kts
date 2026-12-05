plugins {
    id("com.android.application")
    id("kotlin-android")
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "com.linda.agent"
    compileSdk = 34

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    defaultConfig {
        applicationId = "com.linda.agent"
        minSdk = flutter.minSdkVersion
        targetSdk = 34
        // Version comes from pubspec.yaml (version: x.y.z+build) — single source.
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    buildTypes {
        release {
            // Personal app: signed with the debug key so `flutter build apk`
            // works with no keystore setup. For a Play Store release, add a
            // real keystore and signingConfig here (see mobile_app/README.md).
            signingConfig = signingConfigs.getByName("debug")
        }
    }
}

flutter {
    source = "../.."
}
