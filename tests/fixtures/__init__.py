"""Synthetic nslookup output. The layout was taken from real captures; names use
reserved domains and addresses are private or documentation ranges."""

WIN_HEADER = "Server:  dns01.example.net\r\nAddress:  10.9.9.9\r\n\r\n"
WIN_NOTE = "Non-authoritative answer:\r\r\n"
MAC_HEADER = "Server:\t\t10.9.9.9\nAddress:\t10.9.9.9#53\n\n"


def win_ok(domain, *ips):
    label = "Address:  " if len(ips) == 1 else "Addresses:  "
    return f"{WIN_HEADER}Name:    {domain}\r\n{label}" + "\r\n\t  ".join(ips) + "\r\n\r\n"


def win_error(domain, text="Non-existent domain"):
    return f"*** dns01.example.net can't find {domain}.: {text}\r\r\n"


def mac_ok(domain, *ips):
    return f"{MAC_HEADER}Non-authoritative answer:\n" + "".join(
        f"Name:\t{domain}\nAddress: {ip}\n" for ip in ips
    )
