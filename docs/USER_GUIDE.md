# User guide

## Install

### Windows

Windows 11, x64. The installer refuses versions before Windows 10 1809; Windows 10 itself has not been tested.

1. Run `DNS-Inspector-VERSION-Windows-x64-Setup.exe`. It installs for your account and needs no administrator
   and no internet connection.
2. Keep or clear **Create a Desktop shortcut**, and choose **Install**.
3. Start **DNS Inspector** from the Desktop or the Start menu.

If Windows says that the publisher is unknown, the package is an unsigned test build. Install it only if you
got it directly from the project owner, and compare its [checksum](#check-a-download). If Smart App Control or
your organisation blocks it, do not switch off the protection: ask the owner for a signed package.

**Portable:** unpack the whole `Portable.zip` to a folder and start `DNS Inspector.exe` there. It uses the same
data folder as the installed application. To keep the data somewhere else for one session, start it with
`--storage-dir PATH`.

### macOS

macOS 14 or newer. Not built or tested yet; these are the planned steps.

1. Open the DMG: `arm64` for Apple Silicon, `x64` for Intel.
2. Drag **DNS Inspector** to **Applications** and open it from there. Keep it in the Dock if you like.
3. macOS asks for access to the Desktop, because the default data folder is there. If you refuse, the
   application suggests another folder. To allow it later, open **System Settings > Privacy & Security > Files
   and Folders**.

### Update

Close DNS Inspector and install the new version over the old one. Profiles, results, reports and settings are
in the data folder and stay as they are. For the portable version, replace the unpacked folder.

### Uninstall

- **Windows:** Settings > Apps > Installed apps > DNS Inspector > Uninstall.
- **macOS:** move DNS Inspector from Applications to the Trash.

The data folder stays. Delete it yourself if you no longer need it.

### Check a download

The owner sends `SHA256SUMS.txt` with the package. In PowerShell, compare the result with the line in it:

```powershell
Get-FileHash .\DNS-Inspector-1.2.0-Windows-x64-Setup.exe
```

### If something goes wrong

- **The application does not start:** the message names a file, `startup-error.log`. It is in
  `%LOCALAPPDATA%\DNS Inspector` on Windows and `~/Library/Preferences/DNS Inspector` on macOS.
- **Other errors:** see `logs/app.log` in the data folder. Up to four files of 1 MB are kept. They contain
  versions, times, counts and errors, not your domains or DNS answers. Nothing is sent anywhere; read a log
  before you give it to someone.
- **The data folder cannot be used:** the application explains why and suggests a folder in your user profile.
  On Windows, Controlled folder access can block the Desktop. Data that is already in the first folder is not
  copied.
- **Setup says that DNS Inspector is running:** close its window and choose OK.

## First start

The application asks where to store its data. The default is a `DNS Inspector` folder on your
Desktop, also when the Desktop is redirected. If the folder looks like it is synchronised by
OneDrive, iCloud, Dropbox or Google Drive, you see a warning, because copies of your DNS data would
then be uploaded to that account.

### Data from WAF DNS Inspector

The application used to be called WAF DNS Inspector. If it finds data stored under that name, it asks once:

- **Copy to New Folder** copies profiles, history, analyses, reports, backups and settings to a
  `DNS Inspector` folder beside the earlier one. The copy is checked, and an extra backup of the database is
  added to it.
- **Use Earlier Folder** continues with the folder as it is.
- Closing the question changes nothing; the application asks again next time.

The earlier folder is never changed or deleted by copying. Delete it yourself when you no longer need it.
Close the earlier version before copying. If you chose a folder with a name of your own, it is simply used.

### Updated data format

After an update the application may ask to **update your saved data**. It saves a backup first and
removes nothing. An older version of the application cannot open the updated data. If you choose
Cancel, the application closes and changes nothing.

## Workflow

1. **Connect your VPN** if the domains are internal. The application never touches the VPN.
2. **New Profile** (Ctrl+N): enter a name.
3. **Configuration**: paste domains, one per line, or drop or import an `.xlsx`, `.csv` or `.txt` file, and
   select the [DNS resolver](#dns-resolver). Changes save automatically.
4. **Run NSLookup** (F5). Results appear as they arrive. Pause lets active lookups finish; Cancel
   stops them and keeps every completed result.
5. **Results** opens with the DNS results. Click a row for details and raw output. **Inspection Details**
   shows the times and the DNS servers that were requested and that answered.
6. Open an [analysis](#analysis) tab, enter your rules and apply them. This sends no DNS query.
7. Use **Export** for reports.

### Domains

- Spaces around a domain, upper case and a final dot are normalised. The original text is kept.
- Invalid lines are marked red and duplicates amber. The text in the list is never changed.
- The counts below the list show different valid domains, valid lines that repeat one, and invalid lines.
- **Remove duplicates** is on by default: each domain is looked up once with every selected resolver. Switch it
  off to look up every valid line, also repeated ones. Results then show the second lookup of a domain as
  `example.com (2)` where domains are compared, and the "No." column keeps them apart in tables and exports.
- Invalid lines are never looked up.
- **Automatically normalize URLs** is on by default: `https://api.example.com:8443/v1/users` is looked up as
  `api.example.com`. The address is never opened. This happens before duplicates are counted. Switch it off to
  report web addresses, ports and paths as invalid.
- **Normalized** counts valid lines whose looked-up name differs from your text, also because of upper case or a
  final dot. **Review issues** lists these lines with invalid and repeated ones.
- Only fully qualified names are accepted. IP addresses, other schemes such as `ftp://`, and addresses with a user
  name or password are invalid.
- Results and exports show an address only up to the host and port, for example `https://example.com/…`, because
  the rest can hold tokens. Your list in the profile keeps the whole text.

### DNS resolver

| Choice | Server asked |
|---|---|
| System default | The server this computer uses, also through a VPN. This is the default |
| Cloudflare | 1.1.1.1 or 1.0.0.1 |
| Google Public DNS | 8.8.8.8 or 8.8.4.4 |
| Quad9 | 9.9.9.9 or 149.112.112.112 |
| OpenDNS | 208.67.222.222 or 208.67.220.220 |
| Custom DNS | Your own servers. **Custom DNS…** saves them for all profiles |

- Select one or more resolvers. With one server the inspection is a single lookup per domain; with two to ten
  servers it is a comparison. Nothing can run while no resolver is selected.
- The secondary address is used only when you select it. If a server fails, the application reports the
  error and never asks a different server instead.
- **Command preview** shows the commands for the first valid domain, one server after the other. It starts
  nothing. **Copy** copies the commands without prompts and names.
- **Inspection overview** shows the planned lookups: domains × DNS servers. Both addresses of a resolver count
  as two servers. Retries can add `nslookup` processes.
- The query delay covers all servers together: 100 domains and 4 servers are 400 lookups, so at least
  400 seconds with the default delay.

**Public DNS servers see your domain names.** Before every run or retry that uses a server on the
internet, the application lists the servers and asks you to confirm. This includes custom servers with a
public address. Public servers usually do not know internal names, so NXDOMAIN is normal there.

### Lookup settings

| Setting | Default | Range | Note |
|---|---|---|---|
| Query delay | 1000 ms | 0 to 10000 | Minimum time between query starts, across all workers and retries |
| Query timeout | 5 s | 1 to 60 | `nslookup` is stopped after this time |
| Concurrent workers | 1 | 1 to 10 | Help only when a lookup takes longer than the delay |
| Retry attempts | 1 | 0 to 3 | Timeouts, SERVFAIL and network errors only |
| Retry delay | 1000 ms | 0 to 10000 | Added before a retry |

**Retry Failed** creates a new inspection. It repeats only the failed domains, copies the other
results with their original times, and uses the settings of the earlier inspection.

### DNS status

| Group | Meaning |
|---|---|
| Resolved | There is at least one address |
| Unresolved | The DNS server answered, but there is no address (NXDOMAIN, no records) |
| Error | No usable answer: timeout, SERVFAIL, REFUSED, network error or unknown output |
| Cancelled | The lookup did not run |

## Analysis

An analysis compares the stored answers with rules that you enter. It never looks anything up.

1. Open a tab under **Results** and enter the rules on the right, or choose a saved configuration.
2. Choose **Apply Comparison** or **Apply Analysis**.
3. Change the rules and apply again whenever you like. Each analysis is kept; the list above the results
   switches between them, and **Rules Used** shows the rules of the one you see.

The "…" menu creates, renames, duplicates and deletes configurations. **Available in all profiles** offers
a configuration everywhere, for example for a network that several profiles share. **Import…** reads rules from Excel, CSV
or text, with an optional column for labels.

### Address rules

```text
10.0.14.0/24  Primary site
192.0.2.7
2001:db8:14::/48
# a comment
```

`10.0.14.5/24` is refused with a suggestion, because it is unclear whether the host or the network
is meant. When ranges overlap, the most specific one is shown.

### Internal WAF

Compares every resolved address with your WAF networks.

### Cloud WAF

Compares CNAMEs and addresses with one or more **providers** at once. Nothing is looked up again.

1. Select providers on the right. Each has its own rules, which are never mixed. The selection is remembered for the
   profile; nothing is selected for you.
2. To see or change the rules of a provider, click its name. **Expected CNAME Patterns** and **Reference IP Addresses /
   CIDR** below the list show the rules of the highlighted provider, one per line. This does not change its check box.
3. Choose **Apply Analysis**. A changed selection or rule counts only after you apply again.

Your edits are kept while you switch between providers. Apply Analysis saves them; if a rule of a selected provider is
invalid, it shows that line instead. Built-in providers never change: your version is saved as a provider of your own, for
example "AWS (custom)", and takes its place in the selection. Edits of a built-in provider that is not selected are not
saved, and closing the application asks first. A provider that is available in all profiles changes in all of them.

The settings button of a provider also opens its name, logo, source and date. **+** adds a provider. Your own
providers can also be duplicated, shared with all profiles and deleted. Custom Analysis offers the same list.

The cards count every domain once, also with several DNS servers. **Provider Breakdown** shows the domains and share of
each selected provider. A domain that matches several providers counts for each, so the shares can exceed 100%.

**Not used** means: the domain was resolved, the answer had what every selected provider needs, and none matched. It is
not a provider and cannot be selected. Failed lookups, NXDOMAIN and Insufficient Data are never "Not used". Radware, AWS
and Azure are known by CNAME only, so a domain without a CNAME gives Insufficient Data while one of them is selected.

If you entered rules by hand on this tab in an earlier version, **Add earlier manual rules…** saves them as a provider.
Earlier analyses stay as they are.

### Custom Analysis

Compares CNAMEs and addresses with a **reference**. Choose one in the list and select **Apply**. Nothing is looked up again.

- **Not used:** enter or import the rules yourself. They are saved automatically for this profile, and are still
  there when you return from another reference. A match says Matched but names no provider and shows no logo, even if
  a rule looks like a provider's name. Without rules nothing is evaluated.
- **Built-in Presets:** the four providers below.
- **Custom Profiles:** your own references.

| Built-in preset | CNAMEs | Addresses |
|---|---|---|
| Radware Cloud WAF | `*.radwarecloud.net` | None |
| Cloudflare | `*.cdn.cloudflare.net` | Cloudflare's published ranges |
| AWS (CloudFront, Elastic Load Balancing) | `*.cloudfront.net`, `*.elb.amazonaws.com`, `*.elb.*.amazonaws.com` | None |
| Microsoft Azure (Front Door, App Service, public IP names) | `*.azurefd.net`, `*.azurewebsites.net`, `*.cloudapp.azure.com` | None |

The presets come from the documentation of the providers, last checked on 2026-12-25, and are never updated over the
network. A preset cannot be changed; save your changes as a profile of your own.

When you edit a profile or a preset, "Unsaved changes" appears. You can apply the edited rules without saving; the analysis is
then marked "(edited)". **Save** changes the profile, **Discard** returns to the saved rules. Until then your edits are
kept while the application is open, and closing it asks first.

An AWS CloudFront name does not count as Radware. If one of your Radware sites uses a certain CloudFront name, duplicate
the Radware preset and add that exact name; the copy still counts as Radware. A profile made with **Create Reference
Profile…** stands for itself and shows its own name and logo.

**Create Reference Profile…** at the end of the list makes your own reference with CNAMEs, addresses, source, date and a
logo. **Edit Reference Profile…** is in the "…" menu. A logo can be PNG, JPG or SVG, up to 2 MB and from 16 to 4096
pixels wide and high. The application keeps its own copy in the storage folder, so you may delete your file. It never
sends the image anywhere.

**Compare Also With…** in Custom Analysis adds more references to the same analysis. The best result of all references
is the status; the details show each reference on its own.

The **Provider** column of both tabs shows the logo of every provider with a match and "—" without one; Cloud WAF adds
the names. Point at it for the name, the
reference and the matching rule. You can also search for a provider's name. Reports name the providers in text.

| CNAME rule | Matches |
|---|---|
| `edge.example.net` | This name in the CNAME chain |
| `*.example.net` | Any name below `example.net` |
| `*.example.net > *.example.org` | Both names, in this order |

One matching name in the chain is enough. If you enter CNAME rules and address rules and only one kind
matches, the status is Mixed.

### Filter an analysis

**Filter** above the results offers what the inspection contains: analysis status, provider, DNS status, type of match,
DNS records, DNS server and, with several references, the reference that matched. Several options in one section show rows
with any of them; sections and the search text apply together. **No Provider** finds rows without a provider, also those
that match your manual rules. Cloud WAF also has **Not used**. **Show all** clears the filter. Internal WAF has no provider section. Exports of filtered
rows follow the filter; the cards above always count all rows.

### Analysis status

| Status | Meaning |
|---|---|
| Matched | Everything that was compared fits the rules |
| Not Matched | Nothing fits |
| Mixed | Some of it fits |
| Not Evaluated | There were no rules, or no address to compare |
| Insufficient Data | Reference rules only: the answer has neither a CNAME nor an address of the kind the rules need |

A match says that DNS fits your rules. It does not prove that traffic passes through a WAF or that a
site is protected.

### DNS Comparison

All answers of all DNS servers side by side: one row per domain and one column per server. It needs an inspection
with at least two DNS servers and uses the stored results. Nothing is looked up again.

| Status | Meaning |
|---|---|
| Different | At least two servers gave answers that certainly differ, also when another server failed |
| Error | A lookup failed, for example with a timeout |
| Insufficient Data | A result is missing or incomplete, or only some servers reported a CNAME |
| Identical | All servers gave the same records. Order and response time do not count |
| Unresolved | All servers gave the same negative answer |

The check box on each server card chooses what is compared. All servers are selected when you open an inspection, and at
least two stay selected. The columns, statuses, counts, search and exports of this tab follow the selection. The stored
inspection does not change.

The first status in this list that applies is used. Choose the records to compare in the list beside **Export**.
"No record" is an answer; "Not checked", "Not reported" and "Not collected" mean that the information is missing.
Select a row and press Enter to see every record and the raw output. Values that differ are amber.

### Resolver Comparison

One row per domain with the answer of every server, and what differs: DNS status, IPs, internal against
public addresses, or CNAME. It needs an inspection with more than one DNS server.

A difference is not always a fault. Large services give different addresses to different DNS servers.
A server without a usable answer, such as a timeout, is not compared.

## History and comparison

Every inspection is saved with the domains, DNS servers and settings it used. Later changes
to the profile do not affect it. Select two inspections of one profile (Ctrl+click) and choose
**Compare**. If an inspection used several DNS servers, only servers that both used are compared. Addresses are compared only when both inspections got a real answer, so a timeout is
never shown as a removed address.

The lower table lists the analyses of the selected inspection. **View** opens one with its rules. You can
apply other rules to an old inspection at any time, or compare two analyses of the same module.

## Export

Reports go to `exports/<profile>/` in the storage folder and never overwrite a file. If raw output is
too long for an Excel cell, a complete `.txt` file is saved next to the workbook.

| Report | Content |
|---|---|
| DNS results | What the DNS servers answered, with raw output. No analysis |
| Analysis or comparison | The tab you see, all or filtered rows, with the rules that were used |
| Combined | DNS results, raw output and the newest analysis of every module |

Each report names the module, the configuration and the times of the inspection and the analysis.

## Backup and storage

**Settings** can change the folder, back up and restore. A backup is made once a day at start, and before
a restore or an update of the data. The last ten of each kind are kept; backups you create stay. Changing the folder copies the database, preferences and logos;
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
- **Provider logos:** a database backup does not contain the logos you added. Copy the folder `assets/providers` as well
  when you restore on another computer; otherwise a general icon is shown. Logos that are no longer used are kept,
  because earlier analyses may show them.
- **Presets** can become outdated and do not cover every service, special cloud region or address of a provider.
- Imports are limited to 20 MB and 50,000 rows.
