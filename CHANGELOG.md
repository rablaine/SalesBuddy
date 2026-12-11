# What's New in Sales Buddy

Recent updates and improvements, newest first.

Each entry is tagged with the short SHA of the **merge commit** that
brought the change into `main`, so the admin Updates card can show
*exactly* which entries are pending vs already on your machine.
Format: `## M/D/YYYY - <merge-short-sha>`. See
`scripts/tag-changelog.ps1` for the helper that fills this in.

## 12/11/2026 - 8559545e

- Add a Tasks tab alongside HVAs to review every task you created and report HVA/non-HVA creation counts from 2026 onward by day, week or month.

## 12/11/2026 - 86549d90

- *Electron Shell Update* - Right-click note images to copy them to the clipboard, including from the enlarged preview.

## 12/11/2026 - 44c697e9

- Refresh calendars through Outlook first when available, and quietly save usable partial WorkIQ results without losing previously synced meetings.

## 12/11/2026 - ae83351f

- *Electron Shell Update* - Start and update reliably when Git is installed but missing from the desktop app's PATH, and explain startup failures clearly.

## 12/9/2026 - 19b958d9

- Collapse and reorder initiatives in the tracker, with your view remembered in this browser.

## 12/6/2026 - 0b8f75c8

- Add a blocklist in Activity Coverage so you no longer have to repeatedly dismiss known internal meetings.

## 12/6/2026 - 14ebcf49

- Create Tasks/HVAs at the account level from the New Note and Activity Coverage pages when no Milestone is available yet.

## 11/15/2026 - c543bee8

- Render clickable Markdown and safe HTML links in engagement Solution Resources while keeping the original text editable.
- Remove deleted engagements and their discussion history from all initiatives instead of leaving unavailable rows.

## 11/15/2026 - e1362150

- Let local tools provision existing MSX milestones in Sales Buddy before linking engagements, without calling MSX.

## 11/15/2026 - 55f123fb

- Restore scrolling in the partner directory so all partners are reachable.

## 11/15/2026 - b9ef1463

- Propose Copilot fixes for update failures and email review links, with one investigation per user and update version and no automatic merge or deployment.

## 11/13/2026 - 0cd477bf

- Refresh milestone owners during MSX sync so reassigned milestones show the current owner.
- Automatically join the milestone team when creating any task, with a warning if joining fails.
- Sync all MSX result pages, reconcile moved milestones and cleared fields, and report incomplete syncs as failures.

## 11/11/2026 - d374f232

- Keep updates from rolling back when startup cleanup interrupts the update monitor.
- Send update failure reports with available credential-redacted startup files and the signed-in work email, so support can investigate and follow up without collecting files manually.

## 11/10/2026 - f9fb235e

- Save notes after correcting empty-content validation without closing and reopening the draft.

## 11/9/2026 - 630c4e6a

- Keep calendar refreshes working when attendee emails are unavailable, and combine failed dates into one retryable notice instead of stacking notifications.

## 10/27/2026 - d7c0a86c

- Align discovery widget and report monthly ACR to the last three complete months, and show product spend breakdowns when you hover or focus category totals.

## 10/27/2026 - 2e87be7a

- Recover more calendar refresh failures automatically, keep saved meetings intact when WorkIQ fails, and offer a per-day Retry action.
- Focus the 1:1 Report milestone list on your Top 10 or Top 15 ACR milestones, without changing its date scope.

## 10/27/2026 - d2240b72

- Fix false restart warnings caused by different commit hash lengths, and combine matching versions in usage metrics.

## 10/26/2026 - 891e947a

- Fix customer contact Auto-fill results and keep long contact review lists scrollable.
- Rework usage metrics around daily activity, install versions and commit dates, roles, specialties and page popularity. Retire the account-team availability check and reuse existing sign-ins without automatic prompts.
- Flag incorrect SQL Server 2016 data in reports, widgets, SalesIQ and exports without disrupting SQL Renewals or saved dashboards.

## 10/26/2026 - 92592f3d

- Remember dashboard filters and reapply them to widget data when returning from a report or reopening the dashboard.

## 10/24/2026 - e52c5890

- *Electron Shell Update* - Dim the window controls along with the rest of the app when a modal is open.

## 10/23/2026 - b3f2c0f7

- Open the app sooner after updates by checking startup readiness more frequently, while keeping database backups and safety checks.

## 10/23/2026 - f27f5901

- Preview associated notes from a partner page without leaving it, with a link to the full note.

## 10/23/2026 - 06c59e7f

- Speed up normal updates by leaving Python packages untouched and rebuilding them only when recovery needs it, while keeping database backups and migration checks.

## 10/23/2026 - eedbd94a

- *Electron Shell Update* - Close the updater command window automatically after a desktop rebuild or recovery finishes.

## 10/23/2026 - 52c75821

- Get started with a compact two-page setup, choose your appearance, and save your SE specialty and annual compensation buckets before finishing. Sellers skip SE-specific setup.
- Complete initial imports sooner with parallel milestone and revenue syncs and reliable account alias lookups, then move straight to the required setup selections.
- Prevent premature meeting and U2C sync failures during setup, recover U2C when territories become ready, and show widget sync actions only when attention is needed.

## 10/23/2026 - 77c91327

- Preserve historical notes, milestones, account links and territory selections when upgrading older databases, and stop safely when old data needs review rather than silently discarding it.
- Reclaim accumulated migration backups after successful startup, keeping the two newest verified copies per type, and reuse backups on unchanged failed retries instead of filling the drive.
- *Electron Shell Update* - Tolerate brief Windows startup-state file locks and keep the app running when the updater terminal closes.
- Keep the action item description editor from covering the fields below it.
- Change categories on completed HVAs while keeping them completed and preserving recorded completion dates.

## 10/22/2026 - 22668a00

- Fix startup on older databases while preserving revenue links and historical audit records, without relaxing checks against migration-created damage.

## 10/22/2026 - e26ce2be

- Check upgrades against a private database copy before changing your working data, and finish only when the new web server and worker are ready.
- *Electron Shell Update* - Clearly show automatic recovery after a failed update, restore the saved application and database, and submit sanitized diagnostics without requiring a manual download. Optionally request a personal follow-up when a fix is available.

## 10/22/2026 - efb6d23d

- Keep unfinished notes and edits when closing the editor, open drafts directly, and protect recovery with explicit discard actions and safer save retries.
- Browse note milestones immediately and inspect their logged HVAs without leaving the editor.
- Change HVA categories and complete or reopen activities directly in the report, with immediate updates.
- *Electron Shell Update* - Update the desktop runtime and private focus diagnostics for intermittent typing failures, and keep Find clear of window controls.

