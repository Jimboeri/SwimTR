# Developer shortcuts. All commands run inside the web container (docker compose).
COMPOSE = docker compose
RUN = $(COMPOSE) run --rm --user "$$(id -u):$$(id -g)" web

.PHONY: up down build test lint format check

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
