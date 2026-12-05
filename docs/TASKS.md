# Sonderring Engineering & Feature Tasks

> **Document Status**: Canonical Backlog  
> **Traceability**: Linked to [`docs/PRD.md`](PRD.md), [`docs/DATA_MODEL.md`](DATA_MODEL.md), [`docs/livingUserStoriesAndAcceptanceCriteria.md`](livingUserStoriesAndAcceptanceCriteria.md), and [`AGENTS.md`](../AGENTS.md).

## Quick Tasks
This area is to quickly add short tasks
* Home shouldn't be the same page as all tripspaces
* change UX for status and form flow
* for the chronological itinerary, only include confirmed
* Add to do module
* Clean up user list (remove redundant names / attribute leila as superuser)
* Add a note in trip creation guiding users without a known place or dates to create a Potential Trip instead

---

## 📌 Task Status Reference
Every task is tracked through one of three statuses:
- **`To Do`**: Backlogged or planned work not yet active.
- **`In Progress`**: Work currently being designed, specified, or implemented.
- **`Complete`**: Work verified, tested, and shipped.

Urgency levels: **`Low`** | **`Medium`** | **`High`**

---

## 📋 Task Register

| ID | Title | Dimension / Area | Urgency | Status | Documents to Update Upon Completion | Created |
| :--- | :--- | :--- | :---: | :---: | :--- | :---: |
| **TASK-001** | Add Amenities as a Native Attribute for Stay Items | Stay | Low | `To Do` | `DATA_MODEL.md`, `PAGE_OUTLINE.md`, `MARKDOWN_SYNC_SPEC.md`, `tripItemAttributesReference.md`, `livingUserStoriesAndAcceptanceCriteria.md` | 2026-11-01 |
| **TASK-002** | Update Documentation for TripSpace Dimensions | Core / Cross-Dimension | Medium | `To Do` | `PAGE_OUTLINE.md`, `DATA_MODEL.md`, `PRD.md`, `tripItemAttributesReference.md`, `AGENTS.md`, `livingUserStoriesAndAcceptanceCriteria.md` | 2026-11-01 |
| **TASK-003** | Support Check-in and Check-out Time Attributes for Stay Items | Stay | Low | `To Do` | `fundamental-documentation/stay-time-attributes-architecture.md`, `tripItemAttributesReference.md`, `PAGE_OUTLINE.md`, `MARKDOWN_SYNC_SPEC.md`, `livingUserStoriesAndAcceptanceCriteria.md` | 2026-11-01 |
| **TASK-004** | Inline Dropdown for Item Creation Status Selection | UI / Item Creation | Medium | `To Do` | `PAGE_OUTLINE.md`, `tripItemAttributesReference.md`, `livingUserStoriesAndAcceptanceCriteria.md` | 2026-11-02 |
| **TASK-005** | Clickable Status Pill & Removal of Arrow Buttons for Item Status Changes | UI / Item Cards | Medium | `To Do` | `PAGE_OUTLINE.md`, `livingUserStoriesAndAcceptanceCriteria.md` | 2026-11-02 |
| **TASK-006** | Self-Contained Canonical Seed Trips Ingestion & Decoupling | Core / Data & Sync | High | `Complete` | `MARKDOWN_SYNC_SPEC.md`, `DATA_MODEL.md`, `AGENTS.md`, `livingUserStoriesAndAcceptanceCriteria.md` | 2026-11-05 |
| **TASK-007** | Change Trip View UX & Navigation | UI / TripSpace View | Medium | `To Do` | `PAGE_OUTLINE.md`, `livingUserStoriesAndAcceptanceCriteria.md` | 2026-11-06 |
| **TASK-008** | Item Form Controls & Hourly Stay Times | UI / Form Controls | Medium | `To Do` | `tripItemAttributesReference.md`, `PAGE_OUTLINE.md`, `livingUserStoriesAndAcceptanceCriteria.md` | 2026-11-06 |
| **TASK-009** | Dimension Grid Styling & Full-Width View | UI / Dimension Grid | Medium | `To Do` | `PAGE_OUTLINE.md`, `livingUserStoriesAndAcceptanceCriteria.md` | 2026-11-06 |
| **TASK-010** | Clean Up User List & Deduplicate User Profiles | Auth / User Management | Medium | `To Do` | `DATA_MODEL.md`, `PAGE_OUTLINE.md`, `core/models.py`, `livingUserStoriesAndAcceptanceCriteria.md` | 2026-11-15 |
| **TASK-011** | Audit & Correct Transit Mode and Dimension Classification Heuristics | Data / Seed Ingestion | High | `Complete` | `import_seed_trips.py`, `seed-trips/*.md`, `seed_data.json`, `TASKS.md` | 2026-11-15 |
| **TASK-012** | Guide Undecided Trip Creators to Potential Trips | UI / Trip Creation | Medium | `To Do` | `PAGE_OUTLINE.md`, `livingUserStoriesAndAcceptanceCriteria.md`, `templates/base.html` | 2026-12-04 |

