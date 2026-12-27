# Decisions

Records of important choices. Do not reverse one without adding a new record that explains the reason
and impact; then mark the old one "Superseded by ADR-nnn". All records below are Accepted and dated
2026-12-25.

| ID | Decision |
|---|---|
| [ADR-001](#adr-001-pyside6-for-the-user-interface) | PySide6 for the user interface |
| [ADR-002](#adr-002-native-nslookup) | Native `nslookup` |
| [ADR-003](#adr-003-status-from-parsed-output-by-layout) | Status from parsed output, by layout |
| [ADR-004](#adr-004-local-dns-is-the-default) | Local DNS is the default |
| [ADR-005](#adr-005-one-global-rate-limiter) | One global rate limiter |
| [ADR-006](#adr-006-a-match-is-not-proof-of-waf-traffic) | A match is not proof of WAF traffic |
| [ADR-007](#adr-007-sqlite-with-a-rollback-journal) | SQLite with a rollback journal |
| [ADR-008](#adr-008-user-data-outside-the-application) | User data outside the application |
| [ADR-009](#adr-009-history-never-changes) | History never changes |
| [ADR-010](#adr-010-lucide-svg-icons-and-system-fonts) | Lucide SVG icons and system fonts |
| [ADR-011](#adr-011-agentsmd-is-canonical) | `AGENTS.md` is canonical |
| [ADR-012](#adr-012-original-icon-generated-from-svg) | Original icon, generated from SVG |
| [ADR-013](#adr-013-shortcut-to-the-source-installation) | Shortcut to the source installation |
| [ADR-014](#adr-014-resolvers-are-stored-as-snapshots) | Resolvers are stored as snapshots |
| [ADR-015](#adr-015-confirmation-for-public-dns) | Confirmation for public DNS |
| [ADR-016](#adr-016-no-automatic-failover) | No automatic failover |
| [ADR-017](#adr-017-one-inspection-for-a-comparison) | One inspection for a comparison |
| [ADR-018](#adr-018-ask-before-updating-saved-data) | Ask before updating saved data |

## ADR-001: PySide6 for the user interface

- **Context:** a professional desktop application for Windows and macOS with large tables. The
  specification prefers PySide6 and excludes Tkinter and browser-based interfaces.
- **Alternatives:** PyQt6 (GPL or commercial license), Tkinter, a web interface.
- **Decision:** PySide6, installed as `PySide6-Essentials`, version 6.10 or later.
- **Reasoning:** native windows, model/view tables, one code base and the LGPL license. Essentials
  leaves out unused modules. The results filter needs functions added in 6.10.
- **Consequences:** large packages (about 103 MB), and the LGPL terms must be followed.

## ADR-002: Native nslookup

- **Context:** engineers must see the same answer as in their terminal, through their VPN.
- **Alternatives:** a library such as dnspython; the operating system's resolver functions.
- **Decision:** run the system `nslookup` with an argument list, without a shell.
- **Reasoning:** required by the specification; familiar and reproducible evidence.
- **Consequences:** output must be parsed for each platform. `nslookup` ignores Windows NRPT rules and
  macOS scoped resolvers. For macOS the application reads `scutil --dns` and names the server itself.

## ADR-003: Status from parsed output, by layout

- **Context:** Windows `nslookup` exits with 0 for NXDOMAIN and timeouts, and translates its labels.
- **Alternatives:** exit codes; matching English labels.
- **Decision:** parse by structure. The first block is always the DNS server. Queries end with a dot
  so that search suffixes are not added. SERVFAIL and REFUSED are errors, not Unresolved.
- **Reasoning:** prevents false success and prevents the server's address from becoming a result.
- **Consequences:** translated error text is not recognised (ISS-007).

## ADR-004: Local DNS is the default

- **Context:** internal names exist only on internal servers, and queries reveal internal names.
- **Alternatives:** a public resolver as default or fallback.
- **Decision:** use the computer's DNS server. A custom address is an explicit choice per profile.
- **Reasoning:** correct answers through a VPN, and no disclosure to third parties.
- **Consequences:** results depend on the network, so the server is stored with every result.
- **Extended:** the owner approved named public servers on 2026-12-25. The default did not change; see
  ADR-015 and ADR-016.

## ADR-005: One global rate limiter

- **Context:** bulk lookups can overload or alarm corporate DNS servers.
- **Alternatives:** a delay per worker; no limit.
- **Decision:** all workers and retries share one limiter that spaces the start of every `nslookup`.
  It waits while holding its lock.
- **Reasoning:** the load stays the same for any number of workers, and a late wake-up cannot shorten
  the next interval.
- **Consequences:** more workers help only when a lookup takes longer than the delay.

## ADR-006: A match is not proof of WAF traffic

- **Context:** the result could be read as "protected".
- **Alternatives:** stronger wording; HTTP checks.
- **Decision:** report DNS alignment only and say so in the application and the reports.
- **Reasoning:** proxies, hosts files, direct access and WAF policy are invisible to DNS.
- **Consequences:** wording that claims protection or a bypass is not allowed.

## ADR-007: SQLite with a rollback journal

- **Context:** structured local data with history, and a Desktop that is often synchronised.
- **Alternatives:** JSON files; a server database; SQLite in WAL mode.
- **Decision:** one SQLite file with the rollback journal, migrations and a lock file per folder.
- **Reasoning:** transactions without a server. A synchronisation service can copy a `-wal` file out of
  step with its database.
- **Consequences:** one instance per storage folder. The database is not encrypted.

## ADR-008: User data outside the application

- **Context:** application bundles are replaced on update, and changing them breaks signatures.
- **Alternatives:** the bundle or installation folder; a hidden application data folder.
- **Decision:** a folder on the real Desktop by default, which the user can change. The choice is
  stored in `location.json` in the user's configuration folder.
- **Reasoning:** required by the specification; visible to the user and safe during updates.
- **Consequences:** the Desktop may be synchronised to a cloud service, so the application warns.

## ADR-009: History never changes

- **Context:** inspections serve as evidence.
- **Alternatives:** update results in place on retry; store references to the profile.
- **Decision:** each inspection stores complete snapshots. A retry creates a new inspection linked to
  the first one and copies the other results with their original times.
- **Reasoning:** later edits cannot change the past.
- **Consequences:** more storage. Deleting a profile still deletes its history, after confirmation.

## ADR-010: Lucide SVG icons and system fonts

- **Context:** a consistent, sharp interface in two themes.
- **Alternatives:** emojis, Qt's standard icons, icon fonts, several icon sets; bundled fonts.
- **Decision:** Lucide SVG files coloured at run time, and the fonts of the operating system.
- **Reasoning:** one style at any size and colour, and a permissive license.
- **Consequences:** Lucide renames icons over time; `circle-help` is now `circle-question-mark`.

## ADR-011: AGENTS.md is canonical

- **Context:** several assistants and people work on the project.
- **Alternatives:** complete instructions for each tool.
- **Decision:** one instruction file. `CLAUDE.md` exists because Claude Code has been used here, and it
  only points to it. Add another pointer only when a tool is really used.
- **Reasoning:** copies drift apart.
- **Consequences:** every pointer file stays a few lines long.

## ADR-012: Original icon, generated from SVG

- **Context:** the first icon was Lucide's shield with a check mark, so it was not original, and a check
  mark suggests "protected" (ADR-006).
- **Alternatives:** keep it; an image editor or a conversion library.
- **Decision:** a lens over a shield with a small DNS tree. Two SVG drawings, one simplified for 32
  pixels and less. `packaging/make_icon.py` creates PNG, ICO and ICNS with Qt only.
- **Reasoning:** clear at 16 pixels, repeatable on every platform, no new dependency.
- **Consequences:** never edit the generated files by hand. Lucide is still used inside the application.

## ADR-013: Shortcut to the source installation

- **Context:** the owner needs to start the application by double-click, but the unsigned package is
  blocked by Smart App Control.
- **Alternatives:** switch the protection off (not acceptable); a batch file (shows a console window).
- **Decision:** a Desktop shortcut to `pythonw.exe` of the virtual environment, created by
  `scripts/install_shortcut.ps1`.
- **Reasoning:** uses the signed Python, needs no administrator rights and changes no security setting.
- **Consequences:** it depends on the project folder and the environment; run the script again after
  either moves. Replace it with the signed package when PKG-001 is done.

## ADR-014: Resolvers are stored as snapshots

- **Context:** custom resolvers can be changed or deleted, but inspections are evidence (ADR-009).
- **Alternatives:** store only a reference to the resolver.
- **Decision:** profiles and inspections store the whole resolver. Custom resolvers are shared by all
  profiles in the table `dns_presets`. A profile takes over a changed resolver when it is opened.
- **Reasoning:** history cannot change, and a deleted resolver does not break a profile.
- **Consequences:** the same name can stand for different addresses in old inspections, so the address is
  always shown with it.

## ADR-015: Confirmation for public DNS

- **Context:** internal names must not leak to third parties by accident.
- **Alternatives:** a warning without a question; one confirmation per profile; a list of known providers.
- **Decision:** ask for every run and retry, with Cancel as the default button. The controller refuses to
  start without it. A server is public if its address is, whatever its name; tunnelled IPv6 counts too.
- **Reasoning:** the domain list changes between runs, and custom servers can be public as well.
- **Consequences:** one more click for each run. System default is not covered, because the
  application does not choose that server.

## ADR-016: No automatic failover

- **Context:** resolvers have a primary and a secondary address.
- **Alternatives:** ask the secondary address when the primary fails.
- **Decision:** the secondary address is used only when it is selected. Retries ask the same server.
- **Reasoning:** the user must know which server a result came from.
- **Consequences:** when a server is down, its lookups fail and the user decides what to do.

## ADR-017: One inspection for a comparison

- **Context:** several servers must be compared without extra load on DNS.
- **Alternatives:** one inspection per server; parallel queries to different servers.
- **Decision:** one inspection with a row for each domain and server. All servers are asked for a domain
  before the next one. The single rate limiter (ADR-005) covers all of them. At most ten servers.
- **Reasoning:** the answers for a domain are close together in time, and the delay cannot be bypassed.
- **Consequences:** duration grows with the number of servers; the application shows the estimate.

## ADR-018: Ask before updating saved data

- **Context:** the new version needs migration 0002, and the owner's data must not be converted silently.
- **Alternatives:** migrate at once after a backup.
- **Decision:** ask at the start, explain that older versions cannot open the result, and back up first.
- **Reasoning:** the user can stop and close the application without any change.
- **Consequences:** one question after each update that has a migration.

## ADR-019: Optional subnets and Not Evaluated

Superseded by ADR-020: a lookup has no WAF status any more.

- **Context:** the owner wants inspections without WAF subnets (SUB-06). Before, a run was refused.
- **Alternatives:** Not Evaluated for resolved lookups only, with Unresolved and Error as before; an
  empty WAF status.
- **Decision:** every completed lookup of such an inspection has the WAF status Not Evaluated.
  `LookupResult.outcome` combines it with the DNS status for counts, filters and Retry Failed. A
  comparison with an inspection that had subnets looks at DNS answers only.
- **Reasoning:** no WAF statement is made without a basis, and failed lookups stay visible.
- **Consequences:** code that counts, filters or retries must use `outcome`, not `waf_status`. No
  migration is needed.

## ADR-020: DNS resolution is separate from analysis

- **Context:** the owner approved the change from a WAF-specific inspection to a platform for several
  analyses of the same answers (version 1.2.0).
- **Alternatives:** keep the WAF status in the results and add columns for each new check; look up again
  for each analysis.
- **Decision:** a lookup stores only what DNS answered. Modules in `analysis` judge the stored results.
  The package can reach neither processes nor the network, which a test checks.
- **Reasoning:** one lookup serves every question, the DNS servers see each name once, and evidence and
  opinion stay apart.
- **Consequences:** a new module does not touch the DNS engine. The word "Matched" exists only in an
  analysis.

## ADR-021: Declared modules in an internal registry

- **Context:** more modules are planned, and plugins that load code are not allowed.
- **Alternatives:** one view, form, table and report per module; loading modules from a folder.
- **Decision:** a module declares its fields, statuses and texts. One generic view, one editor, one
  storage format and one report builder use the declaration. `MODULES` is a tuple in the source.
- **Reasoning:** three rule modules differ only in their fields and their judgement.
- **Consequences:** the suggested file for each view does not exist. A module with a different kind of
  result, such as the resolver comparison, brings its own view. `requires_network` exists, although no module uses it
  yet; the service refuses such a module without consent.

## ADR-022: Configurations are editable, analysis sessions are not

- **Context:** rules must be reusable, and earlier results must not change.
- **Alternatives:** results that follow the current rules; one analysis per module and inspection.
- **Decision:** configurations save automatically, for one profile or for all. Every Apply stores a new
  session with a copy of the rules. The resolver comparison has no rules, so it is calculated when shown.
- **Reasoning:** a report stays reproducible after the rules were changed or deleted.
- **Consequences:** many sessions can collect; the user can delete them in the history.

## ADR-023: Migration 0003 converts and then removes the old columns

- **Context:** version 1.1.0 stored subnets and WAF status with profiles and results.
- **Alternatives:** keep the old columns unused; drop them without conversion.
- **Decision:** convert to configurations and analysis sessions in one transaction, then drop the columns.
- **Reasoning:** two places for the same fact would drift apart. ADR-018 covers the question and the backup.
- **Consequences:** version 1.1.0 cannot open the updated data; the backup made before the update can be
  used with it. Unresolved and Error move to the DNS status and are Not Evaluated in the converted analysis.

## ADR-024: Radware rules judge only what the answer holds

- **Context:** an answer may lack a CNAME, and `nslookup` can hide the chain.
- **Alternatives:** Not Matched for every missing record.
- **Decision:** each kind of rule is judged if the answer has that kind of record. If nothing can be
  judged, the status is Insufficient Data. Two different outcomes give Mixed. No reference data is shipped.
- **Reasoning:** missing evidence is not evidence of a wrong configuration.
- **Consequences:** with both kinds of rules, a domain without a CNAME is judged by its addresses alone; the message says so.

## ADR-025: Rename with a checked copy of the data

- **Context:** the owner renamed the product to DNS Inspector. Data, shortcuts and environments with the former
  name exist.
- **Alternatives:** move or rename the data folder; keep the old folder silently; keep the old package name.
- **Decision:** at the first start the user chooses between a copy and the earlier folder. The copy is built
  under a temporary name, compared file by file, and gets an extra database backup. If both folders hold data,
  the user picks one and nothing is merged. The package is `dns_inspector`; a two-file package with the
  former name starts it.
- **Reasoning:** a copy can always be undone, also when a cloud client or a full disk interrupts it.
- **Consequences:** the data needs its space twice until the user deletes the earlier folder. The former name
  stays in the few places that a test lists. The existing virtual environment keeps its folder name, because
  environments cannot be moved. Older session logs keep the former names.

## ADR-026: Shared parts for all results tabs

- **Context:** the owner asked for clearer metadata, counts and statuses. One long line held all metadata and
  was cut off in small windows.
- **Alternatives:** a dialog for the details; a permanent details area; a separate layout per module.
- **Decision:** a status row, `SummaryCards` and one toolbar for all tabs. Metadata is in a popover that is built
  only when it opens. Unresolved is amber everywhere, as the owner asked. "Partially completed" is shown for an
  interrupted inspection with finished lookups; the stored status stays "Interrupted".
- **Reasoning:** counts and state are needed at once, the rest only sometimes. Shared parts keep new modules
  consistent.
- **Consequences:** the warning that rules changed is now beside the Apply button. The comparison filter is a
  menu like in the other tabs. No stored data, analysis or export changed.

## ADR-027: Repeated domains and resolver selection without a schema change

- **Context:** the owner asked for an option to look up repeated domains each time, and for check boxes instead of
  Single and Compare modes. Several places found a result by its domain name.
- **Alternatives:** a new column for the occurrence; a separate table of settings; keep the mode as a control.
- **Decision:** `remove_duplicates` is part of the stored settings, and a missing value means on. The occurrence is
  counted from the stored order when results are read. The mode follows from the number of servers.
- **Reasoning:** results already have a unique position, so nothing was missing in the database. Existing data opens
  without an update or a backup step, and saved resolver choices are read as before.
- **Consequences:** code that groups results must use `domain_label`. Exports get an "Occurrence" column in the
  comparison only when a domain repeats. A saved comparison with one server opens as a single resolver. A
  resolver with both addresses is a comparison of two servers, as before.

## ADR-028: DNS Comparison as a separate, calculated module

- **Context:** the owner asked for a detailed side-by-side comparison of DNS servers and for Resolver Comparison to
  stay as it is.
- **Alternatives:** extend Resolver Comparison; store comparison results; new columns for missing information.
- **Decision:** a module `side_by_side` in `analysis/side_by_side.py`. Both comparisons group rows with
  `group_by_occurrence`. Nothing is stored and the database is unchanged. A row gets the first class that applies:
  1. Different: two confirmed answers certainly differ, even if another server failed.
  2. Error: a lookup failed. Two equal failures are never Identical.
  3. Insufficient Data: a result is missing or cancelled, an answer is partial, IPv6 is not known, or only some
     servers reported a CNAME.
  4. Identical when all resolved, Unresolved when all gave the same negative answer.
- **Reasoning:** a certain difference stays true whatever the other servers say. `nslookup` does not always print a
  CNAME (ISS-020), so a CNAME from one server only proves nothing. NXDOMAIN and "no records" are different answers.
- **Consequences:** Resolver Comparison still reports a CNAME from one server only as a difference, so the two tabs can
  disagree there. Whether IPv6 is known is read from the stored message, so those texts are constants in
  `lookup_result.py` and must not change. The ID `dns_comparison` belongs to Resolver Comparison, because it was
  first. Results tabs lose their icons when the window is too narrow for six of them.

## ADR-029: Host names from web addresses

- **Context:** the owner asked to accept full URLs, on by default, without a database change and without exposing
  credentials or tokens in exports.
- **Alternatives:** rewrite the list; regular expressions only; store the full address and hide it on display.
- **Decision:** `urllib.parse.urlsplit` takes the address apart and the existing `normalize_domain` checks the host.
  Anything unclear is refused, not guessed: user names, backslashes, other schemes, empty or wrong ports, numeric
  hosts. `normalize_urls` is part of the stored settings, and a missing value means on. An inspection stores the
  original input only up to host and port.
- **Reasoning:** programs disagree about `example.com@other.example`, so no host is certainly right. A path can hold a
  token as well as a query, a leaked export cannot be taken back, and the profile still has the text.
- **Consequences:** results do not show which path a line had. Earlier inspections are not changed. `urllib.parse` is
  the one module of `urllib` that the network test allows, because it only handles text. The count "Normalized"
  includes upper case and a final dot, as the owner defined it, also when the option is off.

## ADR-030: Provider presets, logos and several references

- **Context:** the owner asked for built-in references for Radware, Cloudflare, AWS and Microsoft Azure, own reference
  profiles with a logo, and a Provider column that shows logos only for real evidence. This replaces the rule that no
  provider data is included.
- **Alternatives:** store presets as rows in the database; a table for providers and images; images inside the
  database; one tab per provider.
- **Decision:**
  - Presets are code in `analysis/providers.py`, with IDs such as `preset:aws`. They are never stored as
    configurations. The first change makes a copy named "AWS (custom)" that keeps the provider (changed by ADR-031:
    only when the user saves).
  - Provider and logo are the keys `provider` and `logo` among the stored values, so every analysis keeps them.
    Additional references are stored in the same field under `more_references`. The database schema does not change.
  - A provider is derived from the stored matches when shown. No match, no provider.
  - Custom Analysis can use several references. Each is judged alone and the most telling status wins: Matched, Mixed,
    Not Matched, Insufficient Data, Not Evaluated. One reference gives exactly the result it gave before.
  - Replaced by ADR-031: references on the Radware tab always count as Radware. AWS CloudFront names are Radware only if the user enters
    them there or in a profile of their own.
  - Images are checked, drawn again as PNG and stored under a random ID in `assets/providers` of the storage folder.
    SVG files with scripts, links to other files or embedded content are refused.
- **Reasoning:** an analysis must not change when a preset or profile changes. A new table would have needed a migration
  that older versions cannot open. Drawing an image again removes metadata and anything active in it.
- **Consequences:** images are never deleted, because an old analysis or a backup may refer to them. A database backup does
  not contain images; without them the general icon or the preset's logo is shown. Presets become outdated and need a new
  version. AWS and Azure have no address ranges, because their published ranges cover all customers and do not name a
  service. The additional references are remembered with the analysis, not with the profile.
- **Sources, read on 2026-12-25:**

| Provider | Entry | Source |
|---|---|---|
| Radware | `*.radwarecloud.net` | [Cloud WAF Service Quick Start Guide](https://www.radware.com/getattachment/29ef9f9c-5910-49a7-9390-abed36572ffd/Radware_Cloud_WAF_Service_Quick_Start_Guide.pdf.aspx), August 2019, page 12 |
| Cloudflare | `*.cdn.cloudflare.net` | [Partial (CNAME) setup](https://developers.cloudflare.com/dns/zone-setups/partial-setup/setup/) |
| Cloudflare | 15 IPv4 and 7 IPv6 ranges | [IP Ranges](https://www.cloudflare.com/ips/) |
| AWS | `*.cloudfront.net` | [CloudFront: custom URLs](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/CNAMEs.html) |
| AWS | `*.elb.amazonaws.com`, `*.elb.*.amazonaws.com` | [Elastic Load Balancing documentation](https://docs.aws.amazon.com/elasticloadbalancing/): Classic Load Balancer, then Application and Network Load Balancer |
| Azure | `*.azurefd.net` | [Front Door endpoints](https://learn.microsoft.com/azure/frontdoor/endpoint) |
| Azure | `*.azurewebsites.net` | [App Service, dangling subdomains](https://learn.microsoft.com/azure/app-service/reference-dangling-subdomain-prevention) |
| Azure | `*.cloudapp.azure.com` | [Public IP addresses](https://learn.microsoft.com/azure/virtual-network/ip-services/public-ip-addresses) |

  Radware's support pages also show an older name below `radwarecloud.com`. It is not included, because the current guide
  does not use it.

## ADR-031: Manual rules, shared references and analysis filters

- **Context:** the Radware tab offered only its own preset, rules could not be entered without a provider's name, and
  analysis tabs could be filtered by status only.
- **Alternatives:** store "Not used" as no configuration at all (manual rules would be lost); a new column for it (a
  migration that older versions cannot open); autosave for profiles as before; a dialog at every switch with unsaved edits.
- **Decision:**
  - Manual rules are a configuration with the value `manual`, one per module and profile. Every analysis copies the value,
    so its results stay without a provider, also if an identical profile is created later.
  - Both reference tabs offer the presets and profiles of both. A profile that was stored on the Radware tab before
    this decision still counts as Radware. A new profile counts as itself; a copy of a preset keeps the provider.
  - Edits of a profile or preset stay in memory until Save or Discard, one draft per profile. Switching keeps them,
    applying uses them and marks the analysis "(edited)", closing the window asks. Internal WAF keeps its autosave.
  - The selection is a preference in `settings.json`. Without one, the profile edited last on that tab is
    selected as before, otherwise "Not used".
  - Filter options are read from the stored rows of the shown analysis. A row with several providers is found by each of
    them. "No Provider" depends on evidence, not on a logo file.
- **Reasoning:** the marker travels with the existing snapshot, so history, exports, backup and copies need no extra
  code and the schema stays at version 3.
- **Consequences:** the selection is not part of a backup and is not copied when a profile is duplicated; the rules are.
  Drafts are lost if the application crashes. Rules that were stored automatically as "Radware reference" or "Reference
  list" remain custom profiles.

## ADR-032: Cloud WAF with several providers

- **Context:** the owner asked for one Cloud WAF analysis with several providers, provider statistics and a "Not used"
  result. Before, the Radware tab used one reference, and "Not used" was only the choice to enter rules by hand.
- **Alternatives:** a new module ID (earlier analyses would lose their tab); one analysis per provider (no overlap in one
  table); a stored "Not used" status (new status in every module, and old analyses without it).
- **Decision:**
  - The module keeps the ID `radware_cwaf`; only its name changes. Several providers use the snapshot of ADR-030, so the
    schema stays at version 3.
  - For this module Insufficient Data wins over Not Matched when providers differ: a provider that could not be judged is no
    confirmed negative. Custom Analysis keeps its order.
  - "Not used" is calculated from stored results: Not Matched, DNS resolved, and at least one named provider. With several
    DNS servers it needs every answer of the domain. It therefore also appears in earlier analyses with one provider.
  - Cards and stored counts of this module are by domain. Analyses from before keep their stored counts in History.
  - Built-in providers stay unchanged (ADR-030). Their settings button saves a copy that replaces them in the selection.
  - Manual rules are not offered on this tab, because it is about named providers. Stored ones are kept and can be saved as a
    provider. This replaces the part of ADR-031 about both tabs.
- **Consequences:** Radware, AWS and Azure have CNAME rules only. While one is selected, a resolved domain without a CNAME is
  Insufficient Data, not "Not used". Statistics change when an analysis is applied, not when a check box changes.

## ADR-033: Rules of a Cloud WAF provider in the panel

- **Context:** the owner asked for the two rule fields of the earlier editor below the provider list, without a Save button.
- **Alternatives:** change built-in providers in place (ADR-030 forbids it); use edits without saving, like Custom Analysis.
- **Decision:** a click on a row chooses what is edited, the check box what is analysed. Edits are drafts per profile and
  provider. Apply Analysis checks the selected providers, saves all valid edits of own providers, and saves an edited, selected
  built-in provider as "Name (custom)", which takes its place. An invalid or empty selected provider stops the analysis and
  is shown. The highlight now means "edited"; the check box alone means "selected". This replaces, for this tab only, the
  part of ADR-031 that a profile changes only with Save.
- **Consequences:** drafts of unselected built-in providers and invalid drafts stay in memory, and closing asks. An edit of a
  shared provider counts for all profiles. Source and date are kept as they were, also when the rules change.

## ADR-034: Choosing the resolvers of DNS Comparison

- **Context:** the owner asked for check boxes on the resolver cards that limit the comparison.
- **Alternatives:** hide table columns only (verdicts and counts would still include the hidden servers); store the selection
  with the profile (an old inspection could open with servers missing, without a visible reason).
- **Decision:** the stored answers of the selected resolvers are compared again with the unchanged comparison function. The
  selection is kept while the inspection is shown and is not stored; opening an inspection selects all. The last two selected
  cards are locked. Exports of this tab contain the selected resolvers and name them under "Compared Resolvers".
- **Consequences:** search finds only answers of selected resolvers. Resolver Comparison and the combined report still use all
  resolvers of the inspection.

## ADR-035: Release packages

- **Context:** the owner asked for packages that colleagues can install on Windows and macOS.
- **Alternatives:** one-file executable (unpacks to a temporary folder at every start, is suspected by virus scanners more
  often, hides the LGPL libraries); MSI (needs more tools for the same result); Universal 2 on macOS (larger, and one more
  thing to verify); a suffix `-unsigned` in the file names (differs from the names the owner specified).
- **Decision:**
  - PyInstaller in one-folder mode, Inno Setup per user, `dmgbuild` for the DMG. The existing files were extended.
  - Separate macOS builds for arm64 and x64. macOS 14 is the minimum, because the pinned Qt version asks for it.
  - `BUILD-INFO` files and the log name the revision and the signing state.
  - On Windows, Qt's network and software OpenGL parts are left out. They are unused, and with them PyInstaller bundled
    OpenSSL files that it found on the building computer.
  - The application holds a named mutex when it runs from a package, so that Setup never replaces files in use.
  - Signing takes a certificate from the certificate store or keychain. No script handles a password locally.
  - The CI workflow never publishes. Actions are pinned to commits.
  - The installer shows no license page, because `LICENSE` grants no rights yet (LIC-001). The file is included.
- **Consequences:** `dmgbuild` is a new build dependency on macOS only. Signing, the macOS scripts and the workflow are
  written but have never run.

## ADR-036: Hosts file and system resolution

- **Context:** the owner asked on 2026-12-27 for a Hosts File page and for Hosts mapping, system resolution and DNS answers side
  by side. `nslookup` cannot give system resolution, and the project allowed no other network access.
- **Alternatives:** `QFileSystemWatcher` (loses a file that is replaced or deleted, so polling would be needed as well); AppleScript
  for Terminal (needs a permission to control other programs and an entitlement); system resolution for every domain of a run
  (doubles the queries, outside the rate limiter); storing the Hosts entries with an inspection (a migration, and internal data in reports).
- **Decision:**
  - One stat of the file every second, reading only after a change.
  - Elevation through `ShellExecuteEx` with `runas` for Notepad, and a `.command` file with fixed text for Terminal.
  - `socket.getaddrinfo` in one module, for one name at a time and only after a click. `test_design.py` allows it only there.
  - The comparison uses the Hosts file of now, is labelled so, and is neither stored nor exported.
  - The path comes from the Windows system directory. The DNS client contains this path; the registry value `DataBasePath`
    was found only in `mswsock.dll` and is not used.
- **Consequences:** the application can now cause a DNS query without `nslookup`. The analysis tabs do not offer it. On macOS a
  cancelled password is visible only in Terminal. A commented sentence that looks like a mapping counts as a commented entry.

## ADR-037: Editing and saving the Hosts file

- **Context:** the page of ADR-036 was read-only and only started Notepad or Terminal, also when the application could write.
  On 2026-12-27 the owner asked for editing in the application. This replaces the rule that it never writes the file.
- **Alternatives:** elevating the whole application (excluded by the owner); PowerShell or `cmd` as the elevated writer (quoting,
  policies, often blocked); a permanent service (an installation with rights of its own); replacing the file by renaming (loses
  its permissions and owner).
- **Decision:**
  - One working copy as text for both views. Lines that were not edited keep their bytes, encoding and line endings.
  - Write in place, and only when the checksum is still that of the edited version. An error restores the old content.
  - Without write permission, the application starts itself for one write (`--write-hosts`, UAC). macOS uses `osascript` with
    administrator privileges. The writer accepts no target and checks the content by checksum.
  - Success is decided by reading the file again, not by the exit code.
  - A read-only mark is explained, not removed. It can be there on purpose.
  - Edit as Admin is now **External Editor**, a secondary action.
- **Consequences:** a program of the same user could put its own request before the UAC question, as with every UAC prompt. The
  unsigned package shows an unknown publisher there until PKG-001. Files with unusual control characters cannot be edited here.

## ADR-038: Spreadsheet editing, one history and described backups for the Hosts file

- **Context:** on 2026-12-27 the owner asked for editing in cells with an Excel clipboard, and for a history of the backups with
  restore. The dialog of ADR-037 for one entry did not fit.
- **Alternatives:** a table of its own beside the text (two truths that must be merged); the undo of the text field (does not know the
  table); details inside the backup (no longer an exact copy); a database table (lost when the folder is copied).
- **Decision:**
  - The text stays the working copy. Rows that are not valid lines yet are kept as cells beside it. They are visible in the
    raw text and prevent saving; empty rows are left out.
  - One undo history for both views. A paste is one step.
  - Tab separates pasted columns. Commas, semicolons and spaces do so only when every row then starts with an address.
  - Values are never corrected or dropped silently: invalid ones are marked, and columns that do not fit are reported.
  - Each backup has a JSON file with its details. Nothing is guessed for older backups; only the time comes from the file name.
  - A backup with a wrong checksum can be looked at, not restored. Restoring uses the checked writing of ADR-037.
  - Backups are not deleted automatically, except the one of a save that was cancelled before anything was written.
  - External Editor is named Open Notepad as Admin or Open Editor as Admin, as the owner asked.
- **Consequences:** backups add up until the user deletes them. The dialog for one entry is gone.
- **Changed on 2026-12-27 (HOST-005), as the owner asked:** list and content are side by side, and selecting replaces the Preview
  button. The entries of a backup stay available as a second view, because the owner asked to keep all functions. A backup that
  cannot be read is explained in the preview, not in a dialog, because it is selected without a deliberate action.

## ADR-039: Direct Access asks configured endpoints with the system's `curl`

- **Context:** on 2026-12-27 the owner asked for a module that checks whether the origins of authorised applications answer
  without the Cloud WAF. That needs HTTP requests, which the application did not send before.
- **Alternatives:** Python `http.client` with `ssl` (another certificate store than the system, no safe cancellation of a blocked
  handshake); `requests` or `httpx` (new dependencies, cannot connect to a chosen address with a normal Host and SNI without
  internals); Qt Network (left out of the package, needs TLS plugins); changing the Hosts file (excluded by the owner).
- **Decision:**
  - The `curl` of the operating system, started with an argument list: `System32\curl.exe` or `/usr/bin/curl`, 7.70 or later.
    `--resolve` and `--connect-to` choose the endpoint; URL, Host and SNI stay those of the application.
  - Certificates are always verified. On Windows an unreachable revocation server does not fail the check
    (`--ssl-revoke-best-effort`); chain, name and validity are still checked.
  - Only `GET`, no redirects are followed, no proxy, no cookies or credentials, at most 1 MB per answer, and a limited rate.
  - Evidence and conclusion are stored apart. The automatic assessment is calculated from the evidence and never stored over it;
    each manual assessment is a new record.
  - "Confirmed" needs more than a response: the origin must return the same content as the public address, or the same page
    title, with a success status. Timeouts, refusals and TLS errors never count as proof of a block.
  - A retest is an inspection of its own that points to the original. A report may include reviewed retests, and then says so.
  - Bodies are not kept, only size, title and checksum. Secrets in headers and addresses are replaced before anything is stored.
  - Details the owner did not specify: deleting a profile deletes its inspections, and deleting an inspection its retests, after a
    question that says so; the authorization is confirmed for every run; an origin inside a documented Cloud WAF range is a
    warning and needs review, but is not blocked; evidence files lie apart from customer reports.
  - Reports are written without new dependencies: `openpyxl` for Excel and a small writer for PowerPoint files.
- **Consequences:** `nslookup` is no longer the only network access; it stays limited to endpoints of the profile and starts only
  after a preview. Networks that allow the web only through a proxy show connection errors.

## ADR-040: Direct Access judges routes with the rules of Cloud WAF Analysis

- **Context:** on 2026-12-27 the owner asked for the existing provider mapping, logos and filters in Direct Access, a route status,
  and the evidence of every tool beside the results. No second list of providers was wanted.
- **Decision:**
  - `services/direct_route.py` calls the functions of `analysis/providers.py` with the built-in references and the Cloud WAF
    references of **all** DNS profiles, because a Direct Access profile belongs to none of them. Manual rules name no provider and
    are left out. The expected CNAME of an application is one more rule of its expected provider.
  - Route Status: Routed, Other Provider, Not Routed, Unverified, DNS Failed, Not Tested. Only a DNS answer with a configured origin
    is Not Routed. A missing match or CNAME is Unverified. General hosting (an AWS load balancer) is never evidence of a WAF or CDN.
  - A route can be green, because the owner chose this colour. It says that DNS matches, and the pages and reports say
    that this is no proof for requests. An assessment is still never green.
  - The rules of the run and the matches are stored with the inspection. Later changes never reach it. A retest uses the current rules.
  - `core/direct_filter.py` filters the table, the overview and the export, so that a number opens exactly what it counts.
    An application matches when one origin matches. A filtered report lists the matching origins only, keeps the assessment
    of the whole application, and names the filter. Ticked applications come before highlighted rows.
  - JSON holds only the built-in rules and those that matched. Names and rules of other customers' references stay out.
  - The details read the stored log (`core/log_sections.py`). The engine was not changed. What is missing is called "Not recorded".
- **Not done:** built-in references for Akamai, Fastly and others. No checked data exists in the project (ADR-030). The user can add
  them as custom providers, with a logo, in Cloud WAF Analysis. CloudFront is a service of the provider AWS.
- **Consequences:** inspections from before this change keep their wording: a match is shown as Routed, no match as Unverified.

## ADR-041: One combined result for route and direct access

- **Context:** on 2026-12-27 the owner asked to find applications that lead to the Cloud WAF but are still directly accessible. Route
  and assessment existed apart, and could only be combined with two filters.
- **Decision:**
  - `Combined` has the nine values that the owner named. `core/direct_assessment.py` calculates it from the route status and the
    final assessment; it is not stored, so it also exists for earlier inspections and follows a manual assessment.
  - Only the route status Routed gives a "Routed" value. DNS Failed and an untested route are Inconclusive.
  - The other routes keep their name even when an origin is confirmed. The assessment, its filter and Action Required still show it.
  - Exposed needs the assessment Direct Access Confirmed: the same content or title as the public address with a success status at
    the configured endpoint, or an engineer. The rules of an assessment were not relaxed.
  - **Stricter:** an answer from a documented address of a Cloud WAF, or from an address in the rules of the expected provider, is
    Review Required. Before, only the current public address of the domain was recognised, so another edge address in the
    inventory could be confirmed as an origin. Rules of other providers of the user do not count; they can hold real origins.
  - The column stands after Domain, so that it is visible without scrolling. The other columns keep their approved order.
  - JSON has format version 3.
- **Consequences:** an earlier inspection with such an edge address now shows Review Required. Its evidence is unchanged. The built-in
  Radware reference has no address ranges (ISS-023), so another Radware edge address is recognised only with an own reference.

## ADR-042: Release 2.0.0 and its draft

- **Context:** on 2026-12-27 the owner approved the version, commits, pushes and package builds, and asked for a draft release. Publishing
  still needs the owner's approval. The first macOS run on GitHub had failed: PySide6 6.12 asks for macOS 26, and three tests and one
  label did not fit macOS.
- **Decision:**
  - One release commit is pushed to `build/release`. All packages come from that run, so that they belong to one commit.
  - `build.yml` still publishes nothing. A second workflow, `draft-release.yml`, may only make a draft. A test checks both.
  - macOS uses PySide6 6.11.3, whose parts are built for macOS 15, and the bundle asks for macOS 15. The strict check of the
    package stays. An exception for the newer version was rejected, because nobody can test macOS 14 here.
  - `ResultsFilter` compares prepared values, and the stored order needs no comparison. The limit of the speed test was not changed.
- **Consequences:** the Windows and macOS packages hold different Qt versions. macOS 14 is not supported.

## Accepted deviations from the specification

| Specification | Implementation | Reason |
|---|---|---|
| `circle-help` icon | `circle-question-mark` | Renamed by Lucide; same drawing |
| `assets/fonts` | Not present | ADR-010 |
| `lookup_worker.py` | Part of `worker_manager.py` | The worker is a few lines |
| `PySide6` | `PySide6-Essentials` | ADR-001 |
| Dependency list | `defusedxml` added | `openpyxl` uses it to block XML attacks |
| `ui/analysis_views/` with a view per module | One generic view and two special ones | ADR-021 |
| `models/analysis_profile.py` per module | One `AnalysisConfiguration` | ADR-021 |
| Tab "DNS Resolver Comparison" | "Resolver Comparison" | Fits the smallest window |
| Storage folder remembered | `location.json` in the user's configuration folder | ADR-008 |
