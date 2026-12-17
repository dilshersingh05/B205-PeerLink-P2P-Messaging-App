"""PeerLink Tkinter application for direct IP-based messaging."""

import argparse
import configparser
import logging
import queue
import threading
import tkinter as tk
from collections import defaultdict
from pathlib import Path
from tkinter import filedialog, ttk

from contacts import AddressBook
from peer import PeerListener, send
from transfer import TEXT_LIMIT, valid_alias


ROOT = Path(__file__).resolve().parent
PURPLE = '#783be8'
INK = '#40217d'
SURFACE = '#faf7ff'
EDGE = '#cdbafb'


class PeerLinkWindow:
    def __init__(self, root, name, bind, port, book, received):
        self.root, self.name, self.book = root, name, book
        self.events, self.outbox = queue.Queue(), queue.Queue()
        self.recents, self.history = {}, defaultdict(list)
        self.visible, self.selected = [], None
        self.probe_address = None
        self.listener = PeerListener((bind, port), received, self.incoming, name=name)
        self.port = self.listener.server_address[1]
        self.listener_thread = threading.Thread(target=self.listener.serve_forever,
                                                kwargs={'poll_interval': 0.1}, daemon=True)
        self.listener_thread.start()
        threading.Thread(target=self.deliver, daemon=True).start()

        root.title(f'PeerLink · {name}')
        root.geometry('680x495')
        root.minsize(470, 360)
        root.configure(bg=SURFACE)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.grid_columnconfigure(0, weight=1)
        root.grid_rowconfigure(3, weight=1)
        header = tk.Frame(root, bg=PURPLE, padx=13, pady=8)
        header.grid(row=0, column=0, sticky='ew')
        tk.Label(header, text='PeerLink', bg=PURPLE, fg='white', font=('Segoe UI', 15, 'bold')).pack(side='left')
        tk.Label(header, text=f'{name} · {bind}:{self.port}', bg=PURPLE, fg='white').pack(side='right')

        address_bar = tk.Frame(root, bg=SURFACE, padx=12, pady=7)
        address_bar.grid(row=1, column=0, sticky='ew')
        tk.Label(address_bar, text='Peer IP address', bg=SURFACE, fg=INK,
                 font=('Segoe UI', 10, 'bold')).pack(anchor='w', pady=(0, 4))
        address_input = tk.Frame(address_bar, bg=SURFACE)
        address_input.pack(fill='x')
        self.alias = tk.StringVar(master=root)
        self.host = tk.StringVar(master=root, value='127.0.0.1')
        self.contact_port = tk.StringVar(master=root)
        self.entry(address_input, textvariable=self.host).pack(side='left', fill='x', expand=True, ipady=4)
        tk.Label(address_input, text='Port', bg=SURFACE, fg=INK).pack(side='left', padx=(8, 4))
        port_entry = self.entry(address_input, textvariable=self.contact_port, width=6)
        port_entry.pack(side='left', ipady=4)
        port_entry.bind('<Return>', lambda _event: self.connect())
        self.connect_button = self.button(address_input, 'Connect', self.connect)
        self.connect_button.pack(side='left', padx=(8, 5))
        ttk.Button(address_input, text='Contacts', command=self.toggle_contacts).pack(side='left')

        self.contact_panel = tk.Frame(root, bg='#eee5ff', padx=10, pady=6)
        self.contact_panel.grid(row=2, column=0, sticky='ew', padx=12, pady=(0, 8))
        self.contact_panel.grid_remove()
        self.list = tk.Listbox(self.contact_panel, height=3, width=22, exportselection=False,
                               highlightthickness=1, highlightbackground=EDGE, bd=0,
                               fg=INK, selectbackground=PURPLE)
        self.list.pack(side='left', fill='x', expand=True, padx=(0, 8))
        self.list.bind('<<ListboxSelect>>', self.select)
        actions = tk.Frame(self.contact_panel, bg='#eee5ff')
        actions.pack(side='right')
        tk.Label(actions, text='Contact name', bg='#eee5ff', fg=INK).pack(anchor='w')
        self.entry(actions, textvariable=self.alias, width=17).pack(fill='x', pady=(0, 5))
        self.button(actions, 'Save', self.add).pack(side='left')
        ttk.Button(actions, text='Remove', command=self.remove).pack(side='left', padx=(5, 0))

        conversation = tk.Frame(root, bg=SURFACE, padx=12)
        conversation.grid(row=3, column=0, sticky='nsew')
        self.title = tk.Label(conversation, text='Select a peer', bg=SURFACE, fg=INK, font=('Segoe UI', 10, 'bold'))
        self.title.pack(anchor='w', pady=(0, 4))
        self.transcript = tk.Text(conversation, state='disabled', wrap='word', height=10, width=20,
                                  bg='white', fg=INK, font=('Segoe UI', 10), padx=9, pady=8, spacing3=4,
                                  relief='flat', highlightthickness=1, highlightbackground=EDGE)
        self.transcript.pack(expand=True, fill='both', pady=(0, 7))
        compose = tk.Frame(conversation, bg=SURFACE)
        compose.pack(fill='x')
        self.message = self.entry(compose)
        self.message.pack(side='left', fill='x', expand=True, ipady=4)
        self.message.bind('<Return>', self.send_text)
        self.button(compose, 'Send', self.send_text).pack(side='left', padx=(6, 4))
        self.button(compose, 'Photo', lambda: self.pick_file('photo')).pack(side='left', padx=(0, 4))
        self.button(compose, 'File', lambda: self.pick_file('file')).pack(side='left')
        self.status = tk.StringVar(master=root, value='Enter the other peer’s IP address and listening port')
        tk.Label(root, textvariable=self.status, bg=SURFACE, fg=INK, padx=12, pady=6).grid(row=4, column=0, sticky='w')
        self.refresh()
        root.after(50, self.drain)

    @staticmethod
    def entry(parent, **options):
        return tk.Entry(parent, bg='white', fg=INK, insertbackground=INK, relief='flat', bd=0,
                        highlightthickness=1, highlightbackground=EDGE, highlightcolor=PURPLE, **options)

    @staticmethod
    def button(parent, label, action):
        return tk.Button(parent, text=label, command=action, bg=PURPLE, fg='white', relief='flat',
                         activebackground='#6430cf', activeforeground='white', padx=10, pady=4)

    def toggle_contacts(self):
        if self.contact_panel.winfo_manager():
            self.contact_panel.grid_remove()
        else:
            self.contact_panel.grid()

    def connect(self):
        host = self.host.get().strip()
        try:
            port = int(self.contact_port.get())
            if not host or not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            self.status.set('Enter a peer IP address and a TCP port between 1 and 65535')
            return
        self.probe_address = (host, port)
        self.selected = None
        self.refresh()
        self.connect_button.configure(state='disabled')
        self.status.set(f'Connecting to {host}:{port}…')
        self.outbox.put((f'{host}:{port}', (host, port), 'probe', None))

    def incoming(self, name, address, kind, detail):
        # The listener's worker threads never call the Tk interpreter directly.
        self.events.put(('received', name, address, kind, detail))

    def deliver(self):
        while (job := self.outbox.get()) is not None:
            alias, address, kind, value = job
            try:
                peer_name = send(address, self.name, self.port, kind, value)
                if kind == 'probe':
                    self.events.put(('connected', alias, address, peer_name))
                else:
                    self.events.put(('sent', alias, kind, value))
            except (OSError, ValueError) as error:
                logging.warning('Transfer to %s failed (%s)', alias, error)
                action = 'connect' if kind == 'probe' else 'send'
                self.events.put(('error', f'Could not {action} to {alias} ({error})', address if kind == 'probe' else None))

    def drain(self):
        """Associate each inbound endpoint with a saved alias or a recent peer."""
        for _ in range(30):
            try:
                kind, *values = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == 'received':
                name, address, category, detail = values
                endpoints = self.addresses()
                alias = next((key for key, endpoint in endpoints.items() if endpoint == address), None)
                if alias is None:
                    alias = name if name not in endpoints else f'{name}@{address[0]}:{address[1]}'
                    self.recents[alias] = address
                self.selected = self.selected or alias
                line = detail if category == 'text' else f'[{category}] Saved to {detail}'
                self.history[alias].append(f'{name}: {line}')
                self.refresh()
            elif kind == 'connected':
                label, address, peer_name = values
                if self.probe_address != address:
                    continue
                self.cancel_probe()
                self.connect_button.configure(state='normal')
                endpoints = self.addresses()
                alias = next((name for name, endpoint in endpoints.items() if endpoint == address), None)
                if alias is None:
                    alias = peer_name if valid_alias(peer_name) and peer_name not in endpoints else label
                    self.recents[alias] = address
                self.selected = alias
                self.alias.set(alias if valid_alias(alias) else '')
                self.history[alias].append(f'Connected to {alias}.')
                self.status.set(f'{alias} is reachable')
                self.refresh()
            elif kind == 'sent':
                alias, category, value = values
                line = value if category == 'text' else f'[{category}] {value.name}'
                self.history[alias].append(f'You: {line}')
                self.status.set(f'Delivered to {alias}')
                self.show_chat()
            else:
                address = values[1]
                if address is not None:
                    if self.probe_address != address:
                        continue
                    self.cancel_probe()
                self.status.set(values[0])
        self.root.after(50, self.drain)

    def addresses(self):
        return {**self.recents, **self.book.entries}

    def refresh(self):
        self.visible = sorted(self.addresses(), key=str.casefold)
        self.list.delete(0, 'end')
        for index, name in enumerate(self.visible):
            label = name if name in self.book.entries else f'{name} (recent)'
            self.list.insert('end', label)
            if self.selected == name:
                self.list.selection_set(index)
        self.show_chat()

    def select(self, _event=None):
        selection = self.list.curselection()
        if selection:
            self.cancel_probe()
            self.selected = self.visible[selection[0]]
            host, port = self.addresses()[self.selected]
            self.alias.set(self.selected if valid_alias(self.selected) else '')
            self.host.set(host)
            self.contact_port.set(str(port))
            self.show_chat()

    def show_chat(self):
        self.title.configure(text=self.selected or 'Select a peer')
        self.transcript.configure(state='normal')
        self.transcript.delete('1.0', 'end')
        self.transcript.insert('end', '\n'.join(self.history.get(self.selected, [])))
        self.transcript.configure(state='disabled')
        self.transcript.see('end')

    def add(self):
        alias, host = self.alias.get().strip(), self.host.get().strip()
        try:
            self.book.add(alias, host, int(self.contact_port.get()))
        except (OSError, ValueError) as error:
            self.status.set(f'Unable to save contact ({error})')
            return
        self.cancel_probe()
        self.selected = alias
        self.status.set(f'Saved {alias}')
        self.refresh()

    def cancel_probe(self):
        self.probe_address = None
        self.connect_button.configure(state='normal')

    def remove(self):
        try:
            self.book.remove(self.selected)
        except (OSError, ValueError) as error:
            self.status.set(str(error))
            return
        self.recents.pop(self.selected, None)
        self.selected = None
        self.status.set('Contact removed')
        self.refresh()

    def submit(self, kind, value):
        address = self.addresses().get(self.selected)
        if address is None:
            self.status.set('Connect to a peer or select a saved contact first')
            return False
        self.outbox.put((self.selected, address, kind, value))
        return True

    def send_text(self, _event=None):
        text = self.message.get().strip()
        if not 1 <= len(text) <= TEXT_LIMIT:
            self.status.set(f'Enter a message of 1–{TEXT_LIMIT} characters')
        elif self.submit('text', text):
            self.message.delete(0, 'end')
        return 'break'

    def pick_file(self, kind):
        if self.selected is None:
            self.status.set('Add and select a peer first')
            return
        filters = [('All files', '*')]
        if kind == 'photo':
            filters.insert(0, ('Photos', '*.png *.jpg *.jpeg *.webp *.gif *.bmp'))
        path = filedialog.askopenfilename(parent=self.root, filetypes=filters)
        if path:
            self.submit(kind, Path(path))

    def close(self):
        """Stop accepting connections before destroying the Tk widgets."""
        self.outbox.put(None)
        self.listener.shutdown()
        self.listener.server_close()
        self.listener_thread.join()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description='Open the PeerLink direct IP messenger')
    parser.add_argument('--config', type=Path, default=ROOT / 'network.ini')
    parser.add_argument('--name')
    parser.add_argument('--listen')
    parser.add_argument('--port', type=int)
    parser.add_argument('--data-dir', type=Path)
    args = parser.parse_args()
    config = configparser.ConfigParser()
    config.read_dict({'peer': {'name': 'Peer', 'listen': '127.0.0.1', 'port': '6303'},
                      'paths': {'profiles': 'direct_data', 'received': 'received_files', 'logs': 'logs'}})
    try:
        if args.config.exists():
            with args.config.open(encoding='utf-8') as stream:
                config.read_file(stream)
        base = args.config.resolve().parent
        name = args.name or config['peer']['name']
        port = config.getint('peer', 'port') if args.port is None else args.port
        if not valid_alias(name) or not 0 <= port <= 65535:
            raise ValueError('Use a valid peer name and TCP port')
        logs = base / config['paths']['logs']
        logs.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s',
                            handlers=[logging.StreamHandler(), logging.FileHandler(logs / f'peer_{name}.log', encoding='utf-8')])
        book = AddressBook((args.data_dir or base / config['paths']['profiles']) / f'peer_{name}' / 'contacts.json')
        root = tk.Tk()
        PeerLinkWindow(root, name, args.listen or config['peer']['listen'], port, book,
                       base / config['paths']['received'] / f'peer_{name}')
        root.mainloop()
    except (OSError, ValueError, configparser.Error, tk.TclError) as error:
        parser.exit(1, f'Cannot open PeerLink ({error})\n')


if __name__ == '__main__':
    main()
