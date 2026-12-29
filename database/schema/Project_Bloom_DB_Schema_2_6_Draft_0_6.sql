-- Project Bloom 2.6 Draft 0.6 — TIME-001 temporal evidence integration
-- Canonical SQLite DDL target for Drift schema generation.
-- Tested as ordinary SQLite DDL; SQLCipher/Drift/native binding is a separate prototype gate.
PRAGMA foreign_keys = ON;

BEGIN IMMEDIATE;

CREATE TABLE UserProfile (
  id TEXT PRIMARY KEY NOT NULL,
  displayName TEXT NOT NULL CHECK (length(trim(displayName)) BETWEEN 1 AND 80),
  createdAtUtc INTEGER NOT NULL CHECK (createdAtUtc >= 0),
  updatedAtUtc INTEGER NOT NULL CHECK (updatedAtUtc >= createdAtUtc),
  locale TEXT NOT NULL DEFAULT 'ru' CHECK (length(locale) BETWEEN 2 AND 16),
  lastObservedDeviceTimezone TEXT,
  preferencesJson TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(preferencesJson)),
  onboardingStatus TEXT NOT NULL DEFAULT 'not_started'
    CHECK (onboardingStatus IN ('not_started','in_progress','completed','skipped')),
  userPseudoId TEXT,
  globalRemindersPaused INTEGER NOT NULL DEFAULT 0 CHECK (globalRemindersPaused IN (0,1)),
  quietHoursStart TEXT CHECK (quietHoursStart IS NULL OR (length(quietHoursStart)=5 AND quietHoursStart GLOB '[0-2][0-9]:[0-5][0-9]' AND substr(quietHoursStart,1,2) BETWEEN '00' AND '23')),
  quietHoursEnd TEXT CHECK (quietHoursEnd IS NULL OR (length(quietHoursEnd)=5 AND quietHoursEnd GLOB '[0-2][0-9]:[0-5][0-9]' AND substr(quietHoursEnd,1,2) BETWEEN '00' AND '23')),
  reminderReconcileGeneration INTEGER NOT NULL DEFAULT 0 CHECK (reminderReconcileGeneration >= 0),
  reminderReconciledGeneration INTEGER NOT NULL DEFAULT 0
    CHECK (reminderReconciledGeneration >= 0 AND reminderReconciledGeneration <= reminderReconcileGeneration),
  reconcileLeaseOwner TEXT,
  reconcileLeaseUntilUtc INTEGER,
  deletionState TEXT NOT NULL DEFAULT 'active' CHECK (deletionState IN ('active','deleting')),
  deletionStartedAtUtc INTEGER,
  deletionReason TEXT,
  CHECK ((quietHoursStart IS NULL) = (quietHoursEnd IS NULL))
);

-- One-row database identity used by crash-safe restore and schema verification.
CREATE TABLE DatabaseMetadata (
  singletonKey TEXT PRIMARY KEY NOT NULL CHECK (singletonKey='database'),
  databaseGeneration TEXT NOT NULL,
  restoreId TEXT,
  schemaVersion INTEGER NOT NULL CHECK (schemaVersion >= 1),
  createdAtUtc INTEGER NOT NULL CHECK (createdAtUtc >= 0),
  activePurgeId TEXT,
  purgeProfileId TEXT,
  purgeStartedAtUtc INTEGER,
  purgeDatabaseGeneration TEXT,
  CHECK ((activePurgeId IS NULL AND purgeProfileId IS NULL AND purgeStartedAtUtc IS NULL AND purgeDatabaseGeneration IS NULL) OR
         (activePurgeId IS NOT NULL AND length(activePurgeId)>0 AND purgeProfileId IS NOT NULL AND
          purgeStartedAtUtc IS NOT NULL AND purgeDatabaseGeneration IS NOT NULL))
);
-- App initialization / migration inserts exactly one row and updates PRAGMA user_version.

CREATE TABLE Pet (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  name TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 40),
  species TEXT NOT NULL DEFAULT 'maine_coon',
  appearanceConfigJson TEXT NOT NULL CHECK (json_valid(appearanceConfigJson)),
  level INTEGER NOT NULL DEFAULT 1 CHECK (level >= 1),
  experience INTEGER NOT NULL DEFAULT 0 CHECK (experience >= 0),
  trust INTEGER NOT NULL DEFAULT 0 CHECK (trust BETWEEN 0 AND 100),
  mood TEXT NOT NULL DEFAULT 'neutral' CHECK (mood IN ('neutral','joy','curiosity','sleepy','support')),
  createdAtUtc INTEGER NOT NULL CHECK (createdAtUtc >= 0),
  updatedAtUtc INTEGER NOT NULL CHECK (updatedAtUtc >= createdAtUtc),
  UNIQUE(profileId,id),
  UNIQUE(profileId),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);

CREATE TABLE Habit (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  title TEXT NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 120),
  category TEXT,
  description TEXT,
  isActive INTEGER NOT NULL DEFAULT 1 CHECK (isActive IN (0,1)),
  archivedAtUtc INTEGER,
  reminderEnabled INTEGER NOT NULL DEFAULT 0 CHECK (reminderEnabled IN (0,1)),
  reminderTime TEXT CHECK (reminderTime IS NULL OR (length(reminderTime)=5 AND reminderTime GLOB '[0-2][0-9]:[0-5][0-9]' AND substr(reminderTime,1,2) BETWEEN '00' AND '23')),
  reminderRevision INTEGER NOT NULL DEFAULT 0 CHECK (reminderRevision >= 0),
  latestScheduleVersion INTEGER NOT NULL DEFAULT 1 CHECK (latestScheduleVersion >= 1),
  createdAtUtc INTEGER NOT NULL CHECK (createdAtUtc >= 0),
  updatedAtUtc INTEGER NOT NULL CHECK (updatedAtUtc >= createdAtUtc),
  UNIQUE(profileId,id),
  CHECK ((isActive=1 AND archivedAtUtc IS NULL) OR (isActive=0 AND archivedAtUtc IS NOT NULL)),
  CHECK (reminderEnabled=0 OR reminderTime IS NOT NULL),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);
CREATE INDEX ix_habit_profile_active ON Habit(profileId,isActive,archivedAtUtc);

CREATE TABLE TimezoneTransition (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  fromTimezone TEXT NOT NULL,
  toTimezone TEXT NOT NULL,
  detectedAtUtc INTEGER NOT NULL,
  effectiveFromUtc INTEGER NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pending','applied','superseded')),
  createdAtUtc INTEGER NOT NULL,
  appliedAtUtc INTEGER,
  reason TEXT NOT NULL DEFAULT 'device_timezone_changed',
  UNIQUE(profileId,id),
  CHECK (effectiveFromUtc > detectedAtUtc),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX ux_timezone_transition_pending_profile
  ON TimezoneTransition(profileId) WHERE status='pending';
CREATE INDEX ix_timezone_transition_resolve
  ON TimezoneTransition(profileId,status,effectiveFromUtc);

CREATE TABLE HabitScheduleHistory (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  habitId TEXT NOT NULL,
  scheduleVersion INTEGER NOT NULL CHECK (scheduleVersion >= 1),
  timezoneId TEXT NOT NULL,
  scheduleType TEXT NOT NULL CHECK (scheduleType IN ('daily','selected_weekdays','legacy_unresolved')),
  weekdaysMask INTEGER,
  legacyScheduleJson TEXT,
  effectiveFromUtc INTEGER NOT NULL,
  timezoneTransitionId TEXT,
  historyQuality TEXT NOT NULL DEFAULT 'native' CHECK (historyQuality IN ('native','backfilled')),
  createdAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  UNIQUE(profileId,habitId,scheduleVersion),
  CHECK ((scheduleType='daily' AND weekdaysMask=127) OR
         (scheduleType='selected_weekdays' AND weekdaysMask BETWEEN 1 AND 127) OR
         (scheduleType='legacy_unresolved' AND weekdaysMask IS NULL)),
  FOREIGN KEY (profileId,habitId) REFERENCES Habit(profileId,id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,timezoneTransitionId) REFERENCES TimezoneTransition(profileId,id) ON DELETE RESTRICT
);
CREATE INDEX ix_schedule_resolver
  ON HabitScheduleHistory(profileId,habitId,effectiveFromUtc DESC,scheduleVersion DESC);

-- TIME-001: observed user action and its temporal evidence.
-- pending is a transaction-internal state only; a committed pending row is an integrity finding.
CREATE TABLE CompletionTimeEvidence (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  eventType TEXT NOT NULL CHECK (eventType IN ('habit_completion','task_completion','goal_completion')),
  targetEntityId TEXT NOT NULL,
  clientActionId TEXT NOT NULL CHECK (length(trim(clientActionId)) > 0),
  trustStateAtCapture TEXT NOT NULL CHECK (trustStateAtCapture IN (
    'TRUSTED','TIME_ANOMALY','BOOT_UNVERIFIED','RESTORE_UNVERIFIED','INTEGRITY_LOCKED','LEGACY_IMPORT'
  )),
  evidenceQuality TEXT NOT NULL CHECK (evidenceQuality IN (
    'TRUSTED_ANCHOR_CHAIN','BOOT_STABILITY_ASSUMED','UNVERIFIED_BOOT','UNVERIFIED_RESTORE',
    'UNVERIFIED_STORAGE','UNVERIFIED_INTEGRITY','LEGACY_UNVERIFIABLE'
  )),
  resolutionStatus TEXT NOT NULL CHECK (resolutionStatus IN (
    'pending','materialized','legacy_materialized','unverifiable'
  )),
  observedWallTimeMs INTEGER NOT NULL,
  elapsedRealtimeMs INTEGER NOT NULL CHECK (elapsedRealtimeMs >= 0),
  bootCount INTEGER CHECK (bootCount IS NULL OR bootCount >= 0),
  bootSessionId TEXT,
  anchorRevision INTEGER CHECK (anchorRevision IS NULL OR anchorRevision >= 0),
  timezoneSnapshot TEXT NOT NULL,
  observedUtcOffsetSeconds INTEGER,
  resolvedUtcMs INTEGER,
  resolvedUtcOffsetSeconds INTEGER,
  sourcePayloadJson TEXT NOT NULL CHECK (json_valid(sourcePayloadJson)),
  sourcePayloadHash TEXT NOT NULL CHECK (
    length(sourcePayloadHash)=64 AND sourcePayloadHash NOT GLOB '*[^0-9a-f]*'
  ),
  rewardPlanSnapshotJson TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(rewardPlanSnapshotJson)),
  rewardPlanHash TEXT NOT NULL CHECK (
    length(rewardPlanHash)=64 AND rewardPlanHash NOT GLOB '*[^0-9a-f]*'
  ),
  UNIQUE(profileId,id),
  UNIQUE(profileId,clientActionId),
  CHECK (
    (evidenceQuality='TRUSTED_ANCHOR_CHAIN' AND trustStateAtCapture IN ('TRUSTED','TIME_ANOMALY')
      AND resolvedUtcMs IS NOT NULL AND resolvedUtcOffsetSeconds IS NOT NULL
      AND bootCount IS NOT NULL AND bootSessionId IS NOT NULL AND anchorRevision IS NOT NULL) OR
    (evidenceQuality='BOOT_STABILITY_ASSUMED' AND trustStateAtCapture IN ('TRUSTED','TIME_ANOMALY')
      AND bootCount IS NOT NULL AND bootSessionId IS NOT NULL AND anchorRevision IS NOT NULL
      AND ((resolvedUtcMs IS NOT NULL AND resolvedUtcOffsetSeconds IS NOT NULL) OR
           (resolvedUtcMs IS NULL AND resolvedUtcOffsetSeconds IS NULL))) OR
    (evidenceQuality='UNVERIFIED_BOOT' AND trustStateAtCapture IN ('BOOT_UNVERIFIED','TIME_ANOMALY')
      AND resolvedUtcMs IS NULL AND resolvedUtcOffsetSeconds IS NULL) OR
    (evidenceQuality='UNVERIFIED_RESTORE' AND trustStateAtCapture='RESTORE_UNVERIFIED'
      AND resolvedUtcMs IS NULL AND resolvedUtcOffsetSeconds IS NULL) OR
    (evidenceQuality='UNVERIFIED_STORAGE' AND trustStateAtCapture IN ('TRUSTED','TIME_ANOMALY','BOOT_UNVERIFIED','RESTORE_UNVERIFIED')
      AND resolvedUtcMs IS NULL AND resolvedUtcOffsetSeconds IS NULL) OR
    (evidenceQuality='UNVERIFIED_INTEGRITY' AND trustStateAtCapture='INTEGRITY_LOCKED'
      AND resolvedUtcMs IS NULL AND resolvedUtcOffsetSeconds IS NULL) OR
    (evidenceQuality='LEGACY_UNVERIFIABLE' AND trustStateAtCapture='LEGACY_IMPORT'
      AND resolvedUtcMs IS NULL AND resolvedUtcOffsetSeconds IS NULL)
  ),
  CHECK (
    (resolutionStatus='pending' AND evidenceQuality IN ('TRUSTED_ANCHOR_CHAIN','BOOT_STABILITY_ASSUMED') AND resolvedUtcMs IS NOT NULL) OR
    (resolutionStatus='materialized' AND evidenceQuality IN ('TRUSTED_ANCHOR_CHAIN','BOOT_STABILITY_ASSUMED') AND resolvedUtcMs IS NOT NULL) OR
    (resolutionStatus='legacy_materialized' AND evidenceQuality='LEGACY_UNVERIFIABLE') OR
    (resolutionStatus='unverifiable' AND resolvedUtcMs IS NULL AND
      evidenceQuality IN ('UNVERIFIED_BOOT','UNVERIFIED_RESTORE','UNVERIFIED_STORAGE','UNVERIFIED_INTEGRITY','BOOT_STABILITY_ASSUMED'))
  ),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);