---

## 📝 Task Details

### TASK-001: Add Amenities as a Native Attribute for Stay Items
* **ID**: `TASK-001`
* **Area / Dimension**: `Stay`
* **Status**: `To Do`
* **Urgency**: `Low`
* **Date Added**: 2026-11-01
* **Documents to Update Upon Completion**:
  - [`docs/DATA_MODEL.md`](DATA_MODEL.md) (Add `amenities` attribute to `Stay` model schema)
  - [`docs/tripItemAttributesReference.md`](tripItemAttributesReference.md) (Add Stay Amenities field and input specifications)
  - [`docs/PAGE_OUTLINE.md`](PAGE_OUTLINE.md) (Update Stay creation/edit modal inputs)
  - [`docs/MARKDOWN_SYNC_SPEC.md`](MARKDOWN_SYNC_SPEC.md) (Update Stay markdown parser and serializer)
  - [`docs/livingUserStoriesAndAcceptanceCriteria.md`](livingUserStoriesAndAcceptanceCriteria.md) (Synchronize acceptance criteria for Stay item creation and editing)
* **Context**:
  Currently, stay amenities (e.g., gym, shuttle, pool, laundry, restaurant) are preserved inside the `Notes` field of Stay items as plaintext (e.g., `"Amenities: Gym, shuttle, laundry, restaurant"`).
* **Objective**:
  Promote amenities from an unstructured note into a first-class model attribute and UI form control for Stay items.
* **Scope & Implementation Notes**:
  1. **Data Model**: Add an `amenities` field (e.g., `JSONField`, `ArrayField`, or comma-delimited string/tags) to the Stay Django model in `core/models.py`.
  2. **UI Input**: Add an amenities tag-selector or multi-select input in the Stay creation and edit modals.
  3. **Markdown Sync**: Update serializer and parser in `MARKDOWN_SYNC_SPEC.md` to support `* Amenities: ...` on Stay items.
  4. **Data Migration**: Parse existing Stay notes to extract legacy `"Amenities: ..."` strings into the new attribute.

### TASK-002: Update Documentation for TripSpace Dimensions
* **ID**: `TASK-002`
* **Area / Dimension**: `Core / Cross-Dimension`
* **Status**: `To Do`
* **Urgency**: `Medium`
* **Date Added**: 2026-11-01
* **Documents to Update Upon Completion**:
  - [`docs/PAGE_OUTLINE.md`](PAGE_OUTLINE.md) (Dimension views, column/section layouts, notes containers, and status-first modal flows)
  - [`docs/DATA_MODEL.md`](DATA_MODEL.md) (TripSpace structure, dimension associations, item taxonomy, and readiness states)
  - [`docs/PRD.md`](PRD.md) (TripSpace domain definitions, 4 dimensions, and functional requirements)
  - [`docs/tripItemAttributesReference.md`](tripItemAttributesReference.md) (Item attributes vs UI inputs across Move, Stay, Taste, Play)
  - [`AGENTS.md`](../AGENTS.md) (Nomenclature, dimension views, and item input vs attribute boundaries)
  - [`docs/livingUserStoriesAndAcceptanceCriteria.md`](livingUserStoriesAndAcceptanceCriteria.md) (Synchronize living user stories and acceptance criteria for all dimension views and forms)
* **Context**:
  The architecture of TripSpaces is built upon four foundational dimensions: Move, Stay, Taste, and Play. As the project evolves, specifications around dimension views (UI layout, notes components, visual hierarchy), item forms/inputs (status-first modal workflows, input vs attribute boundaries), and the overall domain structure of a TripSpace require comprehensive, unified documentation.
