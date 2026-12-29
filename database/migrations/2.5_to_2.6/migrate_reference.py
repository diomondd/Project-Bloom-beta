#!/usr/bin/env python3
"""Reference migration harness for Project Bloom 2.5 logical model -> 2.6 Draft 0.6 (TIME-001).

IMPORTANT: 2.5 specification defines a logical model, not a physical SQLite/Drift DDL.
This harness therefore validates a documented reference fixture only. It refuses to
claim compatibility with a real installed DB until its generated Drift schema is supplied.
"""
from __future__ import annotations
import argparse, hashlib, json, os, re, sqlite3, sys, tempfile
from pathlib import Path
from datetime import datetime, timezone

BASE = Path(__file__).resolve().parent
TARGET_DDL = BASE.parents[1] / "schema" / "Project_Bloom_DB_Schema_2_6_Draft_0_6.sql"
NOW = 1_798_500_000_000  # deterministic fixture timestamp (ms UTC)
UTC_FALLBACK = "Etc/UTC"

LEGACY_FIXTURE_DDL = r'''
PRAGMA foreign_keys=ON;
CREATE TABLE UserProfile(id TEXT PRIMARY KEY, displayName TEXT, createdAt INTEGER, timezone TEXT, locale TEXT, preferencesJson TEXT, analyticsConsent INTEGER, onboardingStatus TEXT);
CREATE TABLE Pet(id TEXT PRIMARY KEY, name TEXT, species TEXT, appearanceConfigJson TEXT, level INTEGER, experience INTEGER, trust INTEGER, mood TEXT, createdAt INTEGER, updatedAt INTEGER);
CREATE TABLE Habit(id TEXT PRIMARY KEY, title TEXT, category TEXT, description TEXT, scheduleJson TEXT, reminderEnabled INTEGER, reminderTime TEXT, isActive INTEGER, createdAt INTEGER, updatedAt INTEGER, archivedAt INTEGER);
CREATE TABLE HabitCompletion(id TEXT PRIMARY KEY, habitId TEXT, completedAt INTEGER, occurredAtUtc INTEGER, localDate TEXT, timezoneSnapshot TEXT, dayKey TEXT, periodKey TEXT, status TEXT, createdAt INTEGER, updatedAt INTEGER);
CREATE TABLE Task(id TEXT PRIMARY KEY, title TEXT, description TEXT, category TEXT, dueAt INTEGER, reminderEnabled INTEGER, reminderAt INTEGER, status TEXT, createdAt INTEGER, updatedAt INTEGER, completedAt INTEGER, archivedAt INTEGER);
CREATE TABLE TaskCompletion(id TEXT PRIMARY KEY, taskId TEXT, completedAt INTEGER, occurredAtUtc INTEGER, localDate TEXT, timezoneSnapshot TEXT, dayKey TEXT, status TEXT, createdAt INTEGER);
CREATE TABLE Goal(id TEXT PRIMARY KEY, title TEXT, goalType TEXT, periodType TEXT, targetValue INTEGER, unit TEXT, startAt INTEGER, endAt INTEGER, progressRuleJson TEXT, isActive INTEGER, createdAt INTEGER);
CREATE TABLE Achievement(id TEXT PRIMARY KEY, achievementKey TEXT, title TEXT, description TEXT, conditionJson TEXT, rewardConfigJson TEXT, isActive INTEGER);
CREATE TABLE UserAchievement(id TEXT PRIMARY KEY, achievementId TEXT, unlockedAt INTEGER, progressValue INTEGER, isClaimed INTEGER);
CREATE TABLE ActivitySource(id TEXT PRIMARY KEY, provider TEXT, platform TEXT, connectionStatus TEXT, grantedPermissionsJson TEXT, lastSyncAt INTEGER, createdAt INTEGER, updatedAt INTEGER);
CREATE TABLE ActivityRecord(id TEXT PRIMARY KEY, sourceId TEXT, externalId TEXT, originPackageName TEXT, activityType TEXT, startAt INTEGER, endAt INTEGER, durationSeconds INTEGER, steps INTEGER, distanceMeters INTEGER, energyKcal INTEGER, metadataJson TEXT, importedAt INTEGER, updatedAt INTEGER);
CREATE TABLE DailyActivity(id TEXT PRIMARY KEY, localDate TEXT, timezone TEXT, steps INTEGER, distanceMeters INTEGER, activeMinutes INTEGER, energyKcal INTEGER, sourceSummaryJson TEXT, calculatedAt INTEGER, calculationVersion INTEGER);
CREATE TABLE CurrencyTransaction(id TEXT PRIMARY KEY, sourceType TEXT, sourceId TEXT, idempotencyKey TEXT, currency TEXT, amount INTEGER, reason TEXT, createdAt INTEGER, occurredAtUtc INTEGER, localDate TEXT, timezoneSnapshot TEXT, dayKey TEXT, configVersion INTEGER);
CREATE TABLE Purchase(id TEXT PRIMARY KEY, catalogItemId TEXT, quantity INTEGER, unitPrice INTEGER, totalPrice INTEGER, currency TEXT, createdAt INTEGER, idempotencyKey TEXT, currencyTransactionId TEXT);
CREATE TABLE ItemInstance(id TEXT PRIMARY KEY, catalogItemId TEXT, acquiredAt INTEGER, acquisitionTransactionId TEXT, state TEXT, createdAt INTEGER, updatedAt INTEGER);
CREATE TABLE Location(id TEXT PRIMARY KEY, type TEXT, title TEXT, isUnlocked INTEGER, unlockedAt INTEGER, configurationJson TEXT);
CREATE TABLE PlacedItem(id TEXT PRIMARY KEY, itemInstanceId TEXT, locationId TEXT, positionX REAL, positionY REAL, rotation REAL, zIndex INTEGER, placedAt INTEGER);
CREATE TABLE CatalogItem(id TEXT PRIMARY KEY, title TEXT, category TEXT, price INTEGER, currency TEXT, assetPath TEXT, placementRulesJson TEXT, interactionRulesJson TEXT, availabilityStage TEXT, isAvailable INTEGER);
CREATE TABLE MoodEntry(id TEXT PRIMARY KEY, mood TEXT, energy INTEGER, note TEXT, createdAt INTEGER, localDate TEXT);
CREATE TABLE OnboardingStep(id TEXT PRIMARY KEY, stepKey TEXT, status TEXT, unlockedAt INTEGER, completedAt INTEGER, skippedAt INTEGER);
CREATE TABLE UserConsent(id TEXT PRIMARY KEY, purposeId TEXT, status TEXT, grantedAt INTEGER, updatedAt INTEGER, consentVersion INTEGER);
CREATE TABLE DataSourcePermission(id TEXT PRIMARY KEY, sourceId TEXT, permissionKey TEXT, status TEXT, checkedAt INTEGER, updatedAt INTEGER);
CREATE TABLE BackupManifest(id TEXT PRIMARY KEY, backupVersion INTEGER, schemaVersion INTEGER, createdAt INTEGER, appVersion TEXT, contentFlagsJson TEXT);
PRAGMA user_version=25;
'''


def _json(value, default=None):
    if value is None:
        return json.dumps(default if default is not None else {}, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, str):
        try:
            json.loads(value)
            return value
        except Exception:
            return json.dumps({"legacyRaw": value}, ensure_ascii=False, separators=(",", ":"))
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _int(value, default=None):
    if value is None or value == "":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()




