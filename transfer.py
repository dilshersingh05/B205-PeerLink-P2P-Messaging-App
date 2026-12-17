"""Length-prefixed frames and local attachment storage for PeerLink."""

import json
import re
import struct
from pathlib import Path


PREFIX = struct.Struct('!II')
HEADER_LIMIT = 4096
FILE_LIMIT = 10 * 1024 * 1024
TEXT_LIMIT = 4000


def valid_alias(alias):
    return isinstance(alias, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,24}', alias) is not None


def safe_name(name):
    if not isinstance(name, str):
        raise ValueError('Attachment name is missing')
    name = name.replace('\\', '/').rsplit('/', 1)[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f]', '-', name).strip('. ')
    if not 1 <= len(name) <= 160:
        raise ValueError('Invalid attachment name')
    if re.fullmatch(r'(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])', name.split('.')[0]):
        name = 'file-' + name
    return name


def read_exact(reader, size):
    data = reader.read(size)
    if len(data) != size:
        raise ValueError('Incomplete PeerLink frame')
    return data


def read_frame(reader):
    # The two big-endian lengths precede both variable-length sections.
    header_size, body_size = PREFIX.unpack(read_exact(reader, PREFIX.size))
    if not 1 <= header_size <= HEADER_LIMIT or body_size > FILE_LIMIT:
        raise ValueError('Invalid PeerLink frame size')
    header = json.loads(read_exact(reader, header_size).decode('utf-8'))
    if not isinstance(header, dict):
        raise ValueError('Expected a PeerLink object')
    return header, read_exact(reader, body_size)


def write_frame(writer, header, data=b''):
    metadata = json.dumps(header, ensure_ascii=True, separators=(',', ':')).encode('ascii')
    if len(metadata) > HEADER_LIMIT or len(data) > FILE_LIMIT:
        raise ValueError('PeerLink frame is too large')
    writer.write(PREFIX.pack(len(metadata), len(data)))
    writer.write(metadata)
    writer.write(data)
    writer.flush()


def read_attachment(path):
    with path.open('rb') as stream:
        data = stream.read(FILE_LIMIT + 1)
    if len(data) > FILE_LIMIT:
        raise ValueError('Attachments are limited to 10 MiB')
    return data


def store_attachment(folder, filename, content):
    folder.mkdir(parents=True, exist_ok=True)
    original = Path(safe_name(filename))
    destination = folder / original
    number = 1
    while True:
        try:
            handle = destination.open('xb')
        except FileExistsError:
            # Exclusive creation also protects against simultaneous transfers.
            number += 1
            destination = folder / f'{original.stem}_{number}{original.suffix}'
            continue
        try:
            with handle:
                handle.write(content)
        except OSError:
            destination.unlink(missing_ok=True)
            raise
        return destination