## 10/21/2026 - eb1db554

- Fix startup migration failures on older databases while preserving existing task and note links.

## 10/21/2026 - 0ed52240

- Contact photos in the note editor open in a compact window without an empty right half.
- Calendar refreshes accept repeated copies of the same WorkIQ result, avoiding false errors on days without matching customer meetings.
- *Electron Shell Update* - Capture private, local input-focus diagnostics through Help when text fields stop responding, so we can investigate without recording what you type.
- Refresh milestone choices while writing a note, without saving it or losing your selections.
- Browse your owned HVAs under Browse > Work, with counts, status, activity dates and inline completion for open or unknown-status activities. The existing activity refresh now includes tasks outside milestones already in Sales Buddy.
- Download local navbar diagnostics from Help when a menu closes without navigating, in Chrome or the desktop app.

## 10/21/2026 - d2ece58e

- Get an editable FY27 Data Motions dashboard automatically on upgrade, with ten report-backed widgets for Fabric acquisition, modernization, expansion, trials and RTI, database whitespace and growth, P-to-F renewals, and SQL motions. Add another copy anytime from dashboard templates and follow each widget to its full report.
- Find upcoming SQL renewals and SQL 2016 EOS / ESU discovery candidates in separate reports. One SQL Motions sync refreshes both sources together; ESU protection remains unverified. Data SEs and all sellers receive weekly Fabric, P-to-F and SQL refreshes, and widgets show shared setup, sync progress and retry options when data is missing.
- Load dashboards faster, filter by customer or seller, and group Details by seller. Rearrange widgets with drag-and-drop swaps, automatic neighbor placement and Undo. Use focused Whitespace Analysis and Revenue Analyzer views to investigate opportunities, and audit Fabric trials, expansion and capacity by customer.

## 10/20/2026 - bea40fcc

- Group topic notes in a sortable account table with customer, seller, territory, note counts and latest tagged-note dates, newest first by default. Read opening and topic-matched excerpts, open note or account previews, or switch to All notes; your view choice is remembered.

## 10/19/2026 - 4450b9ab

- The 1:1 Report remembers your last selected reporting period for future visits.

## 10/19/2026 - 7bf5aa99

- Use a 30-day 1:1 Report for monthly reviews and sort customer activity by estimated ACR, seller, or territory.
- Select multiple workload prefixes in U2C and MSX Workspace, with independent remembered selections for each report.
- Clipboard and email exports now use the report title instead of the hidden welcome message.
- Right-side flyouts stay below the navigation bar, including the desktop app's title and menu bars.
- Customer contact editing now exits correctly after Done and keeps individually saved contacts visible after Cancel.

## 10/19/2026 - b57bd582

- Save Customer and Seller filters for dashboards and individual widgets, including Connect Goals.
  Use the Filters side panel to narrow published dashboards without changing saved settings.
  U2C metrics and trends follow the selected customers' original snapshot milestones.

## 10/18/2026 - 5e50cb39

- Open seller pages by name from Quick Launcher.

## 10/18/2026 - 57c9a59b

- Create multiple custom dashboards with resizable report widgets, content-fitted library previews, and locally saved drafts. Choose Cards or Dividers, undo changes, and preview your dashboard before publishing.
- Customize or delete the Connect Goals starter dashboard and recreate it with Add from template. Set up compensation buckets once to update all widgets that need them. Dashboards now appears before Reports in the navigation.
- Track initiatives and combined monthly ACR, hygiene gaps, meeting coverage, revenue risk and opportunity, upcoming P-to-F renewals, and Fabric capacity pressure with new widgets. Investigate capacity utilization in the dedicated Fabric Capacity Pressure report.

## 10/16/2026 - d325c465

- Make meeting imports more reliable, including saved Internal Contact matching and WorkIQ responses with extra commentary.
- Keep applied MSX Workspace filters through reloads and newly opened report windows.
- Hide completed milestones from seller summaries and restore the Home Action Items calendar grid.

## 10/16/2026 - 691276f6

- *Electron Shell Update* - Show a glowing loading line while opening pages or processing actions, enabled by default with Appearance controls to turn it off, preview it, and adjust its brightness.

## 10/16/2026 - 25f586d3

- Keep calendar meeting-refresh progress through reloads and month navigation, with shared automatic/manual tracking and accurate per-day results.

## 10/16/2026 - 2af06d76

- *Electron Shell Update* - Remember your window size, position, and maximized state across restarts and updates, and keep restored windows accessible when monitors change.

## 10/16/2026 - 3a8d66cc

- Count manual milestone syncs toward the scheduled run and show actual completion times in Admin. Interrupted runs can catch up without changing your sync settings.

## 10/16/2026 - 74fab465

- Import Copilot follow-ups even when WorkIQ returns a numbered list instead of JSON, preserving existing suggestions if the response cannot be parsed.

## 10/16/2026 - a76e3b53

- Keep U2C history within the selected quarter and save clearly labeled daily observations when MSXi does not provide a matching publication date.
- Retry unfinished quarter close-out while preserving the previous quarter's saved data.

## 10/16/2026 - 8c02b02e

- *Electron Shell Update* - Choose GPU or software rendering from the View menu to improve window dragging on machines that struggle under graphics load. GPU rendering remains the default; changes apply after restarting the app.

## 10/15/2026 - 18b2bad8

- Wide customer pages now show a dated activity timeline with note, engagement, opportunity and team milestone history.

## 10/15/2026 - 1eef8705

- Restore visible keyboard selection in note attendee, topic and partner suggestions, with quieter result styling.

## 10/15/2026 - f449b600

- Refresh Home's note-draft indicator when returning with Back, and resume drafts in the correct note form.

## 10/15/2026 - dbde4949

- Sort engagement and project action items by due date, or save your own manual order.

## 10/15/2026 - 12d780df

- Add P to F renewal reporting with customer names, full expiration dates, and details on customer Fabric tabs. Renewals refresh with Fabric 360 in one sync, with weekly and startup catch-up for Data SEs.
- Keep customer Fabric tabs focused on renewal status, workload charts, capacities and revenue, without report headers, sync controls or extra workload details.
- Explain renewal statuses on hover and show 100% monthly revenue bars when only RI or PAYG is reported and matches the total.

## 10/15/2026 - 950018ce

- Keep the note editor, scrollbar, and status footer inside the desktop window.

## 10/15/2026 - 8a05c44d

