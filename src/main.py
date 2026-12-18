"""Show the OxyLedger terminal screens and handle user input."""

import json
from getpass import getpass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

try:
    # prompt_toolkit gives the name box Tab and arrow-key autocomplete.
    from prompt_toolkit import prompt as interactive_prompt
    from prompt_toolkit.completion import WordCompleter
    from prompt_toolkit.shortcuts import CompleteStyle
    HAS_AUTOCOMPLETE = True
except ImportError:
    HAS_AUTOCOMPLETE = False

from contact_manager import (
    ContactManager,
    best_name_similarity,
    binary_search_name,
    compact_phone,
    find_possible_duplicates,
    linear_search_name,
    phonetic_name_match,
    search_contacts,
)


# Files used by the app.
APP_FOLDER = Path(__file__).resolve().parents[1]
DATA_FOLDER = APP_FOLDER / "data"
manager = ContactManager(DATA_FOLDER / "contacts.json", DATA_FOLDER / "settings.json")
manager.settings = manager.load_settings()

# Only these result counts are offered in Settings.
saved_limit = manager.settings.get("search_result_limit", 10)
result_limit = saved_limit if saved_limit in {5, 10, 20} else 10


# Small screen helpers
def divider(character="─", width=66):
    """Print one horizontal line in the terminal."""
    print(character * width)


def heading(text):
    """Print the title area used by every screen."""
    print()
    divider("═")
    print(text.center(66))
    divider("═")


def pause():
    """Wait for Enter so the user can read the current screen."""
    input("\nPress ENTER to continue...")


def choose_number(message, allowed_numbers=None):
    """Read a menu number and return None when the input is not valid."""
    answer = input(message).strip()
    if not answer:
        return None
    if not answer.isdigit():
        print("Please enter a number.")
        return None

    number = int(answer)
    if allowed_numbers is not None and number not in allowed_numbers:
        print("That option is not available.")
        return None
    return number


def ask_for_name():
    """Ask for a name and offer autocomplete when prompt_toolkit is installed."""
    names = [contact["name"] for contact in manager.sorted_contacts()]
    if not HAS_AUTOCOMPLETE:
        return input("Type a name (0 = back): ").strip()

    completer = WordCompleter(names, ignore_case=True, match_middle=False)
    return interactive_prompt(
        "Type a name (TAB = choices, arrows = select, ENTER = search): ",
        completer=completer,
        complete_style=CompleteStyle.MULTI_COLUMN,
        complete_while_typing=False,
    ).strip()


def print_contact(contact, show_id=False):
    """Print one contact in the same layout on every screen."""
    if show_id:
        print(f"[{contact['id']}] {contact['name']}")
    else:
        print(contact["name"])
    print(f"    Phone : {compact_phone(contact['phone'])}")
    if contact.get("email"):
        print(f"    Email : {contact['email']}")
    if contact.get("note"):
        print(f"    Note  : {contact['note']}")
    print(f"    Calls : {contact.get('call_count', 0)}")


# Search screens
def show_results(results):
    """Print the contact matches returned by a search."""
    for number, result in enumerate(results, start=1):
        contact = result["contact"]
        print(f"{number}. {contact['name']}  |  score: {result['score']}")
        print(f"   {compact_phone(contact['phone'])}")
        print("   Why: " + ", ".join(result["reasons"]))
        print()


def select_result(results, query):
    """Ask which search result is correct, then open its details."""
    allowed_numbers = set(range(len(results) + 1))
    while True:
        choice = choose_number(
            "Which contact is correct? Enter its number (0 = Back): ",
            allowed_numbers,
        )
        if choice is None:
            continue
        if choice == 0:
            return
        show_search_details(query, results[choice - 1]["contact"])
        return


def search_screen():
    """Search contacts by name and let the user choose a result."""
    heading("SEARCH CONTACTS")
    query = ask_for_name()
    if not query or query == "0":
        return

    suggestions = manager.autocomplete(query)
    if suggestions:
        print("\nAutocomplete suggestions:")
        for contact in suggestions:
            print(f"  • {contact['name']}")

    embedding_settings = None
    if manager.settings.get("embeddings_enabled"):
        embedding_settings = manager.settings
    results = search_contacts(
        manager.contacts,
        query,
        limit=result_limit,
        embedding_settings=embedding_settings,
    )

    print()
    divider()
    print(f"RESULTS FOR: {query!r}")
    divider()
    if not results:
        print("No matching contacts found.")
        print("Tip: try the beginning of the name or check the spelling.")
        pause()
        return

    show_results(results)
    select_result(results, query)


