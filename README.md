# PeerLink

A Tkinter peer-to-peer messenger that connects directly to the IP address and TCP port of a selected contact.

## Run two peers

From this folder, open two terminals using Python 3.12 or later with Tkinter.

~~~powershell
python app.py --name Alice --port 6303
python app.py --name Bob --port 6304
~~~

In Alice's window, enter 127.0.0.1 as the **Peer IP address** and 6304 as the **Port**. Click **Connect** to check the address and select Bob, then type a message or choose **Photo** or **File**. Open **Contacts** to save an address or select a saved peer. Bob can connect to Alice on port 6303 or reply from the incoming conversation.

network.ini configures listening, contact storage and output paths. For two computers on the same network, bind each instance to a LAN interface using --listen and enter the other peer's LAN address in the contact form. The app saves files under received_files/ and logs under logs/.
