.PHONY: dev up down logs shell pull-models seed

dev:
	docker-compose up -d redis ollama
	pip install -r api/requirements.txt
	cd api && python seed.py
	cd api && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000 &
	cd web && npm install && npm run dev

seed:
	cd api && python seed.py

up:
	docker-compose up -d

down:
	docker-compose down

pull-models:
	docker exec -it douyin-ollama ollama pull qwen2.5:14b
	docker exec -it douyin-ollama ollama pull bge-large-zh-v1.5

logs:
	docker-compose logs -f

shell-api:
	docker exec -it douyin-api bash

shell-web:
	docker exec -it douyin-web sh
