# USGS Water Data Agent

The USGS Water Data Agent lets you ask questions in iChatBio about daily sensor readings and laboratory analyses of water samples from the U.S. Geological Survey (USGS).

## What can I ask?

In iChatBio, select the USGS Water Data Agent and type a question in plain language. If you don't know the station ID, start with a state or county, then use a station ID from the results.

| To … | Ask … |
| --- | --- |
| Find monitoring stations | Where is nitrate monitored in Wake County, North Carolina? |
| Check what a station measures | What is measured at USGS-02087946? |
| Count sample records | How many phosphorus records are there at USGS-0423205010? |
| Retrieve lab results | Show me calcium measurements at USGS-02087946 from January 2020 through July 2023. |
| Get daily sensor readings | What is the latest daily gage height at USGS-02087500? |

Sensor readings are daily values, not real-time measurements. For lab results, name the sample form if it matters to your analysis. For example, **DOC** selects filtered organic carbon (`00681`) and **TOC** selects unfiltered organic carbon (`00680`). Ask for “organic carbon” to see both forms separately.

## Report an issue

[Search existing issues](https://github.com/anisanazim/USGS_Water_Agent/issues) or [open a new issue](https://github.com/anisanazim/USGS_Water_Agent/issues/new). Include your question, what you expected, and what the agent returned. For a data discrepancy, add the station ID, date range, and a link to the USGS record if available. Issues are public, so remove private data and API keys.

## Developer quick start

You'll need Git, Python 3.12 or newer, and an API key for an OpenAI-compatible model that supports tool calling. 

```powershell
git clone https://github.com/anisanazim/USGS_Water_Agent.git
Set-Location USGS_Water_Agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
Copy-Item .env.example .env
```

In `.env`, uncomment and set `OPENAI_API_KEY` and `OPENAI_MODEL`. If you use a proxy, set `OPENAI_BASE_URL` to its endpoint. Existing shell variables take precedence over `.env`, so check that the key and endpoint belong to the same provider.

Run a query from the repository root. The CLI calls the model and USGS directly; you don't need to start the server.

```powershell
.\.venv\Scripts\python.exe ask.py "What is measured at USGS-02087946?"
```

### Run the iChatBio server

```powershell
.\.venv\Scripts\python.exe -m uvicorn --app-dir src agent:create_app --factory --port 9999
```

Open the [agent card](http://localhost:9999/.well-known/agent-card.json) to check that the server is running. The entrypoint is `query_water_data`.

### Run offline tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q --ignore=tests/eval --ignore=tests/smoke --ignore=tests/test_e2e_queries.py
```

This includes the [parameter resolution cases](tests/param_resolution/golden.json). For live tests and evaluation, see the [testing guide](testing_evaluation_pipeline.md).

For manual/live testing, use the [Test Queries – USGS Water Agent](<tests/Test Queries_USGS Water Agent.docx>) document, which includes test queries, expected results, and current agent limitations.

## Further reading

- [Architecture and data flow](architecture_and_data_flow.md)
- [Configuration options](.env.example)