CREATE INDEX ix_completion_evidence_pending_audit
  ON CompletionTimeEvidence(profileId,resolutionStatus,eventType);
CREATE INDEX ix_completion_evidence_target
  ON CompletionTimeEvidence(profileId,eventType,targetEntityId);


CREATE TABLE HabitCompletion (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  habitId TEXT NOT NULL,
  occurrenceKey TEXT NOT NULL,
  localDate TEXT NOT NULL,
  occurredAtUtc INTEGER NOT NULL,
  completedAtUtc INTEGER NOT NULL,
  timezoneSnapshot TEXT NOT NULL,
  dayKey TEXT NOT NULL,
  periodKey TEXT NOT NULL,
  scheduleVersion INTEGER NOT NULL,
  scheduleVersionQuality TEXT NOT NULL DEFAULT 'native' CHECK (scheduleVersionQuality IN ('native','backfilled')),
  status TEXT NOT NULL CHECK (status IN ('completed','cancelled')),
  createdAtUtc INTEGER NOT NULL,
  updatedAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  UNIQUE(profileId,habitId,occurrenceKey),
  CHECK (occurrenceKey = localDate),
  FOREIGN KEY (profileId,habitId) REFERENCES Habit(profileId,id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,habitId,scheduleVersion) REFERENCES HabitScheduleHistory(profileId,habitId,scheduleVersion) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,id) REFERENCES CompletionTimeEvidence(profileId,id) ON DELETE RESTRICT
);
CREATE INDEX ix_habit_completion_period ON HabitCompletion(profileId,habitId,periodKey,status);
CREATE INDEX ix_habit_completion_date ON HabitCompletion(profileId,localDate,status);

CREATE TABLE Task (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  title TEXT NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 120),
  description TEXT,
  category TEXT,
  dueAtUtc INTEGER,
  reminderEnabled INTEGER NOT NULL DEFAULT 0 CHECK (reminderEnabled IN (0,1)),
  reminderAtUtc INTEGER,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived')),
  createdAtUtc INTEGER NOT NULL,
  updatedAtUtc INTEGER NOT NULL,
  archivedAtUtc INTEGER,
  UNIQUE(profileId,id),
  CHECK ((status='active' AND archivedAtUtc IS NULL) OR (status='archived' AND archivedAtUtc IS NOT NULL)),
  CHECK (reminderEnabled=0 OR reminderAtUtc IS NOT NULL),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);

CREATE TABLE TaskCompletion (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  taskId TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('completed','cancelled')),
  completedAtUtc INTEGER NOT NULL,
  localDate TEXT NOT NULL,
  dayKey TEXT NOT NULL,
  timezoneSnapshot TEXT NOT NULL,
  createdAtUtc INTEGER NOT NULL,
  updatedAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  UNIQUE(profileId,taskId),
  FOREIGN KEY (profileId,taskId) REFERENCES Task(profileId,id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,id) REFERENCES CompletionTimeEvidence(profileId,id) ON DELETE RESTRICT
);
CREATE INDEX ix_task_completion_status ON TaskCompletion(profileId,status);

CREATE TABLE Goal (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  title TEXT NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 120),
  goalType TEXT NOT NULL,
  periodType TEXT NOT NULL CHECK (periodType IN ('day','week','custom')),
  targetValue INTEGER NOT NULL CHECK (targetValue > 0),
  unit TEXT,
  startAtUtc INTEGER NOT NULL,
  endAtUtc INTEGER,
  progressRuleJson TEXT NOT NULL CHECK (json_valid(progressRuleJson)),
  progressRuleHash TEXT NOT NULL CHECK (length(progressRuleHash)=64 AND progressRuleHash NOT GLOB '*[^0-9a-f]*'),
  revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
  isActive INTEGER NOT NULL DEFAULT 1 CHECK (isActive IN (0,1)),
  createdAtUtc INTEGER NOT NULL,
  updatedAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  CHECK (endAtUtc IS NULL OR endAtUtc > startAtUtc),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);
CREATE INDEX ix_goal_profile_active ON Goal(profileId,isActive,startAtUtc,endAtUtc);

CREATE TABLE GoalCompletion (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  goalId TEXT NOT NULL,
  periodKey TEXT NOT NULL,
  targetValueSnapshot INTEGER NOT NULL CHECK (targetValueSnapshot > 0),
  achievedProgressSnapshot INTEGER NOT NULL CHECK (achievedProgressSnapshot >= targetValueSnapshot),
  unitSnapshot TEXT,
  periodTypeSnapshot TEXT NOT NULL CHECK (periodTypeSnapshot IN ('day','week','custom')),
  periodStartAtUtcSnapshot INTEGER NOT NULL,
  periodEndAtUtcSnapshot INTEGER NOT NULL,
  timezoneSnapshot TEXT NOT NULL,
  progressRuleJsonSnapshot TEXT NOT NULL CHECK (json_valid(progressRuleJsonSnapshot)),
  progressRuleHashSnapshot TEXT NOT NULL CHECK (length(progressRuleHashSnapshot)=64 AND progressRuleHashSnapshot NOT GLOB '*[^0-9a-f]*'),
  completedAtUtc INTEGER NOT NULL,
  dayKey TEXT NOT NULL,
  createdAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  UNIQUE(profileId,goalId,periodKey),
  CHECK (periodEndAtUtcSnapshot > periodStartAtUtcSnapshot),
  FOREIGN KEY (profileId,goalId) REFERENCES Goal(profileId,id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,id) REFERENCES CompletionTimeEvidence(profileId,id) ON DELETE RESTRICT
);

CREATE TABLE Achievement (
  id TEXT PRIMARY KEY NOT NULL,
  achievementKey TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  description TEXT,
  conditionJson TEXT NOT NULL CHECK (json_valid(conditionJson)),
  rewardConfigJson TEXT NOT NULL CHECK (json_valid(rewardConfigJson)),
  contentConfigVersion INTEGER NOT NULL CHECK (contentConfigVersion >= 1),
  isActive INTEGER NOT NULL DEFAULT 1 CHECK (isActive IN (0,1))
);

CREATE TABLE UserAchievement (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  achievementId TEXT NOT NULL,
  unlockedAtUtc INTEGER NOT NULL,
  progressValue INTEGER NOT NULL DEFAULT 0 CHECK (progressValue >= 0),
  isClaimed INTEGER NOT NULL DEFAULT 0 CHECK (isClaimed IN (0,1)),
  UNIQUE(profileId,id),
  UNIQUE(profileId,achievementId),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT,
  FOREIGN KEY (achievementId) REFERENCES Achievement(id) ON DELETE RESTRICT
);

CREATE TABLE ActivitySource (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  provider TEXT NOT NULL,
  platform TEXT NOT NULL CHECK (platform IN ('android','ios','manual')),
  connectionStatus TEXT NOT NULL CHECK (connectionStatus IN ('connected','disconnected','permission_denied','unknown')),
  grantedPermissionsJson TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(grantedPermissionsJson)),
  lastSyncAtUtc INTEGER,
  createdAtUtc INTEGER NOT NULL,
  updatedAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);

CREATE TABLE ActivityRecord (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  sourceId TEXT NOT NULL,
  externalId TEXT,
  originPackageName TEXT,
  activityType TEXT NOT NULL,
  startAtUtc INTEGER NOT NULL,
  endAtUtc INTEGER NOT NULL,
  durationSeconds INTEGER CHECK (durationSeconds IS NULL OR durationSeconds >= 0),
  steps INTEGER CHECK (steps IS NULL OR steps >= 0),
  distanceMeters INTEGER CHECK (distanceMeters IS NULL OR distanceMeters >= 0),
  energyKcal INTEGER CHECK (energyKcal IS NULL OR energyKcal >= 0),
  metadataJson TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadataJson)),
  importedAtUtc INTEGER NOT NULL,
  updatedAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  CHECK (endAtUtc >= startAtUtc),
  FOREIGN KEY (profileId,sourceId) REFERENCES ActivitySource(profileId,id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX ux_activity_external
  ON ActivityRecord(profileId,sourceId,externalId) WHERE externalId IS NOT NULL;
CREATE INDEX ix_activity_time ON ActivityRecord(profileId,sourceId,startAtUtc,endAtUtc);

CREATE TABLE DailyActivity (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  localDate TEXT NOT NULL,
  timezoneId TEXT NOT NULL,
  steps INTEGER NOT NULL DEFAULT 0 CHECK (steps >= 0),
  distanceMeters INTEGER NOT NULL DEFAULT 0 CHECK (distanceMeters >= 0),
  activeMinutes INTEGER NOT NULL DEFAULT 0 CHECK (activeMinutes >= 0),
  energyKcal INTEGER NOT NULL DEFAULT 0 CHECK (energyKcal >= 0),
  sourceSummaryJson TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(sourceSummaryJson)),
  calculatedAtUtc INTEGER NOT NULL,
  calculationVersion INTEGER NOT NULL CHECK (calculationVersion >= 1),
  UNIQUE(profileId,id),
  UNIQUE(profileId,localDate,timezoneId),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);

CREATE TABLE CurrencyTransaction (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  sourceType TEXT NOT NULL CHECK (sourceType IN ('reward','purchase','system_correction','legacy')),
  sourceId TEXT NOT NULL CHECK (length(sourceId) > 0),
  idempotencyKey TEXT NOT NULL CHECK (length(idempotencyKey) > 0),
  currency TEXT NOT NULL CHECK (currency IN ('bloom_coins')),
  amount INTEGER NOT NULL CHECK (amount <> 0 OR sourceType='legacy'),
  reasonCode TEXT NOT NULL,
  createdAtUtc INTEGER NOT NULL,
  occurredAtUtc INTEGER NOT NULL,
  localDate TEXT,
  timezoneSnapshot TEXT,
  dayKey TEXT,
  configVersion INTEGER,
  legacySourceType TEXT,
  UNIQUE(profileId,id),
  UNIQUE(profileId,idempotencyKey),
  CHECK ((sourceType='purchase' AND amount < 0) OR
         (sourceType='reward' AND amount > 0) OR
         (sourceType='system_correction' AND amount <> 0) OR
         (sourceType='legacy')),
  CHECK ((sourceType='legacy') OR legacySourceType IS NULL),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);
CREATE INDEX ix_currency_tx_profile_currency_time ON CurrencyTransaction(profileId,currency,createdAtUtc);
CREATE INDEX ix_currency_tx_source ON CurrencyTransaction(profileId,sourceType,sourceId);

CREATE TABLE SystemCorrection (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  correctionType TEXT NOT NULL CHECK (correctionType IN ('coins','xp','data_fix')),
  reasonCode TEXT NOT NULL,
  relatedEntityType TEXT,
  relatedEntityId TEXT,
  createdAtUtc INTEGER NOT NULL,
  createdBy TEXT NOT NULL DEFAULT 'system' CHECK (createdBy='system'),
  detailsJson TEXT CHECK (detailsJson IS NULL OR json_valid(detailsJson)),
  UNIQUE(profileId,id),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);

