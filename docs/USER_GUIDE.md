# User guide

## First start

The application asks where to store its data. The default is a `WAF DNS Inspector` folder on your
Desktop, also when the Desktop is redirected. If the folder looks like it is synchronised by
OneDrive, iCloud, Dropbox or Google Drive, you see a warning, because copies of your DNS data would
then be uploaded to that account.

## Workflow

1. **Connect your VPN** if the domains are internal. The application never touches the VPN.
2. **New Profile** (Ctrl+N): enter a name.
3. **Configuration**: paste domains, one per line, or import `.xlsx`, `.csv` or `.txt`. Add the WAF
   subnets, one per line. Changes save automatically.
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

### Status

| Status | Meaning |
|---|---|
| Matched | Every resolved address is in a configured subnet |
| Not Matched | No resolved address is |
| Mixed | Some are and some are not |
| Unresolved | The DNS server answered, but there is no address (NXDOMAIN, no records) |
| Error | No usable answer: timeout, SERVFAIL, REFUSED, network error or unknown output |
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

Every inspection is saved with the domains, subnets, DNS server and settings it used. Later changes
to the profile do not affect it. Select two inspections of one profile (Ctrl+click) and choose
**Compare**. Addresses are compared only when both inspections got a real answer, so a timeout is
never shown as a removed address.

## Export

Reports go to `exports/<profile>/` in the storage folder and never overwrite a file. If raw output is
too long for an Excel cell, a complete `.txt` file is saved next to the workbook.

## Backup and storage

**Settings** can change the folder, back up and restore. A backup is made once a day at start. Before
a restore, the current data is backed up. Changing the folder copies the database and preferences;
the old folder and its exported reports stay where they are.

## Shortcuts

Ctrl+N new profile, Ctrl+F search, F5 run, Esc close details, Ctrl+1/2/3 main pages, Enter open.

## VPN and DNS behaviour

- **System default** lets `nslookup` choose the server. On Windows that is normally the server of the
  preferred network connection.
- **Custom server** sends every query to the address you enter.
- The server shown in the results is the one `nslookup` reports asking. Some networks intercept DNS
  and answer in its place, which no client can see.
- Names are looked up as absolute names, so DNS search suffixes are never added.

## Known limitations

- **Windows split DNS (NRPT):** `nslookup` ignores Name Resolution Policy Table rules that some VPNs
  use. If internal names fail while browsers work, set the internal DNS server as a custom server.
- **macOS split DNS:** `nslookup` ignores per-domain resolvers. The application reads them with
  `scutil --dns` and asks the matching server. This is not yet tested on a real Mac.
- **Windows in other languages:** addresses and CNAMEs are read correctly by layout, but translated
  error messages cannot be recognised. Such lookups show "Unrecognised output" with the raw text.
- The hosts file, proxies and DNS over HTTPS are not considered.
- Raw output holds the last attempt when a lookup was retried.
- Do not open the same storage folder on two computers at once through a synchronised folder.
- Imports are limited to 20 MB and 50,000 rows.
