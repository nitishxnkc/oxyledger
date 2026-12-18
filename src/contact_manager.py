"""Save contacts and find names for the OxyLedger terminal app."""

import json
import math
import re
from datetime import date, datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen


# Each letter group has the same Soundex number.
SOUNDEX_NUMBERS = {
    "B": "1", "F": "1", "P": "1", "V": "1",
    "C": "2", "G": "2", "J": "2", "K": "2", "Q": "2", "S": "2", "X": "2", "Z": "2",
    "D": "3", "T": "3", "L": "4", "M": "5", "N": "5", "R": "6",
}


# Text and phone helpers
def normalise_text(value):
    """Make text easy to compare by keeping only lowercase letters and digits."""
    return re.sub(r"[^a-z0-9]", "", value.lower())


def normalise_phone(phone):
    """Remove spaces, plus signs, and punctuation from a phone number."""
    return re.sub(r"\D", "", phone)


def compact_phone(phone):
    """Show an international phone number in a short, readable format."""
    digits = normalise_phone(phone)
    if not digits:
        return phone.strip()
    if not phone.strip().startswith("+"):
        return digits

    # These are the country-code lengths used by the included contact data.
    country_length = 2 if digits.startswith(("33", "86", "91")) else 1
    return f"+{digits[:country_length]} {digits[country_length:]}"


def words_in(value):
    """Return clean words from a name or search query."""
    words = []
    for word in value.split():
        clean_word = normalise_text(word)
        if clean_word:
            words.append(clean_word)
    return words


# Exact lookup and autocomplete
def merge_sort_contacts(contacts):
    """Return a new contact list sorted by name."""
    if len(contacts) <= 1:
        return contacts[:]

    middle = len(contacts) // 2
    left_side = merge_sort_contacts(contacts[:middle])
    right_side = merge_sort_contacts(contacts[middle:])
    sorted_contacts = []
    left_index = 0
    right_index = 0

    # Take the smaller name from the front of either half.
    while left_index < len(left_side) and right_index < len(right_side):
        left_name = normalise_text(left_side[left_index]["name"])
        right_name = normalise_text(right_side[right_index]["name"])
        if left_name <= right_name:
            sorted_contacts.append(left_side[left_index])
            left_index += 1
        else:
            sorted_contacts.append(right_side[right_index])
            right_index += 1

    sorted_contacts.extend(left_side[left_index:])
    sorted_contacts.extend(right_side[right_index:])
    return sorted_contacts


def binary_search_name(sorted_contacts, query):
    """Find one exact name in a sorted list and count the checks made."""
    wanted_name = normalise_text(query)
    low = 0
    high = len(sorted_contacts) - 1
    checks = 0

    while low <= high:
        middle = (low + high) // 2
        checks += 1
        middle_name = normalise_text(sorted_contacts[middle]["name"])

        if middle_name == wanted_name:
            return sorted_contacts[middle], checks
        if middle_name < wanted_name:
            low = middle + 1
        else:
            high = middle - 1

    return None, checks


def linear_search_name(contacts, query):
    """Check saved contacts one by one for an exact name."""
    wanted_name = normalise_text(query)
    checks = 0

    for contact in contacts:
        checks += 1
        if normalise_text(contact["name"]) == wanted_name:
            return contact, checks

    return None, checks


class TrieNode:
    """Store one prefix, its next letters, and matching contact IDs."""

    def __init__(self):
        self.children = {}
        self.contact_ids = []


class ContactTrie:
    """Store contact names so their starting letters can be suggested quickly."""

    def __init__(self):
        self.root = TrieNode()

    def insert(self, name, contact_id):
        """Add one contact name to the autocomplete tree."""
        node = self.root
        for letter in normalise_text(name):
            if letter not in node.children:
                node.children[letter] = TrieNode()
            node = node.children[letter]
            if contact_id not in node.contact_ids:
                node.contact_ids.append(contact_id)

    def suggest(self, prefix, limit=5):
        """Return IDs whose names begin with the given prefix."""
        node = self.root
        for letter in normalise_text(prefix):
            if letter not in node.children:
                return []
            node = node.children[letter]
        return node.contact_ids[:limit]


def build_trie(contacts):
    """Build one autocomplete tree from all contacts."""
    trie = ContactTrie()
    for contact in contacts:
        trie.insert(contact["name"], contact["id"])
    return trie