* **Objective**:
  Conduct a systematic update and alignment of all documentation covering the overall structure of a TripSpace and its dimensions, including UI views, form workflows, and data relationships.
* **Scope & Implementation Notes**:
  1. **Overall TripSpace & Dimension Structure**:
     - Define and document the structural hierarchy: TripSpace (canvas) $\rightarrow$ Dimension (Move, Stay, Taste, Play) $\rightarrow$ Item $\rightarrow$ Category/Attributes.
     - Document dimension-level properties, readiness state lifecycles (`Idea`, `Confirmed`, `Complete`), and validation rules.
  2. **Dimension Views**:
     - Detail the workspace UI structure for each dimension (column/grid behavior, headers, icons, and dimension-level notes components).
     - Specify responsive layout behavior across desktop, tablet, and mobile views.
  3. **Views & Forms (Item Modals)**:
     - Document status-first creation and editing modal flows across all four dimensions.
     - Detail required vs optional fields per readiness state (e.g., date requirements in `Confirmed` vs optional in `Idea`).
     - Clarify the separation between frontend Item Inputs (UI controls) and backend Item Attributes (DB fields).
  4. **Cross-Document Traceability**:
     - Ensure synchronized terminology across `PRD.md`, `DATA_MODEL.md`, `PAGE_OUTLINE.md`, and `tripItemAttributesReference.md`.
     - Update `livingUserStoriesAndAcceptanceCriteria.md` to reflect the updated views, forms, and validation rules.

### TASK-003: Support Check-in and Check-out Time Attributes for Stay Items
* **ID**: `TASK-003`
* **Area / Dimension**: `Stay`
* **Status**: `To Do`
* **Urgency**: `Low`
* **Date Added**: 2026-11-01
* **Documents to Update Upon Completion**:
  - [`docs/fundamental-documentation/stay-time-attributes-architecture.md`](fundamental-documentation/stay-time-attributes-architecture.md) (Canonical architectural reference for stay time extensibility)
  - [`docs/tripItemAttributesReference.md`](tripItemAttributesReference.md) (Update Stay "More Options" specifications to include optional check-in/out times)
  - [`docs/PAGE_OUTLINE.md`](PAGE_OUTLINE.md) (Update Stay modal specifications to document optional time picker controls)
  - [`docs/MARKDOWN_SYNC_SPEC.md`](MARKDOWN_SYNC_SPEC.md) (Document optional stay check-in/out time parsing and serialization)
  - [`docs/livingUserStoriesAndAcceptanceCriteria.md`](livingUserStoriesAndAcceptanceCriteria.md) (Synchronize acceptance criteria for optional stay times)
* **Context**:
  The backend database schema in `core/models.py` natively supports check-in and check-out timestamps (`DateTimeField`) and disambiguation flags (`has_check_in_time`, `has_check_out_time`). The date-only convention in documentation was established as a UI simplification, not a schema limitation. See deep-dive analysis in [`docs/fundamental-documentation/stay-time-attributes-architecture.md`](fundamental-documentation/stay-time-attributes-architecture.md).
* **Objective**:
  Preserve backend schema capability and provide a clean pathway to expose optional check-in and check-out time controls in the UI and markdown synchronization engine.
* **Scope & Implementation Notes**:
  1. **Schema Preservation**: Maintain `check_in` and `check_out` as `DateTimeField` along with `has_check_in_time` and `has_check_out_time` boolean flags in `core/models.py`.
  2. **UI Form Controls**: Add optional time picker inputs (`#inputStayCheckInTime`, `#inputStayCheckOutTime`) under "More Options" in the Stay creation/edit modal.
  3. **Markdown Sync**: Update parser and serializer to support optional stay timestamps without breaking date-only files.
  4. **Validation**: Ensure date and time invariants ($check\_out \ge check\_in$) are respected.

### TASK-004: Inline Dropdown for Item Creation Status Selection
* **ID**: `TASK-004`
* **Area / Dimension**: `UI / Item Creation`
* **Status**: `To Do`
* **Urgency**: `Medium`
* **Date Added**: 2026-11-02
* **Documents to Update Upon Completion**:
  - [`docs/PAGE_OUTLINE.md`](PAGE_OUTLINE.md) (Update item creation flow from multi-step status modal to direct modal opening with status preset via dropdown)
  - [`docs/tripItemAttributesReference.md`](tripItemAttributesReference.md) (Update Section 2.1 Status-First Question Flow to reflect dropdown entry)
  - [`docs/livingUserStoriesAndAcceptanceCriteria.md`](livingUserStoriesAndAcceptanceCriteria.md) (Synchronize user stories and acceptance criteria for item creation UX)