- Remember Whitespace pillar selections and column sorting between visits.

## 10/15/2026 - 266da0c1

- Jump to pages and reports from anywhere with Ctrl+Space and the searchable Quick Launcher.

## 10/15/2026 - 775d18a4

- Base Whitespace on management's seven strategic pillars, refreshed with the regular revenue import, with instant filtering as you select pillars.

## 10/15/2026 - a965c62d

- Add a customer Fabric tab and automatic weekly Fabric 360 refreshes for Data SEs.
- Rename the SE specialty to Infra SE.

## 10/15/2026 - e2360375

- Keep data syncs running after you leave a page, with saved progress, outcomes and safe recovery.
- Add Admin Panel > Sync Status to view schedules, start syncs, and follow progress across the app.
- Run independent syncs together and explain queued work or saves waiting behind a sync.

## 10/14/2026 - b7b65b93

- Restore scrolling on the All Reports page.

## 10/14/2026 - f79cb48a

- Fix revenue sync failures from duplicate account or product labels, and retain previous revenue data if an import fails.

## 10/13/2026 - 893b78b2

- *Electron Shell Update* - Update menus and window to follow your theme.

## 10/13/2026 - a3bf6de8

- Add theme and SE specialty pickers to Settings.

## 10/13/2026 - 026ae9d6

- Restore Ctrl+Enter to save notes.

## 10/13/2026 - 7b08b5a9

- Add Fabric reserved-instance and PAYG revenue imports, charts, and monthly totals.
- Fix WorkIQ text-decoding errors on Windows.

## 10/10/2026 - 94c1432c

- Add Fabric consumption reports for workload mix, capacity utilization, and trial audits.

## 10/9/2026 - 7162f63e

- Restore ACR imports after Microsoft replaces the MSX Insights revenue report and semantic model.

## 10/9/2026 - 7bfb0944

- *Electron Shell Update* - UI redesign. It might not be perfect yet, so please let me know if you have any issues.

## 10/2/2026 - a25a8a4

- *Electron Shell Update* - Improve desktop startup and reconnect automatically after backend interruptions.

## 10/2/2026 - d2e9c16

- Search all milestone fields and filter by customer in Milestone Tracker.

## 10/2/2026 - 2adbc77

- Fix milestone sync and task creation after the HVA update, with clearer error messages.

## 9/30/2026 - c041318

- Show live U2C progress and clearly mark when the goal is reached.

## 9/30/2026 - 7188f65

- Include internal projects in Initiative Tracker.
- Organize the Reports menu and hub into matching groups.

## 9/30/2026 - a2ea9be

- Add Initiative Tracker for seller discussions, linked work, and 1:1 agendas.

## 9/24/2026 - 0c4a3b0

- Sharpen the interface with tighter corners across cards, buttons, forms, modals, and other controls.

## 9/24/2026 - 0997de1

- Update HoK tracking to the more relevant High-Value Activity (HVA) tracking throughout Sales Buddy.

## 9/24/2026 - df23519

- Add FY27 Data Connect Goals reporting and compensation bucket selection. Estimates may differ from official results.

## 9/23/2026 - fa8df50

- Improve WorkIQ telemetry so failed calendar lookups are no longer reported as parse errors.

## 9/22/2026 - 4ab959a

- Remove the redundant back-to-report button from seller 1:1 notes.

## 9/21/2026 - 99a26dd

- Add Remaining U2C milestones and their linked engagements to seller 1:1 agendas with a custom discussion note.

## 9/21/2026 - a8006da

- Build the U2C Attainment report from the official MSX Insights baseline, automatically refresh it daily, and preserve completed quarters for reference.
- Add a workload-aware quarterly trend chart showing committed ACR progressing toward the frozen target, with permanent weekly history and SalesIQ access.
- Improve milestone filtering and reliability, including unmatched MSXi milestones, seller and customer filters, automatic failure warnings, and safe quarter rollover.

## 9/5/2026 - 863d58f

- Edit engagement story fields directly on the engagement page and save changes by pressing Enter or clicking away.
- Add persistent Business Outcomes and clarify monthly ACR editing with fixed currency labels and number-only input.

## 9/5/2026 - 7c4c0f8

- Show engagement breadcrumbs in seller, customer, engagement order for clearer account context.

## 9/5/2026 - bca5c27

- Create a fully detailed, automatically linked engagement directly from any customer milestone that does not already have one.
- Default 1:1 agenda selection to engagements and preserve each workspace's resized Standing notes area across agenda updates.
- Add rich-text formatting, editable tables, links, lists, headings, and images to persistent 1:1 Standing notes.

## 9/4/2026 - e4b3f92

- Add persistent seller and manager 1:1 workspaces with standing notes, discussion agendas, talking points, history, and contextual launch points.
- Prioritize on-team milestones in seller agenda pickers and automatically hide active agenda items until they are discussed or removed.
- Turn milestone agenda items into linked engagements, capture discussion notes against both records, and edit engagement story details without leaving the 1:1 workspace.

## 9/4/2026 - 2bd170a

- Make Engagement / Milestone Hygiene actionable with customer-scoped milestone linking, existing-or-new engagement remediation, and live summary counts.
- Add seller grouping, customer-aware ordering, highest-ACR default sorting, and clearer milestone details to Engagement / Milestone Hygiene.

## 9/1/2026 - 0bfd2a0

- Keep customerless CAIP milestones out of current-book milestone lists, dashboards, reports, calendars, and SalesIQ results.

## 9/1/2026 - 8160d1e

- Keep FY HVA Coverage focused on your current book by excluding milestones without an attached customer.

## 9/1/2026 - 6fb1b11

- Add CAIP Coverage to Activity Coverage with milestone-team Activities Logged and HVA metrics, automatic MSX evidence sync, and collapsible newest-first fiscal-year groups.

## 8/31/2026 - 16ca58f

- Automatically complete activities created from Activity Coverage, notes, and Fill My Day while retaining completed activity evidence and keeping the MSX Workspace focused on open tasks.

## 8/31/2026 - c7a2857

- Keep your place in Activity Coverage when dismissing meetings or creating standalone HVA tasks by updating affected rows without reloading the page.

## 8/31/2026 - d59b8e6

- Fix Activity Coverage so collapsing one meeting after Expand All leaves the other meetings expanded and keeps bulk controls synchronized.

## 8/31/2026 - 4777054

- Keep your place in Activity Coverage when creating or linking an activity by updating the meeting row without reloading the page.

## 8/31/2026 - 9b0c9f6