def _insert_legacy_completion_evidence(dst, profile_id, event_type, target_id, evidence_id, timestamp_ms, timezone_id, source_row):
    """Backfill evidence for a historical fact without asserting trusted UTC provenance."""
    payload = json.dumps({"legacyImport": True, "sourceTable": event_type, "sourceRow": source_row},
                         ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    empty_plan = "[]"
    dst.execute("""INSERT INTO CompletionTimeEvidence(
      id,profileId,eventType,targetEntityId,clientActionId,trustStateAtCapture,evidenceQuality,resolutionStatus,
      observedWallTimeMs,elapsedRealtimeMs,bootCount,bootSessionId,anchorRevision,timezoneSnapshot,
      observedUtcOffsetSeconds,resolvedUtcMs,resolvedUtcOffsetSeconds,sourcePayloadJson,sourcePayloadHash,
      rewardPlanSnapshotJson,rewardPlanHash)
      VALUES(?,?,?,?,?,'LEGACY_IMPORT','LEGACY_UNVERIFIABLE','legacy_materialized',?,0,NULL,NULL,NULL,?,NULL,NULL,NULL,?,?,?,?)""",
      (evidence_id, profile_id, event_type, target_id,
       f"legacy-migration:{event_type}:{evidence_id}", timestamp_ms, timezone_id,
       payload, _sha(payload), empty_plan, _sha(empty_plan)))

def _row_dict(row):
    return dict(row)


def _table_exists(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _project_pet_experience_from_ledger(db, profile_id):
    """Synchronize the derived Pet XP cache with the authoritative XP ledger."""
    xp = db.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM RewardGrant "
        "WHERE profileId=? AND rewardType='xp'",
        (profile_id,),
    ).fetchone()[0]
    if xp < 0:
        raise ValueError(f"XP ledger would become negative for profile {profile_id}: {xp}")
    db.execute(
        "UPDATE Pet SET experience=? WHERE profileId=?",
        (xp, profile_id),
    )
    projected = db.execute(
        "SELECT experience FROM Pet WHERE profileId=?",
        (profile_id,),
    ).fetchone()
    if projected is None or projected[0] != xp:
        raise AssertionError(f"Pet XP projection mismatch: expected={xp}, actual={projected}")
    return xp


def _columns(db, table):
    return {r[1] for r in db.execute(f'PRAGMA table_info("{table}")')}


def _rows(db, table):
    return [_row_dict(r) for r in db.execute(f'SELECT * FROM "{table}"')]


def create_reference_fixture(path: str | Path, pet_experience: int = 420):
    db = sqlite3.connect(path)
    db.executescript(LEGACY_FIXTURE_DDL)
    db.execute("INSERT INTO UserProfile VALUES(?,?,?,?,?,?,?,?)", (
        "legacy-profile-1", "Bloom user", 1_700_000_000_000, "Europe/Helsinki", "ru",
        '{"theme":"dark"}', 1, "completed"))
    db.execute("INSERT INTO Pet VALUES(?,?,?,?,?,?,?,?,?,?)", (
        "pet-1", "Bloom", "maine_coon", '{"coat":"gray_brown"}', 4, pet_experience, 35, "joy",
        1_700_000_000_000, 1_700_500_000_000))
    db.execute("INSERT INTO Habit VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
        "habit-1", "Read", "learning", None, '{"days":[1,3,5]}', 1, "08:30", 1,
        1_700_000_000_000, 1_700_500_000_000, None))
    db.execute("INSERT INTO HabitCompletion VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
        "hc-1", "habit-1", 1_700_100_000_000, 1_700_100_000_000, "2023-11-15",
        "Europe/Helsinki", "2023-11-15", "2023-W46", "completed", 1_700_100_000_000,
        1_700_100_000_000))
    db.execute("INSERT INTO Task VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (
        "task-1", "Water plants", None, "home", None, 0, None, "completed",
        1_700_000_000_000, 1_700_300_000_000, 1_700_200_000_000, None))
    db.execute("INSERT INTO TaskCompletion VALUES(?,?,?,?,?,?,?,?,?)", (
        "tc-1", "task-1", 1_700_200_000_000, 1_700_200_000_000, "2023-11-16",
        "Europe/Helsinki", "2023-11-16", "completed", 1_700_200_000_000))
    db.execute("INSERT INTO Goal VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
        "goal-1", "Read 5 days", "habit_count", "week", 5, "days", 1_700_000_000_000,
        1_706_000_000_000, '{"source":"habit_completion"}', 1, 1_700_000_000_000))
    db.execute("INSERT INTO Achievement VALUES(?,?,?,?,?,?,?)", (
        "ach-1", "first_habit", "First habit", "Complete one habit", '{"count":1}',
        '{"xp":10}', 1))
    db.execute("INSERT INTO UserAchievement VALUES(?,?,?,?,?)", (
        "ua-1", "ach-1", 1_700_200_000_000, 1, 1))
    db.execute("INSERT INTO CurrencyTransaction VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        "ct-legacy-1", "habit_completion", "hc-1", "legacy-coin-1", "bloom_coins", 5,
        "habit reward", 1_700_100_000_000, 1_700_100_000_000, "2023-11-15",
        "Europe/Helsinki", "2023-11-15", 3))
    db.execute("INSERT INTO CurrencyTransaction VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        "ct-legacy-2", "unknown_future_source", None, "legacy-coin-2", "bloom_coins", 0,
        "legacy adjustment", 1_700_300_000_000, 1_700_300_000_000, None, None, None, None))
    db.execute("INSERT INTO CatalogItem VALUES(?,?,?,?,?,?,?,?,?,?)", (
        "bed-1", "Bed", "furniture", 100, "bloom_coins", "assets/bed.png", "{}", "{}", "android_1", 1))
    db.execute("INSERT INTO CurrencyTransaction VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        "ct-purchase-1", "store_purchase", "purchase-1", "legacy-purchase-coin-1", "bloom_coins", -2,
        "store purchase", 1_700_200_000_000, 1_700_200_000_000, "2023-11-16",
        "Europe/Helsinki", "2023-11-16", 3))
    db.execute("INSERT INTO Purchase VALUES(?,?,?,?,?,?,?,?,?)", (
        "purchase-1", "bed-1", 1, 2, 2, "bloom_coins", 1_700_200_000_000, "purchase-idem-1", "ct-purchase-1"))
    db.execute("INSERT INTO ItemInstance VALUES(?,?,?,?,?,?,?)", (
        "item-1", "bed-1", 1_700_200_000_000, "ct-legacy-1", "placed", 1_700_200_000_000,
        1_700_200_000_000))
    db.execute("INSERT INTO Location VALUES(?,?,?,?,?,?)", (
        "loc-1", "home", "Home", 1, 1_700_000_000_000, '{}'))
    db.execute("INSERT INTO PlacedItem VALUES(?,?,?,?,?,?,?,?)", (
        "placed-1", "item-1", "loc-1", 0.4, 0.6, 0.0, 1, 1_700_200_000_000))
    db.execute("INSERT INTO ActivitySource VALUES(?,?,?,?,?,?,?,?)", (
        "activity-source-1", "health_connect", "android", "connected", '["steps"]',
        1_700_300_000_000, 1_700_000_000_000, 1_700_300_000_000))
    db.execute("INSERT INTO ActivityRecord VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
        "activity-1", "activity-source-1", "external-1", "com.example.health", "walking",
        1_700_100_000_000, 1_700_130_000_000, 1800, 2500, 1800, 100, '{}',
        1_700_140_000_000, 1_700_140_000_000))
    db.execute("INSERT INTO DailyActivity VALUES(?,?,?,?,?,?,?,?,?,?)", (
        "daily-1", "2023-11-15", "Europe/Helsinki", 2500, 1800, 30, 100, '{}',
        1_700_140_000_000, 1))
    db.execute("INSERT INTO MoodEntry VALUES(?,?,?,?,?,?)", (
        "mood-1", "good", 4, "A calm day", 1_700_200_000_000, "2023-11-16"))
    db.execute("INSERT INTO OnboardingStep VALUES(?,?,?,?,?,?)", (
        "onb-1", "pet_name", "completed", 1_700_000_000_000, 1_700_000_000_000, None))
    db.execute("INSERT INTO UserConsent VALUES(?,?,?,?,?,?)", (
        "consent-1", "analytics", "granted", 1_700_000_000_000, 1_700_000_000_000, 1))
    db.execute("INSERT INTO DataSourcePermission VALUES(?,?,?,?,?,?)", (
        "permission-1", "activity-source-1", "steps", "granted", 1_700_000_000_000, 1_700_000_000_000))
    db.execute("INSERT INTO BackupManifest VALUES(?,?,?,?,?,?)", (
        "backup-1", 1, 25, 1_700_400_000_000, "2.5.0", '{"profile":true}'))
    db.commit(); db.close()


def _parse_schema_statements(sql):
    """Split DDL into executable statements, separating triggers for post-backfill install."""
    out, triggers, buf = [], [], ""
    for line in sql.splitlines(True):
        buf += line
        if sqlite3.complete_statement(buf):
            stmt = buf.strip()
            buf = ""
            if not stmt:
                continue
            up = stmt.upper()
            if up.startswith("PRAGMA FOREIGN_KEYS") or up.startswith("PRAGMA USER_VERSION") or up in ("BEGIN IMMEDIATE;", "COMMIT;"):
                continue
            if re.search(r"\bCREATE\s+TRIGGER\b", up):
                triggers.append(stmt)
            elif re.search(r"\bCREATE\s+(?:UNIQUE\s+)?(?:TABLE|INDEX)\b", up):
                out.append(stmt)
    if buf.strip():
        raise RuntimeError("Incomplete statement while parsing target DDL")
    return out, triggers


def _finding(db, pid, ftype, severity, key, details, at=NOW):
    db.execute("""INSERT INTO IntegrityFinding
      (id,profileId,findingType,severity,dedupeKey,detailsJson,status,occurrenceCount,firstSeenAtUtc,lastSeenAtUtc)
      VALUES(?,?,?,?,?,?,'open',1,?,?)""",
      ("finding-" + _sha(pid + key)[:24], pid, ftype, severity, key,
       json.dumps(details, ensure_ascii=False, sort_keys=True, separators=(",", ":")), at, at))