* **Context**:
  Currently, creating an item triggers a two-step modal flow where "Step 1" prompts the user to select a readiness status (`Idea` vs `Confirmed` vs `Complete`) on an initial modal screen before transitioning to the item form. This creates unnecessary friction, layout shifting, and extra clicks during rapid trip planning.
* **Objective**:
  Enhance the item creation UX by replacing the separate modal status-selection screen with an inline dropdown directly accessible when initiating item creation.
* **Scope & Implementation Notes**:
  1. **Direct Trigger Dropdown**: Replace the separate "Step 1" modal screen with a dropdown trigger on the item creation button (e.g., a split button or click dropdown: `+ Add Item ▾` $\rightarrow$ `Idea`, `Confirmed`), or an inline status dropdown embedded in the item form header.
  2. **Direct Modal Presentation**: Selecting an option immediately opens the item modal pre-configured for that status, displaying only the relevant inputs without an interstitial step.
  3. **Cross-Dimension Consistency**: Standardize this creation pattern across all four dimensions (Move, Stay, Taste, Play).

### TASK-005: Clickable Status Pill & Removal of Arrow Buttons for Item Status Changes
* **ID**: `TASK-005`
* **Area / Dimension**: `UI / Item Cards`
* **Status**: `To Do`
* **Urgency**: `Medium`
* **Date Added**: 2026-11-02
* **Documents to Update Upon Completion**:
  - [`docs/PAGE_OUTLINE.md`](PAGE_OUTLINE.md) (Update card specifications: deprecate arrow cycle buttons, document interactive status pill)
  - [`docs/livingUserStoriesAndAcceptanceCriteria.md`](livingUserStoriesAndAcceptanceCriteria.md) (Update acceptance criteria for direct status transitions on cards)
  - Frontend templates / components (`core/templates/`): Update item card markup and asynchronous click handlers.
* **Context**:
  On existing item cards inside dimension views, transitioning an item between readiness states currently uses a "little arrows button" (or status cycle arrows). This causes visual noise, takes up card real estate, and is less intuitive than interacting directly with the status badge itself.
* **Objective**:
  Streamline card ergonomics and reduce visual clutter by removing the arrow buttons and making the status pill/badge directly clickable to change status.
* **Scope & Implementation Notes**:
  1. **Remove Arrow Controls**: Delete the cycle/arrow buttons from item cards across all dimension views (Move, Stay, Taste, Play).
  2. **Interactive Status Pill**: Make the status pill/badge (e.g., `Idea`, `Confirmed`) directly clickable with hover affordance (pointer cursor, subtle highlight).
  3. **Dropdown / Direct Toggle**: Clicking the status pill reveals a compact popover/dropdown allowing the traveler to switch statuses instantly (`Idea` $\leftrightarrow$ `Confirmed` $\leftrightarrow$ `Complete`).
  4. **Optimistic UI & API Update**: Trigger an asynchronous PATCH request to update item status and fluidly re-render or relocate the card across status sections without a full page refresh.

### TASK-006: Self-Contained Canonical Seed Trips Ingestion & Decoupling
* **ID**: `TASK-006`
* **Area / Dimension**: `Core / Data & Sync`
* **Status**: `Complete`
* **Urgency**: `High`
* **Date Added**: 2026-11-05
* **Date Completed**: 2026-11-05
* **Documents to Update Upon Completion**:
  - [`docs/MARKDOWN_SYNC_SPEC.md`](MARKDOWN_SYNC_SPEC.md) (Self-contained `docs/seed-trips/` paths and `yy-mm-[trip name].md` naming)
  - [`docs/DATA_MODEL.md`](DATA_MODEL.md) (Verification of canonical relational models)
  - [`AGENTS.md`](../AGENTS.md) (Zero external folder dependency, authentic 9 seed trips)
  - [`docs/livingUserStoriesAndAcceptanceCriteria.md`](livingUserStoriesAndAcceptanceCriteria.md) (US-SYNC-01 updated criteria)