- Show open project tasks in the home-page Action Items card.

## 8/31/2026 - 670e407

- Add manual database compaction in Admin Tools to reclaim disk space left by deleted data, with before-and-after size reporting.
- Automatically compact the database after fiscal-year customer cleanup when at least 50 MB and 10% can be reclaimed, without failing a completed transition if maintenance is temporarily blocked.

## 8/28/2026 - b74f4b2

- Improve Activity Coverage editing with automatic draft saves, clearer customer and milestone selections, one-click clearing, live collapsed-row updates, and milestone results ranked by relevance.

## 8/28/2026 - 0c7e0d7

- Fix Ghost Aura meeting times, prefill new notes with the meeting time, and reliably cache up to 15 prioritized attendees plus the organizer for immediate import.

## 8/27/2026 - bce5ecb

- Make existing-activity matching easier to verify with a searchable picker showing activity date, milestone, activity type, and actual MSX creation date.
- Simplify Activity Coverage with a compact meeting filter, header expand control, continuous Full FY list, fewer toolbar actions, and remembered Meetings/Milestones and Weekly/Full FY preferences.

## 8/26/2026 - 62e598f

- Fix fiscal-year transitions stalling while backing up high-activity customers, show live customer backup progress, and report recoverable backup failures without suggesting the completed transition be rerun.

## 8/25/2026 - 0eeabf9

- Make fiscal-year calendar imports durable across restarts and run WorkIQ meeting queries in reliable five-day parallel batches, reducing week import time while preserving fast Outlook imports and per-day checkpoints.
- Treat empty WorkIQ process output as a retryable import failure instead of pausing with a `NoneType` error.

## 8/25/2026 - 701e2db

- Use configured corporate Outlook calendars for fast, deterministic historical meeting imports, with safe WorkIQ fallback when classic Outlook is unavailable or belongs only to a personal account.

## 8/25/2026 - 8d81100

- *Electron Shell Update* - Updating Sales Buddy now restores its window when finished instead of restarting silently in the system tray when Start minimized is enabled.

## 8/25/2026 - 25f6d44

- Add Activity Coverage to populate fiscal-year calendar history with resumable catch-up, refresh existing MSX activities, and create editable activities without leaving Sales Buddy.
- Add durable five-worker meeting preparation that stores WorkIQ summaries, drafts task details, prefers on-team milestone matches, and supports expand-all auditing with manual milestone overrides.
- Prefer HVA-credit activity types during meeting preparation, support safe preparation reruns, add Weekly and Full FY review modes, clarify calendar and MSX actions with contextual F1 guidance, and add searchable customer and milestone pickers with richer matching context.
- Prefer canonical Top accounts when duplicate MSX accounts share a TPID, repair stale customer account links during account sync, and refresh the local opportunity and milestone cache before Activity Coverage matching.
- Add milestone HVA coverage for active on-team milestones, with current-fiscal-year metrics, prior-year HVA context, covered/inactive filters, prepared-meeting handoff, and standalone HVA task creation.
- Automatically run the improved account sync once before Activity Coverage milestone matching when needed, ensuring the milestone refresh starts from current account assignments.

## 8/21/2026 - b3ab7f4

- Account sync now reads native MSX v-teams for accurate Growth and Acquisition sellers plus core solution engineers, rebuilds POD assignments from current account data, and supports both live progress and background operation.
- Account sync no longer imports CSAM or Digital Solution Specialist assignments.

## 8/20/2026 - 015f4df

- Revenue sync now uses the AzureBlue MSXI report, returning ACR for substantially more accounts and capturing more complete consumption for existing accounts.
- Revenue sync now retries transient Power BI TLS failures and removes repeated pagination boundary rows, preventing avoidable sync failures and duplicate-product errors.

## 8/18/2026 - 9881a07

- Fixed "Sync Accounts" failing with "No accounts found for this user." MSX stopped populating the account-team source we relied on, so account discovery now reads your account team memberships the same way MSX's own account team view does. Sync Now pulls your current accounts again.

## 8/10/2026 - fdb50fc

- *Electron Shell Update* - Fixed the in-app Update button failing with "Your local changes to the following files would be overwritten by merge" when the install directory had drifted (leftover edits from a half-finished prior update, CRLF churn, or stray build artifacts). Updates now reset the tree to the latest `origin/main` instead of refusing to pull, so the app updates cleanly every time.

## 8/6/2026 - d5452a6

- 🎉 **Revenue can now sync straight from MSXI - no CSV export.** 🎉 Open Import Revenue Data and click "Sync revenue now" to pull your accounts' ACR using your `az login`, with live progress. It also refreshes on its own in the background: the automatic milestone sync runs Monday, Wednesday, and Friday, and revenue rides along with it at most once every 7 days.
- The sync pulls 25 months of history (two full fiscal years plus the current one) and every bucket, rather than only the ones you picked in the export.
- Revenue rows now link to your customer records by TPID instead of guessing from the account name, so revenue lands on the right customer far more reliably.
- Sales Buddy now notices when MSXI renames or retires revenue buckets at the fiscal year boundary. If buckets you had selected disappear, it clears the selection, tells you which ones went away, and shows the new list to pick from. Review notes on surviving buckets are kept; the rest are saved to a JSON archive in your data folder before being removed.
- The setup wizard is down to two steps. Sign-in now sits on the welcome screen, and a single "Start Import" button pulls your accounts, milestones, and revenue in turn, each with its own progress bar, result summary, and retry.
- Removed the CSV revenue import. Everything now comes from the MSXI sync, so the upload form, the export instructions, and the hidden "Revenue Pull" beta page are gone. Revenue you imported previously is untouched.
- Removed the monthly "last month's revenue is finalized, go import it" banner. Sales Buddy pulls that for you now, so there is nothing to go do.
- Your import history is kept across syncs instead of being replaced each time, so you can still see every revenue import going back to your first one.
- The bucket-change notice now clears itself once you pick your buckets, rather than waiting for you to find the X.
- The revenue sync reports live progress as each batch of accounts comes back from MSXI, so the bar keeps moving through the long pulls instead of sitting still.

## 8/5/2026 - 5055be1

- *Electron Shell Update* - Added Find in Page to the desktop app. Press Ctrl+F (or Edit > Find in Page) to search the current page, cycle matches with Enter and Shift+Enter, and close with Esc. Matches are highlighted with the current one in orange, and a counter shows your position.

## 8/5/2026 - bc26b1b