def _preflight_source(src):
    version = src.execute("PRAGMA user_version").fetchone()[0]
    if version != 25:
        raise ValueError(f"Expected source user_version=25, got {version}; refusing migration")
    # This harness accepts only its own reference fixture column layout. It must not be
    # mistaken for a generic adapter to an unknown physical Drift schema.
    reference = sqlite3.connect(":memory:")
    reference.executescript(LEGACY_FIXTURE_DDL)
    expected_tables = {r[0] for r in reference.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    source_tables = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    if source_tables != expected_tables:
        reference.close()
        raise ValueError(f"Source table set does not match reference fixture; missing={sorted(expected_tables-source_tables)}, extra={sorted(source_tables-expected_tables)}")
    for table in sorted(expected_tables):
        expected_columns = [r[1] for r in reference.execute(f'PRAGMA table_info("{table}")')]
        actual_columns = [r[1] for r in src.execute(f'PRAGMA table_info("{table}")')]
        if actual_columns != expected_columns:
            reference.close()
            raise ValueError(f"Source {table} column layout differs from reference fixture: expected={expected_columns}, actual={actual_columns}")
    reference.close()
    profiles = _rows(src, "UserProfile")
    if len(profiles) != 1:
        raise ValueError(f"Expected exactly one legacy profile, found {len(profiles)}; manual review required")
    return profiles[0]


def migrate_reference_v25_to_v26(source_path: str | Path, destination_path: str | Path, fail_after_backfill=False):
    source_path, destination_path = Path(source_path), Path(destination_path)
    if destination_path.exists():
        raise FileExistsError(f"Destination already exists: {destination_path}; migration never overwrites source/target")
    src = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    try:
        profile = _preflight_source(src)
        pid = str(profile["id"])
        source_rows_before = {t: src.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                              for t in ("UserProfile", "Pet", "Habit", "HabitCompletion", "CurrencyTransaction", "ItemInstance")
                              if _table_exists(src, t)}
        target_sql = TARGET_DDL.read_text(encoding="utf-8")
        schema_statements, trigger_statements = _parse_schema_statements(target_sql)
        dst = sqlite3.connect(destination_path)
        dst.row_factory = sqlite3.Row
        dst.execute("PRAGMA foreign_keys=ON")
        try:
            for stmt in schema_statements:
                dst.execute(stmt)
            dst.execute("BEGIN IMMEDIATE")
            created = _int(profile.get("createdAt"), NOW)
            created = max(0, created if created is not None else NOW)
            updated = _int(profile.get("updatedAt"), created) if "updatedAt" in profile.keys() else created
            updated = max(created, updated if updated is not None else created)
            display = (profile.get("displayName") or "Legacy user").strip() or "Legacy user"
            if display != profile.get("displayName"):
                _finding(dst, pid, "legacy_profile_display_name_normalized", "warning", "profile-name", {"original": profile.get("displayName"), "stored": display}, created)
            prefs = _json(profile.get("preferencesJson"), {}) if "preferencesJson" in profile.keys() else "{}"
            onboarding = profile.get("onboardingStatus") if profile.get("onboardingStatus") in ("not_started", "in_progress", "completed", "skipped") else "in_progress"
            tz = profile.get("timezone") if "timezone" in profile.keys() else None
            dst.execute("""INSERT INTO UserProfile
              (id,displayName,createdAtUtc,updatedAtUtc,locale,lastObservedDeviceTimezone,preferencesJson,onboardingStatus)
              VALUES(?,?,?,?,?,?,?,?)""", (pid, display, created, updated,
              profile.get("locale") if "locale" in profile.keys() and profile.get("locale") else "ru",
              tz, prefs, onboarding))
            if "analyticsConsent" in profile.keys() and profile.get("analyticsConsent"):
                _finding(dst, pid, "legacy_consent_requires_reconsent", "warning", "legacy-analytics-consent",
                         {"legacyAnalyticsConsent": profile.get("analyticsConsent"), "action": "do_not_transfer_as_active_consent"}, created)

            # Pet XP is preserved as an explicit migration correction, not a fabricated gameplay reward.
            pets = _rows(src, "Pet") if _table_exists(src, "Pet") else []
            if len(pets) > 1:
                raise ValueError("2.5 logical model expects one Pet; multiple rows require manual reconciliation")
            pet_xp = 0
            if pets:
                pet = pets[0]
                pet_xp = _int(pet.get("experience"), 0)
                if pet_xp is None or pet_xp < 0:
                    raise ValueError(f"Invalid legacy Pet.experience={pet.get('experience')}; refusing to discard XP")
                pcreated = _int(pet.get("createdAt"), created) or created
                pupdated = max(pcreated, _int(pet.get("updatedAt"), pcreated) or pcreated)
                dst.execute("""INSERT INTO Pet(id,profileId,name,species,appearanceConfigJson,level,experience,trust,mood,createdAtUtc,updatedAtUtc)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (pet["id"], pid, (pet.get("name") or "Bloom")[:40], pet.get("species") or "maine_coon",
                  _json(pet.get("appearanceConfigJson"), {}), max(1, _int(pet.get("level"), 1) or 1), 0,
                  min(100, max(0, _int(pet.get("trust"), 0) or 0)), pet.get("mood") if pet.get("mood") in ("neutral","joy","curiosity","sleepy","support") else "neutral",
                  pcreated, pupdated))
                if pet_xp > 0:
                    correction_id = "legacy-xp-correction-" + _sha(pid)[:16]
                    dst.execute("""INSERT INTO SystemCorrection(id,profileId,correctionType,reasonCode,relatedEntityType,relatedEntityId,createdAtUtc,detailsJson)
                      VALUES(?,?, 'xp','legacy_xp_baseline','Pet',?,?,?)""",
                      (correction_id, pid, pet["id"], pupdated,
                       json.dumps({"source":"2.5 Pet.experience","legacyExperience":pet_xp,"migration":"2.5_to_2.6"}, separators=(",", ":"))))
                    dst.execute("""INSERT INTO RewardGrant
                      (id,profileId,grantBatchId,sourceType,sourceId,componentKey,rewardType,amount,configIntegrityState,rewardConfigVersion,rewardConfigHash,idempotencyKey,status,resultType,createdAtUtc)
                      VALUES(?,?,?,'system_correction',?,'legacy_xp_baseline','xp',?,'legacy_unverifiable',NULL,NULL,?,'granted','xp_aggregate',?)""",
                      ("legacy-xp-grant-" + _sha(pid)[:16], pid, "migration-xp:" + pid, correction_id, pet_xp,
                       "migration-xp-idem:" + pid, pupdated))
                    _finding(dst, pid, "legacy_xp_baseline_created", "info", "legacy-xp-baseline",
                             {"xp": pet_xp, "source": "Pet.experience", "reason": "new schema derives XP cache from RewardGrant"}, pupdated)

            # Habits and an explicitly unresolved, backfilled schedule version.
            habits = _rows(src, "Habit") if _table_exists(src, "Habit") else []
            for h in habits:
                hcreated = _int(h.get("createdAt"), created) or created
                hupdated = max(hcreated, _int(h.get("updatedAt"), hcreated) or hcreated)
                active = 1 if _int(h.get("isActive"), 1) else 0
                archived = _int(h.get("archivedAt"), None)
                if not active and archived is None:
                    archived = hupdated
                if active:
                    archived = None
                reminder_enabled = 1 if _int(h.get("reminderEnabled"), 0) else 0
                reminder_time = h.get("reminderTime")
                if reminder_enabled and (not isinstance(reminder_time, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", reminder_time)):
                    reminder_enabled, reminder_time = 0, None
                    _finding(dst, pid, "legacy_reminder_unresolved", "warning", "reminder:" + h["id"], {"habitId": h["id"], "originalReminderTime": h.get("reminderTime")}, hupdated)
                dst.execute("""INSERT INTO Habit(id,profileId,title,category,description,isActive,archivedAtUtc,reminderEnabled,reminderTime,createdAtUtc,updatedAtUtc)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (h["id"], pid, (h.get("title") or "Untitled")[:120], h.get("category"), h.get("description"),
                  active, archived, reminder_enabled, reminder_time, hcreated, hupdated))
                schedule_id = "legacy-schedule-" + h["id"]
                schedule_tz = tz or UTC_FALLBACK
                dst.execute("""INSERT INTO HabitScheduleHistory(id,profileId,habitId,scheduleVersion,timezoneId,scheduleType,weekdaysMask,legacyScheduleJson,effectiveFromUtc,historyQuality,createdAtUtc)
                  VALUES(?,?,?,1,?,'legacy_unresolved',NULL,?,?, 'backfilled',?)""",
                  (schedule_id, pid, h["id"], schedule_tz, h.get("scheduleJson"), hcreated, hcreated))
                if not tz:
                    _finding(dst, pid, "legacy_timezone_unknown", "warning", "habit-tz:" + h["id"],
                             {"habitId": h["id"], "storedTimezonePlaceholder": UTC_FALLBACK, "scheduleType": "legacy_unresolved"}, hcreated)

            # Preserve canonical completions; date collisions are quarantined instead of collapsed.
            completions = _rows(src, "HabitCompletion") if _table_exists(src, "HabitCompletion") else []
            by_occurrence = {}
            for c in completions:
                by_occurrence.setdefault((c.get("habitId"), c.get("localDate")), []).append(c)
            for (hid, local_date), group in by_occurrence.items():
                if hid not in {h["id"] for h in habits}:
                    for c in group:
                        _finding(dst, pid, "legacy_orphan_habit_completion", "error", "orphan-habit-completion:" + c["id"], c, _int(c.get("createdAt"), NOW) or NOW)
                    continue
                if not local_date or len(group) > 1:
                    for c in group:
                        _finding(dst, pid, "legacy_habit_occurrence_conflict", "error", "habit-occurrence:" + c["id"], c, _int(c.get("createdAt"), NOW) or NOW)
                    continue
                c = group[0]
                occurred = _int(c.get("occurredAtUtc"), None) or _int(c.get("completedAt"), None) or _int(c.get("createdAt"), None)
                completed = _int(c.get("completedAt"), None) or occurred
                if occurred is None or completed is None:
                    _finding(dst, pid, "legacy_completion_missing_timestamp", "error", "completion-time:" + c["id"], c)
                    continue
                status = c.get("status") if c.get("status") in ("completed", "cancelled") else None
                if status is None:
                    _finding(dst, pid, "legacy_completion_unknown_status", "error", "completion-status:" + c["id"], c, completed)
                    continue
                snap_tz = c.get("timezoneSnapshot") or tz or UTC_FALLBACK
                period = c.get("periodKey") or ("legacy:" + c["id"])
                _insert_legacy_completion_evidence(dst, pid, "habit_completion", hid, c["id"], completed, snap_tz, c)
                dst.execute("""INSERT INTO HabitCompletion
                  (id,profileId,habitId,occurrenceKey,localDate,occurredAtUtc,completedAtUtc,timezoneSnapshot,dayKey,periodKey,scheduleVersion,scheduleVersionQuality,status,createdAtUtc,updatedAtUtc)
                  VALUES(?,?,?,?,?,?,?,?,?,?,1,'backfilled',?,?,?)""",
                  (c["id"], pid, hid, local_date, local_date, occurred, completed, snap_tz,
                   c.get("dayKey") or local_date, period, status,
                   _int(c.get("createdAt"), completed) or completed, max(_int(c.get("updatedAt"), completed) or completed, _int(c.get("createdAt"), completed) or completed)))

            # Task rows are migrated as definitions; completion facts are imported separately.
            tasks = _rows(src, "Task") if _table_exists(src, "Task") else []
            for t in tasks:
                tcreated = _int(t.get("createdAt"), created) or created
                tupdated = max(tcreated, _int(t.get("updatedAt"), tcreated) or tcreated)
                archived = _int(t.get("archivedAt"), None)
                status = "archived" if t.get("status") == "archived" or archived is not None else "active"
                if status == "archived" and archived is None: archived = tupdated
                if status == "active": archived = None
                due = _int(t.get("dueAt"), None)
                reminder_at = _int(t.get("reminderAt"), None)
                rem = 1 if _int(t.get("reminderEnabled"), 0) and reminder_at is not None else 0
                dst.execute("""INSERT INTO Task(id,profileId,title,description,category,dueAtUtc,reminderEnabled,reminderAtUtc,status,createdAtUtc,updatedAtUtc,archivedAtUtc)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", (t["id"], pid, (t.get("title") or "Untitled")[:120], t.get("description"), t.get("category"),
                  due, rem, reminder_at if rem else None, status, tcreated, tupdated, archived))
            task_completions = _rows(src, "TaskCompletion") if _table_exists(src, "TaskCompletion") else []
            grouped_tc = {}
            for tc in task_completions: grouped_tc.setdefault(tc.get("taskId"), []).append(tc)
            known_task_ids = {t["id"] for t in tasks}
            for tc in task_completions:
                if tc.get("taskId") not in known_task_ids:
                    _finding(dst, pid, "legacy_orphan_task_completion", "error", "orphan-task-completion:" + tc["id"], tc)
            for t in tasks:
                group = grouped_tc.get(t["id"], [])
                if len(group) > 1:
                    for tc in group: _finding(dst, pid, "legacy_task_completion_conflict", "error", "task-completion:" + tc["id"], tc)
                    continue
                tc = group[0] if group else None
                legacy_completed = t.get("status") == "completed" and _int(t.get("completedAt"), None) is not None
                if tc is None and legacy_completed:
                    tc = {"id": "legacy-task-completion-" + t["id"], "taskId": t["id"], "completedAt": t.get("completedAt"),
                          "occurredAtUtc": t.get("completedAt"), "localDate": None, "timezoneSnapshot": tz or UTC_FALLBACK,
                          "dayKey": None, "status": "completed", "createdAt": t.get("completedAt")}
                if tc is None: continue
                if tc.get("status") not in ("completed", "cancelled"):
                    _finding(dst, pid, "legacy_task_completion_unknown_status", "error", "task-status:" + tc["id"], tc); continue
                stamp = _int(tc.get("completedAt"), None) or _int(tc.get("occurredAtUtc"), None) or _int(tc.get("createdAt"), None)
                if stamp is None:
                    _finding(dst, pid, "legacy_task_completion_missing_timestamp", "error", "task-time:" + tc["id"], tc); continue
                local_date = tc.get("localDate") or datetime.fromtimestamp(stamp/1000, timezone.utc).date().isoformat()
                task_tz = tc.get("timezoneSnapshot") or tz or UTC_FALLBACK
                _insert_legacy_completion_evidence(dst, pid, "task_completion", t["id"], tc["id"], stamp, task_tz, tc)
                dst.execute("""INSERT INTO TaskCompletion(id,profileId,taskId,status,completedAtUtc,localDate,dayKey,timezoneSnapshot,createdAtUtc,updatedAtUtc)
                  VALUES(?,?,?,?,?,?,?,?,?,?)""", (tc["id"], pid, t["id"], tc["status"], stamp, local_date,
                  tc.get("dayKey") or local_date, task_tz,
                  _int(tc.get("createdAt"), stamp) or stamp, _int(tc.get("createdAt"), stamp) or stamp))

            # Goals/achievements: immutable goal completion facts did not exist in 2.5 and are not invented.
            goals = _rows(src, "Goal") if _table_exists(src, "Goal") else []
            for g in goals:
                progress = _json(g.get("progressRuleJson"), {})
                start = _int(g.get("startAt"), created) or created
                end = _int(g.get("endAt"), None)
                raw_period = str(g.get("periodType") or "custom").lower()
                ptype = {"daily":"day", "day":"day", "weekly":"week", "week":"week", "custom":"custom"}.get(raw_period, "custom")
                target = _int(g.get("targetValue"), None)
                if target is None or target < 1 or (end is not None and end <= start):
                    _finding(dst, pid, "legacy_goal_invalid_range", "error", "goal-invalid:" + g["id"], g)
                    continue
                dst.execute("""INSERT INTO Goal(id,profileId,title,goalType,periodType,targetValue,unit,startAtUtc,endAtUtc,progressRuleJson,progressRuleHash,revision,isActive,createdAtUtc,updatedAtUtc)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (g["id"], pid, (g.get("title") or "Untitled")[:120], g.get("goalType") or "legacy",
                  ptype, target, g.get("unit"), start, end if end is None or end > start else None, progress,
                  _sha(progress), 1, 1 if _int(g.get("isActive"), 1) else 0, _int(g.get("createdAt"), start) or start,
                  _int(g.get("createdAt"), start) or start))
            # Achievement is global bundled content in 2.6. Never promote the old definition
            # to a guessed contentConfigVersion. A production adapter may map achievementKey
            # to an already-loaded current bundle; this reference fixture has no such bundle.
            legacy_achievement_rows = _rows(src, "Achievement") if _table_exists(src, "Achievement") else []
            legacy_achievement_map = {a["id"]: a for a in legacy_achievement_rows}
            if _table_exists(src, "UserAchievement"):
                for ua in _rows(src, "UserAchievement"):
                    current = dst.execute("SELECT id FROM Achievement WHERE id=?", (ua.get("achievementId"),)).fetchone()
                    if not current:
                        _finding(dst, pid, "legacy_user_achievement_missing_current_config", "warning", "user-achievement:" + ua["id"],
                                 {"legacyUserAchievement": ua, "legacyAchievementDefinition": legacy_achievement_map.get(ua.get("achievementId")),
                                  "action": "map_by_achievementKey_to_current_bundled_content_before_release"})
                        continue
                    dst.execute("""INSERT INTO UserAchievement(id,profileId,achievementId,unlockedAtUtc,progressValue,isClaimed)
                      VALUES(?,?,?,?,?,?)""", (ua["id"], pid, ua["achievementId"], _int(ua.get("unlockedAt"), created) or created,
                      max(0, _int(ua.get("progressValue"), 0) or 0), 1 if _int(ua.get("isClaimed"), 0) else 0))

            # Currency ledger: preserve every supported Bloom Coins amount. Historical source
            # semantics cannot be proven to a 2.6 RewardGrant, so use sourceType=legacy.
            transactions = _rows(src, "CurrencyTransaction") if _table_exists(src, "CurrencyTransaction") else []
            seen_idem = set()
            for ct in transactions:
                currency = ct.get("currency") or "bloom_coins"
                if currency != "bloom_coins":
                    raise ValueError(f"Unsupported legacy currency {currency!r} in CurrencyTransaction {ct['id']}; manual mapping required")
                amount = _int(ct.get("amount"), None)
                if amount is None: raise ValueError(f"Invalid CurrencyTransaction.amount in {ct['id']}")
                raw_idem = ct.get("idempotencyKey")
                idem = str(raw_idem) if raw_idem else "legacy:" + ct["id"]
                if idem in seen_idem:
                    _finding(dst, pid, "legacy_duplicate_idempotency_key", "error", "ct-idem:" + ct["id"], {"row": ct, "originalIdempotencyKey": idem})
                    idem = "legacy:" + ct["id"]
                seen_idem.add(idem)
                source_id = ct.get("sourceId") or "legacy:" + ct["id"]
                created_at = _int(ct.get("createdAt"), NOW) or NOW
                occurred = _int(ct.get("occurredAtUtc"), created_at) or created_at
                legacy_src = str(ct.get("sourceType")) if ct.get("sourceType") is not None else "<null>"
                reason = str(ct.get("reason") or "legacy_transaction")
                dst.execute("""INSERT INTO CurrencyTransaction(id,profileId,sourceType,sourceId,idempotencyKey,currency,amount,reasonCode,createdAtUtc,occurredAtUtc,localDate,timezoneSnapshot,dayKey,configVersion,legacySourceType)
                  VALUES(?,?,'legacy',?,?,?,?,?,?,?,?,?,?,?,?)""", (ct["id"], pid, source_id, idem, currency, amount, reason[:80], created_at, occurred,
                  ct.get("localDate"), ct.get("timezoneSnapshot"), ct.get("dayKey"), _int(ct.get("configVersion"), None), legacy_src))
            # Old Purchase lacked a proven duplicatePolicyAtPurchase and PurchaseRequest fingerprint.
            # Preserve each raw purchase instead of fabricating those immutable snapshots.
            if _table_exists(src, "Purchase"):
                for purchase in _rows(src, "Purchase"):
                    _finding(dst, pid, "legacy_purchase_policy_unverifiable", "warning", "legacy-purchase:" + purchase["id"],
                             {"legacyPurchase": purchase, "action": "purchase details quarantined; ledger and ItemInstance provenance remain preserved"},
                             _int(purchase.get("createdAt"), NOW) or NOW)

            # Locations and acquired item instances remain profile-owned; unknown catalog provenance is preserved as unsupported.
            locations = _rows(src, "Location") if _table_exists(src, "Location") else []
            allowed_location_types = {"home", "garden", "gym", "other"}
            for loc in locations:
                lcreated = created
                legacy_location_type = loc.get("type") or "home"
                location_type = legacy_location_type if legacy_location_type in allowed_location_types else "other"
                location_config = _json(loc.get("configurationJson"), {})
                if location_type == "other" and legacy_location_type not in allowed_location_types:
                    _finding(dst, pid, "legacy_location_type_unmapped", "warning", "location-type:" + loc["id"],
                             {"locationId": loc["id"], "legacyType": legacy_location_type, "mappedType": "other"}, lcreated)
                dst.execute("""INSERT INTO Location(id,profileId,locationDefinitionKey,type,titleSnapshot,isUnlocked,unlockedAtUtc,configurationJson,createdAtUtc,updatedAtUtc)
                  VALUES(?,?,?,?,?,?,?,?,?,?)""", (loc["id"], pid, "legacy:" + loc["id"], location_type,
                  (loc.get("title") or legacy_location_type or "Legacy location")[:80], 1 if _int(loc.get("isUnlocked"), 0) else 0,
                  _int(loc.get("unlockedAt"), None), location_config, lcreated, lcreated))
            legacy_catalog = {r["id"]: r for r in (_rows(src, "CatalogItem") if _table_exists(src, "CatalogItem") else [])}
            old_items = _rows(src, "ItemInstance") if _table_exists(src, "ItemInstance") else []
            placed_rows = _rows(src, "PlacedItem") if _table_exists(src, "PlacedItem") else []
            placed_by_item = {r.get("itemInstanceId"): r for r in placed_rows}
            currency_ids = {r["id"] for r in transactions}
            for item in old_items:
                cat = legacy_catalog.get(item.get("catalogItemId"), {})
                snap = {"legacyCatalogItemId": item.get("catalogItemId"), "title": cat.get("title"), "category": cat.get("category"),
                        "assetPath": cat.get("assetPath"), "legacyCatalogSnapshot": True}
                acquired = _int(item.get("acquiredAt"), _int(item.get("createdAt"), created)) or created
                state = "placed" if item["id"] in placed_by_item and placed_by_item[item["id"]].get("locationId") in {x["id"] for x in locations} else "unsupported"
                tx_id = item.get("acquisitionTransactionId") if item.get("acquisitionTransactionId") in currency_ids else None
                dst.execute("""INSERT INTO ItemInstance(id,profileId,catalogItemId,catalogItemSnapshotJson,duplicatePolicyAtAcquisition,contentConfigVersionAtAcquisition,uniqueOwnershipKey,acquiredAtUtc,acquisitionTransactionId,state,createdAtUtc,updatedAtUtc)
                  VALUES(?,?,?, ?,NULL,NULL,NULL,?,?,?, ?,?)""", (item["id"], pid, item.get("catalogItemId") or "legacy:unknown-item",
                  json.dumps(snap, ensure_ascii=False, separators=(",", ":")), acquired, tx_id, state,
                  _int(item.get("createdAt"), acquired) or acquired, _int(item.get("updatedAt"), acquired) or acquired))
                _finding(dst, pid, "legacy_item_policy_unverifiable", "info", "legacy-item:" + item["id"],
                         {"itemInstanceId": item["id"], "catalogItemId": item.get("catalogItemId"), "duplicatePolicyAtAcquisition": None,
                          "reason": "2.5 logical model did not define historical duplicate policy/config version"}, acquired)
            valid_location_ids = {x["id"] for x in locations}
            valid_item_ids = {x["id"] for x in old_items}
            for placed in placed_rows:
                if placed.get("itemInstanceId") not in valid_item_ids or placed.get("locationId") not in valid_location_ids:
                    _finding(dst, pid, "legacy_placed_item_orphan", "error", "placed-orphan:" + placed["id"], placed); continue
                dst.execute("""INSERT INTO PlacedItem(id,profileId,itemInstanceId,locationId,positionX,positionY,rotation,zIndex,placedAtUtc)
                  VALUES(?,?,?,?,?,?,?,?,?)""", (placed["id"], pid, placed["itemInstanceId"], placed["locationId"],
                  float(placed.get("positionX") or 0), float(placed.get("positionY") or 0), float(placed.get("rotation") or 0),
                  _int(placed.get("zIndex"), 0) or 0, _int(placed.get("placedAt"), NOW) or NOW))

            # Activity and diary tables are straightforward profile scoping with FK validation.
            if _table_exists(src, "ActivitySource"):
                for a in _rows(src, "ActivitySource"):
                    dst.execute("""INSERT INTO ActivitySource(id,profileId,provider,platform,connectionStatus,grantedPermissionsJson,lastSyncAtUtc,createdAtUtc,updatedAtUtc)
                      VALUES(?,?,?,?,?,'[]',?,?,?)""", (a["id"], pid, a.get("provider") or "legacy", a.get("platform") or "android",
                      "unknown", _int(a.get("lastSyncAt"), None), _int(a.get("createdAt"), created) or created,
                      _int(a.get("updatedAt"), created) or created))
                    if a.get("grantedPermissionsJson") not in (None, "", "[]", "{}"):
                        _finding(dst, pid, "legacy_os_permission_requires_recheck", "warning", "activity-permission:" + a["id"],
                                 {"activitySourceId": a["id"], "legacyPermissionSnapshot": a.get("grantedPermissionsJson"), "action": "reconcile_with_os"})
            source_ids = {r["id"] for r in _rows(src, "ActivitySource")} if _table_exists(src, "ActivitySource") else set()
            if _table_exists(src, "ActivityRecord"):
                for ar in _rows(src, "ActivityRecord"):
                    if ar.get("sourceId") not in source_ids:
                        _finding(dst, pid, "legacy_activity_record_orphan", "error", "activity-orphan:" + ar["id"], ar); continue
                    start = _int(ar.get("startAt"), created) or created
                    end = max(start, _int(ar.get("endAt"), start) or start)
                    dst.execute("""INSERT INTO ActivityRecord(id,profileId,sourceId,externalId,originPackageName,activityType,startAtUtc,endAtUtc,durationSeconds,steps,distanceMeters,energyKcal,metadataJson,importedAtUtc,updatedAtUtc)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (ar["id"], pid, ar["sourceId"], ar.get("externalId"), ar.get("originPackageName"),
                      ar.get("activityType") or "unknown", start, end, ar.get("durationSeconds"), ar.get("steps"), ar.get("distanceMeters"),
                      ar.get("energyKcal"), _json(ar.get("metadataJson"), {}), _int(ar.get("importedAt"), end) or end, _int(ar.get("updatedAt"), end) or end))
            if _table_exists(src, "DailyActivity"):
                for d in _rows(src, "DailyActivity"):
                    dst.execute("""INSERT INTO DailyActivity(id,profileId,localDate,timezoneId,steps,distanceMeters,activeMinutes,energyKcal,sourceSummaryJson,calculatedAtUtc,calculationVersion)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (d["id"], pid, d.get("localDate") or "1970-01-01", d.get("timezone") or tz or UTC_FALLBACK,
                      max(0, _int(d.get("steps"), 0) or 0), max(0, _int(d.get("distanceMeters"), 0) or 0),
                      max(0, _int(d.get("activeMinutes"), 0) or 0), max(0, _int(d.get("energyKcal"), 0) or 0),
                      _json(d.get("sourceSummaryJson"), {}), _int(d.get("calculatedAt"), created) or created,
                      max(1, _int(d.get("calculationVersion"), 1) or 1)))

            if _table_exists(src, "MoodEntry"):
                for m in _rows(src, "MoodEntry"):
                    energy = _int(m.get("energy"), None)
                    if energy is not None and not 1 <= energy <= 5:
                        _finding(dst, pid, "legacy_mood_energy_out_of_range", "warning", "mood-energy:" + m["id"],
                                 {"moodEntryId": m["id"], "legacyEnergy": m.get("energy"), "action": "store_energy_as_null"},
                                 _int(m.get("createdAt"), created) or created)
                        energy = None
                    dst.execute("INSERT INTO MoodEntry(id,profileId,mood,energy,note,createdAtUtc,localDate) VALUES(?,?,?,?,?,?,?)",
                      (m["id"], pid, m.get("mood") or "neutral", energy, m.get("note"), _int(m.get("createdAt"), created) or created,
                       m.get("localDate") or "1970-01-01"))
            if _table_exists(src, "OnboardingStep"):
                onboarding_map = {"locked": "locked", "unlocked": "available", "available": "available",
                                  "completed": "completed", "skipped": "skipped"}
                for o in _rows(src, "OnboardingStep"):
                    legacy_status = o.get("status")
                    status = onboarding_map.get(legacy_status)
                    if status is None:
                        status = "locked"  # conservative: never manufacture a completed/unlocked state
                        _finding(dst, pid, "legacy_onboarding_status_unknown", "warning", "onboarding-status:" + o["id"],
                                 {"onboardingStepId": o["id"], "legacyStatus": legacy_status, "mappedStatus": status},
                                 _int(o.get("unlockedAt"), created) or created)
                    dst.execute("INSERT INTO OnboardingStep(id,profileId,stepKey,status,unlockedAtUtc,completedAtUtc,skippedAtUtc) VALUES(?,?,?,?,?,?,?)",
                      (o["id"], pid, o.get("stepKey") or o["id"], status, _int(o.get("unlockedAt"), None),
                       _int(o.get("completedAt"), None), _int(o.get("skippedAt"), None)))
            if _table_exists(src, "UserConsent"):
                for c in _rows(src, "UserConsent"):
                    _finding(dst, pid, "legacy_consent_document_unverifiable", "warning", "consent:" + c["id"],
                             {"legacyConsent": c, "action": "do_not_create_active_consent_without_exact_document_hash"},
                             _int(c.get("updatedAt"), created) or created)
            if _table_exists(src, "DataSourcePermission"):
                for dp in _rows(src, "DataSourcePermission"):
                    _finding(dst, pid, "legacy_data_permission_requires_os_recheck", "warning", "data-permission:" + dp["id"],
                             {"legacyPermission": dp, "action": "reconcile_with_os_before_any_data_access"},
                             _int(dp.get("updatedAt"), created) or created)
            if _table_exists(src, "BackupManifest"):
                for b in _rows(src, "BackupManifest"):
                    dst.execute("""INSERT INTO BackupManifest(id,profileId,backupVersion,schemaVersion,createdAtUtc,appVersion,contentFlagsJson)
                      VALUES(?,?,?,25,?,?,?)""", (b["id"], pid, max(1, _int(b.get("backupVersion"), 1) or 1),
                      _int(b.get("createdAt"), created) or created, b.get("appVersion") or "2.5-legacy", _json(b.get("contentFlagsJson"), {})))

            if fail_after_backfill:
                raise RuntimeError("Injected failure after backfill, before verification/commit")

            # Projection triggers are intentionally installed after legacy backfill.
            # Synchronize the derived cache explicitly before installing them so the
            # migration transaction starts with the same invariant as a normal write.
            if pets:
                _project_pet_experience_from_ledger(dst, pid)

            # Legacy XP projection must exactly equal the new append-only XP component ledger.
            if pets:
                expected_xp = pet_xp
                actual_xp = dst.execute("SELECT COALESCE(SUM(amount),0) FROM RewardGrant WHERE profileId=? AND rewardType='xp'", (pid,)).fetchone()[0]
                if expected_xp != actual_xp:
                    raise AssertionError(f"XP mismatch: legacy={expected_xp}, new ledger={actual_xp}")
                projected_xp = dst.execute("SELECT experience FROM Pet WHERE profileId=?", (pid,)).fetchone()[0]
                if projected_xp != actual_xp:
                    raise AssertionError(f"Pet XP projection mismatch: ledger={actual_xp}, Pet={projected_xp}")
            # Add singleton metadata only after the data model has been populated.
            generation = "migration-" + _sha(pid + ":25:26")[:24]
            dst.execute("INSERT INTO DatabaseMetadata(singletonKey,databaseGeneration,schemaVersion,createdAtUtc) VALUES('database',?,26,?)",
                        (generation, NOW))
            # Install append-only / state / profile guards only after legacy backfill.
            for stmt in trigger_statements:
                dst.execute(stmt)
            fk = dst.execute("PRAGMA foreign_key_check").fetchall()
            if fk:
                raise AssertionError(f"foreign_key_check failed: {[tuple(r) for r in fk[:10]]}")
            integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok": raise AssertionError(f"integrity_check={integrity}")
            old_balance = sum(_int(r["amount"], 0) or 0 for r in transactions if r.get("currency") in (None, "bloom_coins"))
            new_balance = dst.execute("SELECT COALESCE(SUM(amount),0) FROM CurrencyTransaction WHERE profileId=? AND currency='bloom_coins'", (pid,)).fetchone()[0]
            if old_balance != new_balance: raise AssertionError(f"Coin ledger balance mismatch: {old_balance} != {new_balance}")
            dst.execute("PRAGMA user_version=26")
            dst.commit()
            result = {
                "status": "passed", "source_user_version": 25, "target_user_version": dst.execute("PRAGMA user_version").fetchone()[0],
                "profileId": pid, "sourceCounts": source_rows_before,
                "targetCounts": {t: dst.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in
                                  ("UserProfile","Pet","Habit","HabitScheduleHistory","CompletionTimeEvidence","HabitCompletion","Task","TaskCompletion","Goal","GoalCompletion","Achievement","UserAchievement","CurrencyTransaction","RewardGrant","CompletionRewardDecision","ItemInstance","Location","PlacedItem","IntegrityFinding")},
                "legacyCoinBalance": old_balance, "newCoinBalance": new_balance,
                "foreignKeyCheck": "empty", "integrityCheck": integrity,
                "xpLegacy": pet_xp if pets else None,
                "xpNewLedger": dst.execute("SELECT COALESCE(SUM(amount),0) FROM RewardGrant WHERE profileId=? AND rewardType='xp'", (pid,)).fetchone()[0],
                "note": "reference fixture only; not a verified physical 2.5 Drift schema"
            }
            return result
        except Exception:
            dst.rollback()
            dst.close()
            try: destination_path.unlink()
            except FileNotFoundError: pass
            raise
        finally:
            try: dst.close()
            except Exception: pass
    finally:
        src.close()


def run_tests():
    results = []
    with tempfile.TemporaryDirectory(prefix="bloom_migration_") as td:
        root = Path(td)
        src, dst = root / "v25.sqlite", root / "v26.sqlite"
        create_reference_fixture(src)
        before = hashlib.sha256(src.read_bytes()).hexdigest()
        report = migrate_reference_v25_to_v26(src, dst)
        after = hashlib.sha256(src.read_bytes()).hexdigest()
        assert before == after, "source DB changed"
        assert report["target_user_version"] == 26 and report["foreignKeyCheck"] == "empty"
        assert report["legacyCoinBalance"] == report["newCoinBalance"] == 3
        assert report["xpLegacy"] == report["xpNewLedger"] == 420
        out = sqlite3.connect(dst)
        assert out.execute("SELECT sourceType,legacySourceType,sourceId FROM CurrencyTransaction WHERE id='ct-legacy-1'").fetchone() == ("legacy", "habit_completion", "hc-1")
        assert out.execute("SELECT sourceType,sourceId,amount FROM CurrencyTransaction WHERE id='ct-legacy-2'").fetchone() == ("legacy", "legacy:ct-legacy-2", 0)
        assert out.execute("SELECT scheduleType,historyQuality FROM HabitScheduleHistory").fetchone() == ("legacy_unresolved", "backfilled")
        assert out.execute("SELECT status,occurrenceKey,scheduleVersionQuality FROM HabitCompletion").fetchone() == ("completed", "2023-11-15", "backfilled")
        assert out.execute("SELECT id,status FROM TaskCompletion WHERE taskId='task-1'").fetchone() == ("tc-1", "completed")
        assert out.execute("SELECT COUNT(*) FROM ActivityRecord").fetchone()[0] == 1
        assert out.execute("SELECT steps FROM DailyActivity WHERE id='daily-1'").fetchone() == (2500,)
        assert out.execute("SELECT grantedPermissionsJson,connectionStatus FROM ActivitySource WHERE id='activity-source-1'").fetchone() == ('[]', 'unknown')
        assert out.execute("SELECT COUNT(*) FROM IntegrityFinding WHERE findingType='legacy_os_permission_requires_recheck'").fetchone()[0] == 1
        assert out.execute("SELECT COUNT(*) FROM IntegrityFinding WHERE findingType='legacy_data_permission_requires_os_recheck'").fetchone()[0] == 1
        assert out.execute("SELECT state FROM ItemInstance WHERE id='item-1'").fetchone() == ("placed",)
        assert out.execute("SELECT deletionState FROM UserProfile WHERE id='legacy-profile-1'").fetchone() == ("active",)
        assert out.execute("SELECT COUNT(*) FROM IntegrityFinding WHERE findingType='legacy_consent_document_unverifiable'").fetchone()[0] == 1
        assert out.execute("SELECT COUNT(*) FROM Achievement").fetchone()[0] == 0
        assert out.execute("SELECT COUNT(*) FROM UserAchievement").fetchone()[0] == 0
        assert out.execute("SELECT COUNT(*) FROM IntegrityFinding WHERE findingType='legacy_user_achievement_missing_current_config'").fetchone()[0] == 1
        assert out.execute("SELECT COUNT(*) FROM IntegrityFinding WHERE findingType='legacy_purchase_policy_unverifiable'").fetchone()[0] == 1
        assert out.execute("SELECT sourceType,legacySourceType,amount FROM CurrencyTransaction WHERE id='ct-purchase-1'").fetchone() == ('legacy', 'store_purchase', -2)
        purchase_finding = out.execute("SELECT detailsJson FROM IntegrityFinding WHERE findingType='legacy_purchase_policy_unverifiable'").fetchone()[0]
        assert 'purchase-1' in purchase_finding and 'ct-purchase-1' in purchase_finding
        assert out.execute("SELECT COUNT(*) FROM GoalCompletion").fetchone()[0] == 0
        assert out.execute("SELECT experience FROM Pet WHERE profileId='legacy-profile-1'").fetchone()[0] == 420
        out.close()
        reopened = sqlite3.connect(dst)
        assert reopened.execute("SELECT experience FROM Pet WHERE profileId='legacy-profile-1'").fetchone()[0] == 420
        reopened.close()
        try:
            migrate_reference_v25_to_v26(src, dst)
            raise AssertionError("migration rerun unexpectedly overwrote its destination")
        except FileExistsError:
            pass
        rerun_check = sqlite3.connect(dst)
        assert rerun_check.execute("SELECT COUNT(*) FROM RewardGrant WHERE rewardType='xp'").fetchone()[0] == 1
        assert rerun_check.execute("SELECT experience FROM Pet WHERE profileId='legacy-profile-1'").fetchone()[0] == 420
        rerun_check.close()
        results.append("PASS: migration projects Pet.experience from XP ledger; projection survives close/reopen and destination rerun cannot duplicate grants")
        results.append("PASS: reference migration preserves profile, habit occurrence, task completion, coin ledger, item and placement; target integrity/FK checks clean")

        zero_src, zero_dst = root / "zero-xp.sqlite", root / "zero-xp-target.sqlite"
        create_reference_fixture(zero_src, pet_experience=0)
        migrate_reference_v25_to_v26(zero_src, zero_dst)
        zero_db = sqlite3.connect(zero_dst)
        assert zero_db.execute("SELECT experience FROM Pet WHERE profileId='legacy-profile-1'").fetchone()[0] == 0
        assert zero_db.execute("SELECT COALESCE(SUM(amount),0) FROM RewardGrant WHERE rewardType='xp'").fetchone()[0] == 0
        zero_db.close()
        results.append("PASS: zero XP migration keeps both the ledger and Pet.experience at zero")

        projection = sqlite3.connect(":memory:")
        projection.executescript("""
            CREATE TABLE Pet(profileId TEXT PRIMARY KEY, experience INTEGER NOT NULL);
            CREATE TABLE RewardGrant(profileId TEXT NOT NULL, rewardType TEXT NOT NULL, amount INTEGER NOT NULL);
            INSERT INTO Pet VALUES('profile', 0);
            INSERT INTO RewardGrant VALUES('profile', 'xp', 100);
            INSERT INTO RewardGrant VALUES('profile', 'xp', 25);
            INSERT INTO RewardGrant VALUES('profile', 'xp', -10);
        """)
        assert _project_pet_experience_from_ledger(projection, "profile") == 115
        assert projection.execute("SELECT experience FROM Pet WHERE profileId='profile'").fetchone()[0] == 115
        projection.execute("INSERT INTO RewardGrant VALUES('profile', 'xp', -200)")
        try:
            _project_pet_experience_from_ledger(projection, "profile")
            raise AssertionError("negative XP projection was accepted")
        except ValueError as error:
            assert "would become negative" in str(error)
        assert projection.execute("SELECT experience FROM Pet WHERE profileId='profile'").fetchone()[0] == 115
        projection.close()
        results.append("PASS: multiple XP grants and a valid negative correction project to the ledger sum; negative total is rejected without changing Pet.experience")
        results.append("PASS: historical reward/purchase source types without provable 2.6 RewardGrant/PurchaseRequest linkage -> legacy; original sourceType preserved; missing sourceId gets stable legacy:{id}; zero amount retained")
        results.append("PASS: old Purchase snapshot is quarantined with original identifiers/amounts when duplicate policy and request fingerprint cannot be proven; matching CT still preserves ledger balance")
        results.append("PASS: unresolved historical schedule is preserved as legacy_unresolved/backfilled; no periodKey-derived occurrence")
        results.append("PASS: consent is not promoted to active consent without exact document hash; migration finding created")
        results.append("PASS: global achievement definitions are not assigned a guessed contentConfigVersion; unmatched user unlock is preserved with legacy definition in IntegrityFinding")
        results.append("PASS: no GoalCompletion is fabricated from legacy goal progress")
        results.append("PASS: activity records and daily aggregates migrate; old OS permissions are cleared and flagged for recheck")
        results.append("PASS: source DB remains byte-for-byte unchanged; staging output only")

        # Fault injection must leave the source untouched and no partial target artifact.
        fail_dst = root / "failed.sqlite"
        try:
            migrate_reference_v25_to_v26(src, fail_dst, fail_after_backfill=True)
            raise AssertionError("injected failure was not raised")
        except RuntimeError as e:
            assert "Injected failure" in str(e)
        assert not fail_dst.exists()
        assert hashlib.sha256(src.read_bytes()).hexdigest() == before
        results.append("PASS: injected failure rolls back/deletes staging output; source remains byte-for-byte unchanged")

        # Unsupported source version is refused before target creation.
        bad = root / "v24.sqlite"
        create_reference_fixture(bad)
        bdb = sqlite3.connect(bad); bdb.execute("PRAGMA user_version=24"); bdb.commit(); bdb.close()
        bad_dst = root / "bad-target.sqlite"
        try:
            migrate_reference_v25_to_v26(bad, bad_dst)
            raise AssertionError("wrong schema version was accepted")
        except ValueError as e:
            assert "user_version=25" in str(e)
        assert not bad_dst.exists()
        results.append("PASS: unsupported source user_version is rejected before migration")

        # Multi-profile source is refused; 2.5->2.6 plan only authorizes one legacy profile.
        multi = root / "multi.sqlite"
        create_reference_fixture(multi)
        mdb = sqlite3.connect(multi); mdb.execute("INSERT INTO UserProfile VALUES('second','Second',1700000000000,'UTC','en','{}',0,'completed')"); mdb.commit(); mdb.close()
        multi_dst = root / "multi-target.sqlite"
        try:
            migrate_reference_v25_to_v26(multi, multi_dst)
            raise AssertionError("multi-profile source was accepted")
        except ValueError as e:
            assert "exactly one" in str(e)
        assert not multi_dst.exists()
        results.append("PASS: multi-profile source is rejected for manual reconciliation")

        # Source layout deviations are rejected; a document version is not a schema contract.
        altered = root / "altered-layout.sqlite"
        create_reference_fixture(altered)
        adb = sqlite3.connect(altered); adb.execute("ALTER TABLE Habit ADD COLUMN unreviewedField TEXT"); adb.commit(); adb.close()
        altered_dst = root / "altered-layout-target.sqlite"
        try:
            migrate_reference_v25_to_v26(altered, altered_dst)
            raise AssertionError("unreviewed source schema layout was accepted")
        except ValueError as e:
            assert "column layout differs" in str(e)
        assert not altered_dst.exists()
        results.append("PASS: source with an unreviewed column-layout change is rejected before migration")

        # Duplicate idempotency keys are never silently reused in the target ledger.
        duplicate_idem = root / "duplicate-idem.sqlite"
        create_reference_fixture(duplicate_idem)
        idb = sqlite3.connect(duplicate_idem)
        idb.execute("UPDATE CurrencyTransaction SET idempotencyKey='legacy-coin-1' WHERE id='ct-legacy-2'")
        idb.commit(); idb.close()
        duplicate_idem_dst = root / "duplicate-idem-target.sqlite"
        migrate_reference_v25_to_v26(duplicate_idem, duplicate_idem_dst)
        idb = sqlite3.connect(duplicate_idem_dst)
        assert idb.execute("SELECT idempotencyKey FROM CurrencyTransaction WHERE id='ct-legacy-2'").fetchone()[0] == 'legacy:ct-legacy-2'
        assert idb.execute("SELECT COUNT(*) FROM IntegrityFinding WHERE findingType='legacy_duplicate_idempotency_key'").fetchone()[0] == 1
        assert idb.execute("SELECT COALESCE(SUM(amount),0) FROM CurrencyTransaction").fetchone()[0] == 3
        idb.close()
        results.append("PASS: duplicate legacy idempotency key is deterministically re-keyed with original value recorded; ledger balance preserved")

        # Same habit/localDate collision cannot be represented in the v2.6 canonical key.
        duplicate = root / "duplicate.sqlite"
        create_reference_fixture(duplicate)
        ddb = sqlite3.connect(duplicate)
        ddb.execute("INSERT INTO HabitCompletion VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
            "hc-duplicate", "habit-1", 1_700_100_000_100, 1_700_100_000_100, "2023-11-15",
            "Europe/Helsinki", "2023-11-15", "2023-W46", "completed", 1_700_100_000_100, 1_700_100_000_100))
        ddb.commit(); ddb.close()
        duplicate_dst = root / "duplicate-target.sqlite"
        migrate_reference_v25_to_v26(duplicate, duplicate_dst)
        ddb = sqlite3.connect(duplicate_dst)
        assert ddb.execute("SELECT COUNT(*) FROM HabitCompletion").fetchone()[0] == 0
        assert ddb.execute("SELECT COUNT(*) FROM IntegrityFinding WHERE findingType='legacy_habit_occurrence_conflict'").fetchone()[0] == 2
        assert ddb.execute("PRAGMA foreign_key_check").fetchall() == []
        ddb.close()
        results.append("PASS: duplicate habit/localDate rows are quarantined individually; no arbitrary row is silently selected or collapsed")

        # Legacy onboarding 'unlocked' maps to v2.6 'available'; unknown values never become completed.
        onb = root / "onboarding-states.sqlite"
        create_reference_fixture(onb)
        odb = sqlite3.connect(onb)
        odb.execute("UPDATE OnboardingStep SET status='unlocked' WHERE id='onb-1'")
        odb.execute("INSERT INTO OnboardingStep VALUES(?,?,?,?,?,?)", ("onb-unknown", "future_step", "unexpected", None, None, None))
        odb.commit(); odb.close()
        onb_dst = root / "onboarding-states-target.sqlite"
        migrate_reference_v25_to_v26(onb, onb_dst)
        odb = sqlite3.connect(onb_dst)
        assert odb.execute("SELECT status FROM OnboardingStep WHERE id='onb-1'").fetchone()[0] == "available"
        assert odb.execute("SELECT status FROM OnboardingStep WHERE id='onb-unknown'").fetchone()[0] == "locked"
        assert odb.execute("SELECT COUNT(*) FROM IntegrityFinding WHERE findingType='legacy_onboarding_status_unknown'").fetchone()[0] == 1
        odb.close()
        results.append("PASS: legacy onboarding 'unlocked' maps to available; unknown status is conservatively locked and recorded")

        # Unmapped legacy location type, orphan task completion and out-of-range diary energy are not allowed to break or silently corrupt staging.
        anomalies = root / "anomalies.sqlite"
        create_reference_fixture(anomalies)
        xdb = sqlite3.connect(anomalies)
        xdb.execute("UPDATE Location SET type='street' WHERE id='loc-1'")
        xdb.execute("INSERT INTO TaskCompletion VALUES(?,?,?,?,?,?,?,?,?)", ("tc-orphan", "missing-task", 1_700_200_000_000, 1_700_200_000_000, "2023-11-15", "Europe/Helsinki", "2023-11-15", "completed", 1_700_200_000_000))
        xdb.execute("UPDATE MoodEntry SET energy=9 WHERE id='mood-1'")
        xdb.commit(); xdb.close()
        anomalies_dst = root / "anomalies-target.sqlite"
        migrate_reference_v25_to_v26(anomalies, anomalies_dst)
        xdb = sqlite3.connect(anomalies_dst)
        assert xdb.execute("SELECT type FROM Location WHERE id='loc-1'").fetchone()[0] == "other"
        assert xdb.execute("SELECT COUNT(*) FROM IntegrityFinding WHERE findingType='legacy_location_type_unmapped'").fetchone()[0] == 1
        assert xdb.execute("SELECT COUNT(*) FROM TaskCompletion WHERE id='tc-orphan'").fetchone()[0] == 0
        assert xdb.execute("SELECT COUNT(*) FROM IntegrityFinding WHERE findingType='legacy_orphan_task_completion'").fetchone()[0] == 1
        assert xdb.execute("SELECT energy FROM MoodEntry WHERE id='mood-1'").fetchone()[0] is None
        assert xdb.execute("SELECT COUNT(*) FROM IntegrityFinding WHERE findingType='legacy_mood_energy_out_of_range'").fetchone()[0] == 1
        assert xdb.execute("PRAGMA foreign_key_check").fetchall() == []
        xdb.close()
        results.append("PASS: unmapped location type is preserved as other+finding; orphan TaskCompletion is quarantined; invalid mood energy is nulled+recorded")
    return results, report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", help="create a reference v25 SQLite fixture at this path")
    ap.add_argument("--source", help="migrate a v25 reference-shaped DB")
    ap.add_argument("--destination", help="new target DB path; must not exist")
    ap.add_argument("--test", action="store_true", help="run regression tests")
    args = ap.parse_args()
    if args.fixture:
        create_reference_fixture(args.fixture); print(f"Created reference fixture: {args.fixture}")
    if args.test:
        results, report = run_tests()
        for r in results: print(r)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print(f"ALL {len(results)} MIGRATION TESTS PASSED")
    if args.source or args.destination:
        if not (args.source and args.destination): ap.error("--source and --destination must be provided together")
        print(json.dumps(migrate_reference_v25_to_v26(args.source, args.destination), ensure_ascii=False, indent=2))
    if not (args.fixture or args.test or args.source): ap.print_help()

if __name__ == "__main__":
    main()
