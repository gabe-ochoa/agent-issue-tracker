.PHONY: run login test browser
PYTHON ?= python3
run:
	$(PYTHON) -m tracker serve
login:
	$(PYTHON) -m tracker login-code
test:
	$(PYTHON) -m unittest discover -s tests -v
browser:
	$(PYTHON) tests/browser.py
