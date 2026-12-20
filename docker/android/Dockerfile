# Android build toolchain for SwimTR (P3-00): JDK 21 + Android SDK command-line tools.
# JDK 21 because Robolectric needs it to test against SDK 36+ (P3-05b); the app still targets Java 17.
# Used through `make android-*`; nothing is installed on the laptop.
# The Gradle cache lives outside the image (mounted from ~/.cache/swimtr-gradle).
FROM eclipse-temurin:21-jdk-jammy

ARG CMDLINE_TOOLS=13114758
# android-34 for the Phase 0 proof of concept, android-37.0 (Android 17) for the app (P3-05c).
ARG PLATFORMS="android-34 android-37.0"
ARG BUILD_TOOLS="34.0.0 35.0.0 37.0.0"

ENV ANDROID_HOME=/opt/android-sdk \
    ANDROID_SDK_ROOT=/opt/android-sdk \
    GRADLE_USER_HOME=/gradle \
    ANDROID_USER_HOME=/gradle/android-user
ENV PATH=$PATH:$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools

RUN apt-get update \
    && apt-get install -y --no-install-recommends unzip curl git \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

# Google's command-line tools, from the official download site.
RUN mkdir -p $ANDROID_HOME/cmdline-tools \
    && curl -fsSL -o /tmp/tools.zip \
       "https://dl.google.com/android/repository/commandlinetools-linux-${CMDLINE_TOOLS}_latest.zip" \
    && unzip -q /tmp/tools.zip -d $ANDROID_HOME/cmdline-tools \
    && mv $ANDROID_HOME/cmdline-tools/cmdline-tools $ANDROID_HOME/cmdline-tools/latest \
    && rm /tmp/tools.zip

# Accept the Android SDK licences, install the SDK parts the build needs, and let the
# developer's user id (the build runs as that user) add any other part Gradle asks for.
RUN yes | sdkmanager --licenses > /dev/null \
    && sdkmanager "platform-tools" \
       $(for p in $PLATFORMS; do printf 'platforms;%s ' "$p"; done) \
       $(for v in $BUILD_TOOLS; do printf 'build-tools;%s ' "$v"; done) \
    && chmod -R a+rwX $ANDROID_HOME

WORKDIR /work
