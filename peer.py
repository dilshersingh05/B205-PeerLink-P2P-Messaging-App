"""PeerLink transport with one direct connection per transfer."""

import logging
import socket
import socketserver
from transfer import TEXT_LIMIT, read_attachment, read_frame, safe_name, store_attachment, valid_alias, write_frame


SOCKET_TIMEOUT = 12


def send(address, sender, port, kind, value):
    """Open a direct connection, send one bounded frame, and check its reply."""
    fields = {'version': 1, 'sender': sender, 'port': port, 'kind': kind}
    if kind == 'text':
        if not value.strip() or len(value) > TEXT_LIMIT:
            raise ValueError(f'Enter 1–{TEXT_LIMIT} characters')
        content = value.encode('utf-8')
    elif kind in ('file', 'photo'):
        fields['name'] = safe_name(value.name)
        content = read_attachment(value)
    elif kind == 'probe':
        content = b''
    else:
        raise ValueError('Unknown message kind')
    with socket.create_connection(address, timeout=SOCKET_TIMEOUT) as connection:
        with connection.makefile('rwb') as stream:
            write_frame(stream, fields, content)
            reply, payload = read_frame(stream)
    if payload or reply.get('ok') is not True:
        raise ValueError(str(reply.get('error', 'The peer rejected the message')))
    return reply.get('peer')


class IncomingMessage(socketserver.StreamRequestHandler):
    timeout = SOCKET_TIMEOUT

    def handle(self):
        try:
            sender, port, kind, detail = self.receive()
        except (OSError, ValueError) as error:
            logging.warning('Rejected transfer from %s (%s)', self.client_address[0], error)
            try:
                write_frame(self.wfile, {'ok': False, 'error': 'Could not accept the transfer'})
            except OSError:
                pass
            return
        # Return the observed IP and advertised listener port for direct replies.
        if kind != 'probe':
            self.server.on_message(sender, (self.client_address[0], port), kind, detail)
        try:
            write_frame(self.wfile, {'ok': True, 'peer': self.server.name})
            logging.info('Accepted %s from %s', kind, sender)
        except OSError as error:
            logging.debug('Could not acknowledge transfer: %s', error)

    def receive(self):
        """Validate the sender's advertised endpoint before displaying or saving content."""
        fields, content = read_frame(self.rfile)
        sender = fields.get('sender')
        kind = fields.get('kind')
        port = fields.get('port')
        if fields.get('version') != 1 or not valid_alias(sender) or type(port) is not int or not 1 <= port <= 65535:
            raise ValueError('Invalid protocol version or sender')
        if kind == 'text':
            if len(content) > 4 * TEXT_LIMIT:
                raise ValueError('Invalid text size')
            detail = content.decode('utf-8')
            if not detail.strip() or len(detail) > TEXT_LIMIT:
                raise ValueError('Invalid text message')
        elif kind in ('file', 'photo'):
            detail = store_attachment(self.server.downloads, fields.get('name'), content)
        elif kind == 'probe' and not content:
            detail = None
        else:
            raise ValueError('Unknown request kind')
        return sender, port, kind, detail


class PeerListener(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, downloads, on_message, name=None):
        self.downloads = downloads
        self.on_message = on_message
        self.name = name
        super().__init__(address, IncomingMessage)
