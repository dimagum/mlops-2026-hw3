COMPOSE = docker compose -f deploy/docker-compose.yml --env-file .env
CONFIG ?= baseline
CONCURRENCY ?= 4
LLM_MODEL ?= qwen3:8b

.PHONY: up health seed test eval load down clean

up:
	$(COMPOSE) up -d --build

health:
	@curl -fsS http://localhost:8000/healthz && echo " <- app"
	@curl -fsS http://localhost:8001/healthz && echo " <- domain"

# seed:
# 	$(COMPOSE) exec domain python -m domain_service.seed
# 	$(COMPOSE) exec app python -m app.seed

seed: seed-domain seed-app

seed-domain:
	$(COMPOSE) exec domain python -m domain_service.seed

seed-app:
	$(COMPOSE) exec app python -m app.seed

test:
	$(COMPOSE) exec -e LLM_BACKEND=stub -e LLM_API_KEY= app pytest -q

eval:
	$(COMPOSE) exec app python -m eval.run --config configs/$(CONFIG).yaml --out reports/results/$(CONFIG)

load:
	$(COMPOSE) exec app python -m eval.load --config configs/$(CONFIG).yaml --concurrency $(CONCURRENCY) --out reports/results/load-$(CONFIG)-c$(CONCURRENCY)

down:
	$(COMPOSE) --profile local-llm down

clean:
	$(COMPOSE) --profile local-llm down -v --remove-orphans

up-local:
	$(COMPOSE) --profile local-llm up -d --build

model:
	$(COMPOSE) exec ollama ollama pull $(LLM_MODEL)

import-model:
	$(COMPOSE) cp $(HOME)/models/Qwen3-8B-Q4_K_M.gguf ollama:/tmp/
	$(COMPOSE) cp deploy/Modelfile.qwen3 ollama:/tmp/Modelfile
	$(COMPOSE) exec ollama ollama create qwen3:8b -f /tmp/Modelfile