* **Context**:
  Previously, markdown synchronization had an external coupling to `settings.BASE_DIR.parent / 'Trips'`, violating repo self-containment. Additionally, the initial synthetic database contained outdated/non-existent trips rather than the 9 verified canonical trips from sonderring.com.
* **Objective**:
  Completely decouple the codebase from any directory outside the Git repository, provide an idempotent markdown ingestion management command, and seed the database with the verified authentic 9 trips.
* **Scope & Implementation Delivered**:
  1. **Decoupled Sync**: Updated `core/md_sync.py` so `get_trips_directory()` targets `docs/seed-trips/` inside the repository with canonical `yy-mm-[trip name].md` naming.
  2. **Management Importer**: Implemented `python manage.py import_seed_trips` with support for `--clear` and `--dir`, parsing metadata, trippers, and all items into relational models.
  3. **Zero Fabrication**: Verified all 9 trips against ground truth with all Taste and Play items strictly normalized to `Status: IDEA`.
  4. **Fixture & Baseline Parity**: Exported updated database state to `core/fixtures/seed_data.json` and unified `core/seed_initial.py`.
  5. **Sync Protection**: Added `disable_markdown_sync` context manager and deterministic tripper ordering to protect seed documents from test corruption.

### TASK-007: Change Trip View
* **ID**: `TASK-007`
* **Fix add trip text** If user has past trips, the button for new trip should just say "Add a TripSpace"
* When editing a trip, you shouldn't have the status first, it should just go to edit. 
* You need to be able to click the location and have it open on google maps in a new window

### TASK-008: Change Item Form
* **ID**: `TASK-008`
* **Change UI for the form when adding an item** 
* Default should be show more options, not show fewer options. 
* The time should be by hour only (only for stay checkin and checkout)
* For idea start and end are in fewer options, but for confirmed it should be in the main few
* Maybe add cancellation rules?
* For move, stay, and play have the length be duration
* For move you should be able to add like driving directions

### TASK-009: Item View Styling
* **ID**: `TASK-009`
* **Change View for Dimensions in tripspace**
* the item grid should span the webpage to fit it
* You should be able to click it and have a modal with all of the info

### TASK-010: Clean Up User List & Deduplicate User Profiles
* **ID**: `TASK-010`
* **Area / Dimension**: `Auth / User Management`
* **Status**: `To Do`
* **Urgency**: `Medium`
* **Date Added**: 2026-11-15
* **Documents to Update Upon Completion**:
  - [`docs/DATA_MODEL.md`](DATA_MODEL.md) (User Profile schema, superuser / primary admin attributes, handle uniqueness)
  - [`docs/PAGE_OUTLINE.md`](PAGE_OUTLINE.md) (Tripper selection, member management, and demo switcher UX)
  - `core/models.py` / `core/fixtures/seed_data.json` (User models, deduplication migration, and canonical fixture data)
  - [`docs/livingUserStoriesAndAcceptanceCriteria.md`](livingUserStoriesAndAcceptanceCriteria.md) (Acceptance criteria for user profile deduplication and canonical attribution)
* **Context**:
  The user list across the application (in database fixtures, demo user switcher, and trip member assignment dropdowns) contains redundant names and duplicate profiles. Furthermore, there is ambiguity about how the primary traveler/creator identity is handled across trips.
* **Objective**:
  Audit, clean up, and deduplicate the user list so that no redundant names or duplicate accounts exist. Establish a clean and intuitive attribution model where "leila" is unambiguously recognized as the primary user/superuser.
* **User Notes & Considerations**:
  - *Redundant Names Removal*: Clean up the user list across the system to eliminate duplicate or redundant traveler names.
  - *Superuser / Primary User Attribution*: Explore having the system recognize that `@leila` is always "me" (the primary app owner/admin) and attribute actions/ownership to a superuser of sorts.
  - *Design Questions to Resolve*:
    - Should `@leila` be flagged with a native `is_superuser` or `is_primary_admin` attribute on `UserProfile`?
    - How should the demo switcher and session default to `@leila` when logging in or creating trips?
    - How should seed trip imports map external `@leila` mentions directly to this canonical superuser account without generating orphan profiles?
