# Input that is probably a mistake gives a warning but does not stop the report. Build the HTML report into ./html
#   make report   - generate the report and check the warnings are given
#   make clean    - remove the generated report
#   make help     - show this help

HTML   ?= ./html
REPORT ?= apheleia_project_report
# Report date, so the report is the same whatever day it is run. None for a report with no date
TODAY  ?= 2026-11-09
# Number of WARNING lines the input must give
WARNINGS := 3

.PHONY: help report clean

help:
	@echo "Targets:"
	@echo "  make report  - generate the HTML report in $(HTML) and check it gives $(WARNINGS) warnings"
	@echo "  make clean   - remove $(HTML)"
	@echo "  make help    - show this help"

report:
	@out=$$($(REPORT) --input . --html $(HTML) --today $(TODAY) 2>&1); status=$$?; \
	echo "$$out"; \
	if [ $$status -ne 0 ]; then echo "FAIL: $(REPORT) exited with status $$status, expected 0"; exit 1; fi; \
	found=$$(echo "$$out" | grep -c "^WARNING :"); \
	if [ $$found -ne $(WARNINGS) ]; then echo "FAIL: $$found warnings, expected $(WARNINGS)"; exit 1; fi; \
	echo "OK: report generated in $(HTML) with $$found warnings (exit status 0)"

clean:
	rm -rf $(HTML)
