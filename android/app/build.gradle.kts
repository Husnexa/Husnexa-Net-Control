import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// Release signing: the keystore and its passwords live OUTSIDE the repository (keystore.properties is git-ignored).
val keystoreProps = Properties().apply {
    val f = rootProject.file("keystore.properties")
    if (f.exists()) f.inputStream().use { load(it) }
}

android {
    namespace = "com.husnexa.netcontrol"
    compileSdk = 35
    buildToolsVersion = "35.0.0"

    defaultConfig {
        applicationId = "com.husnexa.netcontrol"
        minSdk = 26
        targetSdk = 35
        // Release builds: keep versionName equal to the GitHub release tag without the "v", and raise versionCode every release.
        // (-PappVersion / -PappCode only exist to build a pretend newer version for testing the update flow.)
        versionCode = (project.findProperty("appCode") as String?)?.toInt() ?: 1
        versionName = (project.findProperty("appVersion") as String?) ?: "1.1.1"

        // Where the in-app update looks. Only the "updatetest" build type (never shipped) points elsewhere.
        buildConfigField("String", "UPDATE_API_URL", "\"https://api.github.com/repos/Husnexa/Husnexa-Net-Control/releases/latest\"")
        buildConfigField("String", "UPDATE_HOSTS", "\"api.github.com,github.com,objects.githubusercontent.com,release-assets.githubusercontent.com\"")
        buildConfigField("boolean", "UPDATE_ALLOW_HTTP", "false")
    }

    signingConfigs {
        if (keystoreProps.getProperty("storeFile") != null) {
            create("release") {
                storeFile = file(keystoreProps.getProperty("storeFile"))
                storePassword = keystoreProps.getProperty("storePassword")
                keyAlias = keystoreProps.getProperty("keyAlias")
                keyPassword = keystoreProps.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        // Local test build for the update flow: talks to a fake release server on the PC (emulator alias 10.0.2.2).
        create("updatetest") {
            initWith(getByName("debug"))
            matchingFallbacks += "debug"
            buildConfigField("String", "UPDATE_API_URL", "\"http://10.0.2.2:8081/latest\"")
            buildConfigField("String", "UPDATE_HOSTS", "\"10.0.2.2\"")
            buildConfigField("boolean", "UPDATE_ALLOW_HTTP", "true")
        }
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfigs.findByName("release")?.let { signingConfig = it }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    testOptions {
        unitTests.isReturnDefaultValues = true
    }

    packaging {
        resources.excludes += "/META-INF/{AL2.0,LGPL2.1}"
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2025.09.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.9.4")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.9.4")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2")
    debugImplementation("androidx.compose.ui:ui-tooling")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
