CONFIG ?= baseline
CONCURRENCY ?= 1
COMPOSE := docker compose
LOCAL := --profile local-llm
GGUF ?= $(HOME)/models/Qwen3-8B-Q4_K_M.gguf

.PHONY: env up up-local down clean health seed seed-domain seed-app test release-check eval load import-model pull-embeddings

env:
	test -f .env || cp .env.example .env

up: env
	$(COMPOSE) up -d --build db domain agent

up-local: env
	$(COMPOSE) $(LOCAL) up -d --build

down:
	$(COMPOSE) $(LOCAL) down

clean:
	$(COMPOSE) $(LOCAL) down -v

health:
	$(COMPOSE) exec -T agent python -m nimbus.health

seed: seed-domain seed-app

seed-domain:
	$(COMPOSE) exec -T domain python -m nimbus.seed domain

seed-app:
	$(COMPOSE) exec -T agent python -m nimbus.seed app

test:
	$(COMPOSE) exec -T domain python -m pytest tests -q

release-check: test

eval:
	$(COMPOSE) exec -T agent python -m nimbus.evaluate --config $(CONFIG)

load:
	$(COMPOSE) exec -T agent python -m nimbus.load --config $(CONFIG) --concurrency $(CONCURRENCY)

import-model:
	$(COMPOSE) $(LOCAL) up -d ollama
	$(COMPOSE) $(LOCAL) exec -T ollama mkdir -p /models
	$(COMPOSE) $(LOCAL) cp $(GGUF) ollama:/models/qwen3-8b.gguf
	$(COMPOSE) $(LOCAL) cp deploy/Modelfile.qwen3 ollama:/models/Modelfile.qwen3
	$(COMPOSE) $(LOCAL) exec -T ollama ollama create qwen3:8b -f /models/Modelfile.qwen3

pull-embeddings:
	$(COMPOSE) $(LOCAL) exec -T ollama ollama pull bge-m3