- Added a hidden beta "Revenue Pull" page that fetches your Azure ACR directly from MSXI - fully headless using your `az login`, with no manual CSV export. It reports coverage stats and a per-account audit so we can validate it against full account lists before it replaces the manual revenue import.

## 8/4/2026 - 3696d7e

- Fixed daily automatic backups silently stopping. The recent WAL-safe backup change wasn't compatible with the way the scheduled task runs, so the backup failed every day without warning and no new files were saved. Backups now run correctly again.

## 8/3/2026 - 1cc45ad

- Fixed some imported meeting summaries still coming back blank. Certain WorkIQ responses were being misread as a different format, which dropped the whole summary. They now import fully every time.

## 8/3/2026 - 0b2e841

- Fixed meeting summaries imported from WorkIQ losing their formatting. Summaries now keep their paragraph breaks instead of collapsing into one block of text, no longer pull in stray meeting metadata, and reliably show their action items. Some imports had also started coming back with a blank summary, which is fixed too.

## 7/28/2026 - bd7246d

- Fixed pasting contact photos failing with "Error saving photo". A newer version of the image library (OpenCV 5) dropped the face-detection feature the app relied on, which broke photo saves. Photos now save reliably again, and the app automatically uses the compatible library version.

## 7/27/2026 - a2c9c7e

- Updated the revenue import instructions to point at the new **Azure Service Level Subscription Details SL4 - WW** MSXI report, and to check both **ServiceLevel2** and **ServiceLevel4** under Choose Fields when exporting your CSV.

## 7/27/2026 - 5c612ab

- Developer tooling: `scripts/dev.ps1` no longer leaks `AZURE_CONFIG_DIR` into the calling terminal. It now restores `FLASK_ENV` and `AZURE_CONFIG_DIR` to their prior values when the dev server exits, so later `az` commands in the same shell aren't silently redirected to the dev-isolated config dir.

## 7/27/2026 - 2d102fd

- The **Rebuild desktop app** button no longer hangs on older installs. If your installed app is too old to rebuild itself, you now get a clear message and a link to download the installer instead of a spinner that never finishes.

## 7/26/2026 - 631983a

- New **Start minimized** setting (Admin panel > Auto-Start, desktop app only). Turn it on and Sales Buddy starts quietly in the system tray when you log in instead of opening a window - your morning updates run in the background and the app opens instantly when you click the tray icon. Opening it from a desktop or Start Menu shortcut always shows the window.
- Installing or updating now warms the app up hidden in the tray during the final step, so when you click Finish the window pops up already loaded instead of cold-starting.
- Desktop-app updates can now finish themselves: when an update includes changes to the app shell, the Update button lets you know it'll take a little longer and rebuilds the desktop app automatically - no reinstall needed. A **Rebuild desktop app** button is also available under Admin > Danger Zone if you ever need to trigger it manually. (One-time note: your current app is too old to rebuild itself, so pick up this change by downloading the installer once from the [releases page](https://github.com/rablaine/SalesBuddy/releases/latest). Everything is automatic after that.)

## 7/26/2026 - dccf0ec

- Developer tooling: `scripts/dev.ps1` now accepts dash-prefixed action switches (`-Stop`, `-Start`, `-Restart`, `-Status`) alongside the positional form. Previously a token like `-Stop` was silently ignored and fell through to the default start action, so stopping the dev server actually relaunched it. Also gitignored the installation-specific `data-path.txt`.

## 7/26/2026 - 5badb46

- Added new High-Value Activity task types for FY27 (L300+ Demo, Rapid Prototyping, Solution Whiteboarding, and Technical Workshop). These now appear when creating MSX tasks and count toward your HVA credit. Also added the Assessment task category.

## 7/26/2026 - 0991553

- Fixed a problem that could block the desktop app from updating (a leftover build file made the update stop with an error). The app now installs its build dependencies in a way that leaves that file untouched, so updates apply cleanly.

## 7/26/2026 - 6fd6fa2

- Your automatic and manual backups are now taken with a consistent, crash-safe snapshot method, so a backup can never capture a half-written or stale copy of your database - even if you're actively using Sales Buddy the moment it runs.
- The daily backup no longer flashes a console window on screen at 11 AM. It now runs completely in the background.

## 7/26/2026 - 35dbe67

- Installing or updating the desktop app now opens Sales Buddy as soon as it's ready, instead of leaving you staring at a finished installer wondering if anything happened. The app starts warming up in the background during the last step of setup, so by the time you close the installer the window is already coming up.

## 7/26/2026 - 2929592

- The desktop app is now packaged with an updated, more secure build toolchain. This clears out the security warnings and "deprecated" notices you may have seen scroll by while installing or updating - including a critical advisory in the old packaging tools - and doesn't change how the app works. It's a behind-the-scenes cleanup of the install and update process.

## 7/25/2026 - 5d88a42

- Updating the desktop app is now much more resilient. If a previous version didn't shut down cleanly, Sales Buddy clears the leftover background processes on its own the next time it starts - so you no longer get stuck on "can't reach the server" after an update. And if an update can't run (for example, right after a fresh install before your system finishes setting up), the current version keeps running with a clear message instead of being left in a broken state.

## 7/24/2026 - 554128d

- Your database now lives in a protected location outside the app's install folder, so it can't be touched by an update, repair, or uninstall. When you first run this version your existing database is moved there automatically and safely - it's verified after the move, and the original is kept as a timestamped backup (never deleted).

## 7/24/2026 - 0b055e3

- Updating the desktop app no longer makes you quit it first. If Sales Buddy is open, the installer now asks for a quick OK to close it, then shuts it down for you and continues - instead of stopping with "quit from the tray and run setup again." Your data is protected the same as before.

## 7/24/2026 - 7808a21

- The desktop app now supports multiple windows. Open a fresh window from **File > New Window** (Ctrl+N) or the tray, and open any internal link in its own window with middle-click, Ctrl+click, or right-click "Open Link in New Window" - so you can keep a customer, your notes, and the calendar open side by side. Closing the last window tucks it back to the tray as before.
- Rows, tags, and calendar meetings are now real links: middle-click, Ctrl+click, or right-click to open a customer, note, territory, seller, POD, or a matched calendar meeting in its own window. Left-click still behaves exactly as before.

## 7/23/2026 - b8351d9

- Meeting sync now ignores internal "SME&C" segment meetings (kickoffs, co-sell connections, etc.) so they stop flooding your calendar and no longer get mis-matched to a customer named "SME". Existing ones are cleaned up automatically.
- Fixed customer name matching so generic words like "Corporate", "Properties", "Office", "Capital" and similar no longer single-handedly match a meeting to a customer (e.g. "Corporate Office Properties" was grabbing "FY27 Role Breakout | Corporate DSE"). Those customers still match on their email domain and full name.