def show_search_details(query, contact):
    """Show how each name-search method handled the selected contact."""
    exact_contact, linear_checks = linear_search_name(manager.contacts, query)
    sorted_contacts = manager.sorted_contacts()
    sorted_contact, binary_checks = binary_search_name(sorted_contacts, query)

    autocomplete_found = False
    for suggestion in manager.autocomplete(query):
        if suggestion["id"] == contact["id"]:
            autocomplete_found = True
            break

    spelling_similarity = best_name_similarity(query, contact["name"])
    pronunciation_found = phonetic_name_match(query, contact["name"])

    embedding_settings = manager.settings if manager.settings.get("embeddings_enabled") else None
    ranked_results = search_contacts(manager.contacts, query, embedding_settings=embedding_settings)
    ranking_position = None
    for number, result in enumerate(ranked_results, start=1):
        if result["contact"]["id"] == contact["id"]:
            ranking_position = number
            break

    exact_found = exact_contact is not None and exact_contact["id"] == contact["id"]
    sorted_found = sorted_contact is not None and sorted_contact["id"] == contact["id"]

    heading(f"SEARCH DETAILS: {contact['name']}")
    print(f"Query: {query!r}    Contacts searched: {len(manager.contacts)}")
    divider()
    print(f"{'Search method':<22} {'Found contact?':<25} {'Details':>15}")
    divider()
    print(f"{'Exact scan':<22} {str(exact_found):<25} {str(linear_checks) + ' checks':>15}")
    print(f"{'Sorted lookup':<22} {str(sorted_found):<25} {str(binary_checks) + ' checks':>15}")
    print(f"{'Autocomplete':<22} {str(autocomplete_found):<25} {'prefix match':>15}")
    print(f"{'Spelling similarity':<22} {str(spelling_similarity >= 0.30):<25} {str(int(spelling_similarity * 100)) + '% similar':>15}")
    print(f"{'Pronunciation match':<22} {str(pronunciation_found):<25} {'phonetic':>15}")

    rank_text = f"position {ranking_position}" if ranking_position else "not ranked"
    print(f"{'Final ranking':<22} {str(ranking_position is not None):<25} {rank_text:>15}")
    pause()


# Contact screens
def add_contact_screen():
    """Ask for contact details and save the new contact."""
    heading("ADD CONTACT")
    name = input("Name  : ").strip()
    phone = compact_phone(input("Phone : ").strip())
    if not name or not phone:
        print("Name and phone are required. Contact was not added.")
        pause()
        return

    email = input("Email (optional): ").strip()
    note = input("Note  (optional): ").strip()
    duplicates = find_possible_duplicates(manager.contacts, name, phone)
    if duplicates:
        print("\nPossible duplicate contact(s):")
        for item in duplicates:
            old_contact = item["contact"]
            print(f"  • {old_contact['name']} — {item['similarity']}% similar")
            print(f"    Reason: {item['reason']}")
        answer = input("Add this contact anyway? (y/N): ").strip().lower()
        if answer != "y":
            print("Contact was not added.")
            pause()
            return

    manager.add_contact(name, phone, email, note)
    print(f"\n{name} was added successfully.")
    pause()


def view_contacts_screen():
    """List all contacts and let the user open one by ID."""
    heading("ALL CONTACTS")
    if not manager.contacts:
        print("No contacts saved yet.")
        pause()
        return

    for contact in manager.sorted_contacts():
        print_contact(contact, show_id=True)
        divider()

    contact_id = choose_number("Open contact ID (0 = back): ")
    if not contact_id:
        return
    if not manager.find_by_id(contact_id):
        print("No contact has that ID.")
        pause()
        return
    contact_details_screen(contact_id)


