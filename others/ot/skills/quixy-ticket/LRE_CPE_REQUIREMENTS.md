# LRE / LRP CPE requirements by product area

Source: `LRE_LRP_CPEs_Product_areas_assignements_actions.xlsx`, sent by Aliza
(LRE/LRP R&D). R&D asked that every CPE follows it; two were filed without the
required data and process.

## Routing

| Issue is in | Workspace now | New workspace (from the second week of January) |
|---|---|---|
| LoadRunner Enterprise (LRE Login, Admin Site, LoadTest, Site Management, General) | LoadRunner Enterprise (PC) - **10B** | **17O** (LRE) |
| LoadRunner Professional (LRP) | not in the sheet | **17Q** (LRP) |
| LoadRunner Core (Controller, LG, protocols, VuGen, Analysis) | LoadRunner Core - **10C** | **17N** (LRC) |

ADM RnD workspaces are moving to a shared space in Internal. Everyone who has
access to the current workspaces gets access to the new ones automatically, so
until the move 17O/17Q/17N reject users with no role there ("You are not
allowed to submit CPE Incidents in this workspace"). Use 10B/10C until then;
after the move, use 17O/17Q/17N. R&D will send an update closer to the date.

Move the case to Core when the problem is controller-to-LG connectivity or
protocol/script errors: run the test manually from the same controller and
LG(s) with `wlrun.exe`; if it fails the same way outside LRE, it is Core.

## Notation

- **Server logs** = `Orchidtmp\LTLogger\w3wp` and `LRECoreAPI`.
- **Controller log** = `Orchidtmp\LTLogger\LTOPSvc`.
- **Screenshot + F12** = screenshot plus the browser F12 console/network output.
- "Required" without a path means the item above in this notation.

## LRE Login and Admin Site (all 10B)

| Area | Issue | Additional checks | Server logs | Screenshot | Event log | Controller log |
|---|---|---|---|---|---|---|
| Login | Failed to login | LRE Backend service is running | Required | + F12 | | |
| Hosts | UI issues and failures | System health check | Required | + F12 | Required | Required for failed to add/configure host, configure LR Agent, check host |
| Pools, Locations, MI Listener | | | Required | + F12 | | |
| Runs list + DP Queue | | | Required | + F12 | | |
| Timeslots | UI and failure in timeslot maintenance | | Required | + F12 | Required for non-UI issues | |
| System Health | Failure in any LRE component | | Required | Required | | Required for LRE host failure |
| Remote Installation | | Installation copied to hosts? `.msi` running on host? Installation finished but progress not reported? | Required | Required | | |
| Analysis Servers, Orchestration, Licenses, Usage Reports | | | Required | Required | | |
| Cloud | Failure on cloud accounts creation, templates, assignments to projects | | Required | Required | | |
| Servers | | System health check | Required | Required | | |
| Alerts | UI and alerts functionality | LRE Alerts service is running | Required + `PCAlertsSvc` | Required | | |
| Site Configuration | UI, LDAP / SSO configuration | | Required | Required | | |
| Roles and Permissions | UI | | Required | + F12 | | |
| Users | User management, import users | LDAP import: check LDAP connectivity | Required | + F12 | | |
| Projects | Failure on create, migrate, upgrade, remove, restore, delete, duplicate, update | DB connectivity + permissions | Required | + F12 | Project's logs for migration / upgrade issues | |
| Audit | | | Required | + F12 | | |

## LoadTest (all 10B)

| Area | Issue | Additional checks | Server logs | Screenshot | Event log | Controller log |
|---|---|---|---|---|---|---|
| Dashboard | UI + run's activities | | Required | + F12 | Run | |
| Load Test execution - Offline | No data | | Required | + Groups, Transactions & Messages + Results tab | Run | Required |
| Tests management + lists (Tests, Scripts, Runs) | UI | | Required | + F12 | | |
| Scripts management | Upload / View / Edit / Download | | Required | + F12 | | |
| Tests management | Details / Coded test / Attachments / Audit | | Required | + F12 | | |
| Design Load Test | Create / Update / Delete / Validation / Edit test (workload, groups, scheduler, assign LGs, LG management, test options, runtime settings, parameters, assets) | | Required | + F12 | | |
| Test Runs | Run's list activities + DP Queue | | Required | + F12 | Run, Timeslots | |
| Start run + Initialization | Failure on available controllers, download scripts, hosts becoming non operational, Cloud / Docker LG provisioning | Run system health check for LRE servers and the failed controllers. For controller-to-LG connectivity, run a test manually from the same controller + LG(s); if it fails, move to Core (10C) | Required | + F12 | Run, Controllers | Required |
| Load Test execution - Online | UI, all activities, errors | Protocol / connectivity errors: move to Core (10C) | Required | + F12 | Run, Hosts, Timeslot | Required + `Orchidtmp\LTLogger\Wlrun` |
| Post Execution - Collate, Analyze | Failed to collate / analyze + DP Queue | Results exist on LGs/controller? Analysis failure: check / move to Core (10C) Analysis. Analysis pending: check Data Processor queue | Required | Required | Run, Hosts, Timeslot | Required + `HP.PC.AnalysisWrapper` log for analysis failure |
| Assets - Monitors / Analysis Templates | | Monitors: check connectivity | Required + `orchidtmp\LTLogger\MEApplication` for monitors | Required | | |
| Hosts Management | Add, Update, Reconfigure / Check host, Delete, maintenance | System health | Required | Required | Host | Required for controllers |
| Timeslots | Create / Update / Delete / Check availability, future / recurrent timeslot auto-starts | | Required | Required | Timeslot | |
| Performance Trending | Create / Update / Delete / Add + publish runs, UI | | Required | Required | For publish run's results: Timeslot | |
| Reports | | | Required | Required | | |
| NV Integration | Edit test, runtime errors, NVInsights, Analysis NV | | Required | Required | | |

## Site Management and General (all 10B)

| Area | Issue | Additional checks | Server logs | Screenshot |
|---|---|---|---|---|
| Site Management | All activities | DB connectivity + permissions | Required + `orchidtmp\LTLogger\Site.API` | Required |
| General: Installation + configuration + HTTPS/SSL | | System health check for SSL | Required + `orchidtmp\Configuration\configurationWizardLog_pcs.txt` | Required |
| Identity Changer, Entity Unlocker, REST APIs usage | | | Required | Required |
| DB Password changer | | | `LRECoreApi` logs only | Required |

## LoadRunner Core (all 10C)

| Area | Issue | Additional checks | Attach |
|---|---|---|---|
| Controller / LG | Controller to LG connectivity | Check connectivity from the Controller application to the LGs directly, in addition to telnet/ping | Errors screen in Controller; event viewer log, dump files on crash; Agent log from LG and other logs per situation |
| LG OFW, MI Listener | Connectivity / communication | Same direct connectivity check | Errors screen in Controller; MIL log, check the machine is polling |
| Running tests | Online protocol messages, script errors, abnormal termination | Run the test manually from the controller with `wlrun.exe`; are the errors the same as in LRE? | Errors screen in Controller; event viewer log, dump files on crash |
| Web protocol | Recording / replaying | Follow the Web protocol support wiki (rndwiki Confluence page 1188769887) | Script / scenario if possible; logs; Wireshark / Fiddler capture |
| Protocols | Other protocol issue | | Logs |
| DevWeb | | | Logs |
| TruClient | | Follow the TruClient "Improve Support Submittal" wiki page | Logs |
| VuGen | Scripting, record, replay, LRE integration | | Logs |
| SA Analysis | Standalone analysis, LRE integration | Always check whether it reproduces in Standalone Analysis | RawResults if possible; logs; Analysis Runtime log |
| Analysis | Analysis report (HTML) presentation, content | | Logs; Analysis API log |
| VTS | | Check the VTS wiki page | Logs; VTS log |
| IP Spoofing | | | Logs |
