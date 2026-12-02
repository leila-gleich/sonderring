# Desired Features & Technical Specifications — Sonderring

> **Document Status**: Canonical Backlog & Living Specification  
> **Version**: 1.0.0  
> **Traceability**: Linked to [`docs/PRD.md`](PRD.md), [`docs/MVP.md`](MVP.md), [`docs/DATA_MODEL.md`](DATA_MODEL.md), [`docs/TASKS.md`](TASKS.md), and [`AGENTS.md`](../AGENTS.md).

---

## 📖 README & Feature Categorization Index

This document tracks desired, approved, and candidate features slated for Sonderring. Each feature is designed to respect Sonderring’s four foundational pillars: **Authenticity**, **Conciseness**, **Standardization**, and **Transparency**.

### Categorization Framework

```mermaid
flowchart TD
    ROOT["<b>Sonderring Feature Catalog</b>"]
    
    ROOT --> CAT1["<b>Category 1: Pre-Trip Alignment & Incubation</b><br>• Trip Incubator (No Dates / No Location)<br>• Checkbox-Driven Question Selector<br>• Consensus Dashboard & Date Heatmap<br>• One-Click 'Convert to Trip'"]
    ROOT --> CAT2["<b>Category 2: Workspace Operations & Logistics</b><br>• Trip-Owned Action Items (To-Do Module)<br>• In-Context Item Badges & Checklists<br>• No 'General' Menu Item Invariant"]
    ROOT --> CAT3["<b>Category 3: Stay & Dimension Attributes</b><br>• Native Stay Amenities (Hot Tub, Dog-Friendly)<br>• Hourly Check-in / Check-out Times"]
    ROOT --> CAT4["<b>Category 4: Group Collaboration & Guest Intake</b><br>• Token-Based Frictionless Guest Voting<br>• External Recommendation Intake"]
```

### Feature Register

| Feature ID | Feature Name | Category | MVP Phasing | Description & Primary Outcome |
| :--- | :--- | :--- | :---: | :--- |
| **FEAT-INC-01** | **Trip Incubator (Lean Alignment)** | Pre-Trip Alignment | Phase 1 (MVP) | Plan trips starting with only an idea/vibe; dates and location initially unbound (`TBD`). |
| **FEAT-INC-02** | **Filter-Style Question Selector** | Pre-Trip Alignment | Phase 1 (MVP) | Airbnb-style checkbox builder allowing organizers to select which survey questions to include. |
| **FEAT-INC-03** | **Consensus Heatmap Dashboard** | Pre-Trip Alignment | Phase 1 (MVP) | Visual aggregation matrix showing date overlap (Could Work / Depends / Cannot) and location consensus. |
| **FEAT-INC-04** | **One-Click "Convert to Trip"** | Pre-Trip Alignment | Phase 1 (MVP) | Locks winning dates and destination directly into the TripSpace, graduating out of incubation. |
| **FEAT-OPS-01** | **Trip Action Items (To-Do Table)** | Workspace Operations | Phase 1 (MVP) | Trip-owned task table supporting unlinked trip prep and optional pointers to Move/Stay/Taste/Play items. |
| **FEAT-OPS-02** | **In-Context Item Checklist Badges** | Workspace Operations | Phase 2 | Sub-task counters and quick-check popovers directly on dimension item cards. |
| **FEAT-DIM-01** | **Native Stay Amenities Attribute** | Dimension Attributes | Phase 1 (MVP) | Promotes amenities (hot tub, fire pit, etc.) from plaintext notes to filterable model attributes. |
| **FEAT-DIM-02** | **Hourly Stay Check-In / Check-Out** | Dimension Attributes | Phase 1 (MVP) | Supports exact check-in/out times while preserving date-only backwards compatibility. |

---

## 1. Category 1: Pre-Trip Alignment & The Trip Incubator

### 1.1. Core Rationale & Anti-Fatigue Philosophy
Real-world group trips almost never start with confirmed dates and an exact address. They begin with an abstract concept (e.g., *Mountain Weekend 26*, *Cabin Getaway*, *Ski Trip 27*).

