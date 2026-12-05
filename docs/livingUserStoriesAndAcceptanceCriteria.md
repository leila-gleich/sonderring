# Living User Stories & Acceptance Criteria

> **Document Status**: Canonical & Living  
> **Last Updated**: 2026-12-04  
> **Traceability & Source Documents**:  
> • [`PRD.md`](PRD.md) (Product Requirements Document)  
> • [`MVP.md`](MVP.md) (MVP Scope & Roadmap)  
> • [`CYBERSECURITY.md`](CYBERSECURITY.md) (Security Architecture & Threat Model)  
> • [`PAGE_OUTLINE.md`](PAGE_OUTLINE.md) (Site Architecture & UI Flows)  
> • [`DATA_MODEL.md`](DATA_MODEL.md) (Canonical Data Model & Schema)  
> • [`API_SPECIFICATION.md`](API_SPECIFICATION.md) (REST API Contract)  
> • [`MARKDOWN_SYNC_SPEC.md`](MARKDOWN_SYNC_SPEC.md) (Markdown Sync Spec)  
> • [`tripItemAttributesReference.md`](tripItemAttributesReference.md)  
> • [`TASKS.md`](TASKS.md) (Engineering & Feature Tasks)  
> • [`AGENTS.md`](../AGENTS.md) (Domain Nomenclature)  
> • [`README.md`](README.md)  
> • [`seed-trips/README.md`](seed-trips/README.md) (Canonical Seed Trips Archive)  

---

## 📋 Document Maintenance Protocol

