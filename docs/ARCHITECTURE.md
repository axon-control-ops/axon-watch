# axon-watch: architecture

This document is the single description of how the project is organised. Update it in the same change as any structure change. Recommendations below were checked against the linked pages on 2026-10-11; the label says how authoritative each one is.

**This project existed before this document.** The stack and structure below are recommendations, not a description of what is here today. Where the project already does something differently, keep it that way and write the real layout in this file.

## Stack

### Python with pyproject.toml

A pyproject.toml describes the project; pip install -e . installs it for development.

Basis: official docs: [Python Packaging: Writing your pyproject.toml](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/), [pytest: Good integration practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html)

## Structure

- `src/<package_name>/`: Your importable code. Keeping it under src/ stops tests from importing the in-development copy by accident. (official docs: [Python Packaging: src layout vs flat layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/), [pytest: Good integration practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html))
- `pyproject.toml`: Describes the project: [build-system], [project] (name and version are required) and [tool] tables. (official docs: [Python Packaging: Writing your pyproject.toml](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/))
- `tests/`: pytest tests outside the package, in files named test_*.py. (official docs: [pytest: Good integration practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html))
- `docs/`: Project documents: PROJECT.md (what and why), ARCHITECTURE.md (how it is organised). (common practice)
- `docs/decisions/`: One short file per significant decision (an Architectural Decision Record). (common practice: [Architectural Decision Records](https://adr.github.io/))

## Practices in use

- **Write commit messages in the Conventional Commits format.** A fixed shape (feat:, fix:, docs: ...) makes history readable and lets tools build changelogs and version numbers. (published standard: [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/))
- **Keep a decision log (Architectural Decision Records).** Short notes explaining why a design choice was made, so nobody has to guess later. (common practice: [Architectural Decision Records](https://adr.github.io/))
- **Keep configuration in environment variables, never in code.** Anything that changes between deployments (keys, URLs) lives outside the code, so the code could be shared without leaking credentials. Switched on by default when the project has a server, keys or accounts. (published standard: [The Twelve-Factor App: Config](https://12factor.net/config))
- **Add tests with pytest.** pytest documents a tests/ folder, test_*.py file names and installing the project with pip install -e . so tests run against your code. (official docs: [pytest: Good integration practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html))
- **Put your code in a src/ folder.** pytest's docs strongly recommend the src layout, and the Packaging guide lists its benefits: it stops tests from accidentally using the in-development copy of the code. (official docs: [pytest: Good integration practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html), [Python Packaging: src layout vs flat layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/))
- **Describe the project in pyproject.toml.** The Packaging guide describes pyproject.toml with [build-system] (strongly recommended), [project] (name and version required) and [tool] tables. (official docs: [Python Packaging: Writing your pyproject.toml](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/))