## 7/23/2026 - c3b3ca7

- The desktop app now shows the proper Sales Buddy icon and name in the Windows taskbar - including when you pin it - instead of a generic "Electron" icon.
- Clicking around the desktop app (menus, dashboard links, opening an engagement) *should* now stay inside the app window instead of popping open your browser.
- Quitting from the system tray now shuts everything down cleanly, with no leftover background processes.
- Updating the desktop app is safer and more reliable: your database is protected across updates, and the install recovers cleanly even under a messy shutdown.

## 7/21/2026 - 9194b49

- New **Alignment Override** in Fiscal Year Management. When the new fiscal year starts but MSX hasn't updated your account-team assignments yet, you can pick the territories you're aligned to and have the account sync pull from those instead - so you're not stuck waiting on MSX to catch up. Everything downstream (milestones and the rest) follows your picks. Flip it off once MSX is updated and you're back to normal. Includes a one-click preview of how many customers it would pull before you commit.
- The fiscal-year "Finalize" now shows live progress while it purges last year's accounts, so that step no longer looks frozen on a large cleanup.
- Fixed the Fiscal Year Management card still nagging "It's transition time!" after you'd already completed this year's transition - it now stays quiet until next year.

## 7/20/2026 - 723291f

- When your Azure sign-in expires, Sales Buddy now catches it the moment an MSX or AI action fails and drops a banner at the top of the page with a one-click "Sign In to Azure" button - so you can re-authenticate right where you are instead of features quietly failing or having to dig into the admin panel. It works just like the "VPN required" banner, but for sign-in.

## 7/17/2026 - 03d822f

- Fixed the admin panel's Auto-Start status showing "Not registered" in the desktop app even when login autostart was actually set up. The desktop app registers autostart differently than the older browser install, and the admin panel was only checking the old spot. It now reads the right one, and the enable/disable toggle and Register button work in the desktop app too.

## 7/17/2026 - 29dd273

- Removed the old "install as an app" (PWA) support now that Sales Buddy has a real desktop app. This drops the service worker, web manifest, and offline page - which also clears out a class of stale-cache gremlins where an installed shortcut could show an old cached version. Use the desktop app (or just a browser tab) going forward.

## 7/17/2026 - 89c2ac6

- Off-VPN milestone syncs now bail in about a second. Before starting, the sync makes a single quick check that it can actually reach MSX - if you're off VPN/corpnet, it stops right away with the "connect to VPN and retry" banner instead of grinding through batch after batch for 15+ seconds first. Nothing gets touched.
- All MSX-backed syncs (milestones, marketing, and the rest) also bail out fast when a call confirms MSX is unreachable, instead of sitting through minutes of doomed retries.
- Fixed the admin "Update Now" button falsely reporting "update available" right after you clicked it. It now waits for the *new* version to actually come up before reloading, instead of latching onto the old server that's still shutting down.
- The desktop app is now officially version 1.0.

## 7/17/2026 - 6bbe2a9

- Fixed the milestone tracker's MSX sync misbehaving when you're off VPN: it used to churn through and report a scary number of milestones as "deactivated" (with error noise) even though nothing had actually changed. It now detects that it can't reach MSX, stops immediately, and shows a clear "connect to VPN and retry" message - without touching any of your milestones.

## 7/17/2026 - 40e10db

- Sales Buddy can now run as a desktop app - a real window with a system-tray icon that keeps your background tasks running - while still opening in your browser whenever you prefer. It has a proper app menu, back/forward navigation, and an About box.
- Added a "Move to desktop app" button in the admin Updates card so you can switch an existing install over to the desktop app in one click, without reinstalling.
- The desktop app can update itself: "Check for Updates" from the tray or menu pulls the latest version and restarts automatically, and it also checks quietly on launch.
- More reliable Azure sign-in. Fixed intermittent 401/403 sign-in failures caused by the Windows credential broker, and the app now records clear sign-in diagnostics so auth problems are easier to pin down.

## 7/16/2026 - 0d7527c

- Sales Buddy now runs under a supervisor that watches the web server and the background worker and automatically restarts either one if it crashes or hangs. If a background sync wedges or a process dies, it comes back on its own within seconds instead of silently staying down - so the app you rely on in the morning is far less likely to need a manual restart.

## 7/9/2026 - 7c07aa8

- Background jobs (MSX syncs, meeting prefetch, milestone updates, health checks) now run in a separate worker process from the web server. A slow or stuck background sync can no longer freeze or take down the app you're actively using - the web app stays responsive on its own, and it can now report whether the background worker is alive.

## 7/9/2026 - e205d2a

- Customer backups now save more reliably. The per-customer JSON files written to your OneDrive backup folder no longer get skipped when OneDrive briefly locks a file mid-sync (the write is retried), and any edit made right before you close the app is now flushed to backup instead of being lost.
- Added structured startup, shutdown, and crash logging so problems can actually be diagnosed. Sales Buddy records boot, clean-shutdown, and crash events to a log file and can now tell whether the previous run exited cleanly or was killed, instead of leaving you guessing.

## 7/8/2026 - f7bb47b

- Fixed the fiscal year "Finalize & Purge Orphans" step failing when any purged customer had contacts saved. The purge now removes a customer's contacts along with its notes, engagements, milestones, and opportunities, so finalization completes cleanly.

## 7/6/2026 - bfc866b

- Fixed WorkIQ-powered features (meeting attendee lookup, customer and partner contact scraping, daily meeting sync, and action-item suggestions) silently returning nothing. WorkIQ had started splitting some values across lines, which broke the response parsing. Sales Buddy now repairs those responses before reading them, so these features work again.

## 6/2/2026 - 852ce79

- Fixed a bug where Sales Buddy could lose its sign-in if you signed out of `az` in any other terminal, even though the app is supposed to keep its own separate session. Sales Buddy's session is now truly independent - signing in or out of `az` elsewhere no longer affects the app.

## 5/29/2026 - 9c53e89

- Fixed a bug where the server would silently lock up some time after auto-starting at login. The startup script was capturing the server's output through a pipe that nothing ever read, so once the OS pipe buffer filled, every waitress worker thread blocked on its next log write and the server stopped responding (manual `start.bat` launches were unaffected). The script now writes server output to a rotated log file at `%LOCALAPPDATA%\SalesBuddy\logs\server.log` (5 MB cap, one prior file kept), and no longer blocks on a "press any key" prompt when running headless under the scheduled task.

