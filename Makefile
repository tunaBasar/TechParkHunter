.PHONY: install-local run-local dev backend frontend install clean collect-jobs

# Yerel masaüstü kurulumu ve başlatma (bkz. scripts/local/).
install-local:
	bash scripts/local/install.sh --build-web

run-local:
	scripts/local/techparkhunter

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
	find backend -type d -name __pycache__ -not -path 'backend/.venv/*' -exec rm -rf {} +
	@echo "Python önbellekleri temizlendi. Kullanıcı verilerine dokunulmadı."

collect-jobs:
	cd backend && uv run python -m scripts.collect_jobs
