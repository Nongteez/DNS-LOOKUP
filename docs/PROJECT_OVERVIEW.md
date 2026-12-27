# Project overview

## Purpose

DNS Inspector looks up many domains at once with the operating system's `nslookup`, stores the
answers, and analyses them as often as needed without another lookup. It began with one question, does DNS
point to our Internal WAF, and now has separate modules for Internal WAF, Cloud WAF, custom
rules and the comparison of DNS servers.

A match shows that DNS agrees with the rules the user entered. It does not prove that web traffic passes
through a WAF.

## Users and use cases

For IT security and network engineers who:

- check that a list of applications resolves to the WAF
- find domains that point elsewhere, or only partly to the WAF
- compare results before and after a DNS change
- compare the answers of internal and public DNS servers
- hand over a report with the raw evidence

## Workflow

1. Connect the VPN if the domains are internal.
2. Create or open a profile.
3. Enter or import domains and choose one DNS server or several to compare.
4. Run the lookup and follow the results as they arrive.
5. Open an analysis tab, enter or choose rules, and apply them to the stored results.
6. Review, compare with an earlier inspection or analysis, and export.

## Main features

Profiles, domain import (Excel, CSV, text), analysis modules with saved rules, choice of system,
public or custom DNS servers, comparison of up to ten servers, rate-limited lookups with pause, resume, cancel and retry, live results, automatic history,
comparison, export (Excel, CSV, text), backup and restore, light, dark and system themes.

**Direct Access** is a separate module with its own profiles and history. For applications that the user is authorised to test, it
compares the response of the public address with that of each configured origin, and reports origins that answer without the
Cloud WAF. It supports the start of operation of a Cloud WAF, the follow-up of open findings and the report for the customer.

## Platforms and technology

Windows and macOS. Python 3.12+, PySide6 (Qt 6), SQLite, openpyxl, PyInstaller. What was actually
tested on each platform is in the [test report](project-memory/TEST_REPORT.md).

## Scope

In scope: A and AAAA lookups through native `nslookup`, CNAME chains, local analysis of the answers, local storage
and reports.

Not goals:

- Proving that HTTP traffic passes through a WAF, or testing WAF protection
- Port or vulnerability scanning, discovery of origins, attack simulation. Direct Access sends one read-only request to
  each configured endpoint and does not verify a firewall policy
- Managing the VPN or changing DNS settings
- Cloud storage, accounts, telemetry or a web version
- Replacing `nslookup` with a DNS library

## Stage

Version 2.0.0 is complete. Its packages wait for the final review of the owner and are not published. See
[PROGRESS.md](project-memory/PROGRESS.md).
