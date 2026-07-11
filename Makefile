.PHONY: run stop install build deploy collect-college collect-nba

run:
	./start.sh

stop:
	-lsof -ti tcp:8008 | xargs kill -9 2>/dev/null
	-lsof -ti tcp:5173 | xargs kill -9 2>/dev/null

install:
	python3 -m venv venv
	venv/bin/pip install -r backend/requirements.txt
	cd frontend && npm install

build:
	cd frontend && npm run build

deploy:
	./deploy.sh

collect-college:
	source venv/bin/activate && python scripts/collect_college.py --season 2026

collect-nba:
	source venv/bin/activate && python scripts/collect_nba.py --data-dir data_branch