CREATE TABLE Location (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  locationDefinitionKey TEXT NOT NULL,
  type TEXT NOT NULL CHECK (type IN ('home','garden','gym','other')),
  titleSnapshot TEXT NOT NULL,
  isUnlocked INTEGER NOT NULL DEFAULT 0 CHECK (isUnlocked IN (0,1)),
  unlockedAtUtc INTEGER,
  configurationJson TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(configurationJson)),
  createdAtUtc INTEGER NOT NULL,
  updatedAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  UNIQUE(profileId,locationDefinitionKey),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);

CREATE TABLE RewardGrant (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  grantBatchId TEXT NOT NULL,
  sourceType TEXT NOT NULL CHECK (sourceType IN ('achievement','habit_completion','goal_completion','starter_gift','system_correction')),
  sourceId TEXT NOT NULL,
  achievementKey TEXT,
  componentKey TEXT NOT NULL,
  rewardType TEXT NOT NULL CHECK (rewardType IN ('coins','xp','item','location_unlock')),
  rewardRefId TEXT,
  amount INTEGER,
  configIntegrityState TEXT NOT NULL CHECK (configIntegrityState IN ('valid','legacy_unverifiable')),
  rewardConfigVersion INTEGER,
  rewardConfigHash TEXT,
  idempotencyKey TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('granted','satisfied_existing')),
  resultType TEXT NOT NULL CHECK (resultType IN ('currency_transaction','xp_aggregate','item_instance','location_unlock')),
  currencyTransactionId TEXT,
  locationId TEXT,
  satisfiedByItemInstanceId TEXT,
  createdAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  UNIQUE(profileId,grantBatchId,componentKey),
  UNIQUE(profileId,sourceType,sourceId,componentKey),
  UNIQUE(profileId,idempotencyKey),
  UNIQUE(profileId,currencyTransactionId),
  CHECK ((configIntegrityState='valid' AND rewardConfigVersion IS NOT NULL AND rewardConfigVersion>0 AND
          rewardConfigHash IS NOT NULL AND length(rewardConfigHash)=64 AND rewardConfigHash NOT GLOB '*[^0-9a-f]*') OR
         (configIntegrityState='legacy_unverifiable' AND rewardConfigHash IS NULL AND
          (rewardConfigVersion IS NULL OR rewardConfigVersion>=0))),
  CHECK ((rewardType IN ('item','location_unlock') AND rewardRefId IS NOT NULL) OR (rewardType IN ('coins','xp') AND rewardRefId IS NULL)),
  CHECK ((rewardType='coins' AND amount IS NULL AND resultType='currency_transaction' AND
          currencyTransactionId IS NOT NULL AND locationId IS NULL AND satisfiedByItemInstanceId IS NULL AND status='granted') OR
         (rewardType='xp' AND amount IS NOT NULL AND amount<>0 AND resultType='xp_aggregate' AND
          currencyTransactionId IS NULL AND locationId IS NULL AND satisfiedByItemInstanceId IS NULL AND status='granted' AND
          (amount>0 OR sourceType='system_correction')) OR
         (rewardType='item' AND amount IS NULL AND resultType='item_instance' AND currencyTransactionId IS NULL AND locationId IS NULL AND
          ((status='granted' AND satisfiedByItemInstanceId IS NULL) OR (status='satisfied_existing' AND satisfiedByItemInstanceId IS NOT NULL))) OR
         (rewardType='location_unlock' AND amount IS NULL AND resultType='location_unlock' AND currencyTransactionId IS NULL AND
          locationId IS NOT NULL AND satisfiedByItemInstanceId IS NULL)),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,currencyTransactionId) REFERENCES CurrencyTransaction(profileId,id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED,
  FOREIGN KEY (profileId,locationId) REFERENCES Location(profileId,id) ON DELETE RESTRICT
);
CREATE INDEX ix_reward_grant_source ON RewardGrant(profileId,sourceType,sourceId);

CREATE TABLE CatalogItem (
  id TEXT PRIMARY KEY NOT NULL,
  title TEXT NOT NULL,
  category TEXT NOT NULL,
  price INTEGER NOT NULL CHECK (price >= 0),
  currency TEXT NOT NULL CHECK (currency IN ('bloom_coins')),
  assetPath TEXT,
  placementRulesJson TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(placementRulesJson)),
  interactionRulesJson TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(interactionRulesJson)),
  availabilityStage TEXT NOT NULL,
  isAvailable INTEGER NOT NULL DEFAULT 1 CHECK (isAvailable IN (0,1)),
  duplicatePolicy TEXT NOT NULL DEFAULT 'allow_multiple' CHECK (duplicatePolicy IN ('allow_multiple','unique')),
  contentConfigVersion INTEGER NOT NULL CHECK (contentConfigVersion >= 1)
);


-- TIME-001: immutable decision record; not an economic ledger.
CREATE TABLE CompletionRewardDecision (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  evidenceId TEXT NOT NULL,
  componentKey TEXT NOT NULL CHECK (length(trim(componentKey)) > 0),
  dependencyClass TEXT NOT NULL CHECK (dependencyClass IN ('NONE','DAY','PERIOD')),
  decisionStatus TEXT NOT NULL CHECK (decisionStatus IN ('granted','satisfied_existing','skipped','unverifiable')),
  reasonCode TEXT NOT NULL CHECK (length(trim(reasonCode)) > 0),
  componentSnapshotJson TEXT NOT NULL CHECK (json_valid(componentSnapshotJson)),
  componentHash TEXT NOT NULL CHECK (
    length(componentHash)=64 AND componentHash NOT GLOB '*[^0-9a-f]*'
  ),
  rewardGrantId TEXT,
  UNIQUE(profileId,id),
  UNIQUE(profileId,evidenceId,componentKey),
  UNIQUE(profileId,rewardGrantId),
  CHECK (
    (decisionStatus IN ('granted','satisfied_existing') AND rewardGrantId IS NOT NULL) OR
    (decisionStatus IN ('skipped','unverifiable') AND rewardGrantId IS NULL)
  ),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,evidenceId) REFERENCES CompletionTimeEvidence(profileId,id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,rewardGrantId) REFERENCES RewardGrant(profileId,id) ON DELETE RESTRICT
);
CREATE INDEX ix_completion_reward_decision_profile_status
  ON CompletionRewardDecision(profileId,decisionStatus,dependencyClass);

CREATE TABLE PurchaseRequest (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  catalogItemId TEXT NOT NULL,
  quantity INTEGER NOT NULL CHECK (quantity >= 1),
  currency TEXT NOT NULL CHECK (currency IN ('bloom_coins')),
  unitPrice INTEGER NOT NULL CHECK (unitPrice > 0),
  totalPrice INTEGER NOT NULL CHECK (totalPrice > 0),
  requestFingerprint TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','completed','already_owned','cancelled')),
  createdAtUtc INTEGER NOT NULL,
  updatedAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  CHECK (totalPrice = unitPrice * quantity),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);
CREATE INDEX ix_purchase_request_status ON PurchaseRequest(profileId,status,createdAtUtc);

CREATE TABLE Purchase (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  purchaseRequestId TEXT NOT NULL,
  catalogItemId TEXT NOT NULL,
  catalogItemSnapshotJson TEXT,
  quantity INTEGER NOT NULL CHECK (quantity >= 1),
  unitPrice INTEGER NOT NULL CHECK (unitPrice > 0),
  totalPrice INTEGER NOT NULL CHECK (totalPrice > 0),
  currency TEXT NOT NULL CHECK (currency IN ('bloom_coins')),
  duplicatePolicyAtPurchase TEXT NOT NULL CHECK (duplicatePolicyAtPurchase IN ('allow_multiple','unique')),
  createdAtUtc INTEGER NOT NULL,
  currencyTransactionId TEXT NOT NULL,
  requestFingerprint TEXT NOT NULL,
  UNIQUE(profileId,id),
  UNIQUE(profileId,purchaseRequestId),
  UNIQUE(profileId,currencyTransactionId),
  CHECK (totalPrice = unitPrice * quantity),
  CHECK (duplicatePolicyAtPurchase <> 'unique' OR quantity = 1),
  CHECK (catalogItemSnapshotJson IS NULL OR json_valid(catalogItemSnapshotJson)),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,purchaseRequestId) REFERENCES PurchaseRequest(profileId,id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,currencyTransactionId) REFERENCES CurrencyTransaction(profileId,id) ON DELETE RESTRICT
);

CREATE TABLE ItemInstance (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  catalogItemId TEXT NOT NULL,
  catalogItemSnapshotJson TEXT,
  duplicatePolicyAtAcquisition TEXT CHECK (duplicatePolicyAtAcquisition IS NULL OR duplicatePolicyAtAcquisition IN ('allow_multiple','unique')),
  contentConfigVersionAtAcquisition INTEGER CHECK (contentConfigVersionAtAcquisition IS NULL OR contentConfigVersionAtAcquisition >= 1),
  uniqueOwnershipKey TEXT,
  acquiredAtUtc INTEGER NOT NULL,
  acquisitionRewardGrantId TEXT,
  acquisitionTransactionId TEXT,
  state TEXT NOT NULL DEFAULT 'inventory' CHECK (state IN ('inventory','placed','unsupported')),
  createdAtUtc INTEGER NOT NULL,
  updatedAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  UNIQUE(profileId,acquisitionRewardGrantId),
  CHECK (catalogItemSnapshotJson IS NULL OR json_valid(catalogItemSnapshotJson)),
  CHECK (acquisitionRewardGrantId IS NULL OR acquisitionTransactionId IS NULL),
  CHECK (duplicatePolicyAtAcquisition IS NULL OR
         (duplicatePolicyAtAcquisition='unique' AND uniqueOwnershipKey IS NOT NULL) OR
         (duplicatePolicyAtAcquisition='allow_multiple' AND uniqueOwnershipKey IS NULL)),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,acquisitionRewardGrantId) REFERENCES RewardGrant(profileId,id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,acquisitionTransactionId) REFERENCES CurrencyTransaction(profileId,id) ON DELETE RESTRICT
);
CREATE INDEX ix_item_instance_inventory ON ItemInstance(profileId,state,catalogItemId);
CREATE UNIQUE INDEX ux_item_instance_unique_ownership
  ON ItemInstance(profileId,uniqueOwnershipKey) WHERE uniqueOwnershipKey IS NOT NULL;

CREATE TABLE PlacedItem (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  itemInstanceId TEXT NOT NULL,
  locationId TEXT NOT NULL,
  positionX REAL NOT NULL CHECK (positionX BETWEEN 0.0 AND 1.0),
  positionY REAL NOT NULL CHECK (positionY BETWEEN 0.0 AND 1.0),
  rotation REAL NOT NULL DEFAULT 0.0 CHECK (rotation >= 0.0 AND rotation < 360.0),
  zIndex INTEGER NOT NULL DEFAULT 0,
  placedAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  UNIQUE(profileId,itemInstanceId),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,itemInstanceId) REFERENCES ItemInstance(profileId,id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,locationId) REFERENCES Location(profileId,id) ON DELETE RESTRICT
);
CREATE INDEX ix_placed_item_location ON PlacedItem(profileId,locationId,zIndex);

CREATE TABLE MoodEntry (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  mood TEXT NOT NULL,
  energy INTEGER CHECK (energy IS NULL OR energy BETWEEN 1 AND 5),
  note TEXT,
  createdAtUtc INTEGER NOT NULL,
  localDate TEXT NOT NULL,
  UNIQUE(profileId,id),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);
CREATE INDEX ix_mood_entry_date ON MoodEntry(profileId,localDate);

CREATE TABLE OnboardingStep (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  stepKey TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('locked','available','completed','skipped')),
  unlockedAtUtc INTEGER,
  completedAtUtc INTEGER,
  skippedAtUtc INTEGER,
  UNIQUE(profileId,id),
  UNIQUE(profileId,stepKey),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);

CREATE TABLE UserConsent (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  purposeId TEXT NOT NULL,
  purposeVersion INTEGER NOT NULL CHECK (purposeVersion >= 1),
  documentId TEXT NOT NULL,
  documentVersion INTEGER NOT NULL CHECK (documentVersion >= 1),
  documentHash TEXT NOT NULL CHECK (length(documentHash)=64 AND documentHash NOT GLOB '*[^0-9a-f]*'),
  consentVersion INTEGER NOT NULL CHECK (consentVersion >= 0),
  status TEXT NOT NULL CHECK (status IN ('granted','declined','withdrawn','pending','reconsent_required')),
  grantedAtUtc INTEGER,
  declinedAtUtc INTEGER,
  withdrawnAtUtc INTEGER,
  source TEXT NOT NULL CHECK (source IN ('onboarding','settings','restore','policy_update')),
  locale TEXT NOT NULL,
  updatedAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  UNIQUE(profileId,purposeId),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);

