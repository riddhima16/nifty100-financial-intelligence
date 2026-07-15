.PHONY: load ratios test report dashboard api clean

# Load all 12 Excel files into SQLite database
load:
	python src/etl/loader.py

# Compute all 50+ financial KPIs
ratios:
	python src/analytics/ratios.py

# Run full test suite with HTML report
test:
	pytest tests/ --html=output/pytest_report.html --cov=src --cov-report=html

# Generate all PDF reports (92 tearsheets + 11 sector)
report:
	python src/reports/tearsheet.py

# Launch Streamlit dashboard
dashboard:
	streamlit run src/dashboard/app.py

# Start FastAPI server
api:
	uvicorn src.api.main:app --port 8000 --reload

# Clean generated files (NOT the database)
clean:
	find . -type f -name "*.pyc" -delete
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	@echo "Cleaned."