## 5/22/2026 - c72af75

- Updated auth system for better interoperability with operating-system-level `az login`. Sales Buddy now keeps its Azure CLI state in an isolated per-environment directory (`%USERPROFILE%\SalesBuddy\.azure` for production, `%USERPROFILE%\SalesBuddyDev\.azure` for development) so signing out of `az` in your normal terminal no longer logs the app out, and vice versa. Existing credentials are auto-migrated on first run - no re-authentication required.

## 5/7/2026 - 95517f9

- Improved account-sync availability reporting (retired in the usage metrics update).

## 5/6/2026 - 3aee1d7

- Reworked the admin Updates card to be more resilient. The card now always shows the latest state when you open admin (no more "click Check Now to see what's actually there"), pulls the changelog directly from GitHub's API to avoid CDN staleness, and tracks the last deployed update in the database so "View last update" works across restarts, tabs, and browsers instead of only in the same tab that ran the update.

## 5/5/2026 - a0a20e4

- Added better WorkIQ tracking: every WorkIQ call now records whether it succeeded, the server was down, or the response failed to parse. This will give us a real picture of WorkIQ reliability over time.

## 5/5/2026 - 6506fe0

- Added service availability telemetry (retired in the usage metrics update).

## 5/5/2026 - d79313e

- "Check Now" in the admin Updates card now also refreshes the "View changelog" modal, so a forced re-fetch picks up brand-new entries in both places at once instead of just the card.

## 5/5/2026 - eb0c138

- Synapse Customers report polish: the Current tab now uses the most recent **complete** month for "Latest Month" and the 4-month average (so on May 5 it shows April's numbers, not May's partial data). The active tab is also remembered across visits via localStorage and applied before the page renders, so you no longer see the wrong tab flash on load.

## 5/5/2026 - b0e43c9

- Updated the MSX Account Teams API outage error message to ask users to send the error to Alex so he can engage the MSX team. The previous "try again in a few hours" wording implied the issue would self-resolve, which it won't.

## 5/5/2026 - 5bb2472

- Renamed the "New Synapse Customers" report to "Synapse Customers" with two tabs: **New** (customers who started using Azure Synapse Analytics in the last 6 months, same as before) and **Current** (every customer with any Synapse spend). The Current view replaces the "First Usage" column with an "Avg (Last 4mo)" column so you can spot drop-off, and customers within each seller group are sorted by latest month revenue descending. Old `/reports/new-synapse-users` URLs redirect to the new page.

## 5/1/2026 - 9c6efba

- Removed dead JS from the customer edit form that was throwing a non impacting error.

## 5/1/2026 - c5bb242

- Fixed admin "What just landed" sometimes coming up empty right after an update. The changelog used to be polled hourly in the background, which meant the first poll could grab a stale copy from GitHub's CDN seconds after a push and then sit on it for an hour. Now the changelog is lazy-loaded the first time you open the admin panel after boot, so what you see is always fresh.

## 5/1/2026 - 9902bb4

- Fixed ghost-aura retention so prefetched meetings stay around for 5 business days behind today instead of getting nuked the morning after the meeting. The home calendar will now actually show the trailing ghost aura it was always supposed to.
- Per-day calendar refresh spinners now persist while you navigate to other months and back, and the day auto-redraws with the new ghosts when the WorkIQ pull finishes (no more dead spinners or needing a hard refresh to see the result).
- Manual per-day refreshes no longer trigger the "purge expired ghosts" pass. That now only runs during the morning aura sync and the startup catchup, so clicking refresh on one day can't delete ghosts from other days.

## 4/30/2026 - 8f1ce35

- Fixed a bug in "What just landed" post update that caused it to sometimes not show the deployed changes.

## 4/30/2026 - 50807e7

- Changelog modal now shows the most recent 10 updates instead of the last 30 days, so a busy week doesn't flood it and a quiet stretch doesn't leave it empty.
- Activity and Action Items calendars on the home page now use a uniform cell height across every day (including weekends and out-of-month filler), so rows line up consistently no matter how full or empty a given day is.

## 4/30/2026 - 3ed0c48

- Improved WorkIQ meeting sync: fixed a timezone display bug and made the sync more resilient to flaky responses.

## 4/30/2026 - 8fe53c7

- Added a "View changelog" link in the admin Updates card header that opens a modal with the last 30 days of updates and a link to the full changelog on GitHub.

## 4/29/2026 - 19043e4

- Cache-bust the changelog fetch so the Updates card shows new entries right after a push instead of waiting for GitHub's CDN to expire.
- Restructure the changelog so each entry is tagged with the merge commit it covers, and the admin Updates card filters by commit hash instead of just date. This means multiple updates on the same day each get their own block, and you can see exactly which ones are pending vs already on your machine.

## 4/29/2026 - eb0ed08

- Rewrote milestone sync for a big performance boost (roughly 3-4x faster). Updated how we actually sync from MSX:
  - Opportunities: now scoped to the current Microsoft fiscal year through the next FY (a ~24-month window), plus any opp with no close date set. Previously we pulled all open opps regardless of close date but skipped recently-Won / Lost ones - now those come back too while their milestones still matter.
  - Stale milestone refresh: any local milestone that wasn't returned by the active sync (out-of-window, closed opp, etc.) is now refreshed in batches by milestone GUID directly, instead of round-tripping through the parent opportunity one at a time.
- Sync progress bar now reflects actual time spent per phase so it stops sitting at 82% for half the run.

## 4/28/2026 - 704abcc

- Added changelog viewer to admin Updates card so you can see what's new before and after applying an update.

## 4/28/2026 - 2cccf19

- Removed dead "Committed to bottom" toggle from U2C report (the toggle never did anything because committed and remaining milestones live in separate tables).

## 4/27/2026 - 65d2abb

- Fix Import Attendees getting stuck in "ready" mode after a failed scrape

## 4/27/2026 - 04c8d5e

- Stop milestone sync from re-marking completed milestones as stale

## 4/27/2026 - e1798fa

- Add DSS opportunity comment writeback option when creating notes.  Disabled by default, change in Settings.

## 2026-04-24

- Calendar columns now equal width with proper text truncation so long meeting titles don't break the layout

## 2026-04-23

