DEMO_COMPOSE = docker compose --env-file .env.demo -f docker-compose.demo.yml

.PHONY: demo-up demo-seed demo-reset demo-logs demo-down

demo-up:
	$(DEMO_COMPOSE) up -d --build --wait

demo-seed: demo-up
	$(DEMO_COMPOSE) exec -T erp-demo-web python manage.py seed_demo

demo-reset:
	$(DEMO_COMPOSE) exec -T erp-demo-web python manage.py seed_demo --reset

demo-logs:
	$(DEMO_COMPOSE) logs -f

demo-down:
	$(DEMO_COMPOSE) down