CREATE TABLE ConsentHistory (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  purposeId TEXT NOT NULL,
  purposeVersion INTEGER NOT NULL,
  documentId TEXT NOT NULL,
  documentVersion INTEGER NOT NULL,
  documentHash TEXT NOT NULL,
  consentVersion INTEGER NOT NULL,
  actorType TEXT NOT NULL CHECK (actorType IN ('user','system')),
  eventType TEXT NOT NULL CHECK (eventType IN ('user_accept','user_decline','user_withdraw','system_purpose_changed','system_document_changed','system_reconsent_required')),
  occurredAtUtc INTEGER NOT NULL,
  source TEXT NOT NULL,
  locale TEXT NOT NULL,
  UNIQUE(profileId,id),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX ux_consent_history_user_version
  ON ConsentHistory(profileId,purposeId,consentVersion) WHERE actorType='user';

CREATE TABLE DataSourcePermission (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  sourceId TEXT NOT NULL,
  permissionKey TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('granted','denied','not_determined','restricted','unknown')),
  checkedAtUtc INTEGER NOT NULL,
  updatedAtUtc INTEGER NOT NULL,
  UNIQUE(profileId,id),
  UNIQUE(profileId,sourceId,permissionKey),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT,
  FOREIGN KEY (profileId,sourceId) REFERENCES ActivitySource(profileId,id) ON DELETE RESTRICT
);

CREATE TABLE BackupManifest (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  backupVersion INTEGER NOT NULL CHECK (backupVersion >= 1),
  schemaVersion INTEGER NOT NULL CHECK (schemaVersion >= 1),
  createdAtUtc INTEGER NOT NULL,
  appVersion TEXT NOT NULL,
  contentFlagsJson TEXT NOT NULL CHECK (json_valid(contentFlagsJson)),
  restoreId TEXT,
  payloadHash TEXT,
  kdfId TEXT,
  kdfParametersJson TEXT CHECK (kdfParametersJson IS NULL OR json_valid(kdfParametersJson)),
  UNIQUE(profileId,id),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);

CREATE TABLE IntegrityFinding (
  id TEXT PRIMARY KEY NOT NULL,
  profileId TEXT NOT NULL,
  findingType TEXT NOT NULL,
  severity TEXT NOT NULL CHECK (severity IN ('info','warning','error','critical')),
  dedupeKey TEXT NOT NULL,
  detailsJson TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(detailsJson)),
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved','ignored')),
  occurrenceCount INTEGER NOT NULL DEFAULT 1 CHECK (occurrenceCount >= 1),
  firstSeenAtUtc INTEGER NOT NULL,
  lastSeenAtUtc INTEGER NOT NULL,
  resolvedAtUtc INTEGER,
  UNIQUE(profileId,id),
  FOREIGN KEY (profileId) REFERENCES UserProfile(id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX ux_integrity_finding_open_dedupe
  ON IntegrityFinding(profileId,dedupeKey) WHERE status='open';
CREATE INDEX ix_integrity_finding_status ON IntegrityFinding(profileId,status,lastSeenAtUtc);

-- Cross-table guards for acquisition provenance and placement consistency.
CREATE TRIGGER trg_purchase_currency_source_guard
BEFORE INSERT ON Purchase
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM CurrencyTransaction ct
  WHERE ct.profileId=NEW.profileId AND ct.id=NEW.currencyTransactionId
    AND ct.sourceType='purchase' AND ct.sourceId=NEW.id
    AND ct.currency=NEW.currency AND ct.amount = -NEW.totalPrice
)
BEGIN SELECT RAISE(ABORT,'Purchase/CurrencyTransaction mismatch'); END;

CREATE TRIGGER trg_purchase_request_deletion_gate_insert
BEFORE INSERT ON PurchaseRequest
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_purchase_request_deletion_gate_update
BEFORE UPDATE ON PurchaseRequest
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_purchase_request_update_guard
BEFORE UPDATE ON PurchaseRequest
FOR EACH ROW
WHEN NEW.id IS NOT OLD.id OR NEW.profileId IS NOT OLD.profileId OR
     NEW.catalogItemId IS NOT OLD.catalogItemId OR NEW.quantity IS NOT OLD.quantity OR
     NEW.currency IS NOT OLD.currency OR NEW.unitPrice IS NOT OLD.unitPrice OR
     NEW.totalPrice IS NOT OLD.totalPrice OR NEW.requestFingerprint IS NOT OLD.requestFingerprint OR
     NEW.createdAtUtc IS NOT OLD.createdAtUtc OR
     NOT (OLD.status='pending' AND NEW.status IN ('completed','already_owned','cancelled')) OR
     NEW.updatedAtUtc <= OLD.updatedAtUtc
BEGIN SELECT RAISE(ABORT,'PurchaseRequest update not allowed'); END;

CREATE TRIGGER trg_purchase_request_no_delete
BEFORE DELETE ON PurchaseRequest
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database'
    AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId
    AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration
    AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'PurchaseRequest deletion requires matching active purge context'); END;

CREATE TRIGGER trg_purchase_request_before_purchase
BEFORE INSERT ON Purchase
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM PurchaseRequest pr
  WHERE pr.profileId=NEW.profileId AND pr.id=NEW.purchaseRequestId
    AND pr.status='pending' AND pr.requestFingerprint=NEW.requestFingerprint
    AND pr.catalogItemId=NEW.catalogItemId AND pr.quantity=NEW.quantity
    AND pr.currency=NEW.currency AND pr.unitPrice=NEW.unitPrice AND pr.totalPrice=NEW.totalPrice
)
BEGIN SELECT RAISE(ABORT,'PurchaseRequest fingerprint mismatch or not pending'); END;

CREATE TRIGGER trg_system_correction_currency_guard
BEFORE INSERT ON CurrencyTransaction
FOR EACH ROW
WHEN NEW.sourceType='system_correction' AND NOT EXISTS (
  SELECT 1 FROM SystemCorrection sc
  WHERE sc.profileId=NEW.profileId AND sc.id=NEW.sourceId AND sc.correctionType='coins'
)
BEGIN SELECT RAISE(ABORT,'SystemCorrection/CurrencyTransaction mismatch'); END;

CREATE TRIGGER trg_system_correction_xp_guard
BEFORE INSERT ON RewardGrant
FOR EACH ROW
WHEN NEW.sourceType='system_correction' AND NEW.rewardType='xp' AND NOT EXISTS (
  SELECT 1 FROM SystemCorrection sc
  WHERE sc.profileId=NEW.profileId AND sc.id=NEW.sourceId AND sc.correctionType='xp'
)
BEGIN SELECT RAISE(ABORT,'SystemCorrection/RewardGrant mismatch'); END;

CREATE TRIGGER trg_reward_coin_currency_guard
BEFORE INSERT ON RewardGrant
FOR EACH ROW
WHEN NEW.rewardType='coins' AND EXISTS (
  SELECT 1 FROM CurrencyTransaction ct
  WHERE ct.profileId=NEW.profileId AND ct.id=NEW.currencyTransactionId
    AND NOT (ct.sourceType='reward' AND ct.sourceId=NEW.sourceId AND ct.amount>0)
)
BEGIN SELECT RAISE(ABORT,'RewardGrant/CurrencyTransaction mismatch'); END;

-- Reverse side of the coin reward relation: a reward CT cannot exist without its one RewardGrant.
-- RewardGrant is inserted first; its composite FK is deferred until the end of the DB transaction.
CREATE TRIGGER trg_currency_reward_grant_guard
BEFORE INSERT ON CurrencyTransaction
FOR EACH ROW
WHEN NEW.sourceType='reward' AND NOT EXISTS (
  SELECT 1 FROM RewardGrant rg
  WHERE rg.profileId=NEW.profileId AND rg.currencyTransactionId=NEW.id
    AND rg.sourceId=NEW.sourceId AND rg.rewardType='coins'
    AND rg.status='granted' AND rg.resultType='currency_transaction'
)
BEGIN SELECT RAISE(ABORT,'Reward CurrencyTransaction requires matching RewardGrant'); END;

CREATE TRIGGER trg_item_acquisition_reward_guard
BEFORE INSERT ON ItemInstance
FOR EACH ROW
WHEN NEW.acquisitionRewardGrantId IS NOT NULL AND NOT EXISTS (
  SELECT 1 FROM RewardGrant rg
  WHERE rg.profileId=NEW.profileId AND rg.id=NEW.acquisitionRewardGrantId
    AND rg.rewardType='item' AND rg.status='granted' AND rg.resultType='item_instance'
)
BEGIN SELECT RAISE(ABORT,'ItemInstance/RewardGrant mismatch'); END;

CREATE TRIGGER trg_item_acquisition_transaction_guard
BEFORE INSERT ON ItemInstance
FOR EACH ROW
WHEN NEW.acquisitionTransactionId IS NOT NULL AND NOT EXISTS (
  SELECT 1 FROM CurrencyTransaction ct
  WHERE ct.profileId=NEW.profileId AND ct.id=NEW.acquisitionTransactionId
    AND ct.sourceType='purchase'
)
BEGIN SELECT RAISE(ABORT,'ItemInstance/CurrencyTransaction mismatch'); END;

CREATE TRIGGER trg_placed_item_state_guard
BEFORE INSERT ON PlacedItem
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM ItemInstance ii
  WHERE ii.profileId=NEW.profileId AND ii.id=NEW.itemInstanceId AND ii.state='inventory'
)
BEGIN SELECT RAISE(ABORT,'ItemInstance is not available for placement'); END;

CREATE TRIGGER trg_placed_item_after_insert
AFTER INSERT ON PlacedItem
FOR EACH ROW
BEGIN
  UPDATE ItemInstance SET state='placed',updatedAtUtc=NEW.placedAtUtc
  WHERE profileId=NEW.profileId AND id=NEW.itemInstanceId;
END;

CREATE TRIGGER trg_placed_item_after_delete
AFTER DELETE ON PlacedItem
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database' AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration AND up.deletionState='deleting'
)
BEGIN
  UPDATE ItemInstance SET state='inventory',updatedAtUtc=CAST(strftime('%s','now') AS INTEGER)*1000
  WHERE profileId=OLD.profileId AND id=OLD.itemInstanceId AND state='placed';
END;

CREATE TRIGGER trg_item_unsupported_cannot_place
BEFORE UPDATE OF state ON ItemInstance
FOR EACH ROW
WHEN NEW.state='unsupported' AND EXISTS (
  SELECT 1 FROM PlacedItem pi WHERE pi.profileId=NEW.profileId AND pi.itemInstanceId=NEW.id
)
BEGIN SELECT RAISE(ABORT,'Placed item cannot become unsupported'); END;


-- DatabaseMetadata is a singleton bootstrap record; purge context must never be smuggled in via INSERT/REPLACE.
CREATE TRIGGER trg_database_metadata_bootstrap_guard
BEFORE INSERT ON DatabaseMetadata
FOR EACH ROW
WHEN EXISTS (SELECT 1 FROM DatabaseMetadata WHERE singletonKey='database')
   OR NEW.activePurgeId IS NOT NULL OR NEW.purgeProfileId IS NOT NULL
   OR NEW.purgeStartedAtUtc IS NOT NULL OR NEW.purgeDatabaseGeneration IS NOT NULL
BEGIN SELECT RAISE(ABORT,'DatabaseMetadata must be bootstrapped once with no purge context'); END;

CREATE TRIGGER trg_database_metadata_no_delete
BEFORE DELETE ON DatabaseMetadata
BEGIN SELECT RAISE(ABORT,'DatabaseMetadata cannot be deleted'); END;

-- A purge context can be opened only for an existing profile already in deleting state,
-- and can be cleared only after that profile row has been removed. The context is scoped
-- to one purgeId and the current database generation.
CREATE TRIGGER trg_database_metadata_purge_context_guard
BEFORE UPDATE OF activePurgeId,purgeProfileId,purgeStartedAtUtc,purgeDatabaseGeneration ON DatabaseMetadata
FOR EACH ROW
WHEN NOT (
  (OLD.activePurgeId IS NULL AND NEW.activePurgeId IS NOT NULL
   AND NEW.purgeProfileId IS NOT NULL AND NEW.purgeStartedAtUtc IS NOT NULL
   AND NEW.purgeDatabaseGeneration=OLD.databaseGeneration
   AND NEW.databaseGeneration=OLD.databaseGeneration
   AND EXISTS (SELECT 1 FROM UserProfile up
               WHERE up.id=NEW.purgeProfileId AND up.deletionState='deleting'))
  OR
  (OLD.activePurgeId IS NOT NULL AND NEW.activePurgeId IS NULL
   AND NEW.purgeProfileId IS NULL AND NEW.purgeStartedAtUtc IS NULL
   AND NEW.purgeDatabaseGeneration IS NULL
   AND NOT EXISTS (SELECT 1 FROM UserProfile up WHERE up.id=OLD.purgeProfileId))
)
BEGIN SELECT RAISE(ABORT,'Invalid DatabaseMetadata purge context transition'); END;