# Spelling and pronunciation matching
def levenshtein_distance(first, second):
    """Count the smallest number of letter edits needed to change one text into another."""
    first = normalise_text(first)
    second = normalise_text(second)

    if not first:
        return len(second)
    if not second:
        return len(first)

    previous_row = list(range(len(second) + 1))
    for first_position, first_letter in enumerate(first, start=1):
        current_row = [first_position]
        for second_position, second_letter in enumerate(second, start=1):
            add_letter = current_row[second_position - 1] + 1
            remove_letter = previous_row[second_position] + 1
            change_letter = previous_row[second_position - 1]
            if first_letter != second_letter:
                change_letter += 1
            current_row.append(min(add_letter, remove_letter, change_letter))
        previous_row = current_row

    return previous_row[-1]


def name_similarity(first, second):
    """Turn edit distance into a score from 0 to 1, where 1 means the same."""
    first = normalise_text(first)
    second = normalise_text(second)
    longest_text = max(len(first), len(second), 1)
    distance = levenshtein_distance(first, second)
    return max(0.0, 1.0 - distance / longest_text)


def best_name_similarity(query, full_name):
    """Find the best spelling score for a full name or any part of it."""
    best_score = name_similarity(query, full_name)
    for name_part in full_name.split():
        best_score = max(best_score, name_similarity(query, name_part))
    return best_score


def compressed_name(value):
    """Remove vowels after the first letter to handle shorthand typed names."""
    clean_text = normalise_text(value)
    return clean_text[:1] + "".join(letter for letter in clean_text[1:] if letter not in "aeiou")


def soundex(value):
    """Create a short Soundex code for names that sound alike."""
    letters = re.sub(r"[^A-Za-z]", "", value).upper()
    if not letters:
        return ""

    code = letters[0]
    previous_number = SOUNDEX_NUMBERS.get(letters[0], "")
    for letter in letters[1:]:
        number = SOUNDEX_NUMBERS.get(letter, "")
        if number and number != previous_number:
            code += number
        previous_number = number
        if len(code) == 4:
            break

    return (code + "000")[:4]


def phonetic_name_match(query, full_name):
    """Check whether every typed word sounds like a part of the contact name."""
    query_words = re.findall(r"[A-Za-z]+", query)
    name_words = re.findall(r"[A-Za-z]+", full_name)

    if not query_words or not name_words:
        return False

    for typed_word in query_words:
        found_sound_match = False
        for name_word in name_words:
            same_sound = soundex(typed_word) == soundex(name_word)
            close_spelling = name_similarity(typed_word, name_word) >= 0.50
            if same_sound and close_spelling:
                found_sound_match = True
                break
        if not found_sound_match:
            return False

    return True


def days_since(last_called):
    """Return how many days have passed since the last call."""
    try:
        call_date = datetime.strptime(last_called, "%Y-%m-%d").date()
        return max(0, (date.today() - call_date).days)
    except (TypeError, ValueError):
        return 365


def spelling_score(query, full_name):
    """Return spelling similarity and whether the first name is a close match."""
    query_words = words_in(query)
    name_words = words_in(full_name)

    if len(query_words) < 2 or not name_words:
        return best_name_similarity(query, full_name), False

    # Give the first typed word most of the weight because it is usually a first name.
    first_word_score = max(name_similarity(query_words[0], word) for word in name_words)
    other_scores = []
    for query_word in query_words[1:]:
        other_scores.append(max(name_similarity(query_word, word) for word in name_words))

    other_words_score = sum(other_scores) / len(other_scores)
    first_name_close = name_similarity(query_words[0], name_words[0]) >= 0.45
    return first_word_score * 0.75 + other_words_score * 0.25, first_name_close


def shorthand_score(query, full_name):
    """Compare names after removing vowels, for inputs such as 'kbr chtrj'."""
    short_query = compressed_name(query)
    best_score = name_similarity(short_query, compressed_name(full_name))
    for name_part in full_name.split():
        best_score = max(best_score, name_similarity(short_query, compressed_name(name_part)))
    return best_score * 0.92


# Optional embedding search
def cosine_similarity(first_vector, second_vector):
    """Return how close two embedding vectors are, from -1 to 1."""
    dot_product = sum(first * second for first, second in zip(first_vector, second_vector))
    first_size = math.sqrt(sum(number * number for number in first_vector))
    second_size = math.sqrt(sum(number * number for number in second_vector))
    if first_size == 0 or second_size == 0:
        return 0.0
    return dot_product / (first_size * second_size)


def contact_text_for_embedding(contact):
    """Return the contact text that is safe and useful to send to an embedding model."""
    text = contact["name"]
    if contact.get("note"):
        text += ". " + contact["note"]
    return text


