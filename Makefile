.PHONY: help install api ui build run test desktop desktop-check clean

PYTHON ?= python
NPM ?= npm

help:
	@echo "VarVEn commands"
	@echo "  make install  Install Python and frontend dependencies"
	@echo "  make api      Run the FastAPI development server on :8000"
	@echo "  make ui       Run the Vite development server on :5173"
	@echo "  make build    Build the production frontend"
	@echo "  make run      Build and serve the whole application on :8000"
	@echo "  make test     Run backend tests and a production frontend build"
	@echo "  make desktop  Build a desktop executable for the current operating system"
	@echo "  make desktop-check  Validate the locally built desktop executable"
	@echo "  make clean    Remove generated caches and frontend build output"

install:
	$(PYTHON) -m pip install -r backend/requirements.txt
	cd frontend && $(NPM) install

api:
	cd backend && PYTHONPATH=. $(PYTHON) -m uvicorn app.main:app --reload --port 8000

ui:
	cd frontend && $(NPM) run dev

build:
	cd frontend && $(NPM) run build

run: build
	cd backend && PYTHONPATH=. $(PYTHON) -m uvicorn app.main:app --host 0.0.0.0 --port 8000

test:
	PYTHONPATH=backend $(PYTHON) -m pytest -q backend/tests
	cd frontend && $(NPM) run build

desktop:
	$(PYTHON) -m pip install -r backend/requirements.txt -r packaging/requirements-build.txt
	cd frontend && $(NPM) ci && $(NPM) run build
	$(PYTHON) -m PyInstaller --noconfirm --clean packaging/VarVEn.spec

desktop-check:
	@if [ -x dist/VarVEn ]; then dist/VarVEn --self-test; \
	elif [ -x dist/VarVEn.app/Contents/MacOS/VarVEn ]; then dist/VarVEn.app/Contents/MacOS/VarVEn --self-test; \
	else echo "Run make desktop first (Windows: dist\\VarVEn.exe --self-test)"; exit 2; fi

clean:
	find backend -type d -name __pycache__ -prune -exec rm -rf {} +
	find backend -type f -name '*.pyc' -delete
	rm -rf backend/.pytest_cache frontend/dist frontend/*.tsbuildinfo
	rm -rf build dist release
