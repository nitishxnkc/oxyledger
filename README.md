# OxyLedger

A private, terminal-based contact manager that keeps contact records on your computer and helps you find names even when spelling is incomplete or slightly wrong.

## Features

- Add, view, call, and delete contacts.
- Search names with Tab autocomplete and arrow-key selection.
- Find names using exact matches, prefixes, spelling similarity, and pronunciation similarity.
- Optionally improve name ranking with an embedding model.
- Add local providers such as Ollama and LM Studio, or an OpenAI-compatible API provider.
- Configure the number of search results shown.
- Save contacts and settings locally in JSON files.

## Requirements

- Python 3.10 or newer.
- `prompt_toolkit` for interactive Tab autocomplete and arrow-key selection.
- An embedding provider is optional. Name search works without one.

## Run OxyLedger

From the project folder, create the local Python environment and install the required package:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./run.sh
```

`run.sh` uses `.venv` automatically, so activation is not required. If `data/contacts.json` does not exist, OxyLedger creates an empty contact file.

## Run automated checks

```bash
.venv/bin/python -m unittest discover -s tests -v
```

## Project structure

```text
OxyLedger/
├── src/
│   ├── main.py                # Terminal screens and user interaction
│   └── contact_manager.py     # Contact storage, autocomplete, and search ranking
├── run.sh                     # Starts OxyLedger with the local Python environment
├── requirements.txt           # Required Python package
├── data/
│   ├── contacts.json          # Local contact records
│   └── settings.json          # Local embedding and display settings
└── tests/
    └── test_contact_manager.py # Automated checks for storage and search behavior
```

Keep `data/contacts.json` private because it may contain personal contact information. Keep `data/settings.json` private because it can contain an API key.

## Thanks

Thanks for using OxyLedger.