**Core Design Principles**:
1. **Prerequisite Sequencing**: *A date and place must be determined before beds and budget.* Asking for room preferences or exact spend before agreeing on when and where creates unnecessary friction.
2. **Anti-Survey-Fatigue**: Keep forms ultra-lean. If a poll takes more than 60 seconds to complete, response rates plummet. Default to the minimum viable questions.
3. **Contextual Flexibility**: Some groups have implicit budget agreements; others need explicit price caps. The organizer must have full control over which questions appear.
4. **No Dead Ends**: Unlike standalone Google Forms, responses must actively feed into the trip itinerary.

---

### 1.2. FEAT-INC-01: Lean Trip Incubator (No Dates / No Location)
* **Goal**: Allow a TripSpace to exist in an exploratory state (`time_granularity = 'IDEA'`, `location = 'TBD'`) with a dedicated alignment workspace.
* **Incubator State Rules**:
  - `status`: Stored as `UPCOMING` with readiness flag `is_incubating = True` (or `time_granularity = 'IDEA'`).
  - `start_date` and `end_date` are `NULL`.
  - `location`: Stored as a general regional target or vibe (e.g., *"SoCal Mountains (2–3 hrs drive)"*).
  - The Workspace displays the **Consensus Dashboard** prominently until the trip is graduated.

---

### 1.3. FEAT-INC-02: Filter-Style Question Selector (Organizer Builder)
When creating or editing an Incubator Poll, the organizer uses an **Airbnb-style checkbox filter bar** to enable or disable specific question modules:

```
┌────────────────────────────────────────────────────────────────────────┐
│  Configure Group Consensus Poll                                    [X] │
├────────────────────────────────────────────────────────────────────────┤
│  Select which topics to include for the group:                         │
│                                                                        │
│  CORE PREREQUISITES (Recommended for all trips)                        │
│  [x] Candidate Dates & Availability (3-Tier Grid)                      │
│  [x] Duration Flexibility (e.g., Fri–Sun vs Thurs–Mon)                 │
│  [x] Travel Distance / Drive Time (1–2 hrs, 2–3 hrs, 3–4 hrs, >4 hrs)  │
│                                                                        │
│  OPTIONAL FILTERS (Check to include)                                   │
│  [ ] Specific Destination Options (e.g., Big Bear vs Idyllwild)        │
│  [ ] Lodging Budget Range (e.g., $, $$, $$$ per person/night)          │
│  [ ] Must-Have Stay Amenities (Hot Tub, Dog-Friendly, Fireplace)       │
│  [ ] Sleeping Preferences (Private bedroom vs Shared room)             │
│  [ ] Open-Ended Notes / Wishlist                                       │
│                                                                        │
│  [ Cancel ]                                       [ Generate Share URL ]│
└────────────────────────────────────────────────────────────────────────┘
```

#### Supported Question Modules:
1. **Availability Grid (Core)**:
   - Rows: Candidate weekends / date blocks (e.g., `12/11–12/13`, `12/18–12/20`, `NYE`, `1/8–1/10`).
   - Columns: Strictly 3 states:
     - `That could work` (Green / Yes)
     - `Depends` (Yellow / Conditional)
     - `100% Cannot` (Red / Dealbreaker)
2. **Flexibility & Duration (Core)**:
   - `Fri – Sun (2 Nights)`
   - `Thurs – Sun (3 Nights — Remote work friendly)`
   - `Thurs – Mon (4 Nights — Long weekend)`
   - `Depends on travel time`
3. **Travel Radius (Core)**:
   - `1–2 hours` | `2–3 hours` | `3–4 hours` | `>4 hours`
4. **Destination Candidates (Optional)**:
   - Simple multi-select pills (e.g., `[ Big Bear ] [ Lake Arrowhead ] [ Idyllwild ] [ Mammoth ]`).