* **Scope & Implementation Notes**:
  1. **User List Audit & Deduplication**:
     - Inspect `UserProfile` database records, `core/fixtures/seed_data.json`, and `TripMember` associations.
     - Identify and merge or remove duplicate user profiles and redundant placeholder accounts.
  2. **Canonical Superuser Recognition**:
     - Implement a reliable mechanism recognizing `@leila` as the primary user / superuser.
     - Ensure all newly created or imported TripSpaces attribute ownership directly to this canonical user.
  3. **UI Dropdowns & Member Picker Sanitation**:
     - Ensure the Trippers bar, member invitation modals, and demo switchers only list unique, canonical users.
     - Add guardrails preventing the same user from appearing multiple times in member pickers.
  4. **Fixture & Migration Maintenance**:
     - Update `core/fixtures/seed_data.json` and `core/management/commands/seed_data.py` to maintain a clean, deduplicated baseline.

---

### TASK-011: Audit & Correct Transit Mode and Dimension Classification Heuristics
* **ID**: `TASK-011`
* **Area / Dimension**: `Data / Seed Ingestion`
* **Status**: `Complete`
* **Urgency**: `High`
* **Date Added**: 2026-11-15
* **Documents to Update Upon Completion**: `core/management/commands/import_seed_trips.py`, `docs/seed-trips/*.md`, `core/fixtures/seed_data.json`
* **Context**:
  Move items titled "Drive to Joshua Tree" and other driving legs were erroneously categorized as `Mode: Planes` and given the timeline subtitle `Planes (Arriving to Trip)`.
* **Root Cause**:
  In `import_seed_trips.py`, unanchored substring matching on airline flight codes (specifically `'ua '` for United Airlines) matched substrings in words like `"Joshua "`. Additionally, airport code tokens like `'las'`, `'san'`, and `'cta'` matched words like "Las Vegas", "San Diego", and "Catania", misclassifying road and bus transit as `Planes`. Naive substring checks also misclassified food items containing `'bar'` (e.g. barbecue) as `Drink`.
* **Resolution**:
  1. Replaced unanchored substring searches with regex word boundaries (`\b`) and title-first ground-truth validation across Move, Taste, and Play dimensions.
  2. Added parsing for `Booking Link` across Move, Stay, Taste, and Play elements so links are never dropped during markdown sync.
  3. Corrected misclassified Move legs across `21-10-JT.md`, `22-01-JT.md`, `21-07-Flame.md`, `21-12-NYE.md`, `26-09-Malticilia.md`, and `Pre-TG-Trip.md`.
  4. Corrected misclassified Taste and Play items across `21-10-JT.md`, `22-01-JT.md`, `21-07-Flame.md`, `21-12-NYE.md`, `26-10-Halloween-Staycation.md`, and `26-10-Iceland.md`.
  5. Re-seeded and synchronized `core/fixtures/seed_data.json`. Verified all 100 tests pass cleanly.

---

### TASK-012: Guide Undecided Trip Creators to Potential Trips
* **ID**: `TASK-012`
* **Area / Dimension**: `UI / Trip Creation`
* **Status**: `To Do`
* **Urgency**: `Medium`
* **Date Added**: 2026-12-04
* **Documents to Update Upon Completion**:
  - [`docs/PAGE_OUTLINE.md`](PAGE_OUTLINE.md) (Update Create TripSpace modal guidance and link to Potential Trips)
  - [`docs/livingUserStoriesAndAcceptanceCriteria.md`](livingUserStoriesAndAcceptanceCriteria.md) (Add acceptance criteria for guiding undecided trip creators to Potential Trips)
  - `templates/base.html` (Add helper note and link/action inside `#createTripModal`)
* **Context**:
  When creating a TripSpace (`#createTripModal` in `templates/base.html`), `Destination Location` is required and users select dates/time granularity. Users who have not yet decided on a place or dates should use the Potential Trips workflow instead, where place and dates are optional and can be brainstormed or polled before converting into a TripSpace.
* **Objective**:
  Add a clear note in the trip creation flow informing users that if they do not know the place or dates yet, they should create a **Potential Trip** instead (with a direct link/action to start one).
* **Scope & Implementation Notes**:
  1. **Helper Note in Create Trip Modal**: Display a brief, visible callout or helper note in `#createTripModal` explaining that trips without a decided location or dates should be created as a Potential Trip.
  2. **Direct Navigation / Switch**: Include a direct link or button to the Potential Trips creation flow (`core:potential_trips_list` / `core:create_potential_trip`) so users can switch seamlessly without losing momentum.

