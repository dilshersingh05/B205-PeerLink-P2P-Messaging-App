"""Store manually configured peer addresses for a PeerLink profile."""

import json
import logging

from transfer import valid_alias


class AddressBook:
    def __init__(self, path):
        self.path = path
        self.entries = {}
        try:
            saved = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(saved, dict):
                raise ValueError('Expected a contact list')
            for alias, address in saved.items():
                if (valid_alias(alias) and isinstance(address, list) and len(address) == 2
                        and isinstance(address[0], str) and address[0]
                        and type(address[1]) is int and 1 <= address[1] <= 65535):
                    self.entries[alias] = (address[0], address[1])
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as error:
            logging.warning('Could not read contacts: %s', error)

    def add(self, alias, host, port):
        if not valid_alias(alias) or not host or not 1 <= port <= 65535:
            raise ValueError('Enter a valid alias, host and port')
        self.save({**self.entries, alias: (host, port)})

    def remove(self, alias):
        updated = self.entries.copy()
        if updated.pop(alias, None) is None:
            raise ValueError(f'No contact named {alias}')
        self.save(updated)

    def save(self, entries):
        # Replace the old address book only after a complete snapshot is written.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps(entries, indent=2), encoding='utf-8')
        temporary.replace(self.path)
        self.entries = entries