CREATE TRIGGER trg_user_profile_no_delete_outside_purge
BEFORE DELETE ON UserProfile
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  WHERE dm.singletonKey='database'
    AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.id
    AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration
)
BEGIN SELECT RAISE(ABORT,'UserProfile deletion requires matching active purge context'); END;

-- Immutable ledgers and historical facts.
CREATE TRIGGER trg_currency_transaction_no_update BEFORE UPDATE ON CurrencyTransaction
BEGIN SELECT RAISE(ABORT,'CurrencyTransaction is append-only'); END;
CREATE TRIGGER trg_currency_transaction_no_delete
BEFORE DELETE ON CurrencyTransaction
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database'
    AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId
    AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration
    AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'CurrencyTransaction deletion requires matching active purge context'); END;
CREATE TRIGGER trg_reward_grant_no_update BEFORE UPDATE ON RewardGrant
BEGIN SELECT RAISE(ABORT,'RewardGrant is append-only'); END;
CREATE TRIGGER trg_reward_grant_no_delete
BEFORE DELETE ON RewardGrant
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database'
    AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId
    AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration
    AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'RewardGrant deletion requires matching active purge context'); END;
CREATE TRIGGER trg_goal_completion_no_update BEFORE UPDATE ON GoalCompletion
BEGIN SELECT RAISE(ABORT,'GoalCompletion is immutable'); END;
CREATE TRIGGER trg_goal_completion_no_delete
BEFORE DELETE ON GoalCompletion
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database'
    AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId
    AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration
    AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'GoalCompletion deletion requires matching active purge context'); END;
CREATE TRIGGER trg_system_correction_no_update BEFORE UPDATE ON SystemCorrection
BEGIN SELECT RAISE(ABORT,'SystemCorrection is append-only'); END;
CREATE TRIGGER trg_system_correction_no_delete
BEFORE DELETE ON SystemCorrection
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database'
    AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId
    AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration
    AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'SystemCorrection deletion requires matching active purge context'); END;
CREATE TRIGGER trg_consent_history_no_update BEFORE UPDATE ON ConsentHistory
BEGIN SELECT RAISE(ABORT,'ConsentHistory is append-only'); END;
CREATE TRIGGER trg_consent_history_no_delete
BEFORE DELETE ON ConsentHistory
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database'
    AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId
    AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration
    AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'ConsentHistory deletion requires matching active purge context'); END;
CREATE TRIGGER trg_schedule_history_no_update BEFORE UPDATE ON HabitScheduleHistory
BEGIN SELECT RAISE(ABORT,'HabitScheduleHistory is append-only'); END;
CREATE TRIGGER trg_schedule_history_no_delete
BEFORE DELETE ON HabitScheduleHistory
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database'
    AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId
    AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration
    AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'HabitScheduleHistory deletion requires matching active purge context'); END;
CREATE TRIGGER trg_purchase_no_update BEFORE UPDATE ON Purchase
BEGIN SELECT RAISE(ABORT,'Purchase is append-only'); END;
CREATE TRIGGER trg_purchase_no_delete
BEFORE DELETE ON Purchase
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database'
    AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId
    AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration
    AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'Purchase deletion requires matching active purge context'); END;

-- Completions allow only completed <-> cancelled. All event identity fields are immutable.
CREATE TRIGGER trg_habit_completion_update_guard
BEFORE UPDATE ON HabitCompletion
FOR EACH ROW
WHEN NEW.id IS NOT OLD.id OR NEW.profileId IS NOT OLD.profileId OR NEW.habitId IS NOT OLD.habitId OR
     NEW.occurrenceKey IS NOT OLD.occurrenceKey OR NEW.localDate IS NOT OLD.localDate OR
     NEW.occurredAtUtc IS NOT OLD.occurredAtUtc OR NEW.completedAtUtc IS NOT OLD.completedAtUtc OR
     NEW.timezoneSnapshot IS NOT OLD.timezoneSnapshot OR NEW.dayKey IS NOT OLD.dayKey OR
     NEW.periodKey IS NOT OLD.periodKey OR NEW.scheduleVersion IS NOT OLD.scheduleVersion OR
     NEW.scheduleVersionQuality IS NOT OLD.scheduleVersionQuality OR NEW.createdAtUtc IS NOT OLD.createdAtUtc OR
     NOT ((OLD.status='completed' AND NEW.status='cancelled') OR (OLD.status='cancelled' AND NEW.status='completed')) OR
     NEW.updatedAtUtc <= OLD.updatedAtUtc
BEGIN SELECT RAISE(ABORT,'HabitCompletion update not allowed'); END;
CREATE TRIGGER trg_habit_completion_no_delete
BEFORE DELETE ON HabitCompletion
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database'
    AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId
    AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration
    AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'HabitCompletion deletion requires matching active purge context'); END;

CREATE TRIGGER trg_task_completion_update_guard
BEFORE UPDATE ON TaskCompletion
FOR EACH ROW
WHEN NEW.id IS NOT OLD.id OR NEW.profileId IS NOT OLD.profileId OR NEW.taskId IS NOT OLD.taskId OR
     NEW.completedAtUtc IS NOT OLD.completedAtUtc OR NEW.localDate IS NOT OLD.localDate OR
     NEW.dayKey IS NOT OLD.dayKey OR NEW.timezoneSnapshot IS NOT OLD.timezoneSnapshot OR
     NEW.createdAtUtc IS NOT OLD.createdAtUtc OR
     NOT ((OLD.status='completed' AND NEW.status='cancelled') OR (OLD.status='cancelled' AND NEW.status='completed')) OR
     NEW.updatedAtUtc <= OLD.updatedAtUtc
BEGIN SELECT RAISE(ABORT,'TaskCompletion update not allowed'); END;
CREATE TRIGGER trg_task_completion_no_delete
BEFORE DELETE ON TaskCompletion
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database'
    AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId
    AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration
    AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'TaskCompletion deletion requires matching active purge context'); END;

CREATE TRIGGER trg_pet_level_monotonic
BEFORE UPDATE OF level ON Pet
FOR EACH ROW WHEN NEW.level < OLD.level
BEGIN SELECT RAISE(ABORT,'Pet.level cannot decrease'); END;
CREATE TRIGGER trg_pet_trust_monotonic
BEFORE UPDATE OF trust ON Pet
FOR EACH ROW WHEN NEW.trust < OLD.trust
BEGIN SELECT RAISE(ABORT,'Pet.trust cannot decrease'); END;

-- TimezoneTransition status is mutable only by its state machine; all identity fields remain immutable.
CREATE TRIGGER trg_timezone_transition_update_guard
BEFORE UPDATE ON TimezoneTransition
FOR EACH ROW
WHEN NEW.id IS NOT OLD.id OR NEW.profileId IS NOT OLD.profileId OR
     NEW.fromTimezone IS NOT OLD.fromTimezone OR NEW.toTimezone IS NOT OLD.toTimezone OR
     NEW.detectedAtUtc IS NOT OLD.detectedAtUtc OR NEW.effectiveFromUtc IS NOT OLD.effectiveFromUtc OR
     NEW.createdAtUtc IS NOT OLD.createdAtUtc OR NEW.reason IS NOT OLD.reason OR
     NOT ((OLD.status='pending' AND NEW.status IN ('applied','superseded')))
BEGIN SELECT RAISE(ABORT,'TimezoneTransition update not allowed'); END;
CREATE TRIGGER trg_timezone_transition_no_delete
BEFORE DELETE ON TimezoneTransition
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database'
    AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId
    AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration
    AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'TimezoneTransition deletion requires matching active purge context'); END;

-- Defense-in-depth deletion gate on every profile-owned write table.
-- Repository/service checks remain mandatory; these triggers prevent accidental worker writes.

CREATE TRIGGER trg_pet_deletion_gate_insert
BEFORE INSERT ON Pet
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_pet_deletion_gate_update
BEFORE UPDATE ON Pet
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_habit_deletion_gate_insert
BEFORE INSERT ON Habit
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_habit_deletion_gate_update
BEFORE UPDATE ON Habit
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_timezonetransition_deletion_gate_insert
BEFORE INSERT ON TimezoneTransition
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_timezonetransition_deletion_gate_update
BEFORE UPDATE ON TimezoneTransition
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_habitschedulehistory_deletion_gate_insert
BEFORE INSERT ON HabitScheduleHistory
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_habitschedulehistory_deletion_gate_update
BEFORE UPDATE ON HabitScheduleHistory
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_habitcompletion_deletion_gate_insert
BEFORE INSERT ON HabitCompletion
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_habitcompletion_deletion_gate_update
BEFORE UPDATE ON HabitCompletion
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_task_deletion_gate_insert
BEFORE INSERT ON Task
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_task_deletion_gate_update
BEFORE UPDATE ON Task
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_taskcompletion_deletion_gate_insert
BEFORE INSERT ON TaskCompletion
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_taskcompletion_deletion_gate_update
BEFORE UPDATE ON TaskCompletion
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_goal_deletion_gate_insert
BEFORE INSERT ON Goal
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_goal_deletion_gate_update
BEFORE UPDATE ON Goal
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_goalcompletion_deletion_gate_insert
BEFORE INSERT ON GoalCompletion
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_goalcompletion_deletion_gate_update
BEFORE UPDATE ON GoalCompletion
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_userachievement_deletion_gate_insert
BEFORE INSERT ON UserAchievement
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_userachievement_deletion_gate_update
BEFORE UPDATE ON UserAchievement
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_activitysource_deletion_gate_insert
BEFORE INSERT ON ActivitySource
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_activitysource_deletion_gate_update
BEFORE UPDATE ON ActivitySource
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_activityrecord_deletion_gate_insert
BEFORE INSERT ON ActivityRecord
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_activityrecord_deletion_gate_update
BEFORE UPDATE ON ActivityRecord
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_dailyactivity_deletion_gate_insert
BEFORE INSERT ON DailyActivity
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_dailyactivity_deletion_gate_update
BEFORE UPDATE ON DailyActivity
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_currencytransaction_deletion_gate_insert
BEFORE INSERT ON CurrencyTransaction
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_currencytransaction_deletion_gate_update
BEFORE UPDATE ON CurrencyTransaction
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_systemcorrection_deletion_gate_insert
BEFORE INSERT ON SystemCorrection
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_systemcorrection_deletion_gate_update
BEFORE UPDATE ON SystemCorrection
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_location_deletion_gate_insert
BEFORE INSERT ON Location
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_location_deletion_gate_update
BEFORE UPDATE ON Location
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_rewardgrant_deletion_gate_insert
BEFORE INSERT ON RewardGrant
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_rewardgrant_deletion_gate_update
BEFORE UPDATE ON RewardGrant
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_purchase_deletion_gate_insert
BEFORE INSERT ON Purchase
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_purchase_deletion_gate_update
BEFORE UPDATE ON Purchase
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_iteminstance_deletion_gate_insert
BEFORE INSERT ON ItemInstance
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_iteminstance_deletion_gate_update
BEFORE UPDATE ON ItemInstance
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_placeditem_deletion_gate_insert
BEFORE INSERT ON PlacedItem
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_placeditem_deletion_gate_update
BEFORE UPDATE ON PlacedItem
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_moodentry_deletion_gate_insert
BEFORE INSERT ON MoodEntry
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_moodentry_deletion_gate_update
BEFORE UPDATE ON MoodEntry
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_onboardingstep_deletion_gate_insert
BEFORE INSERT ON OnboardingStep
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_onboardingstep_deletion_gate_update
BEFORE UPDATE ON OnboardingStep
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_userconsent_deletion_gate_insert
BEFORE INSERT ON UserConsent
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_userconsent_deletion_gate_update
BEFORE UPDATE ON UserConsent
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_consenthistory_deletion_gate_insert
BEFORE INSERT ON ConsentHistory
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_consenthistory_deletion_gate_update
BEFORE UPDATE ON ConsentHistory
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_datasourcepermission_deletion_gate_insert
BEFORE INSERT ON DataSourcePermission
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_datasourcepermission_deletion_gate_update
BEFORE UPDATE ON DataSourcePermission
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_backupmanifest_deletion_gate_insert
BEFORE INSERT ON BackupManifest
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_backupmanifest_deletion_gate_update
BEFORE UPDATE ON BackupManifest
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_integrityfinding_deletion_gate_insert
BEFORE INSERT ON IntegrityFinding
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;

