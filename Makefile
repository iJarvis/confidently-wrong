# confidently-wrong. Every target runs cw/tasks.py through uv, so the same steps work without make:
#   uv run python -m cw.tasks build check
# Claude calls go through `claude -p` on your Claude subscription.
TAG     ?= m1b-dev
REPEATS ?= 3
export TAG REPEATS REPLAY
RUN := uv run python -m cw.tasks

.PHONY: setup build data dbt layers index check test eval grade smoke dayone site clean

setup:   ## install Python deps
	uv sync
build:   ## simulate the company, build the modeled layer, the layer files, the index and prompts
	$(RUN) build
data dbt layers index check test eval grade smoke dayone site:
	$(RUN) $@
clean:
	rm -rf build dbt/target dbt/logs