def contact_details_screen(contact_id):
    """Show one contact and allow recording a call or deleting it."""
    while True:
        contact = manager.find_by_id(contact_id)
        if not contact:
            return

        heading("CONTACT DETAILS")
        print_contact(contact)
        divider()
        print("1. Record a call")
        print("2. Delete contact")
        print("3. Back")

        choice = choose_number("Choose an option: ", {1, 2, 3})
        if choice == 1:
            manager.record_call(contact_id)
            print(f"Call recorded for {contact['name']}.")
            pause()
        elif choice == 2:
            answer = input(f"Delete {contact['name']}? (y/N): ").strip().lower()
            if answer == "y":
                manager.delete_contact(contact_id)
                print("Contact deleted.")
                pause()
                return
        elif choice == 3:
            return


# Embedding settings
def save_provider(provider):
    """Make one provider the active embedding provider and save the choice."""
    keys = ["embedding_provider", "provider_name", "api_url", "api_key", "embedding_model"]
    for key in keys:
        manager.settings[key] = provider.get(key, "")
    manager.save_settings()


def built_in_providers():
    """Return the local embedding providers shown in the Settings menu."""
    return [
        (
            "Ollama (local)",
            {
                "embedding_provider": "ollama",
                "provider_name": "Ollama",
                "api_url": "http://localhost:11434",
                "api_key": "",
                "embedding_model": "bge-m3:567m",
            },
        ),
        (
            "LM Studio (local)",
            {
                "embedding_provider": "openai_compatible",
                "provider_name": "LM Studio",
                "api_url": "http://localhost:1234/v1",
                "api_key": "",
                "embedding_model": "",
            },
        ),
    ]


def discover_models(provider):
    """Ask a provider for its available embedding models."""
    base_url = provider.get("api_url", "").rstrip("/")
    headers = {"User-Agent": "OxyLedger/1.0"}
    if provider.get("api_key"):
        headers["Authorization"] = f"Bearer {provider['api_key']}"

    if provider.get("embedding_provider") == "ollama":
        url = base_url + "/api/tags"
    else:
        if base_url.endswith("/embeddings"):
            base_url = base_url[:-len("/embeddings")]
        url = base_url + "/models"

    try:
        with urlopen(Request(url, headers=headers), timeout=8) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (URLError, HTTPError, TimeoutError, OSError, json.JSONDecodeError):
        return []

    if provider.get("embedding_provider") == "ollama":
        return [item["name"] for item in data.get("models", []) if item.get("name")]

    models = []
    for item in data.get("data", data.get("models", [])):
        model_name = item.get("id") or item.get("name")
        if model_name:
            models.append(model_name)
    return models


def choose_model(models):
    """Print a model list and return the selected model name."""
    for number, model in enumerate(models, start=1):
        print(f"{number}. {model}")
    selected = choose_number("Choose model: ", set(range(1, len(models) + 1)))
    if selected:
        return models[selected - 1]
    return ""


def select_embedding_provider():
    """Choose a local provider or a saved API provider."""
    heading("SELECT EMBEDDING PROVIDER")
    choices = built_in_providers()
    for provider in manager.settings.get("saved_api_providers", []):
        choices.append((provider.get("provider_name", "Custom API"), provider))

    for number, (name, _) in enumerate(choices, start=1):
        print(f"{number}. {name}")
    print("0. Back")

    selected = choose_number("Select provider: ", set(range(len(choices) + 1)))
    if selected:
        name, provider = choices[selected - 1]
        save_provider(provider)
        print(f"Selected {name}.")
        pause()


def select_embedding_model():
    """Choose an available model or type a model name manually."""
    provider = {
        "embedding_provider": manager.settings.get("embedding_provider", "ollama"),
        "api_url": manager.settings.get("api_url", ""),
        "api_key": manager.settings.get("api_key", ""),
    }
    heading("SELECT EMBEDDING MODEL")
    print(f"Provider: {manager.settings.get('provider_name', 'Ollama')}")
    print("Looking for available models...")
    models = discover_models(provider)

    if models:
        model = choose_model(models)
    else:
        print("Could not find models automatically.")
        model = input("Type the model ID (or ENTER to keep current): ").strip()

    if model:
        manager.settings["embedding_model"] = model
        manager.settings["models"] = models or [model]
        manager.save_settings()
        print(f"Selected model {model}.")
        pause()


