# Changelog

User-facing changes by version. Work items are in
[TASKS.md](docs/project-memory/TASKS.md).

## Unreleased

Numbered 1.2.0 in the source. No version has been released.

### 1.2.0

- The application is now called **DNS Inspector** and has a new icon. Data from WAF DNS Inspector is found at
  the first start and can be copied to a new folder; the earlier folder is not changed
- DNS lookups and analysis are separate. Look up once, then analyse the stored results as often as you like
  without another DNS query
- Results have a tab for DNS Results, Internal WAF, Cloud WAF, DNS Comparison, Custom Analysis and
  Resolver Comparison
- **DNS Comparison** shows the records of every DNS server side by side, for new and old inspections, with views
  for IPv4, IPv6, CNAME, status and response time, details, filters and its own export. Its cards show the logo of each server
- Check boxes on the server cards of **DNS Comparison** choose which servers are compared, also in exports
- Internal WAF subnets moved from the configuration to the Internal WAF tab. Change them and choose
  Apply Comparison to see the new result at once
- **Cloud WAF** compares CNAMEs and addresses with one or more providers at once. It counts every domain once and shows
  the domains and share of each provider, and which domains use none of them (**Not used**). Click a provider to edit its
  CNAME patterns and addresses below the list; Apply Analysis saves the changes
- Custom Analysis compares CNAMEs and addresses with a reference. **Built-in presets** for Radware
  Cloud WAF, Cloudflare, AWS and Microsoft Azure come from the providers' documentation and are never updated online
- **Reference profiles** of your own can have a logo (PNG, JPG or SVG). It is stored only on this computer
- A **Provider** column shows the logos of the providers that really match. Details, search and reports use their names
- Custom Analysis can compare with several references at once
- Both tabs offer all presets and your own profiles. Custom Analysis also has **Not used** for rules that you enter
  yourself and that name no provider. Changes to a saved profile are stored only when you choose Save
- **Filters** in the analysis tabs for provider, DNS status, type of match, records, DNS server and reference
- Rules can be saved under several names, shared with all profiles and imported from Excel, CSV or text
- Every analysis is kept. History shows the analyses of each inspection and can open, compare, export and
  delete them
- Reports for DNS results, each analysis, the resolver comparison, and a combined report
- Existing subnets and WAF results are converted when the data is updated. Version 1.1.0 cannot open the
  updated data
- Clearer results: the same summary cards, toolbar and order in every tab, and a line with the state of the
  inspection
- **Inspection Details** shows times, resolver, requested and reported DNS servers and the analysis, and can be
  copied
- Unresolved domains are amber. Long domain names, addresses and CNAMEs wrap in the details instead of being
  cut off
- Clearer configuration: drop a file or choose Import above the list, see counts of domains, duplicates and
  invalid lines, and the number of planned lookups before a run
- Web addresses can be pasted or imported: `https://example.com/login` is looked up as `example.com`. The option
  **Automatically normalize URLs** is on for every profile, also existing ones. Nothing is opened, and the list keeps
  your text
- **Review issues** is now a table that also shows normalized lines, and a fourth count shows how many there are
- **Remove duplicates** is now an option of the profile instead of a button that edited the list. It is on by
  default. When it is off, repeated domains are looked up each time and stay separate in results and exports
- Select DNS resolvers with check boxes. Several resolvers are compared automatically
- The command preview looks like a terminal, shows every selected server and copies the commands
- The message after an export appears at the bottom of the window, shows the full file name, and closes after
  5 seconds or with its X button
- Switching the theme is faster, and closing the window no longer interrupts a running export
- **Windows installer and portable package.** No Python is needed. The installer creates the shortcuts, installs over an
  earlier version, and never touches the data folder. These are unsigned test builds
- If the Desktop folder cannot be used, the application explains why and suggests another folder
- The log also records versions, start and end of inspections and analyses, failed exports and database updates, without
  domains or answers. Problems at the start are written to a file that the message names

### 1.1.0

- Choose the DNS server for each profile: system default, Cloudflare, Google, Quad9, OpenDNS or a saved
  custom server, with its primary or secondary address
- Compare up to ten DNS servers in one inspection, with highlighted differences, details for each
  server, history and exports
- Confirmation before domain names are sent to a public DNS server
- Preview of the `nslookup` command
- Output of all attempts is kept when a lookup is retried
- Exports name the DNS provider and the requested server. "Server" columns are now called "Reported
  Server", and the summary counts domains and lookups separately
- Better contrast in both themes; messages no longer cover controls; clearer layout in small windows
- Scrolling over a list or number field no longer changes it
- Native menu bar and shortcuts on macOS (not yet tested on a Mac)
- The last ten automatic backups of each kind are kept; backups you create are never removed
- Internal WAF subnets are optional. Without them an inspection shows DNS results only, with the WAF
  status "Not Evaluated"
- Fixed: changes made more than about half a second before leaving a page were not saved, and Run
  NSLookup then said "Add at least one valid domain first"
- Fixed: closing the window discarded changes without a question when they could not be saved
- Domains with letters that have two possible encodings, such as "ß", are reported instead of being
  changed to another name
- The first start with existing data asks before the database is updated. Version 1.0.0 cannot open the
  updated data

### 1.0.0

- Profiles with domains, Internal WAF subnets, DNS server and lookup settings
- Domain import from Excel, CSV and text files with a preview
- Bulk lookups with native `nslookup`, a global query delay, timeout, workers and retries
- Pause, resume, cancel, run again and retry of failed or selected domains
- Live results with search, filters, columns, details and raw output
- Automatic history and comparison of two inspections
- Export to Excel, CSV and text
- Local storage with backup, restore, a changeable folder and a warning for synchronised folders
- Light, dark and system themes
- Own application icon, also in the Windows taskbar
- Script that creates a Windows Desktop shortcut
- Setup, start and build scripts for macOS (not yet tested on a Mac)

### Security

- Spreadsheet formulas in exported values are neutralised
- Imported files are limited in size, rows and columns
- User text is never rendered as HTML
