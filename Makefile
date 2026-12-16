.PHONY: dev backend frontend install clean browser-login browser-check collect-jobs

install:
	cd backend && uv sync
	cd backend && uv run playwright install chromium
	cd web && npm install
	@echo "✅ Kurulum tamamlandı!"

backend:
	cd backend && uv run uvicorn app.main:app --reload --port 8000

frontend:
	cd web && npx expo start --web

dev:
	$(MAKE) backend & $(MAKE) frontend & wait

clean:
	find backend -type d -name __pycache__ -exec rm -rf {} +
	rm -f backend/techpark_hunter.db
	rm -rf backend/data/companies/*.json
	@echo "🧹 Temizlendi!"

# Otomasyon tarayıcı profiline tek seferlik giriş: make browser-login SITE=linkedin
browser-login:
	@if [ -z "$(SITE)" ]; then echo "Kullanım: make browser-login SITE=linkedin|indeed|kariyernet|youthall|jobgether"; exit 1; fi
	cd backend && uv run python -m scripts.browser_login $(SITE)

browser-check:
	cd backend && uv run python -m scripts.browser_login --check

collect-jobs:
	cd backend && uv run python -m scripts.collect_jobs