def embedding_url(settings):
    """Return the correct embedding address for the selected provider."""
    provider = settings.get("embedding_provider", "ollama")
    base_url = settings.get("api_url", "").rstrip("/")

    if provider == "ollama":
        return (base_url or "http://localhost:11434") + "/api/embed"
    if provider in {"openai_compatible", "lm_studio"}:
        base_url = base_url or "http://localhost:1234/v1"
        return base_url if base_url.endswith("/embeddings") else base_url + "/embeddings"
    if provider == "api":
        return base_url
    return ""


def read_embedding_vectors(response_data):
    """Read vectors from either Ollama's or an OpenAI-style response."""
    if "embeddings" in response_data:
        return response_data["embeddings"]

    items = response_data.get("data", [])
    items.sort(key=lambda item: item.get("index", 0))
    return [item.get("embedding", []) for item in items]


def embedding_similarity_scores(contacts, query, settings):
    """Get one embedding similarity score for every contact, or an empty dictionary."""
    model_name = settings.get("embedding_model", "").strip()
    url = embedding_url(settings)
    if not model_name or not url:
        return {}

    texts = [query]
    for contact in contacts:
        texts.append(contact_text_for_embedding(contact))

    request_data = json.dumps({"model": model_name, "input": texts}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if settings.get("api_key"):
        headers["Authorization"] = f"Bearer {settings['api_key']}"

    request = Request(url, data=request_data, headers=headers, method="POST")
    try:
        with urlopen(request, timeout=30) as response:
            response_data = json.loads(response.read().decode("utf-8"))
    except (URLError, TimeoutError, OSError, json.JSONDecodeError):
        return {}

    vectors = read_embedding_vectors(response_data)
    if len(vectors) != len(texts):
        return {}

    query_vector = vectors[0]
    scores = {}
    for contact, vector in zip(contacts, vectors[1:]):
        scores[contact["id"]] = cosine_similarity(query_vector, vector)
    return scores


def embedding_ranks(scores):
    """Change raw embedding scores into values from 0 to 1 for ranking."""
    if not scores:
        return {}

    lowest_score = min(scores.values())
    highest_score = max(scores.values())
    score_range = highest_score - lowest_score
    if score_range == 0:
        return {contact_id: 0.0 for contact_id in scores}

    ranks = {}
    for contact_id, score in scores.items():
        ranks[contact_id] = (score - lowest_score) / score_range
    return ranks


# Contact ranking and duplicate checking
def contact_score(contact, query, embedding_score=None, embedding_rank=0.0):
    """Give one contact a score and simple reasons for that score."""
    clean_query = normalise_text(query)
    clean_name = normalise_text(contact["name"])
    score = 0.0
    reasons = []

    if clean_query == clean_name:
        score += 100
        reasons.append("exact name match")
    elif clean_name.startswith(clean_query):
        score += 75
        reasons.append("prefix match")

    similarity, first_name_close = spelling_score(query, contact["name"])
    similarity = max(similarity, shorthand_score(query, contact["name"]))
    if first_name_close:
        score += 28
        reasons.append("first name is a close match")
    if len(clean_query) >= 3 and similarity >= 0.30:
        score += similarity * 50
        reasons.append(f"similar spelling ({int(similarity * 100)}%)")

    first_name = contact["name"].split()[0]
    if clean_query and normalise_text(first_name).startswith(clean_query[0]):
        score += 35
        reasons.append("same starting letter")
    if len(clean_query) >= 3 and phonetic_name_match(query, contact["name"]):
        score += 20
        reasons.append("similar pronunciation")

    if embedding_score is not None and embedding_rank >= 0.80:
        score += embedding_rank * 25
        reasons.append(f"top embedding candidate ({int(embedding_score * 100)}%)")

    # Call history is a small tie-breaker after name matching.
    call_count = int(contact.get("call_count", 0))
    if call_count:
        score += min(call_count, 10)
        reasons.append(f"called {call_count} time(s)")
    if days_since(contact.get("last_called", "")) <= 7:
        score += 8
        reasons.append("called recently")

    return score, reasons


def has_name_reason(reasons):
    """Return True when the result matched because of the typed name."""
    name_words = ("match", "spelling", "pronunciation", "embedding", "first name")
    for reason in reasons:
        if any(word in reason for word in name_words):
            return True
    return False


def search_contacts(contacts, query, limit=5, embedding_settings=None):
    """Return the best name matches, highest score first."""
    if not normalise_text(query):
        return []

    use_embeddings = bool(embedding_settings) and len(normalise_text(query)) >= 3
    if use_embeddings:
        embedding_scores = embedding_similarity_scores(contacts, query, embedding_settings)
    else:
        embedding_scores = {}
    ranks = embedding_ranks(embedding_scores)

    results = []
    for contact in contacts:
        score, reasons = contact_score(
            contact,
            query,
            embedding_scores.get(contact["id"]),
            ranks.get(contact["id"], 0.0),
        )
        if has_name_reason(reasons):
            results.append({"contact": contact, "score": round(score, 1), "reasons": reasons})

    results.sort(key=lambda result: (result["score"], result["contact"]["id"]), reverse=True)
    return results[:limit]


def find_possible_duplicates(contacts, name, phone):
    """Return contacts with the same phone number or a very similar name."""
    possible_duplicates = []
    clean_phone = normalise_phone(phone)

    for contact in contacts:
        same_phone = clean_phone and clean_phone == normalise_phone(contact["phone"])
        similarity = best_name_similarity(name, contact["name"])
        if not same_phone and similarity < 0.78:
            continue

        reason = "same phone number" if same_phone else "very similar name"
        if same_phone and similarity >= 0.55:
            reason = "same phone number and similar name"
        possible_duplicates.append({
            "contact": contact,
            "similarity": round(similarity * 100),
            "reason": reason,
        })

    return possible_duplicates


# Local JSON storage
class ContactManager:
    """Load, save, and update OxyLedger contacts and settings."""

    def __init__(self, contact_file, settings_file):
        self.contact_file = Path(contact_file)
        self.settings_file = Path(settings_file)
        self.contacts = self.load_contacts()
        self.settings = {}

    def load_contacts(self):
        """Read contacts from JSON, or create an empty file when needed."""
        if not self.contact_file.exists():
            self.contact_file.parent.mkdir(parents=True, exist_ok=True)
            self.contact_file.write_text("[]\n", encoding="utf-8")
            return []

        try:
            saved_contacts = json.loads(self.contact_file.read_text(encoding="utf-8"))
            return saved_contacts if isinstance(saved_contacts, list) else []
        except (json.JSONDecodeError, OSError):
            return []

    def save_contacts(self):
        """Save all current contacts to JSON."""
        self.contact_file.parent.mkdir(parents=True, exist_ok=True)
        self.contact_file.write_text(json.dumps(self.contacts, indent=2), encoding="utf-8")

    def load_settings(self):
        """Read saved settings, or return an empty dictionary."""
        if not self.settings_file.exists():
            return {}
        try:
            saved_settings = json.loads(self.settings_file.read_text(encoding="utf-8"))
            return saved_settings if isinstance(saved_settings, dict) else {}
        except (json.JSONDecodeError, OSError):
            return {}

    def save_settings(self):
        """Save current settings to JSON."""
        self.settings_file.parent.mkdir(parents=True, exist_ok=True)
        self.settings_file.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")

    def next_id(self):
        """Return the next free numeric ID."""
        largest_id = 0
        for contact in self.contacts:
            largest_id = max(largest_id, contact["id"])
        return largest_id + 1

    def add_contact(self, name, phone, email="", note=""):
        """Create, save, and return a new contact."""
        contact = {
            "id": self.next_id(),
            "name": name.strip(),
            "phone": phone.strip(),
            "email": email.strip(),
            "note": note.strip(),
            "call_count": 0,
            "last_called": "",
        }
        self.contacts.append(contact)
        self.save_contacts()
        return contact

    def delete_contact(self, contact_id):
        """Delete one contact and return whether it was found."""
        old_count = len(self.contacts)
        self.contacts = [contact for contact in self.contacts if contact["id"] != contact_id]
        was_deleted = len(self.contacts) != old_count
        if was_deleted:
            self.save_contacts()
        return was_deleted

    def record_call(self, contact_id):
        """Increase the call count and save today's date for one contact."""
        contact = self.find_by_id(contact_id)
        if not contact:
            return False

        contact["call_count"] = int(contact.get("call_count", 0)) + 1
        contact["last_called"] = date.today().isoformat()
        self.save_contacts()
        return True

    def find_by_id(self, contact_id):
        """Return the contact with this ID, or None when it does not exist."""
        for contact in self.contacts:
            if contact["id"] == contact_id:
                return contact
        return None

    def sorted_contacts(self):
        """Return contacts sorted by name without changing their saved order."""
        return merge_sort_contacts(self.contacts)

    def autocomplete(self, prefix, limit=5):
        """Return contacts whose names start with the typed prefix."""
        trie = build_trie(self.contacts)
        contact_ids = trie.suggest(prefix, limit)
        matches = []
        for contact_id in contact_ids:
            contact = self.find_by_id(contact_id)
            if contact:
                matches.append(contact)
        return matches
