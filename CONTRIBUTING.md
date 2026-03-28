# Contributing

Thanks for your interest in contributing to Gmail MCP Server!

## Getting Started

1. Fork the repository
2. Clone your fork:
   ```bash
   git clone https://github.com/YOUR_USERNAME/gmail-mcp-server.git
   cd gmail-mcp-server
   ```
3. Create a virtual environment and install dev dependencies:
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -e ".[dev]"
   ```
4. Create a branch for your changes:
   ```bash
   git checkout -b feature/your-feature-name
   ```

## Running Tests

```bash
pytest
```

With coverage:

```bash
pytest --cov=gmail_mcp_server
```

## Making Changes

- Keep the single-file architecture — `gmail_mcp_server.py` is intentionally one file for simplicity
- Add tests for new tools or changed behavior
- Follow existing code style (PEP 8, type hints on function signatures)
- Update the README if you add/change/remove tools

## Submitting a Pull Request

1. Push your branch to your fork
2. Open a PR against `main`
3. Describe what changed and why
4. Link any related issues

## Adding a New Tool

1. Add the function in the appropriate section of `gmail_mcp_server.py`
2. Decorate it with `@mcp_server.tool()`
3. Include a clear docstring — MCP clients surface this to users
4. Add a test in `tests/test_tools.py`
5. Add the tool to the README table

## Reporting Bugs

Use the [bug report template](https://github.com/saidulalam01/gmail-mcp-server/issues/new?template=bug_report.md) on GitHub Issues. Include:
- What you expected vs what happened
- Your MCP client (Claude Code, Claude Desktop, Cursor, etc.)
- Python version and OS
- Error messages or logs

## Code of Conduct

Be kind and constructive. We're all here to build something useful.