- Add stale customer report broken down by territory and seller
- Show calendar sync icon when hovering a date so you can refresh just that day
- Improve meeting picker UX consistency and add ghost highlight styling
- Use the daily meeting cache for past-day meeting imports (faster, no live MSX call)
- Make scheduled task failures show up in the admin panel instead of silently failing
- Improve customer matching by trying the first token of the customer name
- Fix WorkIQ parser when meeting subjects contain pipe characters
- Fix a bug where ghost-aura sync was wiping calendar days

## 2026-04-22

- Add morning aura sync that prefetches the day's meetings on app start, with calendar dots showing which days have synced
- Add surgical per-day refresh so you can re-sync just one day from the calendar
- Note form now waits for ghost-aura before showing meeting picker so you don't see stale data
- Add WorkIQ failure telemetry to App Insights for diagnosing scrape issues
- Fix ANSI escape codes corrupting WorkIQ scrape output

## 2026-04-21

- Notes list now paginates so it loads fast even on customers with hundreds of notes
- Customer JSON backup now runs async, so saving a note no longer blocks for 20-60 seconds
- Fix SQLite lock contention during the async backup
- Auto-paste contact avatar after creating a new contact

## 2026-04-17

- Add offline page that explains what's happening when the network drops
- Daily 7AM meeting cache job (closes #120)
- MSI auto-launch and salesbuddy:// protocol handler

## 2026-04-16

- Batched milestone sync and improved opportunity sorting

## 2026-04-15

- WorkIQ status card is now draggable so you can move it out of the way

## 2026-04-14

- Use project title instead of topic name for general note calendar labels (cleaner display)
- Fix installer git detection so reinstalls work cleanly

## 2026-04-13

- Revenue import improvements (better matching, fewer false negatives)

## 2026-04-12

- Remove revenue engagements (replaced by direct revenue tracking)
- Revenue analyzer refinements
- Stale milestone improvements

## 2026-04-10

- Preserve milestone status during stale opportunity sync (no more accidental status drops)
- Fix Enter key in engagement contact dropdown
- Day-normalize MoM/CV calculations in revenue analysis for more accurate trend detection

## 2026-04-09

- Add Recently Viewed entities so you can jump back to where you were (closes #85)
- Fuzzy matching for customer domains
- Inline contact creation from forms (no more modal jump)
- New Action Items hub page
- SalesIQ MCP improvements: new tools, URL linking, milestone filters, system prompt hints

## 2026-04-08

- Action items now have due dates and a calendar tab (closes #116)
- Convert key individuals to engagement contacts so they get the full contact treatment (closes #114)
- Prefetch WorkIQ meetings on note page load for faster meeting picker (closes #117)
- Customer M&A handling: detect stale customers and provide a merge tool (closes #41)

## 2026-04-07

- Auto-add partner from attendees: partner contacts in a meeting auto-link their partner to the note
- Fix duplicate task creation when saving a note with an existing task linked
- Committed milestones no longer show overdue styling and countdown text
- Task improvements: modal chaining, workload filter, back-to-milestones button
- New Connect Impact report ranked by committed ACR/mo
- SalesIQ chat now renders markdown tables
- Split U2C% and Attainment% into separate cards for clarity
- Action item description now opens in a Quill rich-text flyout

## 2026-04-06

- Engagement AI fields, dynamic note form layout, related notes, engagement badges
- Inline editable engagement panels on note form (#113)
- Action item flyout description field with click-to-edit badges (closes #112)
- U2C snapshot report for quarterly milestone attainment tracking (closes #32)
- Add CSAM, DSS, and DAE stats to account sync summary
- Add Marketing Insights to Reports nav menu
- Marketing insights sync and report
- Table paste support in rich text fields

## 2026-04-05

- Fix PWA install card race condition that hid the install prompt
- Add Opportunities and Milestones to Browse nav menu
- MSX workspace report now has seller filter and calculated ACR

## 2026-04-04

- Native MSI installer v1.0.0 (resilient install/uninstall, idempotent)
- MCP server for VS Code Copilot integration

## 2026-04-03

- Switch AI to Azure Management JWT auth, removing the consent flow and ai_enabled toggle
- Add Internal Contacts (model, UI, MSX sync)
- Rename "call logs" to "notes" throughout the app
- Rename "Copilot" to "SalesIQ" throughout the app

## 2026-04-02

- SalesIQ Phase 4: tools registry, chat panel UI, chat endpoint with tool-calling
- Manual Milestone Sync button in admin panel (closes #105)
- Sign MSI with Azure Artifact Signing for trusted installs
- Fix attendee modal backdrop stacking on retry/cancel (closes #109)
- Partner scrape: append notes instead of replacing, detect WorkIQ server errors (closes #107)
- Detect SYSTEM-owned backup task in admin panel (closes #106)

## 2026-04-01

- Customer names in exports now link to TPID URL
- Remove Quick Actions panel from analytics (closes #93)
- Reports route cleanup with consistent header standardization (closes #94)
- AI partner recommendations for engagements
- Commitment status filter on milestone tracker (closes #90)
- Add help icon to navbar (closes #98)
- Configurable date range for What's New report
- Whitespace bucket drill-down (closes #92)
- Dismiss and "not useful" feedback on SalesIQ task suggestions (closes #96)
- Specialties selector keyboard behavior consistency (closes #102)
- Delay revenue import reminder to the 10th of the month
- Fix duplicate project dropdown and JS errors on general notes
- Fix territory-to-POD parsing for suffixed names (closes #104)
- Fix comment posting in milestone modal (closes #103)

## 2026-03-31

- Favorites for milestones, engagements, and opportunities (#86)
- Milestone tracker multiselect filters
- Milestone tracker "lost" hygiene status
- Workload report ACR deduplication
- Contact photo support
- Contact scraper for meeting attendees

## 2026-03-30

- New What's New report
- Make What's New collapsible
- Light mode visual improvements
- Milestone view shows all statuses
- Edit partner contacts inline
- Milestone audit trail (see who changed what when)
- Milestone team hint and on-team badge so you know which milestones are yours
- One-on-one report reorganized
- Fix PWA navigation and cancel-button referrer behavior
- Fix milestone dropdown overflow

## 2026-03-29

- Keyboard shortcuts throughout the app
- Branding update
- MSI installer fixes and OS theme detection
- Milestone calendar tabs
- Fix dirty working tree handling on reinstall
- Suppress git credential popups during update
- Fix NuGet Python PATH detection during install

## 2026-03-28

- New Whitespace report
- Milestone sync scheduler with MWF schedule and startup catchup
- Navbar customer search with `/` keyboard shortcut
- UX navigation overhaul
- Browse PODs in compact native roster rows with unchanged territory/SE counts and personnel, sortable data headings and restored Back context.