5. **Lodging Amenities (Optional)**:
   - Checkboxes mirroring the Stay dimension attributes: `Hot Tub`, `Fire Pit`, `Full Kitchen`, `Dog-Friendly`, `EV Charger`, `Fast Wi-Fi`.
6. **Budget Tolerance (Optional)**:
   - Simple tier selector: `$ (<$100/night)` | `$$ ($100–$200/night)` | `$$$ ($200–$350/night)`.

---

### 1.4. FEAT-INC-03: Consensus Heatmap Dashboard
The trip organizer sees real-time, aggregated responses inside the TripSpace header or consensus tab:

```
┌─────────────────────────────────────────────────────────────────────────────┐
│  MOUNTAIN WEEKEND 26  •  INCUBATOR DASHBOARD                  [ Share Link ]│
│  7 Responses Received (leila, marco, sarah, alex, jordan, sam, chris)       │
├─────────────────────────────────────────────────────────────────────────────┤
│  DATE OVERLAP MATRIX                                                        │
│  Weekend          Could Work   Depends   Cannot      Match Score            │
│  Dec 11 – Dec 13  ██████ 6     █ 1       ░ 0         [93% Match] ★ WINNER   │
│  Dec 18 – Dec 20  ███ 3        ██ 2      ██ 2        [50% Match]            │
│  NYE Banger       ████ 4       █ 1       ██ 2        [64% Match]            │
│  Jan 8 – Jan 10   ██ 2         ██ 2      ███ 3       [35% Match]            │
│                                                                             │
│  PREFERRED TRAVEL TIME                                                      │
│  2–3 hours (5 votes)  ·  1–2 hours (2 votes)                                │
│                                                                             │
│  OPTIONAL SELECTIONS (If enabled)                                           │
│  • Top Destination: Big Bear (5/7 votes)                                    │
│  • Must-Have Amenities: Hot Tub (7/7), Fire Pit (6/7), Dog Friendly (1/7)   │
├─────────────────────────────────────────────────────────────────────────────┤
│  [ ★ Apply to TripSpace (Lock Dec 11–13 & Big Bear) ]                       │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

### 1.5. FEAT-INC-04: One-Click "Convert / Graduate to Trip"
Once consensus is reached, the organizer clicks **"Apply to TripSpace"**:
1. **Locks the Official Dates**:
   - Updates `start_date` and `end_date` to the winning window.
   - Sets `time_granularity = 'EXACT_RANGE'`.
2. **Locks the Destination**:
   - Updates `location` to the selected winning region (e.g., *"Big Bear Lake, CA"*).
3. **Seeds the Dimensions**:
   - Seeds agreed amenities directly into the **Stay** dimension filter parameters.
   - Updates Trip status from `IDEA` to active `UPCOMING`.
4. **Preserves Consensus History**:
   - Archives the final poll results in the Trip record and outputs to `Trips/*.md`.

---

## 2. Category 2: Workspace Operations & Action Items (To-Do Module)

### 2.1. FEAT-OPS-01: Trip-Owned Action Items Table
* **Core Philosophy**: Action items are an operational tool of the **TripSpace**, not an itinerary dimension.
* **Invariant**: **No "General" menu item.** The navigation remains strictly `Move`, `Stay`, `Taste`, and `Play`.
* **Linkage Model**:
  - The `action_items` table is owned directly by `Trip` (`trip_id`).
  - Holds optional foreign keys to `move`, `stay`, `taste`, or `play`.
  - If all item foreign keys are `NULL`, the task is an unlinked **Trip Preparation Task** (e.g., *"Renew passport"*, *"Set up phone eSIM"*, *"Arrange pet sitting"*).
  - If an item foreign key is populated, it behaves as an action item attached to that booking (e.g., *"Request early check-in PIN on Hotel Grímsborgir"*).

```python
class ActionItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    trip = models.ForeignKey(Trip, on_delete=models.CASCADE, related_name='action_items')
    
    # Optional single-target item reference
    move = models.ForeignKey(Move, on_delete=models.CASCADE, null=True, blank=True, related_name='action_items')
    stay = models.ForeignKey(Stay, on_delete=models.CASCADE, null=True, blank=True, related_name='action_items')
    taste = models.ForeignKey(Taste, on_delete=models.CASCADE, null=True, blank=True, related_name='action_items')
    play = models.ForeignKey(Play, on_delete=models.CASCADE, null=True, blank=True, related_name='action_items')

    title = models.CharField(max_length=200)
    is_completed = models.BooleanField(default=False)
    due_date = models.DateField(blank=True, null=True)
    assigned_to = models.ForeignKey(UserProfile, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
```

---

### 2.2. FEAT-OPS-02: In-Context Item Checklist Badges
* Item cards across Move, Stay, Taste, and Play inspect their reverse `action_items` relationship.
* If tasks exist, a small status badge appears: `[☑ 1/2 To-Dos]`.
* Clicking the badge toggles completion inline or allows adding a sub-task directly on the card without navigating away.

---

## 3. Category 3: Stay & Dimension Attributes

### 3.1. FEAT-DIM-01: Native Stay Amenities Attribute
* **Traceability**: Resolves [`TASK-001`](file:///Users/leilagleich/Desktop/sonderring/docs/foundational-docs/TASKS.md#L44-L65).
* **Objective**: Promote amenities (hot tub, pool, kitchen, dog-friendly, laundry, Wi-Fi) from unstructured plaintext in `notes` into a first-class `JSONField` or tag set on the `Stay` model.
* **Direct Integration with Incubator**: When the Incubator poll agrees on *Hot Tub* and *Dog-Friendly*, these are seeded automatically into the Stay filter criteria.

---

## 4. Markdown Sync Specification Parity (`Trips/*.md`)

Every incubated trip and action item serializes cleanly into version-controlled Markdown files in `Trips/*.md`:

```markdown
# Mountain Weekend 26

## Trip Metadata
* **Trip Title**: Mountain Weekend 26
* **Location**: Big Bear Lake, CA
* **Time Granularity**: EXACT_RANGE
* **Dates**: Dec 11, 2026 – Dec 13, 2026
* **Status**: UPCOMING
* **Owner (`created_by`)**: @leila
* **Trippers (`trip_members`)**: @leila, @marco, @sarah, @alex

## Consensus Summary (Incubator Archive)
* **Availability Winner**: Dec 11 – Dec 13 (6/7 votes, 93% agreement)
* **Travel Time**: 2–3 hours drive
* **Key Stay Amenities**: Hot Tub, Fire Pit, Full Kitchen
* **Duration**: Friday – Sunday (Thursday remote-work optional)

## Action Items
### Trip Preparation
- [ ] Finalize rental cabin deposit (@leila)
- [ ] Confirm carpool driver assignments (@marco)

### Stay
- [ ] Bear Mountain Lodge: Request early check-in for groceries (@leila)

## Move
### Potential
* Carpool from LA / Orange County

## Stay
### Potential
* 4-Bedroom Cabin with Hot Tub in Big Bear Lake

## Taste
### Potential
* Group taco night at cabin

## Play
### Potential
* Snowshoeing around the lake
* Board games by the fire
```

---

## 5. Implementation Roadmap & Staging

| Step | Milestone | Scope | Deliverables |
| :---: | :--- | :--- | :--- |
| **1** | **Incubator State & Poll Model** | Core Backend | `TripConsensus` and `ConsensusQuestion` models; support `time_granularity = 'IDEA'`. |
| **2** | **Organizer Builder UI** | Frontend | Checkbox filter bar allowing organizer to toggle Date Grid, Travel Radius, Destination, Amenities. |
| **3** | **Guest Poll Experience** | Public Web UI | Fast, frictionless mobile voting page accessed via unique token (no login required). |
| **4** | **Consensus Heatmap & Convert Action** | UI & Logic | Visual aggregation matrix + "Apply to TripSpace" conversion button. |
| **5** | **Action Items Module** | Core Workspace | `ActionItem` table, Trip-level checklist drawer, and item card badges. |