def add_api_provider():
    """Save an API provider and the embedding model chosen for it."""
    name = input("Provider name: ").strip()
    if not name:
        print("Provider name is required.")
        pause()
        return

    api_key = getpass("API key (input hidden, ENTER for none): ").strip()
    default_url = "https://api.openai.com/v1"
    base_url = input(f"Provider endpoint [ENTER for {default_url}]: ").strip() or default_url
    if not base_url.endswith("/embeddings"):
        base_url = base_url.rstrip("/") + "/embeddings"

    provider = {
        "embedding_provider": "api",
        "provider_name": name,
        "api_url": base_url,
        "api_key": api_key,
        "embedding_model": "",
    }
    print("\nLooking for models from this provider...")
    models = discover_models(provider)

    if models:
        model = choose_model(models)
        if not model:
            model = input("Model ID: ").strip()
    else:
        print("Could not list models automatically.")
        model = input("Model ID: ").strip()

    if not model:
        print("No model selected; provider was not added.")
        pause()
        return

    provider["embedding_model"] = model
    provider["models"] = models or [model]
    manager.settings.setdefault("saved_api_providers", []).append(provider)
    save_provider(provider)

    # API keys are private, so restrict the settings file when the system supports it.
    try:
        manager.settings_file.chmod(0o600)
    except OSError:
        pass

    print(f"Added and selected {name}.")
    pause()


def add_local_provider():
    """Select a local Ollama or LM Studio provider and look for its models."""
    choices = built_in_providers()
    print("1. Ollama — http://localhost:11434")
    print("2. LM Studio — http://localhost:1234/v1")
    selected = choose_number("Choose local provider: ", {1, 2})
    if not selected:
        return

    _, provider = choices[selected - 1]
    save_provider(provider)
    models = discover_models(provider)
    if models:
        print("Models found:")
        model = choose_model(models)
        if model:
            manager.settings["embedding_model"] = model
        manager.settings["models"] = models
        manager.save_settings()
    else:
        print("No models found. Start the local provider, then use Select model.")
    pause()


def add_embedding_provider():
    """Let the user add an API provider or choose a local provider."""
    heading("ADD EMBEDDING PROVIDER")
    print("1. Add API provider")
    print("2. Add local provider (Ollama or LM Studio)")
    print("0. Back")
    choice = choose_number("Choose an option: ", {0, 1, 2})
    if choice == 1:
        add_api_provider()
    elif choice == 2:
        add_local_provider()


def settings_screen():
    """Manage embeddings and the number of search results shown."""
    global result_limit
    heading("SETTINGS")
    embedding_status = "ON" if manager.settings.get("embeddings_enabled", False) else "OFF"
    print(f"Search results shown: {result_limit}")
    print(f"1. Embeddings: {embedding_status}")
    print(f"2. Provider: {manager.settings.get('provider_name', 'Ollama')}")
    print(f"3. Model: {manager.settings.get('embedding_model', 'bge-m3:567m')}")
    print("4. Add provider")
    print("5. Change result count")
    print("0. Back")

    choice = choose_number("Choose an option: ", {0, 1, 2, 3, 4, 5})
    if choice == 1:
        current_value = manager.settings.get("embeddings_enabled", False)
        manager.settings["embeddings_enabled"] = not current_value
        manager.save_settings()
    elif choice == 2:
        select_embedding_provider()
    elif choice == 3:
        select_embedding_model()
    elif choice == 4:
        add_embedding_provider()
    elif choice == 5:
        new_limit = choose_number("Show how many results? (5, 10, or 20): ", {5, 10, 20})
        if new_limit:
            result_limit = new_limit
            manager.settings["search_result_limit"] = new_limit
            manager.save_settings()


# Home screen
def main_menu():
    """Keep showing the home menu until the user exits the application."""
    while True:
        # Clear the terminal before returning to the home screen.
        print("\033[2J\033[H", end="")
        heading("OXYLEDGER")
        print(f"Contacts saved: {len(manager.contacts)}")
        print()
        print("1. Search contacts")
        print("2. Add contact")
        print("3. View all contacts")
        print("4. Settings")
        print("5. Exit")
        divider()

        choice = choose_number("Choose an option: ", {1, 2, 3, 4, 5})
        if choice == 1:
            search_screen()
        elif choice == 2:
            add_contact_screen()
        elif choice == 3:
            view_contacts_screen()
        elif choice == 4:
            settings_screen()
        elif choice == 5:
            print("\nGoodbye. Your contacts have been saved.")
            return


if __name__ == "__main__":
    main_menu()
