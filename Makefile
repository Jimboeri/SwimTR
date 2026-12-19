# Developer shortcuts. All commands run inside the web container (docker compose).
COMPOSE = docker compose
RUN = $(COMPOSE) run --rm --user "$$(id -u):$$(id -g)" web

.PHONY: up down build test lint format check android-image android-check android-build android-shell

up:        ## Start db + web in the background
	$(COMPOSE) up -d --build

down:      ## Stop containers (data is kept)
	$(COMPOSE) down

build:     ## Rebuild the web image (after requirements change)
	$(COMPOSE) build web

test:      ## Run the backend test suite
	$(RUN) pytest $(ARGS)

lint:      ## Check style without changing files
	$(RUN) ruff check .
	$(RUN) black --check .

format:    ## Fix style issues in place
	$(RUN) black .
	$(RUN) ruff check --fix .

check: lint test   ## Everything that must pass before a card is Done

# --- Android (P3-00) ----------------------------------------------------------------
# Gradle runs in the swimtr-android image as your user; its cache is kept between runs.
# DIR picks the project: android (default) or android-nfc-poc.
DIR ?= android
GRADLE_CACHE = $(HOME)/.cache/swimtr-gradle
# The laptop has 6 GB: cap the container and keep Gradle and Kotlin in one small JVM.
ANDROID_MEMORY ?= 3g
GRADLE = ./gradlew --no-daemon -Dorg.gradle.jvmargs=-Xmx1536m \
	-Pkotlin.compiler.execution.strategy=in-process
ANDROID_RUN = mkdir -p $(GRADLE_CACHE) && docker run --rm --memory=$(ANDROID_MEMORY) \
	--user "$$(id -u):$$(id -g)" \
	-e HOME=/gradle -e JAVA_TOOL_OPTIONS=-Duser.home=/gradle \
	-v "$(CURDIR)/$(DIR):/work" -v "$(GRADLE_CACHE):/gradle"

android-image:  ## Build the Android toolchain image
	docker build -t swimtr-android docker/android

android-check:  ## Android lint + unit tests: must pass before an app card is Done
	$(ANDROID_RUN) swimtr-android $(GRADLE) lintDebug testDebugUnitTest $(ARGS)

android-build:  ## Debug APK, then: adb install -r $(DIR)/app/build/outputs/apk/debug/app-debug.apk
	$(ANDROID_RUN) swimtr-android $(GRADLE) assembleDebug $(ARGS)

android-shell:  ## A shell in the Android toolchain container
	$(ANDROID_RUN) -it swimtr-android bash