1. **Continuous Synchronization**: Whenever changes, additions, or deprecations are made to specifications, form guidelines, schema models, or reference documents (such as `tripItemAttributesReference.md` or `AGENTS.md`), this document **must immediately be updated** to maintain parity.
2. **Nomenclature Compliance**: All stories, acceptance criteria, and technical references must adhere strictly to the [TripSpace Nomenclature Architecture](../AGENTS.md#nomenclature-architecture-diagram) (TripSpace $\rightarrow$ Dimension $\rightarrow$ Item $\rightarrow$ Category, Input vs. Attribute, Readiness States: `IDEA`, `CONFIRMED`, `COMPLETE`).
3. **Traceability**: Every story must link back to its originating specification requirement and verify both frontend (Item Input) and backend (Item Attribute) behavioral criteria.
4. **Foundational Pillars Enforcement**: All user stories and criteria must enforce **Authenticity** (zero fabricated data), **Conciseness** (functional, fluff-free descriptions), **Standardization** (uniform fields across dimensions), and **Transparency** (explicit provenance and backlog tracking in [`docs/TASKS.md`](docs/TASKS.md)).

---

## 🗺️ Epic Index

- [Epic 1: TripSpace Management & Metadata (US-TS)](#epic-1-tripspace-management--metadata)
- [Epic 2: Dimension Architecture & Unified Structure (US-DIM)](#epic-2-dimension-architecture--unified-structure)
- [Epic 3: Item Status-First Creation & Workflow (US-FLOW)](#epic-3-item-status-first-creation--workflow)
- [Epic 4: Move Dimension Items (US-MOVE)](#epic-4-move-dimension-items)
- [Epic 5: Stay Dimension Items (US-STAY)](#epic-5-stay-dimension-items)
- [Epic 6: Taste Dimension Items (US-TASTE)](#epic-6-taste-dimension-items)
- [Epic 7: Play Dimension Items (US-PLAY)](#epic-7-play-dimension-items)
- [Epic 8: Security, Field Encryption & Document Vault (US-SEC)](#epic-8-security-field-encryption--document-vault)
- [Epic 9: Bidirectional Markdown Synchronization (US-SYNC)](#epic-9-bidirectional-markdown-synchronization)
- [Epic 10: Trip Incubation & Alignment Consensus (US-INC)](#epic-10-trip-incubation--alignment-consensus)
- [Epic 11: Trip Action Items & Workspace To-Dos (US-OPS)](#epic-11-trip-action-items--workspace-to-dos)

---

## Epic 1: TripSpace Management & Metadata

### US-TS-01: Create and View TripSpaces
**As a** traveler,  
**I want to** create a new TripSpace with core destination and timing metadata,  
**So that** I have a dedicated, structured collaborative canvas for my trip.

#### Acceptance Criteria
- **AC-TS-01.1**: The user can create a TripSpace specifying:
  - **TripSpace Title** (`title`, required string)
  - **Location** (`destination`, string, e.g., "Orange County", "Iceland")
  - **Time Granularity** (`time_granularity`, selection; default: `EXACT_RANGE`; options: `EXACT_RANGE`, `MONTH`, `SEASON_YEAR`, `YEAR`)
  - **Dates** (`start_date`, `end_date`, or textual range based on granularity)
  - **Description** (`description`, text area for trip overview)
- **AC-TS-01.2**: Upon creation, the creator is assigned as Owner (`created_by`) and added to the `trip_members` list.
- **AC-TS-01.3**: TripSpace status defaults to `UPCOMING` and can transition to `CURRENT` or `PAST`.
- **AC-TS-01.4**: Dashboard TripSpace cards remain minimal and uncluttered—showing cover art, title, dates, destination, status pill, and collaborator avatars without per-dimension item count badges.
- **AC-TS-01.5**: On the dashboard, when the user has no upcoming or current trips, the empty-state CTA button displays **Create a Trip** if the user has one or more past trips, and **Create a New Trip** only when the user has no past trips.

---

### US-TS-02: Instant Status Management on Dashboard
**As a** user browsing my trips on the dashboard,  
**I want to** update the status of a trip directly from the list view,  
**So that** I don't need to open the workspace page just to adjust trip readiness.

#### Acceptance Criteria
- **AC-TS-02.1**: Selecting a status in the TripSpace card dropdown updates the trip status via an inline AJAX/Fetch call.
- **AC-TS-02.2**: The interface reflects the new status immediately with a non-blocking toast notification without requiring a full page redirect (unless transitioning between Active and Past sections).

---

### US-TS-03: Member Collaboration & Public Recommendations
**As a** trip owner,  
**I want to** invite fellow trippers and share a public recommendation intake link,  
**So that** friends who are not on the trip can contribute ideas without gaining editing access to my itinerary.

#### Acceptance Criteria
- **AC-TS-03.1**: Trip members can be invited with specific roles (`OWNER`, `EDITOR`, `VIEWER`) from the unified **Share** popover or Tripper avatar stack.
- **AC-TS-03.2**: A public recommendation link in the unified **Share** popover allows external contributors to submit Taste and Play recommendations directly into the TripSpace.

---

## Epic 2: Dimension Architecture & Unified Structure

### US-DIM-01: Four Foundational Dimensions & Day-by-Day Itinerary
**As a** traveler planning a trip,  
**I want** my itinerary organized into a Wanderlog-inspired day-by-day view alongside four dedicated dimensions (Move, Stay, Taste, and Play),  
**So that** I can scan my schedule chronologically and manage dimension details cleanly across desktop and mobile viewports.

#### Acceptance Criteria
- **AC-DIM-01.1**: Every TripSpace provides a collapsible left sidebar outline (desktop), horizontal rail (tablet), and sticky bottom bar (mobile) to switch between:
  - **Itinerary** (Day-by-Day collapsible sections + **Unscheduled ideas** + live status/keyword filtering)
  - **Move** — Transit, flights, rail, ferries, driving routes, car rentals.
  - **Stay** — Lodging, hotels, villas, campgrounds, apartments, rooms.
  - **Taste** — Restaurants, cafés, street food, bars, wineries.
  - **Play** — Activities, tours, sights, hikes, performances, museums.
  - **Vault** — Encrypted trip documents and booking PDFs.
- **AC-DIM-01.2**: Every created item **must belong to exactly one dimension**. An item cannot exist unassociated with a dimension.
- **AC-DIM-01.3**: UI chrome uses minimalist stroke SVG icons rather than raw OS emojis, paired with a warm borderless desert palette and single-storey `g` sans-serif typography (`Avenir Next`, `Avenir`, `Mulish`, `Mallanna`).

---

## Epic 3: Item Status-First Creation & Workflow

### US-FLOW-01: Single-Step Slide-Over Drawer with Top Segmented Readiness Control
**As a** user adding or editing an item in any dimension (Move, Stay, Taste, Play),  
**I want** an immediate slide-over drawer with a prominent 3-way readiness selector at the top and visible date fields,  
**So that** I can switch between Idea, Confirmed, and Complete seamlessly without being forced through a multi-step wizard on every edit.

#### Acceptance Criteria
- **AC-FLOW-01.1**: Opening Add or Edit for any dimension opens a right-side slide-over drawer (bottom sheet on mobile `< 720px`) displaying a 3-way segmented readiness control (`status-segmented-track`) at the top:
  - **Idea** (`IDEA`)
  - **Confirmed** (`CONFIRMED`)
  - **Complete** (`COMPLETE`)
- **AC-FLOW-01.2**: Status is maintained via a hidden input (`input[type="hidden"][name="status"]`) updated immediately by the segmented control without discarding filled inputs.
- **AC-FLOW-01.3**: Date inputs are directly visible in the primary form body (never hidden behind "More Options") and dynamically toggle their required indicator (`*`) based on the selected readiness state.
- **AC-FLOW-01.4**: Validation errors render inline inside the drawer and via floating toast notices rather than native browser `alert()` dialogs.

---

### US-FLOW-02: Status-Driven Readiness Rules
**As a** user filling out an item form,  
**I want** validation and field requirements to match the selected readiness state,  
**So that** I am not blocked by mandatory dates when brainstorming ideas, but prompted for required details when booking is confirmed.

#### Acceptance Criteria
- **AC-FLOW-02.1**: **`IDEA` State**:
  - Dates and times are strictly **optional**.
  - Submit button indicates idea capture (e.g., "Save Transit Idea", "Save Stay Idea", "Save Taste Idea", "Save Activity Idea").
- **AC-FLOW-02.2**: **`CONFIRMED` State**:
  - For **Move**, **Taste**, and **Play**: A single `date` is **mandatory**; time is optional. Required indicator (`*`) is displayed.
  - For **Stay**: Both `check_in` (Start Date) and `check_out` (End Date) are **mandatory**; time attributes are omitted (policies live in `Notes`).
  - Submit button indicates confirmation (e.g., "Save Confirmed Stay", "Save Confirmed Transit").
- **AC-FLOW-02.3**: **`COMPLETE` State**:
  - Archived past item; dates remain valid.
- **AC-FLOW-02.4**: Base inputs required for all items regardless of dimension:
  - **Name*** (title, required)
  - **Status*** (selected via status flow, required)
  - **Type** (dimension-specific dropdown)
  - **Link** (optional URL)
  - **Notes / Description** (optional text area)

---

## Epic 4: Move Dimension Items

### US-MOVE-01: Move Item Inputs & Attributes
**As a** traveler,  
**I want to** record transportation legs (flights, trains, driving routes, car rentals),  
**So that** my travel logistics are clearly scheduled.

#### Acceptance Criteria
- **AC-MOVE-01.1**: **Primary Inputs** (displayed immediately in Step 2):
  - **Name\*** (`title`, text input, required)
  - **Status\*** (`status`, hidden input preset by Step 1, required)
  - **Type** (`mode`, dropdown; options: `Planes`, `Trains`, `Car`)
  - **Origin** (`origin`, text input)
  - **Destination** (`destination`, text input)
  - **Link** (`booking_link`, URL input)
  - **Notes** (`notes` / `description`, text area)
- **AC-MOVE-01.2**: **Expandable "More Options" Section**:
  - Toggled via a dedicated "More Options" button (`#btnToggleMoveMoreOptions`).
  - **Departure Date** (`departure_date`, date input; required if status is `CONFIRMED`).
  - **Departure Time** (`departure_time`, time input; optional, enabled for Planes and Trains).
  - **Company** (`company`, text input, e.g., "Delta Airlines", "Hertz").
  - **Price** (`cost`, float/decimal input, e.g., `249.50`).
  - **Confirmation Code** (`confirmation_code`, text input; encrypted at rest).
  - **Upload Documents** (`documents`, file input; supporting PDF, PNG, JPG).
- **AC-MOVE-01.3**: For Planes and Trains, departure time input is prominently accessible alongside the departure date.

---

## Epic 5: Stay Dimension Items

### US-STAY-01: Stay Item Inputs & Attributes
**As a** traveler,  
**I want to** record accommodations and lodging details,  
**So that** my group has clear check-in, check-out, and duration information.

#### Acceptance Criteria
- **AC-STAY-01.1**: **Primary Inputs** (displayed immediately in Step 2):
  - **Name\*** (`title`, text input, required)
  - **Status\*** (`status`, hidden input preset by Step 1, required)
  - **Type** (`place_type`, dropdown; options: `Hotel`, `Home`, `Apartment`, `Room`, `Bed`)
  - **Location** (`address`, text input)
  - **Link** (`booking_link`, URL input)
  - **Notes** (`description`, text area)
- **AC-STAY-01.2**: **Expandable "More Options" Section**:
  - Toggled via a dedicated "More Options" button (`#btnToggleStayMoreOptions`).
  - **Stay Length** (`stay_length`, integer input, e.g., `3`) paired with **Unit Selector** (`stay_length_unit`, dropdown; options: `Day(s)`, `Week(s)`, `Month(s)`).
  - **Start Date** (`check_in`, date input; required if status is `CONFIRMED`).
  - **End Date** (`check_out`, date input; required if status is `CONFIRMED`).
  - **Price** (`total_price`, float/decimal input, e.g., `450.00`).
  - **Confirmation/Reference** (`confirmation_code`, text input; encrypted at rest).
  - **Upload Documents** (`documents`, file input).
- **AC-STAY-01.3**: Chronological validation ensures `check_out` cannot precede `check_in`.
- **AC-STAY-01.4**: Check-in and check-out times are omitted from model attributes and UI forms; check-in/out policies live in `Notes` if needed.

---

## Epic 6: Taste Dimension Items

### US-TASTE-01: Taste Item Inputs & Dynamic Categorization
**As a** foodie traveler,  
**I want to** catalog dining spots and bars with specific cuisines and drink categories,  
**So that** our dining options are well-organized and easy to decide upon.

#### Acceptance Criteria
- **AC-TASTE-01.1**: **Primary Inputs** (displayed immediately in Step 2):
  - **Name\*** (`title`, text input, required)
  - **Status\*** (`status`, hidden input preset by Step 1, required)
  - **Type** (`taste_type`, dropdown; options: `Food`, `Drink`)
  - **Location** (`address` / venue, text input)
  - **Link** (`booking_link` / menu link, URL input)
  - **Notes** (`description`, text area)
- **AC-TASTE-01.2**: **Conditional Categorization based on Type**:
  - **If Type is `Food`**: Renders **Cuisine** dropdown (`cuisine`; options: `American`, `African`, `Asian`, `Contemporary`, `European`, `Fusion`, `Indian`, `Mediterranean`, `Mexican`, `South American`).
  - **If Type is `Drink`**: Renders **Category** dropdown (`drink_category`; options: `Beer`, `Cocktails`, `Wine`, `Tea & Coffee`, `Juice and Smoothies`, `Other`).
- **AC-TASTE-01.3**: **Expandable "More Options" Section**:
  - Toggled via "More Options" button (`#btnToggleTasteMoreOptions`).
  - **Price Range**: Interactive button selector (`$`, `$$`, `$$$`, `$$$$`).
  - **Date** (`date`, date input; required only if status is `CONFIRMED`, optional if `IDEA`).
  - **Booking Reference** (`confirmation_code`, text input; encrypted at rest).
  - **Upload Documents** (`documents`, file input).
- **AC-TASTE-01.4**: **Schema Invariant**: Taste items **do not have an end date or end time** attribute.

---

## Epic 7: Play Dimension Items

### US-PLAY-01: Play Item Inputs & Attributes
**As a** traveler,  
**I want to** schedule activities, tours, and sightseeing spots,  
**So that** daily adventures and outings are organized.

#### Acceptance Criteria
- **AC-PLAY-01.1**: **Primary Inputs** (displayed immediately in Step 2):
  - **Name\*** (`title`, text input, required)
  - **Status\*** (`status`, hidden input preset by Step 1, required)
  - **Type** (`play_type`, dropdown; options: `Outdoors`, `Tours`, `Events`, `Sightseeing`, `Other`)
  - **Location** (`address` / landmark, text input)
  - **Link** (`booking_link` / ticket URL, URL input)
  - **Notes** (`description`, text area)
- **AC-PLAY-01.2**: **Expandable "More Options" Section**:
  - Toggled via "More Options" button (`#btnTogglePlayMoreOptions`).
  - **Price**: Interactive button selector (`Free`, `$`, `$$`, `$$$`, `$$$$`).
  - **Date** (`date`, date input; required only if status is `CONFIRMED`, optional if `IDEA`).
  - **Time** (`time`, time input, optional).
  - **Confirmation Code** (`confirmation_code`, text input; encrypted at rest).
  - **Upload Documents** (`documents`, file input).
- **AC-PLAY-01.3**: For Play items categorized as a **Tour**, an optional `length` / duration attribute is supported.

---

## Epic 8: Security, Field Encryption & Document Vault

### US-SEC-01: Application-Level Field Encryption
**As a** security-conscious traveler,  
**I want** my confirmation numbers, booking codes, and keypad entries encrypted at the application layer,  
**So that** sensitive travel credentials are never stored in plaintext in the database or logs.

#### Acceptance Criteria
- **AC-SEC-01.1**: All confirmation codes (`_encrypted_confirmation_code`) across Move, Stay, Taste, and Play are encrypted using **AES-256-GCM** prior to persistence.
- **AC-SEC-01.2**: Stay keypad codes and sensitive check-in notes (`notes`) utilize encrypted text fields (`EncryptedTextField`) with Associated Authenticated Data (AAD).
- **AC-SEC-01.3**: Decryption occurs only in memory when rendering views for authenticated members of the TripSpace.

---

### US-SEC-02: Secure Document Vault
**As a** user uploading travel confirmation PDFs and boarding passes,  
**I want** uploaded files safely stored with obfuscated storage paths,  
**So that** unauthenticated users cannot guess document URLs.

#### Acceptance Criteria
- **AC-SEC-02.1**: Uploaded documents are saved under `media/vault/YYYY/MM/<uuid>.<ext>`.
- **AC-SEC-02.2**: Download endpoints require active user authentication and trip membership verification.

---

## Epic 9: Bidirectional Markdown Synchronization

### US-SYNC-01: Markdown File and Fixture Parity
**As a** developer or offline traveler,  
**I want** trip markdown files in `docs/seed-trips/*.md` to mirror the database state in real-time and remain 100% self-contained within the Git repository,  
**So that** changes in either the web interface or text files stay completely synchronized without any dependencies outside the repository.

#### Acceptance Criteria
- **AC-SYNC-01.1**: Every markdown file follows the strict section ordering:
  1. Trip Metadata Header (Title, Location, Time Granularity, Dates, Status, Owner, Trippers, Description)
  2. `## Move` (`### Confirmed`, `### Potential`, `### Complete`)
  3. `## Stay` (`### Confirmed`, `### Potential`, `### Complete`)
  4. `## Taste` (`### Confirmed`, `### Potential`, `### Complete`)
  5. `## Play` (`### Confirmed`, `### Potential`, `### Complete`)
- **AC-SYNC-01.2**: Database saves automatically emit markdown updates, and file updates trigger synchronization hooks.
- **AC-SYNC-01.3**: Canonical seed trips are stored in `docs/seed-trips/*.md` adopting the uniform `yy-mm-[trip name].md` naming convention (e.g., `21-12-Asheville.md`, `26-08-Hawaii.md`).
- **AC-SYNC-01.4**: Ingestion of canonical markdown files is executed via `python manage.py import_seed_trips`, parsing metadata, members, and all items into relational Django models with zero external filesystem dependencies.

### US-SYNC-02: User Data Preservation and Live Seed Synchronization
**As a** user and travel planner,  
**I want** all changes and data I enter on the website (including status toggles, edits, and custom trips) to be immediately captured in the version-controlled seed data fixture and never wiped out by seeding scripts,  
**So that** my real travel plans and updates are preserved permanently across restarts, database refreshes, and multi-machine setups.

#### Acceptance Criteria
- **AC-SYNC-02.1**: Seed management commands and bootstrap routines must NEVER execute bulk deletions (e.g. `Trip.objects.all().delete()`) or wipe user-input data.
- **AC-SYNC-02.2**: Any creation, modification, status update, or deletion made via the web application automatically triggers an atomic export to `core/fixtures/seed_data.json`.
- **AC-SYNC-02.3**: When `python manage.py seed_data` is run, it loads `core/fixtures/seed_data.json` without destroying or overwriting user data. Canonical initial bootstrap only runs if the database is completely empty and no seed fixture exists.

---

## Epic 10: Trip Incubation & Alignment Consensus

### US-INC-01: Lean Trip Incubator & Customizable Poll Builder
**As a** trip organizer,  
**I want to** create a trip without locked dates or locations and configure a lean consensus poll using checkbox toggles,  
**So that** my group can align on dates, travel radius, and destination without filling out an overburdened survey.

#### Acceptance Criteria
- **AC-INC-01.1**: Trip spaces support open-ended incubation with `time_granularity = 'IDEA'` and uncommitted location (`TBD`).
- **AC-INC-01.2**: The organizer can configure poll questions using an Airbnb-style filter builder, selecting only the necessary modules (Availability Grid, Travel Radius, Duration Flexibility, and optional Amenities/Budget).
- **AC-INC-01.3**: The poll generates a unique public token URL allowing invitees to submit availability without requiring an account.
- **AC-INC-01.4**: Availability choices strictly follow the 3-state standard: `That could work`, `Depends`, and `100% Cannot`.

### US-INC-02: Consensus Dashboard & Convert to Trip
**As a** trip organizer,  
**I want to** view a real-time availability heatmap and click a single button to lock in the winning date and location,  
**So that** the group transitions seamlessly from brainstorming to an active, structured TripSpace.

#### Acceptance Criteria
- **AC-INC-02.1**: The TripSpace dashboard displays an aggregated availability heatmap identifying the highest consensus date window.
- **AC-INC-02.2**: Clicking "Apply to TripSpace" locks in the winning dates as `start_date` and `end_date`, sets `time_granularity = 'EXACT_RANGE'`, and updates `location`.
- **AC-INC-02.3**: Any agreed Stay amenities are automatically seeded into the Stay dimension filter criteria.

---

## Epic 11: Trip Action Items & Workspace To-Dos

### US-OPS-01: Trip-Level Action Items Management
**As a** trip planner,  
**I want to** create and track to-do items belonging directly to the trip workspace,  
**So that** I can track pre-trip logistics (passports, insurance, packing) and booking tasks without creating a cluttering "General" menu item.

#### Acceptance Criteria
- **AC-OPS-01.1**: The `action_items` table is owned directly by `Trip` and optionally links to a single `Move`, `Stay`, `Taste`, or `Play` item.
- **AC-OPS-01.2**: If all item foreign keys are null, the task displays as a Trip Preparation task in the Workspace Operations drawer.
- **AC-OPS-01.3**: The navigation menu retains only the 4 canonical dimensions (`Move`, `Stay`, `Taste`, `Play`) with no "General" menu item.
- **AC-OPS-01.4**: Dimension item cards display in-context task badges (e.g. `[☑ 1/2 To-Dos]`) linking directly to their assigned action items.

---

## Epic 12: Potential Trips Module (Ideas, Specific Polls & TripSpace Conversion)

### US-PT-01: Poll-Optional Potential Trips, Vertical Ideas & Specific Poll Builder
**As a** trip organizer,  
**I want to** create a Potential Trip with just a required name (and optional date, place, and description) without immediately creating a poll, add Stay/Move/Taste/Play ideas vertically via an "Add ideas" menu, and then create one or more specific polls selecting which added ideas and survey questions to include,  
**So that** I can collect concrete options (like Airbnb stays with links and details) first and let friends upvote/downvote or vote on availability/locations on demand.

#### Acceptance Criteria
- **AC-PT-01.1**: Creating a `PotentialTrip` requires only `title` (Trip Name) and supports optional `start_date`/`end_date`, `location` (Place), and `description`, with no poll created until the organizer clicks `+ Create Poll`.
- **AC-PT-01.2**: On the Potential Trip page, there are no dimension tabs or empty section placeholders: when no ideas exist, only an **`Add ideas`** button with a dropdown (`Stay`, `Move`, `Taste`, `Play`) appears; once ideas are added (e.g., a Stay with title, Airbnb/listing link up to 2,048 characters with graceful error feedback if exceeded, costs, and details), only populated dimensions render vertically on the main page and preserve full URLs through TripSpace conversion.
- **AC-PT-01.3**: Specific polls (`TripPoll`, each with its own `share_token`) are created from the Potential Trip page. The Create Poll modal does **not** include generic Stay/Move/Taste/Play section checkboxes; instead, organizers select specific added ideas (`selected_options`) to include alongside optional Mountain Weekend poll questions (`Availability`, `Flexibility`, `Max Transport Time`, `Locations`).
- **AC-PT-01.4**: Availability (`DATE`) options strictly require a `start_date` and `end_date` (`end_date >= start_date`) with no optional title or other fields; Flexibility options place start and end day of week side by side (`flexibility_options`, defaulting to 2 options with `+` to add more, requiring at least 2 unique options); Max Transport Time offers **Standard Options** (`1–2 hrs`, `2–3 hrs`, `3–4 hrs`, `4+ hrs`) or **Custom** with a 30-minute increment slider; Locations default to 2 name-only inputs with `+` to add more.
- **AC-PT-01.5**: Polls support full **CRUD** (Create, Read, Update, Delete) for both `TripPoll` instances and legacy inline polls: organizers can edit poll title, description, selected ideas, questions, date ranges, locations (updating kept options in-place to preserve existing votes), flexibility, transport time, and guest toggles (`allow_guest_options`, `show_voter_names`), close/reopen polls, delete polls without deleting saved trip ideas, and lock winning `DATE` and `PLACE` options (`status = 'DATES_LOCKED'`).

### US-PT-02: Zero-Signup Compact Guest Poll View
**As a** non-user friend invited to a potential trip poll,  
**I want to** open a compact shareable poll link (`/plan/<share_token>/`) formatted like the Mountain Weekend form with an optional name and no email input,  
**So that** I can upvote/downvote selected Stay/Move/Taste/Play ideas (with links and details) and submit availability, flexibility, transport tolerance, and location preferences effortlessly in one screen.

#### Acceptance Criteria
- **AC-PT-02.1**: `/plan/<share_token>/` resolves both specific `TripPoll` links and legacy `PotentialTrip` links without login, asks only for an optional `display_name` (no email input), and persists a signed `HttpOnly` cookie (`edit_token`) scoped per poll for updating responses.
- **AC-PT-02.2**: Selected trip ideas (`Stay`, `Move`, `Taste`, `Play`) display their title, link (`Open Link ↗`), location, cost chips, and notes with compact 👍 Upvote / 👎 Downvote controls and option comments; votes roll up onto both the poll card and the Potential Trip page.
- **AC-PT-02.3**: Availability renders as a compact radio-button grid (`That could work`, `Depends`, `100% Cannot`) with a required selection for each date row (enforced client-side and server-side).
- **AC-PT-02.4**: Flexibility renders as a multi-select dropdown checkbox control (`flexibility_selections`), Max Transport Time renders as a dropdown of standard or custom options, and Locations renders as an optional compact checkbox grid (`Yes please!`, `Definitely interested`, `Depends`, `Definitely no`) supporting multi-checkbox selection per row.
- **AC-PT-02.5**: Guests can suggest new options when `allow_guest_options` is enabled and post comments; only the organizer (`created_by`) can edit trip/poll settings, toggle/delete polls, lock winners, delete options, or convert the Potential Trip.

### US-PT-03: Convert Potential Trip into a TripSpace
**As a** trip organizer,  
**I want to** convert a Potential Trip into a full TripSpace with one action,  
**So that** the confirmed dates, location, and winning Stay/Move/Taste/Play options transfer automatically without re-entering data.

#### Acceptance Criteria
- **AC-PT-03.1**: Converting creates a `Trip` (`UPCOMING`) pre-filled from locked/top Place and Date options (`EXACT_RANGE` when start/end dates exist), adds the organizer as `OWNER`, and optionally adds participating Sonderring users as `EDITOR`.
- **AC-PT-03.2**: Selected Dimension options carry over into `Stay`, `Move`, `Taste`, and `Play` items (`IDEA` or `CONFIRMED`), mapping `total_cost` to price, `link` to booking/web link, and preserving `cost_per_night` and `additional_notes` in the item description.
- **AC-PT-03.3**: Post-conversion, the Potential Trip transitions to `CONVERTED` (read-only) and the public poll link never exposes private TripSpace items, encrypted confirmation codes, or Vault documents.

---

## Epic 13: Site-Wide Beta Labeling & In-App Feedback

### US-BETA-01: Navy Blue Site-Wide Beta Button & Feedback Modal
**As a** signed-in traveler or guest visiting any Sonderring page during early beta,  
**I want to** see a clear navy blue `BETA` button in the navigation bar that opens an in-place modal explaining the beta status with a quick feedback form,  
**So that** I know the site is actively evolving and can report bugs or share ideas directly from the page I am on without losing my place.

#### Acceptance Criteria
- **AC-BETA-01.1**: Controlled by `IS_BETA` (default `True` in [config/settings.py](../config/settings.py)), a navy blue `BETA` pill button renders beside the `Sonderring` brand mark in the sticky navbar of [templates/base.html](../templates/base.html) across all authenticated, auth, and public pages (with a matching `Send Beta Feedback` footer trigger). Setting `IS_BETA=False` hides the button, footer trigger, and modal globally.
- **AC-BETA-01.2**: Clicking `BETA` opens `#betaFeedbackModal` displaying the beta notice (*"Sonderring is in early beta with friends—features and layouts are actively evolving. All of your data is secure, but there may be some errors. If you have any feedback, I would love to know!"*) and an inline form with category selection (`Bug`, `Idea`, `General`), required message textarea, optional name field for logged-out guests (no `email` input on public views), and automatic capture of the current `page_url`.
- **AC-BETA-01.3**: Submitting `POST /beta/feedback/` validates non-empty messages (≤ 4,000 chars), enforces IP rate limiting, persists a `BetaFeedback` record (viewable in Django Admin) first, and sends a non-blocking email notification to `BETA_FEEDBACK_RECIPIENT_EMAIL` (default `sonderringllc@gmail.com`) with `reply_to` set to the authenticated user's email when signed in. If email delivery fails, the record remains saved with `email_sent=False` and `email_error` logged, while the user still sees a clean confirmation.

---

## 📊 Traceability Matrix

| Epic / Story ID | Dimension | Scope | Reference Document Section | Primary Template / Code Location |
| :--- | :--- | :--- | :--- | :--- |
| **US-TS-01** | Global | Full Stack | `PRD.md` § 4.1, `tripItemAttributesReference.md` § 1 | [`core/models.py`](../core/models.py), `templates/trip_workspace.html` |
| **US-TS-02** | Global | UI / View | `PRD.md` § 4.1, `PAGE_OUTLINE.md` § 2.1 | `core/views.py`, `templates/home.html` |
| **US-TS-03** | Global | Collaboration | `PRD.md` § 4.1, `PAGE_OUTLINE.md` § 2.3 | `core/models.py`, `templates/trip_workspace.html` |
| **US-DIM-01** | All | Full Stack | `AGENTS.md` § 1.2, `PRD.md` § 4.3 | `templates/trip_workspace.html` |
| **US-FLOW-01**| All | Frontend | `PRD.md` § 4.2, `PAGE_OUTLINE.md` § 3 | `templates/trip_workspace.html` |
| **US-FLOW-02**| All | Full Stack | `AGENTS.md` § 3, `DATA_MODEL.md` § 3 | `core/forms.py`, `core/views.py`, `templates/trip_workspace.html` |
| **US-MOVE-01**| Move | Full Stack | `tripItemAttributesReference.md` § 3.1, `DATA_MODEL.md` § 2.4 | [`core/models.py`](../core/models.py), `templates/trip_workspace.html` |
| **US-STAY-01**| Stay | Full Stack | `tripItemAttributesReference.md` § 3.2, `DATA_MODEL.md` § 2.5 | [`core/models.py`](../core/models.py), `templates/trip_workspace.html` |
| **US-TASTE-01**| Taste | Full Stack | `tripItemAttributesReference.md` § 3.3, `DATA_MODEL.md` § 2.6 | [`core/models.py`](../core/models.py), `templates/trip_workspace.html` |
| **US-PLAY-01**| Play | Full Stack | `tripItemAttributesReference.md` § 3.4, `DATA_MODEL.md` § 2.7 | [`core/models.py`](../core/models.py), `templates/trip_workspace.html` |
| **US-SEC-01** | All | Security | `CYBERSECURITY.md` § 2, `README.md` § Security | `core/fields.py`, `core/encryption.py` |
| **US-SEC-02** | All | Vault | `CYBERSECURITY.md` § 4, `DATA_MODEL.md` § 2.8 | `core/views.py`, `media/vault/` |
| **US-SYNC-01**| All | Data / Tooling| `MARKDOWN_SYNC_SPEC.md` § 2-4, `seed-trips/README.md` | `core/fixture_sync.py`, `core/signals.py` |
| **US-SYNC-02**| All | Data / Fixture| `AGENTS.md` § 6, `docs/MARKDOWN_SYNC_SPEC.md` | `core/fixture_sync.py`, `core/management/commands/seed_data.py`, `core/seed_initial.py` |
| **US-INC-01** | Global | Incubator | `desired-features.md` § 1, `PRD.md` | `core/models.py`, `templates/consensus_poll.html` |
| **US-INC-02** | Global | Incubator | `desired-features.md` § 1.4-1.5 | `core/views.py`, `templates/trip_workspace.html` |
| **US-OPS-01** | Global | Operations | `desired-features.md` § 2, `DATA_MODEL.md` | `core/models.py`, `templates/trip_workspace.html` |
| **US-PT-01** | Global | Potential Trips | `livingUserStoriesAndAcceptanceCriteria.md` Epic 12 | `core/models.py`, `core/potential_views.py`, `templates/potential_trip_workspace.html` |
| **US-PT-02** | Global | Public Poll | `livingUserStoriesAndAcceptanceCriteria.md` Epic 12 | `core/potential_views.py`, `templates/public_potential_trip.html` |
| **US-PT-03** | Global | Conversion | `livingUserStoriesAndAcceptanceCriteria.md` Epic 12 | `core/potential_views.py`, `templates/potential_trip_workspace.html` |
| **US-BETA-01** | Global | Beta Feedback | `livingUserStoriesAndAcceptanceCriteria.md` Epic 13 | `core/models.py`, `core/views.py`, `templates/base.html`, `static/css/desert.css` |