CREATE TRIGGER trg_integrityfinding_deletion_gate_update
BEFORE UPDATE ON IntegrityFinding
FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing') <> 'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;


-- Draft 0.4 P0 hardening: reject INSERT OR REPLACE collisions before SQLite can delete rows.

CREATE TRIGGER trg_currencytransaction_no_replace_0 BEFORE INSERT ON CurrencyTransaction FOR EACH ROW WHEN EXISTS (SELECT 1 FROM CurrencyTransaction WHERE id=NEW.id) BEGIN SELECT RAISE(ABORT,'CurrencyTransaction append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_currencytransaction_no_replace_1 BEFORE INSERT ON CurrencyTransaction FOR EACH ROW WHEN EXISTS (SELECT 1 FROM CurrencyTransaction WHERE profileId=NEW.profileId AND id=NEW.id) BEGIN SELECT RAISE(ABORT,'CurrencyTransaction append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_currencytransaction_no_replace_2 BEFORE INSERT ON CurrencyTransaction FOR EACH ROW WHEN EXISTS (SELECT 1 FROM CurrencyTransaction WHERE profileId=NEW.profileId AND idempotencyKey=NEW.idempotencyKey) BEGIN SELECT RAISE(ABORT,'CurrencyTransaction append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_rewardgrant_no_replace_0 BEFORE INSERT ON RewardGrant FOR EACH ROW WHEN EXISTS (SELECT 1 FROM RewardGrant WHERE id=NEW.id) BEGIN SELECT RAISE(ABORT,'RewardGrant append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_rewardgrant_no_replace_1 BEFORE INSERT ON RewardGrant FOR EACH ROW WHEN EXISTS (SELECT 1 FROM RewardGrant WHERE profileId=NEW.profileId AND id=NEW.id) BEGIN SELECT RAISE(ABORT,'RewardGrant append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_rewardgrant_no_replace_2 BEFORE INSERT ON RewardGrant FOR EACH ROW WHEN EXISTS (SELECT 1 FROM RewardGrant WHERE profileId=NEW.profileId AND grantBatchId=NEW.grantBatchId AND componentKey=NEW.componentKey) BEGIN SELECT RAISE(ABORT,'RewardGrant append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_rewardgrant_no_replace_3 BEFORE INSERT ON RewardGrant FOR EACH ROW WHEN EXISTS (SELECT 1 FROM RewardGrant WHERE profileId=NEW.profileId AND sourceType=NEW.sourceType AND sourceId=NEW.sourceId AND componentKey=NEW.componentKey) BEGIN SELECT RAISE(ABORT,'RewardGrant append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_rewardgrant_no_replace_4 BEFORE INSERT ON RewardGrant FOR EACH ROW WHEN EXISTS (SELECT 1 FROM RewardGrant WHERE profileId=NEW.profileId AND idempotencyKey=NEW.idempotencyKey) BEGIN SELECT RAISE(ABORT,'RewardGrant append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_rewardgrant_no_replace_5 BEFORE INSERT ON RewardGrant FOR EACH ROW WHEN EXISTS (SELECT 1 FROM RewardGrant WHERE profileId=NEW.profileId AND currencyTransactionId=NEW.currencyTransactionId) BEGIN SELECT RAISE(ABORT,'RewardGrant append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_purchase_no_replace_0 BEFORE INSERT ON Purchase FOR EACH ROW WHEN EXISTS (SELECT 1 FROM Purchase WHERE id=NEW.id) BEGIN SELECT RAISE(ABORT,'Purchase append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_purchase_no_replace_1 BEFORE INSERT ON Purchase FOR EACH ROW WHEN EXISTS (SELECT 1 FROM Purchase WHERE profileId=NEW.profileId AND id=NEW.id) BEGIN SELECT RAISE(ABORT,'Purchase append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_purchase_no_replace_2 BEFORE INSERT ON Purchase FOR EACH ROW WHEN EXISTS (SELECT 1 FROM Purchase WHERE profileId=NEW.profileId AND purchaseRequestId=NEW.purchaseRequestId) BEGIN SELECT RAISE(ABORT,'Purchase append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_purchase_no_replace_3 BEFORE INSERT ON Purchase FOR EACH ROW WHEN EXISTS (SELECT 1 FROM Purchase WHERE profileId=NEW.profileId AND currencyTransactionId=NEW.currencyTransactionId) BEGIN SELECT RAISE(ABORT,'Purchase append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_goalcompletion_no_replace_0 BEFORE INSERT ON GoalCompletion FOR EACH ROW WHEN EXISTS (SELECT 1 FROM GoalCompletion WHERE id=NEW.id) BEGIN SELECT RAISE(ABORT,'GoalCompletion append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_goalcompletion_no_replace_1 BEFORE INSERT ON GoalCompletion FOR EACH ROW WHEN EXISTS (SELECT 1 FROM GoalCompletion WHERE profileId=NEW.profileId AND id=NEW.id) BEGIN SELECT RAISE(ABORT,'GoalCompletion append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_goalcompletion_no_replace_2 BEFORE INSERT ON GoalCompletion FOR EACH ROW WHEN EXISTS (SELECT 1 FROM GoalCompletion WHERE profileId=NEW.profileId AND goalId=NEW.goalId AND periodKey=NEW.periodKey) BEGIN SELECT RAISE(ABORT,'GoalCompletion append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_systemcorrection_no_replace_0 BEFORE INSERT ON SystemCorrection FOR EACH ROW WHEN EXISTS (SELECT 1 FROM SystemCorrection WHERE id=NEW.id) BEGIN SELECT RAISE(ABORT,'SystemCorrection append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_systemcorrection_no_replace_1 BEFORE INSERT ON SystemCorrection FOR EACH ROW WHEN EXISTS (SELECT 1 FROM SystemCorrection WHERE profileId=NEW.profileId AND id=NEW.id) BEGIN SELECT RAISE(ABORT,'SystemCorrection append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_consenthistory_no_replace_0 BEFORE INSERT ON ConsentHistory FOR EACH ROW WHEN EXISTS (SELECT 1 FROM ConsentHistory WHERE id=NEW.id) BEGIN SELECT RAISE(ABORT,'ConsentHistory append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_consenthistory_no_replace_1 BEFORE INSERT ON ConsentHistory FOR EACH ROW WHEN EXISTS (SELECT 1 FROM ConsentHistory WHERE profileId=NEW.profileId AND id=NEW.id) BEGIN SELECT RAISE(ABORT,'ConsentHistory append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_consenthistory_no_replace_2 BEFORE INSERT ON ConsentHistory FOR EACH ROW WHEN NEW.actorType='user' AND EXISTS (SELECT 1 FROM ConsentHistory WHERE actorType='user' AND profileId=NEW.profileId AND purposeId=NEW.purposeId AND consentVersion=NEW.consentVersion) BEGIN SELECT RAISE(ABORT,'ConsentHistory append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_habitschedulehistory_no_replace_0 BEFORE INSERT ON HabitScheduleHistory FOR EACH ROW WHEN EXISTS (SELECT 1 FROM HabitScheduleHistory WHERE id=NEW.id) BEGIN SELECT RAISE(ABORT,'HabitScheduleHistory append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_habitschedulehistory_no_replace_1 BEFORE INSERT ON HabitScheduleHistory FOR EACH ROW WHEN EXISTS (SELECT 1 FROM HabitScheduleHistory WHERE profileId=NEW.profileId AND id=NEW.id) BEGIN SELECT RAISE(ABORT,'HabitScheduleHistory append-only conflict; use idempotent lookup'); END;

CREATE TRIGGER trg_habitschedulehistory_no_replace_2 BEFORE INSERT ON HabitScheduleHistory FOR EACH ROW WHEN EXISTS (SELECT 1 FROM HabitScheduleHistory WHERE profileId=NEW.profileId AND habitId=NEW.habitId AND scheduleVersion=NEW.scheduleVersion) BEGIN SELECT RAISE(ABORT,'HabitScheduleHistory append-only conflict; use idempotent lookup'); END;


-- Profile ownership is immutable; restore/import must insert into staging, not re-parent rows.

CREATE TRIGGER trg_pet_profile_immutable BEFORE UPDATE OF profileId ON Pet FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_habit_profile_immutable BEFORE UPDATE OF profileId ON Habit FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_timezonetransition_profile_immutable BEFORE UPDATE OF profileId ON TimezoneTransition FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_habitschedulehistory_profile_immutable BEFORE UPDATE OF profileId ON HabitScheduleHistory FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_habitcompletion_profile_immutable BEFORE UPDATE OF profileId ON HabitCompletion FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_task_profile_immutable BEFORE UPDATE OF profileId ON Task FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_taskcompletion_profile_immutable BEFORE UPDATE OF profileId ON TaskCompletion FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_goal_profile_immutable BEFORE UPDATE OF profileId ON Goal FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_goalcompletion_profile_immutable BEFORE UPDATE OF profileId ON GoalCompletion FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_userachievement_profile_immutable BEFORE UPDATE OF profileId ON UserAchievement FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_activitysource_profile_immutable BEFORE UPDATE OF profileId ON ActivitySource FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_activityrecord_profile_immutable BEFORE UPDATE OF profileId ON ActivityRecord FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_dailyactivity_profile_immutable BEFORE UPDATE OF profileId ON DailyActivity FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_currencytransaction_profile_immutable BEFORE UPDATE OF profileId ON CurrencyTransaction FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_systemcorrection_profile_immutable BEFORE UPDATE OF profileId ON SystemCorrection FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_location_profile_immutable BEFORE UPDATE OF profileId ON Location FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_rewardgrant_profile_immutable BEFORE UPDATE OF profileId ON RewardGrant FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_purchaserequest_profile_immutable BEFORE UPDATE OF profileId ON PurchaseRequest FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_purchase_profile_immutable BEFORE UPDATE OF profileId ON Purchase FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_iteminstance_profile_immutable BEFORE UPDATE OF profileId ON ItemInstance FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_placeditem_profile_immutable BEFORE UPDATE OF profileId ON PlacedItem FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_moodentry_profile_immutable BEFORE UPDATE OF profileId ON MoodEntry FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_onboardingstep_profile_immutable BEFORE UPDATE OF profileId ON OnboardingStep FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_userconsent_profile_immutable BEFORE UPDATE OF profileId ON UserConsent FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_consenthistory_profile_immutable BEFORE UPDATE OF profileId ON ConsentHistory FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_datasourcepermission_profile_immutable BEFORE UPDATE OF profileId ON DataSourcePermission FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_backupmanifest_profile_immutable BEFORE UPDATE OF profileId ON BackupManifest FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

CREATE TRIGGER trg_integrityfinding_profile_immutable BEFORE UPDATE OF profileId ON IntegrityFinding FOR EACH ROW WHEN NEW.profileId IS NOT OLD.profileId BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;


-- Prevent overspending at the ledger boundary. Purchase flow serializes with BEGIN IMMEDIATE.
CREATE TRIGGER trg_currency_tx_no_negative_coin_balance
BEFORE INSERT ON CurrencyTransaction
FOR EACH ROW
WHEN NEW.currency='bloom_coins' AND NEW.amount < 0 AND
     COALESCE((SELECT SUM(amount) FROM CurrencyTransaction
               WHERE profileId=NEW.profileId AND currency=NEW.currency),0) + NEW.amount < 0
BEGIN SELECT RAISE(ABORT,'insufficient_bloom_coins'); END;



-- Draft 0.4 economy hardening: completed requests must prove all deliverables exist.
CREATE TRIGGER trg_purchase_request_completion_guard
BEFORE UPDATE OF status ON PurchaseRequest
FOR EACH ROW
WHEN NEW.status='completed' AND NOT EXISTS (
  SELECT 1
  FROM Purchase p
  WHERE p.profileId=NEW.profileId
    AND p.purchaseRequestId=NEW.id
    AND p.requestFingerprint=NEW.requestFingerprint
    AND p.quantity=NEW.quantity
    AND p.catalogItemId=NEW.catalogItemId
    AND p.currency=NEW.currency
    AND p.unitPrice=NEW.unitPrice
    AND p.totalPrice=NEW.totalPrice
    AND (SELECT COUNT(*) FROM ItemInstance ii
         WHERE ii.profileId=p.profileId
           AND ii.acquisitionTransactionId=p.currencyTransactionId) = p.quantity
)
BEGIN SELECT RAISE(ABORT,'PurchaseRequest cannot complete before exact item delivery'); END;

CREATE TRIGGER trg_purchase_request_already_owned_guard
BEFORE UPDATE OF status ON PurchaseRequest
FOR EACH ROW
WHEN NEW.status='already_owned' AND (
  NEW.quantity<>1 OR EXISTS (SELECT 1 FROM Purchase p WHERE p.profileId=NEW.profileId AND p.purchaseRequestId=NEW.id)
  OR NOT EXISTS (
    SELECT 1 FROM ItemInstance ii
    WHERE ii.profileId=NEW.profileId AND ii.catalogItemId=NEW.catalogItemId
      AND ii.duplicatePolicyAtAcquisition='unique'
  )
)
BEGIN SELECT RAISE(ABORT,'already_owned requires an existing unique item and no purchase'); END;

CREATE TRIGGER trg_purchase_request_cancel_guard
BEFORE UPDATE OF status ON PurchaseRequest
FOR EACH ROW
WHEN NEW.status='cancelled' AND EXISTS (
  SELECT 1 FROM Purchase p WHERE p.profileId=NEW.profileId AND p.purchaseRequestId=NEW.id
)
BEGIN SELECT RAISE(ABORT,'PurchaseRequest with a Purchase cannot be cancelled'); END;

-- Prevent REPLACE from erasing a pending or terminal idempotency request.
CREATE TRIGGER trg_purchase_request_no_replace
BEFORE INSERT ON PurchaseRequest
FOR EACH ROW
WHEN EXISTS (
  SELECT 1 FROM PurchaseRequest
  WHERE id=NEW.id OR (profileId=NEW.profileId AND id=NEW.id)
)
BEGIN SELECT RAISE(ABORT,'PurchaseRequest already exists; use idempotent lookup'); END;

-- Item count is bounded at insertion; terminal request completion enforces exact equality.
CREATE TRIGGER trg_purchase_item_instance_delivery_guard
BEFORE INSERT ON ItemInstance
FOR EACH ROW
WHEN NEW.acquisitionTransactionId IS NOT NULL AND NOT EXISTS (
  SELECT 1 FROM Purchase p
  WHERE p.profileId=NEW.profileId
    AND p.currencyTransactionId=NEW.acquisitionTransactionId
    AND p.catalogItemId=NEW.catalogItemId
    AND p.duplicatePolicyAtPurchase=NEW.duplicatePolicyAtAcquisition
    AND (SELECT COUNT(*) FROM ItemInstance existing
         WHERE existing.profileId=p.profileId
           AND existing.acquisitionTransactionId=p.currencyTransactionId) < p.quantity
    AND (
      (p.duplicatePolicyAtPurchase='allow_multiple' AND NEW.uniqueOwnershipKey IS NULL)
      OR
      (p.duplicatePolicyAtPurchase='unique' AND p.quantity=1
       AND NEW.uniqueOwnershipKey=NEW.catalogItemId)
    )
)
BEGIN SELECT RAISE(ABORT,'ItemInstance does not match pending Purchase delivery'); END;

CREATE TRIGGER trg_item_instance_provenance_immutable
BEFORE UPDATE ON ItemInstance
FOR EACH ROW
WHEN NEW.id IS NOT OLD.id OR NEW.profileId IS NOT OLD.profileId OR
     NEW.catalogItemId IS NOT OLD.catalogItemId OR
     NEW.duplicatePolicyAtAcquisition IS NOT OLD.duplicatePolicyAtAcquisition OR
     NEW.contentConfigVersionAtAcquisition IS NOT OLD.contentConfigVersionAtAcquisition OR
     NEW.uniqueOwnershipKey IS NOT OLD.uniqueOwnershipKey OR
     NEW.acquiredAtUtc IS NOT OLD.acquiredAtUtc OR
     NEW.acquisitionRewardGrantId IS NOT OLD.acquisitionRewardGrantId OR
     NEW.acquisitionTransactionId IS NOT OLD.acquisitionTransactionId OR
     NEW.createdAtUtc IS NOT OLD.createdAtUtc
BEGIN SELECT RAISE(ABORT,'ItemInstance acquisition provenance is immutable'); END;

-- Acquired items are retained while a profile is active; profile purge is the only delete path.
CREATE TRIGGER trg_item_instance_no_delete_outside_purge
BEFORE DELETE ON ItemInstance
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm
  JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database'
    AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId
    AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration
    AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'ItemInstance deletion requires matching active purge context'); END;

-- Placement state can only be changed by the PlacedItem insert/delete triggers.
CREATE TRIGGER trg_item_instance_placement_state_consistency
BEFORE UPDATE OF state ON ItemInstance
FOR EACH ROW
WHEN (NEW.state='placed' AND NOT EXISTS (
        SELECT 1 FROM PlacedItem pi
        WHERE pi.profileId=NEW.profileId AND pi.itemInstanceId=NEW.id
      ))
   OR (NEW.state<>'placed' AND EXISTS (
        SELECT 1 FROM PlacedItem pi
        WHERE pi.profileId=NEW.profileId AND pi.itemInstanceId=NEW.id
      ))
BEGIN SELECT RAISE(ABORT,'ItemInstance.state must match PlacedItem'); END;

CREATE TRIGGER trg_placed_item_identity_immutable
BEFORE UPDATE ON PlacedItem
FOR EACH ROW
WHEN NEW.id IS NOT OLD.id OR NEW.profileId IS NOT OLD.profileId OR
     NEW.itemInstanceId IS NOT OLD.itemInstanceId OR NEW.placedAtUtc IS NOT OLD.placedAtUtc
BEGIN SELECT RAISE(ABORT,'PlacedItem identity is immutable'); END;

-- XP journal is authoritative; Pet.experience is a mechanically maintained cache.
CREATE TRIGGER trg_reward_xp_nonnegative_projection
BEFORE INSERT ON RewardGrant
FOR EACH ROW
WHEN NEW.rewardType='xp' AND (
  NOT EXISTS (SELECT 1 FROM Pet p WHERE p.profileId=NEW.profileId)
  OR COALESCE((SELECT SUM(amount) FROM RewardGrant
               WHERE profileId=NEW.profileId AND rewardType='xp'),0) + NEW.amount < 0
)
BEGIN SELECT RAISE(ABORT,'XP grant requires Pet and cannot make total XP negative'); END;

CREATE TRIGGER trg_reward_xp_update_pet_cache
AFTER INSERT ON RewardGrant
FOR EACH ROW
WHEN NEW.rewardType='xp'
BEGIN
  UPDATE Pet
  SET experience=COALESCE((SELECT SUM(amount) FROM RewardGrant
                           WHERE profileId=NEW.profileId AND rewardType='xp'),0),
      updatedAtUtc=MAX(updatedAtUtc,NEW.createdAtUtc)
  WHERE profileId=NEW.profileId;
END;

CREATE TRIGGER trg_pet_experience_insert_matches_ledger
BEFORE INSERT ON Pet
FOR EACH ROW
WHEN NEW.experience <> COALESCE((SELECT SUM(amount) FROM RewardGrant
                                 WHERE profileId=NEW.profileId AND rewardType='xp'),0)
BEGIN SELECT RAISE(ABORT,'Pet.experience must equal XP journal'); END;

CREATE TRIGGER trg_pet_experience_update_matches_ledger
BEFORE UPDATE OF experience ON Pet
FOR EACH ROW
WHEN NEW.experience <> COALESCE((SELECT SUM(amount) FROM RewardGrant
                                 WHERE profileId=NEW.profileId AND rewardType='xp'),0)
BEGIN SELECT RAISE(ABORT,'Pet.experience is a derived XP cache'); END;

CREATE TRIGGER trg_pet_no_replace
BEFORE INSERT ON Pet
FOR EACH ROW
WHEN EXISTS (SELECT 1 FROM Pet WHERE id=NEW.id OR profileId=NEW.profileId)
BEGIN SELECT RAISE(ABORT,'Pet already exists; use update'); END;


-- TIME-001: polymorphic target validation. This is intentionally trigger-guarded,
-- because targetEntityId refers to Habit, Task, or Goal based on eventType.
CREATE TRIGGER trg_completion_evidence_target_guard
BEFORE INSERT ON CompletionTimeEvidence
FOR EACH ROW
WHEN (NEW.eventType='habit_completion' AND NOT EXISTS (
        SELECT 1 FROM Habit h WHERE h.profileId=NEW.profileId AND h.id=NEW.targetEntityId))
  OR (NEW.eventType='task_completion' AND NOT EXISTS (
        SELECT 1 FROM Task t WHERE t.profileId=NEW.profileId AND t.id=NEW.targetEntityId))
  OR (NEW.eventType='goal_completion' AND NOT EXISTS (
        SELECT 1 FROM Goal g WHERE g.profileId=NEW.profileId AND g.id=NEW.targetEntityId))
BEGIN SELECT RAISE(ABORT,'CompletionTimeEvidence target does not exist in profile'); END;

-- A canonical fact may only be materialized from a verified same-boot chain.
CREATE TRIGGER trg_habit_completion_requires_time_evidence
BEFORE INSERT ON HabitCompletion
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM CompletionTimeEvidence e
  WHERE e.profileId=NEW.profileId AND e.id=NEW.id
    AND e.eventType='habit_completion' AND e.targetEntityId=NEW.habitId
    AND e.resolutionStatus='pending' AND e.resolvedUtcMs IS NOT NULL
    AND e.evidenceQuality IN ('TRUSTED_ANCHOR_CHAIN','BOOT_STABILITY_ASSUMED')
    AND e.resolvedUtcMs=NEW.completedAtUtc AND e.timezoneSnapshot=NEW.timezoneSnapshot
)
BEGIN SELECT RAISE(ABORT,'HabitCompletion requires matching verified TIME-001 evidence'); END;

CREATE TRIGGER trg_task_completion_requires_time_evidence
BEFORE INSERT ON TaskCompletion
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM CompletionTimeEvidence e
  WHERE e.profileId=NEW.profileId AND e.id=NEW.id
    AND e.eventType='task_completion' AND e.targetEntityId=NEW.taskId
    AND e.resolutionStatus='pending' AND e.resolvedUtcMs IS NOT NULL
    AND e.evidenceQuality IN ('TRUSTED_ANCHOR_CHAIN','BOOT_STABILITY_ASSUMED')
    AND e.resolvedUtcMs=NEW.completedAtUtc AND e.timezoneSnapshot=NEW.timezoneSnapshot
)
BEGIN SELECT RAISE(ABORT,'TaskCompletion requires matching verified TIME-001 evidence'); END;

CREATE TRIGGER trg_goal_completion_requires_time_evidence
BEFORE INSERT ON GoalCompletion
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM CompletionTimeEvidence e
  WHERE e.profileId=NEW.profileId AND e.id=NEW.id
    AND e.eventType='goal_completion' AND e.targetEntityId=NEW.goalId
    AND e.resolutionStatus='pending' AND e.resolvedUtcMs IS NOT NULL
    AND e.evidenceQuality IN ('TRUSTED_ANCHOR_CHAIN','BOOT_STABILITY_ASSUMED')
    AND e.resolvedUtcMs=NEW.completedAtUtc AND e.timezoneSnapshot=NEW.timezoneSnapshot
)
BEGIN SELECT RAISE(ABORT,'GoalCompletion requires matching verified TIME-001 evidence'); END;

-- Canonical row insertion consumes evidence inside the same transaction.
CREATE TRIGGER trg_habit_completion_materializes_evidence
AFTER INSERT ON HabitCompletion
FOR EACH ROW
BEGIN
  UPDATE CompletionTimeEvidence SET resolutionStatus='materialized'
  WHERE profileId=NEW.profileId AND id=NEW.id AND resolutionStatus='pending';
END;
CREATE TRIGGER trg_task_completion_materializes_evidence
AFTER INSERT ON TaskCompletion
FOR EACH ROW
BEGIN
  UPDATE CompletionTimeEvidence SET resolutionStatus='materialized'
  WHERE profileId=NEW.profileId AND id=NEW.id AND resolutionStatus='pending';
END;
CREATE TRIGGER trg_goal_completion_materializes_evidence
AFTER INSERT ON GoalCompletion
FOR EACH ROW
BEGIN
  UPDATE CompletionTimeEvidence SET resolutionStatus='materialized'
  WHERE profileId=NEW.profileId AND id=NEW.id AND resolutionStatus='pending';
END;

-- Evidence payload is immutable; only pending -> materialized is permitted, and
-- only after the matching canonical completion row exists.
CREATE TRIGGER trg_completion_evidence_update_guard
BEFORE UPDATE ON CompletionTimeEvidence
FOR EACH ROW
WHEN NEW.id IS NOT OLD.id OR NEW.profileId IS NOT OLD.profileId OR
     NEW.eventType IS NOT OLD.eventType OR NEW.targetEntityId IS NOT OLD.targetEntityId OR
     NEW.clientActionId IS NOT OLD.clientActionId OR NEW.trustStateAtCapture IS NOT OLD.trustStateAtCapture OR
     NEW.evidenceQuality IS NOT OLD.evidenceQuality OR NEW.observedWallTimeMs IS NOT OLD.observedWallTimeMs OR
     NEW.elapsedRealtimeMs IS NOT OLD.elapsedRealtimeMs OR NEW.bootCount IS NOT OLD.bootCount OR
     NEW.bootSessionId IS NOT OLD.bootSessionId OR NEW.anchorRevision IS NOT OLD.anchorRevision OR
     NEW.timezoneSnapshot IS NOT OLD.timezoneSnapshot OR NEW.observedUtcOffsetSeconds IS NOT OLD.observedUtcOffsetSeconds OR
     NEW.resolvedUtcMs IS NOT OLD.resolvedUtcMs OR NEW.resolvedUtcOffsetSeconds IS NOT OLD.resolvedUtcOffsetSeconds OR
     NEW.sourcePayloadJson IS NOT OLD.sourcePayloadJson OR NEW.sourcePayloadHash IS NOT OLD.sourcePayloadHash OR
     NEW.rewardPlanSnapshotJson IS NOT OLD.rewardPlanSnapshotJson OR NEW.rewardPlanHash IS NOT OLD.rewardPlanHash OR
     NOT (OLD.resolutionStatus='pending' AND NEW.resolutionStatus='materialized' AND (
       (NEW.eventType='habit_completion' AND EXISTS (SELECT 1 FROM HabitCompletion c WHERE c.profileId=NEW.profileId AND c.id=NEW.id)) OR
       (NEW.eventType='task_completion' AND EXISTS (SELECT 1 FROM TaskCompletion c WHERE c.profileId=NEW.profileId AND c.id=NEW.id)) OR
       (NEW.eventType='goal_completion' AND EXISTS (SELECT 1 FROM GoalCompletion c WHERE c.profileId=NEW.profileId AND c.id=NEW.id))
     ))
BEGIN SELECT RAISE(ABORT,'CompletionTimeEvidence update not allowed'); END;

CREATE TRIGGER trg_completion_evidence_no_delete
BEFORE DELETE ON CompletionTimeEvidence
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database' AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'CompletionTimeEvidence deletion requires matching active purge context'); END;

-- Completion-sourced RewardGrant rows must be backed by the exact evidence and
-- by a component present in its immutable reward-plan snapshot. Unverified captures
-- may issue only NONE components; INTEGRITY_LOCKED never issues a grant.
CREATE TRIGGER trg_completion_reward_grant_temporal_guard
BEFORE INSERT ON RewardGrant
FOR EACH ROW
WHEN NEW.sourceType IN ('habit_completion','goal_completion')
 AND NOT EXISTS (
   SELECT 1 FROM CompletionTimeEvidence e
   JOIN json_each(e.rewardPlanSnapshotJson) AS component
   WHERE e.profileId=NEW.profileId AND e.id=NEW.sourceId
     AND e.trustStateAtCapture<>'INTEGRITY_LOCKED'
     AND ((NEW.sourceType='habit_completion' AND e.eventType='habit_completion') OR
          (NEW.sourceType='goal_completion' AND e.eventType='goal_completion'))
     AND json_extract(component.value,'$.componentKey')=NEW.componentKey
     AND json_extract(component.value,'$.rewardType')=NEW.rewardType
     AND (
       (e.resolvedUtcMs IS NOT NULL AND e.resolutionStatus='materialized') OR
       (e.resolvedUtcMs IS NULL AND e.resolutionStatus='unverifiable'
         AND json_extract(component.value,'$.dependencyClass')='NONE')
     )
 )
BEGIN SELECT RAISE(ABORT,'completion RewardGrant requires eligible TIME-001 evidence and component'); END;

CREATE TRIGGER trg_completion_reward_decision_integrity_guard
BEFORE INSERT ON CompletionRewardDecision
FOR EACH ROW
WHEN NOT EXISTS (SELECT 1 FROM CompletionTimeEvidence e WHERE e.profileId=NEW.profileId AND e.id=NEW.evidenceId)
  OR EXISTS (
      SELECT 1 FROM CompletionTimeEvidence e
      WHERE e.profileId=NEW.profileId AND e.id=NEW.evidenceId
        AND ((e.resolvedUtcMs IS NOT NULL AND e.resolutionStatus<>'materialized') OR
             (e.resolvedUtcMs IS NULL AND e.resolutionStatus<>'unverifiable' AND e.resolutionStatus<>'legacy_materialized'))
  )
  OR NOT EXISTS (
      SELECT 1 FROM CompletionTimeEvidence e, json_each(e.rewardPlanSnapshotJson) AS component
      WHERE e.profileId=NEW.profileId AND e.id=NEW.evidenceId
        AND json_extract(component.value,'$.componentKey')=NEW.componentKey
        AND json_extract(component.value,'$.dependencyClass')=NEW.dependencyClass
  )
  OR (NEW.dependencyClass IN ('DAY','PERIOD') AND
      (SELECT e.resolvedUtcMs FROM CompletionTimeEvidence e WHERE e.profileId=NEW.profileId AND e.id=NEW.evidenceId) IS NULL
      AND NEW.decisionStatus<>'unverifiable')
  OR (NEW.decisionStatus='unverifiable' AND (NEW.dependencyClass='NONE' OR
      (SELECT e.resolvedUtcMs FROM CompletionTimeEvidence e WHERE e.profileId=NEW.profileId AND e.id=NEW.evidenceId) IS NOT NULL))
  OR (NEW.decisionStatus IN ('granted','satisfied_existing') AND
      (SELECT e.trustStateAtCapture FROM CompletionTimeEvidence e WHERE e.profileId=NEW.profileId AND e.id=NEW.evidenceId)='INTEGRITY_LOCKED')
  OR (NEW.decisionStatus IN ('granted','satisfied_existing') AND NOT EXISTS (
      SELECT 1 FROM CompletionTimeEvidence e JOIN RewardGrant rg
        ON rg.profileId=NEW.profileId AND rg.id=NEW.rewardGrantId
      WHERE e.profileId=NEW.profileId AND e.id=NEW.evidenceId
        AND rg.sourceId=e.id AND rg.componentKey=NEW.componentKey
        AND rg.sourceType=CASE e.eventType
          WHEN 'habit_completion' THEN 'habit_completion'
          WHEN 'goal_completion' THEN 'goal_completion'
          ELSE '__not_rewardable__' END
  ))
BEGIN SELECT RAISE(ABORT,'CompletionRewardDecision does not match temporal evidence or RewardGrant'); END;

CREATE TRIGGER trg_completion_reward_decision_no_update
BEFORE UPDATE ON CompletionRewardDecision
BEGIN SELECT RAISE(ABORT,'CompletionRewardDecision is append-only'); END;
CREATE TRIGGER trg_completion_reward_decision_no_delete
BEFORE DELETE ON CompletionRewardDecision
FOR EACH ROW
WHEN NOT EXISTS (
  SELECT 1 FROM DatabaseMetadata dm JOIN UserProfile up ON up.id=OLD.profileId
  WHERE dm.singletonKey='database' AND dm.activePurgeId IS NOT NULL
    AND dm.purgeProfileId=OLD.profileId AND dm.purgeStartedAtUtc IS NOT NULL
    AND dm.purgeDatabaseGeneration=dm.databaseGeneration AND up.deletionState='deleting'
)
BEGIN SELECT RAISE(ABORT,'CompletionRewardDecision deletion requires matching active purge context'); END;

-- Profile deletion gate and immutable profile ownership for the two new tables.
CREATE TRIGGER trg_completionevidence_deletion_gate_insert
BEFORE INSERT ON CompletionTimeEvidence FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing')<>'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;
CREATE TRIGGER trg_completionevidence_deletion_gate_update
BEFORE UPDATE ON CompletionTimeEvidence FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing')<>'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;
CREATE TRIGGER trg_completionrewarddecision_deletion_gate_insert
BEFORE INSERT ON CompletionRewardDecision FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing')<>'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;
CREATE TRIGGER trg_completionrewarddecision_deletion_gate_update
BEFORE UPDATE ON CompletionRewardDecision FOR EACH ROW
WHEN COALESCE((SELECT deletionState FROM UserProfile WHERE id=NEW.profileId),'missing')<>'active'
BEGIN SELECT RAISE(ABORT,'Profile deletion in progress or missing'); END;
CREATE TRIGGER trg_completionevidence_profile_immutable
BEFORE UPDATE OF profileId ON CompletionTimeEvidence FOR EACH ROW
WHEN NEW.profileId IS NOT OLD.profileId
BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;
CREATE TRIGGER trg_completionrewarddecision_profile_immutable
BEFORE UPDATE OF profileId ON CompletionRewardDecision FOR EACH ROW
WHEN NEW.profileId IS NOT OLD.profileId
BEGIN SELECT RAISE(ABORT,'profileId is immutable'); END;

-- No REPLACE/upsert overwrite is allowed for append-only or evidence identity keys.
CREATE TRIGGER trg_completionevidence_no_replace_0 BEFORE INSERT ON CompletionTimeEvidence FOR EACH ROW WHEN EXISTS (SELECT 1 FROM CompletionTimeEvidence WHERE id=NEW.id) BEGIN SELECT RAISE(ABORT,'CompletionTimeEvidence conflict; use idempotent lookup'); END;
CREATE TRIGGER trg_completionevidence_no_replace_1 BEFORE INSERT ON CompletionTimeEvidence FOR EACH ROW WHEN EXISTS (SELECT 1 FROM CompletionTimeEvidence WHERE profileId=NEW.profileId AND id=NEW.id) BEGIN SELECT RAISE(ABORT,'CompletionTimeEvidence conflict; use idempotent lookup'); END;
CREATE TRIGGER trg_completionevidence_no_replace_2 BEFORE INSERT ON CompletionTimeEvidence FOR EACH ROW WHEN EXISTS (SELECT 1 FROM CompletionTimeEvidence WHERE profileId=NEW.profileId AND clientActionId=NEW.clientActionId) BEGIN SELECT RAISE(ABORT,'CompletionTimeEvidence conflict; use idempotent lookup'); END;
CREATE TRIGGER trg_completionrewarddecision_no_replace_0 BEFORE INSERT ON CompletionRewardDecision FOR EACH ROW WHEN EXISTS (SELECT 1 FROM CompletionRewardDecision WHERE id=NEW.id) BEGIN SELECT RAISE(ABORT,'CompletionRewardDecision conflict; use idempotent lookup'); END;
CREATE TRIGGER trg_completionrewarddecision_no_replace_1 BEFORE INSERT ON CompletionRewardDecision FOR EACH ROW WHEN EXISTS (SELECT 1 FROM CompletionRewardDecision WHERE profileId=NEW.profileId AND id=NEW.id) BEGIN SELECT RAISE(ABORT,'CompletionRewardDecision conflict; use idempotent lookup'); END;
CREATE TRIGGER trg_completionrewarddecision_no_replace_2 BEFORE INSERT ON CompletionRewardDecision FOR EACH ROW WHEN EXISTS (SELECT 1 FROM CompletionRewardDecision WHERE profileId=NEW.profileId AND evidenceId=NEW.evidenceId AND componentKey=NEW.componentKey) BEGIN SELECT RAISE(ABORT,'CompletionRewardDecision conflict; use idempotent lookup'); END;
CREATE TRIGGER trg_completionrewarddecision_no_replace_3 BEFORE INSERT ON CompletionRewardDecision FOR EACH ROW WHEN NEW.rewardGrantId IS NOT NULL AND EXISTS (SELECT 1 FROM CompletionRewardDecision WHERE profileId=NEW.profileId AND rewardGrantId=NEW.rewardGrantId) BEGIN SELECT RAISE(ABORT,'CompletionRewardDecision conflict; use idempotent lookup'); END;

COMMIT;

PRAGMA user_version = 26;
PRAGMA foreign_key_check;
