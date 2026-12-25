# User guide

## First start

The application asks where to store its data. The default is a `WAF DNS Inspector` folder on your
Desktop, also when the Desktop is redirected. If the folder looks like it is synchronised by
OneDrive, iCloud, Dropbox or Google Drive, you see a warning, because copies of your DNS data would
then be uploaded to that account.

After an update the application may ask to **update your saved data**. It saves a backup first and
removes nothing. An older version of the application cannot open the updated data. If you choose
Cancel, the application closes and changes nothing.

## Workflow

1. **Connect your VPN** if the domains are internal. The application never touches the VPN.
2. **New Profile** (Ctrl+N): enter a name.
3. **Configuration**: paste domains, one per line, or import `.xlsx`, `.csv` or `.txt`. Add the WAF
   subnets, one per line, if you want to compare with them, and choose the [DNS resolver](#dns-resolver). Changes save automatically.
4. **Run NSLookup** (F5). Results appear as they arrive. Pause lets active lookups finish; Cancel
   stops them and keeps every completed result.
5. Click a result for details and raw output. Use **Export** for reports.

### Domains

- Spaces around a domain, upper case and a final dot are normalised. The original text is kept.
- Invalid lines are marked red and duplicates amber. Neither is removed without you asking.
- Only fully qualified names are accepted. URLs, ports and IP addresses are reported as invalid.

### Subnets

```text
10.0.14.0/24  Primary site
10.0.18.0/24
192.0.2.7
2001:db8:14::/48
```

`10.0.14.5/24` is refused with a suggestion, because it is unclear whether the host or the network
is meant. When ranges overlap, the most specific one is shown.

Subnets are optional. Leave the field empty to look up DNS only: the WAF status is then "Not
Evaluated", and the results count resolved, unresolved and failed lookups. Lines that start with `#` are
comments.

### DNS resolver

| Choice | Server asked |
|---|---|
| System default | The server this computer uses, also through a VPN. This is the default |
| Cloudflare | 1.1.1.1 or 1.0.0.1 |
| Google Public DNS | 8.8.8.8 or 8.8.4.4 |
| Quad9 | 9.9.9.9 or 149.112.112.112 |
| OpenDNS | 208.67.222.222 or 208.67.220.220 |
| Custom DNS | Your own servers. **Custom DNS…** saves them for all profiles |

- **Single resolver** asks one server. **Compare resolvers** asks two to ten servers for every domain.
- The secondary address is used only when you select it. If a server fails, the application reports the
  error and never asks a different server instead.
- **Command preview** shows the command that will run.
- The query delay covers all servers together: 100 domains and 4 servers are 400 lookups, so at least
  400 seconds with the default delay.

**Public DNS servers see your domain names.** Before every run or retry that uses a server on the
internet, the application lists the servers and asks you to confirm. This includes custom servers with a
public address. Public servers usually do not know internal names, so NXDOMAIN is normal there.

### Compare resolvers

The results have two views. **Lookups** has one row per domain and server. **Comparison** has one row per
domain with the answer of every server, and names what differs: WAF status, DNS status, IPs, internal
against public addresses, CNAME or subnet. Filter it to the domains with differences. Click a row for
the details and raw output of each server.

A difference is not always a fault. Large services give different addresses to different DNS servers.
A server without a usable answer, such as a timeout, is not compared.

### Status

| Status | Meaning |
|---|---|
| Matched | Every resolved address is in a configured subnet |
| Not Matched | No resolved address is |
| Mixed | Some are and some are not |
| Unresolved | The DNS server answered, but there is no address (NXDOMAIN, no records) |
| Error | No usable answer: timeout, SERVFAIL, REFUSED, network error or unknown output |
| Not Evaluated | The inspection had no WAF subnets. DNS Status shows what the lookup returned |
| Cancelled | The lookup did not run |

### Lookup settings

| Setting | Default | Range | Note |
|---|---|---|---|
| Query delay | 1000 ms | 0 to 10000 | Minimum time between query starts, across all workers and retries |
| Query timeout | 5 s | 1 to 60 | `nslookup` is stopped after this time |
| Concurrent workers | 1 | 1 to 10 | Help only when a lookup takes longer than the delay |
| Retry attempts | 1 | 0 to 3 | Timeouts, SERVFAIL and network errors only |
| Retry delay | 1000 ms | 0 to 10000 | Added before a retry |

**Retry Failed** creates a new inspection. It repeats only the failed domains, copies the other
results with their original times, and uses the subnets and settings of the earlier inspection.

## History and comparison

Every inspection is saved with the domains, subnets, DNS servers and settings it used. Later changes
to the profile do not affect it. Select two inspections of one profile (Ctrl+click) and choose
**Compare**. If an inspection used several DNS servers, only servers that both used are compared. Addresses are compared only when both inspections got a real answer, so a timeout is
never shown as a removed address.

## Export

Reports go to `exports/<profile>/` in the storage folder and never overwrite a file. If raw output is
too long for an Excel cell, a complete `.txt` file is saved next to the workbook. A resolver comparison has its own Excel sheet
and its own section in the text file; in CSV each row names the server.

## Backup and storage

**Settings** can change the folder, back up and restore. A backup is made once a day at start, and before
a restore or an update of the data. The last ten of each kind are kept; backups you create stay. Changing the folder copies the database and preferences;
the old folder and its exported reports stay where they are.

## Shortcuts

Ctrl+N new profile, Ctrl+O import, Ctrl+F search, F5 or Ctrl+R run, Ctrl+. cancel, Esc close details,
Ctrl+1/2/3 main pages, Enter open. On macOS use Command instead of Ctrl; all commands are in the menu bar.

## VPN and DNS behaviour

- **System default** lets `nslookup` choose the server. On Windows that is normally the server of the
  preferred network connection.
- The other choices send every query to the address shown.
- **Requested server** is the address the application asked for. **Reported server** is what `nslookup`
  printed. Neither proves who answered. Some networks intercept DNS
  and answer in its place, which no client can see.
- Names are looked up as absolute names, so DNS search suffixes are never added.

## Known limitations

- **Windows split DNS (NRPT):** `nslookup` ignores Name Resolution Policy Table rules that some VPNs
  use. If internal names fail while browsers work, add the internal DNS server as Custom DNS.
- **macOS split DNS:** `nslookup` ignores per-domain resolvers. The application reads them with
  `scutil --dns` and asks the matching server. This is not yet tested on a real Mac.
- **Windows in other languages:** addresses and CNAMEs are read correctly by layout, but translated
  error messages cannot be recognised. Such lookups show "Unrecognised output" with the raw text.
- The hosts file, proxies and DNS over HTTPS are not considered.
- If this computer itself uses a public DNS server, System default sends names there without asking.
- Do not open the same storage folder on two computers at once through a synchronised folder.
- Imports are limited to 20 MB and 50,000 rows.
